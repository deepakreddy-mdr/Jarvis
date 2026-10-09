"""Small same-origin HTTP API and static frontend using Python's stdlib."""

from __future__ import annotations

import json
import logging
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from app.providers.base import ProviderError
from app.rag.pdf import DocumentError
from app.rag.service import RagError, RagService

_STATIC_DIR = Path(__file__).resolve().parent / "static"
_MAX_PDF_BYTES = 25 * 1024 * 1024
_MAX_JSON_BYTES = 64 * 1024
_SAFE_FILENAME = re.compile(r"[^A-Za-z0-9._() -]+")


class JarvisHttpServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def create_server(
    rag_service: RagService,
    *,
    logger: logging.Logger,
    port: int = 8765,
) -> JarvisHttpServer:
    """Create a local-only server with the supplied shared RAG service."""

    class Handler(BaseHTTPRequestHandler):
        server_version = "JARVISLocal/1"

        def log_message(self, format_string: str, *args: object) -> None:
            logger.info("HTTP request", extra={"event": "web_request"})

        def _json(self, status: HTTPStatus, body: dict[str, object]) -> None:
            encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(encoded)

        def _read_body(self, limit: int) -> bytes:
            raw_length = self.headers.get("Content-Length", "")
            try:
                length = int(raw_length)
            except ValueError:
                raise ValueError("Request size is missing or invalid.") from None
            if length < 0 or length > limit:
                raise ValueError("The uploaded request is too large.")
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError("The request ended before the full file was received.")
            return body

        def do_GET(self) -> None:  # noqa: N802 - stdlib handler interface
            route = urlsplit(self.path).path
            if route == "/api/status":
                self._json(HTTPStatus.OK, rag_service.status())
                return
            static_name = {"/": "index.html", "/app.css": "app.css", "/app.js": "app.js"}.get(route)
            if static_name is None:
                self._json(HTTPStatus.NOT_FOUND, {"error": "Page not found."})
                return
            path = _STATIC_DIR / static_name
            try:
                content = path.read_bytes()
            except OSError:
                self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "JARVIS interface is unavailable."})
                return
            content_type = "text/html; charset=utf-8" if static_name.endswith(".html") else "text/css; charset=utf-8" if static_name.endswith(".css") else "text/javascript; charset=utf-8"
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; connect-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:")
            self.end_headers()
            self.wfile.write(content)

        def do_POST(self) -> None:  # noqa: N802 - stdlib handler interface
            route = urlsplit(self.path).path
            if route == "/api/upload":
                if self.headers.get_content_type() != "application/pdf":
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "Choose a PDF file to upload."})
                    return
                try:
                    data = self._read_body(_MAX_PDF_BYTES)
                    raw_name = unquote(self.headers.get("X-File-Name", "document.pdf"))
                    name = Path(raw_name.replace("\\", "/")).name
                    name = _SAFE_FILENAME.sub("_", name).strip(" .")[:120]
                    if not name.lower().endswith(".pdf"):
                        raise DocumentError("The selected file must have a .pdf extension.")
                    info = rag_service.index_pdf(name, data)
                except ValueError as error:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                    return
                except RagError as error:
                    self._json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": str(error)})
                    return
                self._json(
                    HTTPStatus.OK,
                    {"document": {"id": info.document_id, "name": info.name, "pages": info.page_count, "chunks": info.chunk_count}},
                )
                return
            if route == "/api/ask":
                try:
                    if self.headers.get_content_type() != "application/json":
                        raise ValueError("Expected a JSON question.")
                    body = json.loads(self._read_body(_MAX_JSON_BYTES).decode("utf-8"))
                    question = body.get("question") if isinstance(body, dict) else None
                    if not isinstance(question, str):
                        raise ValueError("Enter a question first.")
                    answer = rag_service.ask(question)
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "The question request was invalid."})
                    return
                except ValueError as error:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                    return
                except RagError as error:
                    self._json(HTTPStatus.CONFLICT, {"error": str(error)})
                    return
                except ProviderError as error:
                    self._json(HTTPStatus.BAD_GATEWAY, {"error": str(error)})
                    return
                except Exception:
                    logger.error("Web question failed", extra={"event": "web_ask_error"})
                    self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "JARVIS could not answer right now. Try again."})
                    return
                self._json(HTTPStatus.OK, answer)
                return
            if route == "/api/clear":
                rag_service.clear()
                self._json(HTTPStatus.OK, {"status": "empty"})
                return
            self._json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})

    return JarvisHttpServer(("127.0.0.1", port), Handler)
