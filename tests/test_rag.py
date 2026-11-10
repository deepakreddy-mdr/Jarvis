from __future__ import annotations

import io
import json
import logging
import threading
import unittest
from http.client import HTTPConnection
from urllib.error import HTTPError
from unittest.mock import patch

from app.chat import ChatService
from app.rag.embeddings import EmbeddingError, OllamaEmbedder
from app.rag.index import VectorIndex
from app.rag.models import DocumentChunk, PageText
from app.rag.pdf import DocumentError, chunk_pages, extract_pdf_pages
from app.rag.service import RagError, RagService
from app.web.server import create_server


class FakeEmbedder:
    def embed(self, text: str) -> list[float]:
        lowered = text.casefold()
        if "supervised" in lowered or "labeled" in lowered:
            return [1.0, 0.0, 0.0]
        if "joke" in lowered or "weather" in lowered:
            return [0.0, 1.0, 0.0]
        return [0.0, 0.0, 1.0]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(text) for text in texts]


class CaptureProvider:
    def __init__(self, response: str = "Supervised learning uses labeled examples. [Page 2]"):
        self.response = response
        self.calls: list[tuple[str, str | None]] = []

    def generate_response(self, message: str, *, system_prompt: str | None = None) -> str:
        self.calls.append((message, system_prompt))
        return self.response


def quiet_logger() -> logging.Logger:
    logger = logging.getLogger(f"rag-tests-{id(object())}")
    logger.handlers.clear()
    logger.addHandler(logging.NullHandler())
    logger.propagate = False
    return logger


class PdfProcessingTests(unittest.TestCase):
    def test_rejects_non_pdf_and_empty_text_pdf(self) -> None:
        with self.assertRaisesRegex(DocumentError, "not a valid PDF"):
            extract_pdf_pages(b"hello")
        reader = type("Reader", (), {"is_encrypted": False, "pages": []})
        with patch("app.rag.pdf.PdfReader", return_value=reader()):
            with self.assertRaisesRegex(DocumentError, "any pages"):
                extract_pdf_pages(b"%PDF-1.4 test")

    def test_preserves_one_based_page_numbers(self) -> None:
        page1 = type("Page", (), {"extract_text": lambda self: ""})()
        page2 = type("Page", (), {"extract_text": lambda self: "Supervised learning uses labels."})()
        reader = type("Reader", (), {"is_encrypted": False, "pages": [page1, page2]})()
        with patch("app.rag.pdf.PdfReader", return_value=reader):
            pages = extract_pdf_pages(b"%PDF-1.4 test")
        self.assertEqual(len(pages), 2)
        self.assertEqual(pages[1], PageText(2, "Supervised learning uses labels."))

    def test_chunking_retains_source_page_and_overlap(self) -> None:
        pages = [PageText(4, "a" * 1200), PageText(9, "second page")]
        chunks = chunk_pages(pages, chunk_size=1000, overlap=150)
        self.assertEqual([page for page, _ in chunks], [4, 4, 9])
        self.assertEqual(chunks[0][1][-150:], chunks[1][1][:150])
        with self.assertRaises(ValueError):
            chunk_pages(pages, chunk_size=100, overlap=100)


class EmbeddingTests(unittest.TestCase):
    def test_uses_configured_model_and_local_embeddings_endpoint(self) -> None:
        response = io.BytesIO(json.dumps({"embeddings": [[1, 2, 3]]}).encode())
        with patch("app.rag.embeddings.urlopen", return_value=response) as urlopen:
            result = OllamaEmbedder(
                base_url="http://127.0.0.1:11434", model="embed-test", timeout_seconds=6
            ).embed("some text")
        self.assertEqual(result, [1.0, 2.0, 3.0])
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/embed")
        self.assertEqual(json.loads(request.data), {"model": "embed-test", "input": ["some text"]})

    def test_batch_embedding_sends_multiple_inputs_and_validates_vectors(self) -> None:
        response = io.BytesIO(json.dumps({"embeddings": [[1, 0], [0, 1]]}).encode())
        with patch("app.rag.embeddings.urlopen", return_value=response) as urlopen:
            vectors = OllamaEmbedder(
                base_url="http://localhost:11434", model="embed-test", timeout_seconds=6
            ).embed_many(["first", "second"])
        self.assertEqual(vectors, [[1.0, 0.0], [0.0, 1.0]])
        self.assertEqual(json.loads(urlopen.call_args.args[0].data)["input"], ["first", "second"])

    def test_embedding_rejects_empty_inputs_and_response_count_or_dimension_mismatch(self) -> None:
        embedder = OllamaEmbedder(base_url="http://localhost:11434", model="e", timeout_seconds=5)
        with self.assertRaisesRegex(ValueError, "empty"):
            embedder.embed("")
        with self.assertRaisesRegex(ValueError, "empty"):
            embedder.embed_many([])
        for payload in (
            {"embeddings": [[1, 0]]},
            {"embeddings": [[1, 0], [0, 1, 0]]},
        ):
            with patch("app.rag.embeddings.urlopen", return_value=io.BytesIO(json.dumps(payload).encode())):
                with self.assertRaises(EmbeddingError):
                    embedder.embed_many(["one", "two"])

    def test_missing_model_and_http_server_error_are_reported_safely(self) -> None:
        embedder = OllamaEmbedder(base_url="http://localhost:11434", model="missing-model", timeout_seconds=5)
        for status, expected in ((404, "could not find"), (500, "HTTP 500")):
            error = HTTPError("http://localhost:11434/api/embed", status, "failure", None, io.BytesIO(b"private details"))
            with patch("app.rag.embeddings.urlopen", side_effect=error):
                with self.assertRaises(EmbeddingError) as caught:
                    embedder.embed_many(["text"])
            self.assertIn(expected, str(caught.exception))
            self.assertNotIn("private details", str(caught.exception))

    def test_rejects_invalid_embedding_result(self) -> None:
        response = io.BytesIO(b'{"embeddings": [[NaN]]}')
        with patch("app.rag.embeddings.urlopen", return_value=response):
            with self.assertRaises(EmbeddingError):
                OllamaEmbedder(base_url="http://localhost:11434", model="e", timeout_seconds=5).embed("x")


class VectorIndexTests(unittest.TestCase):
    def test_cosine_search_returns_relevant_metadata_and_respects_threshold(self) -> None:
        chunks = [
            DocumentChunk("id", "course.pdf", 2, "supervised learning"),
            DocumentChunk("id", "course.pdf", 5, "weather report"),
        ]
        index = VectorIndex(chunks, [[1, 0, 0], [0, 1, 0]])
        results = index.search([0.9, 0.1, 0], top_k=1, minimum_score=0.5)
        self.assertEqual(results[0].chunk.page_number, 2)
        self.assertGreater(results[0].score, 0.9)
        self.assertEqual(index.search([0, 1, 0], minimum_score=1.01), [])


class RagServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.provider = CaptureProvider()
        self.service = RagService(
            chat_service=ChatService(self.provider), embedder=FakeEmbedder(), logger=quiet_logger()
        )
        self.data = b"%PDF-1.4 test bytes"
        self.pages = [PageText(1, "Introduction."), PageText(2, "Supervised learning uses labeled examples.")]

    def index(self) -> None:
        with patch("app.rag.service.extract_pdf_pages", return_value=self.pages):
            self.service.index_pdf("machine-learning.pdf", self.data)

    def test_indexing_ready_status_and_same_document_reuses_vectors(self) -> None:
        embedder = FakeEmbedder()
        self.service = RagService(
            chat_service=ChatService(self.provider), embedder=embedder, logger=quiet_logger()
        )
        with patch("app.rag.service.extract_pdf_pages", return_value=self.pages) as extract:
            first = self.service.index_pdf("machine-learning.pdf", self.data)
            second = self.service.index_pdf("renamed.pdf", self.data)
        self.assertEqual(first, second)
        extract.assert_called_once()
        status = self.service.status()
        self.assertEqual(status["stage"], "ready")
        self.assertEqual(status["document"]["pages"], 2)
        self.assertEqual(status["document"]["chunks"], 2)

    def test_question_uses_existing_chat_service_with_context_and_sources(self) -> None:
        self.index()
        response = self.service.ask("What is supervised learning?")
        self.assertEqual(response["sources"], [2])
        self.assertIn("labeled examples", self.provider.calls[0][0])
        self.assertIn("Page 2", self.provider.calls[0][0])
        self.assertIn("only the supplied document context", self.provider.calls[0][1])
        self.assertIn("[Page N]", self.provider.calls[0][1])

    def test_unrelated_question_returns_not_found_without_llm(self) -> None:
        self.index()
        response = self.service.ask("What is the weather tomorrow?")
        self.assertEqual(response["sources"], [])
        self.assertIn("couldn't find enough information", response["answer"])
        self.assertEqual(self.provider.calls, [])

    def test_multiple_questions_reuse_the_same_document_index(self) -> None:
        self.index()
        first = self.service.ask("What is supervised learning?")
        second = self.service.ask("Explain labeled examples.")
        self.assertTrue(first["sources"])
        self.assertTrue(second["sources"])
        self.assertEqual(self.service.status()["stage"], "ready")
        self.assertEqual(len(self.provider.calls), 2)

    def test_empty_question_and_ask_before_document_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "question"):
            self.service.ask(" ")
        with self.assertRaisesRegex(RagError, "Upload and process"):
            self.service.ask("question")

    def test_index_failure_does_not_replace_existing_index(self) -> None:
        self.index()
        with patch("app.rag.service.extract_pdf_pages", side_effect=DocumentError("bad PDF")):
            with self.assertRaises(RagError):
                self.service.index_pdf("bad.pdf", b"%PDF-broken")
        response = self.service.ask("What is supervised learning?")
        self.assertEqual(response["sources"], [2])

    def test_embedding_failure_preserves_previous_ready_index(self) -> None:
        self.index()
        old_document = self.service.status()["document"]

        class FailingEmbedder:
            def embed(self, text: str) -> list[float]:
                raise EmbeddingError("Ollama embeddings returned HTTP 500.")

            def embed_many(self, texts: list[str]) -> list[list[float]]:
                raise EmbeddingError("Ollama embeddings returned HTTP 500.")

        self.service._embedder = FailingEmbedder()
        with patch("app.rag.service.extract_pdf_pages", return_value=[PageText(1, "replacement")]):
            with self.assertRaisesRegex(RagError, "HTTP 500"):
                self.service.index_pdf("replacement.pdf", b"%PDF-replacement")
        self.assertEqual(self.service.status()["document"], old_document)
        self.service._embedder = FakeEmbedder()
        self.assertEqual(self.service.ask("What is supervised learning?")["sources"], [2])

    def test_successful_replacement_switches_document_after_index_is_ready(self) -> None:
        self.index()
        replacement_pages = [PageText(1, "Weather data and forecasts.")]
        replacement_bytes = b"%PDF-1.4 replacement"
        with patch("app.rag.service.extract_pdf_pages", return_value=replacement_pages):
            replacement = self.service.index_pdf("weather.pdf", replacement_bytes)
        self.assertEqual(replacement.name, "weather.pdf")
        self.assertEqual(self.service.status()["document"]["name"], "weather.pdf")
        self.assertEqual(self.service.ask("What is the weather?")["sources"], [1])


class FakeWebService:
    def __init__(self) -> None:
        self.cleared = False

    def status(self):
        return {"stage": "ready", "document": None}

    def index_pdf(self, name: str, data: bytes):
        from app.rag.service import DocumentInfo

        return DocumentInfo("abc", name, 2, 3)

    def ask(self, question: str):
        if not question.strip():
            raise ValueError("Enter a question first.")
        return {"answer": "Answer [Page 2]", "sources": [2]}

    def clear(self):
        self.cleared = True


class WebApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.service = FakeWebService()
        cls.server = create_server(cls.service, logger=quiet_logger(), port=0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_port

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def request(self, method: str, path: str, body: bytes = b"", headers: dict[str, str] | None = None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
        request_headers = dict(headers or {})
        if method == "POST":
            request_headers.setdefault("Origin", f"http://127.0.0.1:{self.port}")
            request_headers.setdefault("X-JARVIS-CSRF", self.server.csrf_token)
            request_headers.setdefault("Sec-Fetch-Site", "same-origin")
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        result = (response.status, response.getheader("Content-Type"), response.read())
        connection.close()
        return result

    def test_frontend_and_status_are_served(self) -> None:
        status, content_type, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", content_type)
        self.assertIn(b"Ask JARVIS", body)
        self.assertEqual(self.request("GET", "/api/status")[0], 200)

    def test_upload_api_uses_pdf_content_and_sanitizes_name(self) -> None:
        status, _, body = self.request(
            "POST", "/api/upload", b"%PDF-1.4 fake",
            {"Content-Type": "application/pdf", "Content-Length": "13", "X-File-Name": "../../course.pdf"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["document"]["name"], "course.pdf")
        self.assertEqual(self.request("POST", "/api/clear")[0], 200)
        self.assertTrue(self.service.cleared)

    def test_invalid_upload_and_empty_question_are_friendly(self) -> None:
        status, _, body = self.request(
            "POST", "/api/upload", b"nope",
            {"Content-Type": "text/plain", "Content-Length": "4"},
        )
        self.assertEqual(status, 400)
        self.assertIn("PDF", json.loads(body)["error"])
        status, _, body = self.request(
            "POST", "/api/ask", b'{"question":"  "}',
            {"Content-Type": "application/json", "Content-Length": "17"},
        )
        self.assertEqual(status, 400)
        self.assertIn("question", json.loads(body)["error"])

    def test_answer_api_returns_sources(self) -> None:
        body = b'{"question":"test"}'
        status, _, result = self.request(
            "POST", "/api/ask", body,
            {"Content-Type": "application/json", "Content-Length": str(len(body))},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(result)["sources"], [2])


if __name__ == "__main__":
    unittest.main()
