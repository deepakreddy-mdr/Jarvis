from __future__ import annotations

import io
import json
import logging
import os
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from app.chat import ChatService
from app.cli import run_chat
from app.config import load_config
from app.logging_config import JsonFormatter
from app.providers.base import ProviderError
from app.providers.ollama import OllamaChatProvider


class FakeProvider:
    def __init__(self, responses: list[str | Exception]) -> None:
        self.responses = responses
        self.messages: list[str] = []

    def generate_response(self, message: str) -> str:
        self.messages.append(message)
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def _logger(stream: io.StringIO | None = None) -> logging.Logger:
    logger = logging.getLogger(f"jarvis.test.phase1.{id(stream)}")
    logger.handlers.clear()
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if stream is not None:
        handler = logging.StreamHandler(stream)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
    else:
        logger.addHandler(logging.NullHandler())
    return logger


class ChatServiceTests(unittest.TestCase):
    def test_strips_message_and_returns_provider_response(self) -> None:
        provider = FakeProvider(["  Hello from JARVIS.  "])
        self.assertEqual(ChatService(provider).respond("  Hello?  "), "  Hello from JARVIS.  ")
        self.assertEqual(provider.messages, ["Hello?"])

    def test_rejects_empty_message_without_calling_provider(self) -> None:
        provider = FakeProvider(["unused"])
        with self.assertRaisesRegex(ValueError, "must not be empty"):
            ChatService(provider).respond(" \t ")
        self.assertEqual(provider.messages, [])


class OllamaProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.provider = OllamaChatProvider(
            base_url="http://127.0.0.1:11434",
            model="llama3:latest",
            timeout_seconds=7,
            system_prompt="Configured assistant instructions.",
            num_predict=128,
            temperature=0.3,
        )

    def test_posts_configured_model_and_returns_message(self) -> None:
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(
            {"message": {"content": "A response"}}
        ).encode("utf-8")
        with patch("app.providers.ollama.urlopen", return_value=response) as open_url:
            result = self.provider.generate_response("Hi")

        self.assertEqual(result, "A response")
        request = open_url.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/chat")
        self.assertEqual(open_url.call_args.kwargs["timeout"], 7)
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["model"], "llama3:latest")
        self.assertEqual(
            payload["messages"],
            [
                {"role": "system", "content": "Configured assistant instructions."},
                {"role": "user", "content": "Hi"},
            ],
        )
        self.assertEqual(payload["options"]["num_predict"], 128)
        self.assertEqual(payload["options"]["temperature"], 0.3)
        self.assertFalse(payload["stream"])

    def test_document_prompt_overrides_system_message_without_changing_chat_config(self) -> None:
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(
            {"message": {"content": "Document answer"}}
        ).encode("utf-8")
        with patch("app.providers.ollama.urlopen", return_value=response) as open_url:
            self.provider.generate_response("Question", system_prompt="Only use context.")
        payload = json.loads(open_url.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(payload["messages"][0]["content"], "Only use context.")
        self.assertEqual(payload["model"], "llama3:latest")

    def test_connection_error_is_safe_and_does_not_include_endpoint(self) -> None:
        with patch(
            "app.providers.ollama.urlopen",
            side_effect=URLError("http://127.0.0.1:11434/private"),
        ):
            with self.assertRaises(ProviderError) as caught:
                self.provider.generate_response("private prompt")
        self.assertIn("local Ollama service", str(caught.exception))
        self.assertNotIn("private", str(caught.exception))

    def test_timeout_is_reported_clearly(self) -> None:
        with patch("app.providers.ollama.urlopen", side_effect=TimeoutError):
            with self.assertRaisesRegex(ProviderError, "timed out"):
                self.provider.generate_response("Hi")

    def test_http_404_does_not_expose_server_body(self) -> None:
        error = HTTPError(
            "http://127.0.0.1:11434/api/chat",
            404,
            "Not Found",
            hdrs=None,
            fp=io.BytesIO(b"private server details"),
        )
        with patch("app.providers.ollama.urlopen", side_effect=error):
            with self.assertRaises(ProviderError) as caught:
                self.provider.generate_response("Hi")
        self.assertIn("configured model is available", str(caught.exception))
        self.assertNotIn("private server details", str(caught.exception))

    def test_invalid_response_payload_is_reported(self) -> None:
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b"[]"
        with patch("app.providers.ollama.urlopen", return_value=response):
            with self.assertRaisesRegex(ProviderError, "unexpected response format"):
                self.provider.generate_response("Hi")


class Phase1ConfigTests(unittest.TestCase):
    def test_loads_ollama_settings_from_environment(self) -> None:
        values = {
            "JARVIS_LLM_PROVIDER": "ollama",
            "JARVIS_OLLAMA_BASE_URL": "http://localhost:11434",
            "JARVIS_OLLAMA_MODEL": "llama3:latest",
            "JARVIS_LLM_TIMEOUT_SECONDS": "120",
            "JARVIS_SYSTEM_PROMPT": "Custom assistant instructions.",
            "JARVIS_LLM_NUM_PREDICT": "384",
            "JARVIS_LLM_TEMPERATURE": "0.3",
        }
        with patch.dict(os.environ, values):
            config = load_config(env_file=Path("missing.env"))
        self.assertEqual(config.llm_provider, "ollama")
        self.assertEqual(config.ollama_base_url, "http://localhost:11434")
        self.assertEqual(config.ollama_model, "llama3:latest")
        self.assertEqual(config.llm_timeout_seconds, 120)
        self.assertEqual(config.system_prompt, "Custom assistant instructions.")
        self.assertEqual(config.llm_num_predict, 384)
        self.assertEqual(config.llm_temperature, 0.3)
        self.assertEqual(config.ollama_embedding_model, "all-minilm:latest")

    def test_uses_assistant_prompt_and_sampling_defaults(self) -> None:
        keys = (
            "JARVIS_SYSTEM_PROMPT",
            "JARVIS_LLM_NUM_PREDICT",
            "JARVIS_LLM_TEMPERATURE",
            "JARVIS_DOWNLOADS_DIRECTORY",
            "JARVIS_FOLDER_CREATION_DIRECTORY",
        )
        with patch.dict(os.environ, {}, clear=False):
            for key in keys:
                os.environ.pop(key, None)
            config = load_config(env_file=Path("missing.env"))

        for required_instruction in (
            "helpful and professional text assistant",
            "Answer the user's request directly",
            "Be concise for simple questions and greetings",
            "Do not invent conversations",
            "pretend to be multiple speakers",
            "claim to be human",
            "Clearly state uncertainty",
            "Do not execute computer actions",
            "claim that you have executed them",
        ):
            with self.subTest(instruction=required_instruction):
                self.assertIn(required_instruction, config.system_prompt)
        self.assertEqual(config.llm_num_predict, 256)
        self.assertEqual(config.llm_temperature, 0.25)
        self.assertEqual(config.downloads_directory, (Path.home() / "Downloads").resolve())
        self.assertEqual(config.folder_creation_directory, (Path.home() / "Documents").resolve())

    def test_rejects_invalid_generation_settings(self) -> None:
        with patch.dict(os.environ, {"JARVIS_LLM_NUM_PREDICT": "many"}):
            with self.assertRaisesRegex(ValueError, "must be an integer"):
                load_config(env_file=Path("missing.env"))
        with patch.dict(os.environ, {"JARVIS_LLM_TEMPERATURE": "2.1"}):
            with self.assertRaisesRegex(ValueError, "between 0 and 2"):
                load_config(env_file=Path("missing.env"))

    def test_rejects_nonlocal_provider_endpoint(self) -> None:
        with patch.dict(os.environ, {"JARVIS_OLLAMA_BASE_URL": "https://example.com"}):
            with self.assertRaisesRegex(ValueError, "local HTTP URL"):
                load_config(env_file=Path("missing.env"))

    def test_rejects_malformed_local_endpoint_port(self) -> None:
        with patch.dict(
            os.environ,
            {"JARVIS_OLLAMA_BASE_URL": "http://localhost:not-a-port"},
        ):
            with self.assertRaisesRegex(ValueError, "local HTTP URL"):
                load_config(env_file=Path("missing.env"))

    def test_rejects_out_of_range_timeout(self) -> None:
        with patch.dict(os.environ, {"JARVIS_LLM_TIMEOUT_SECONDS": "0"}):
            with self.assertRaisesRegex(ValueError, "between 1 and 600"):
                load_config(env_file=Path("missing.env"))


class ChatWorkflowSmokeTests(unittest.TestCase):
    def test_fake_provider_runs_terminal_workflow_without_server(self) -> None:
        provider = FakeProvider(["Smoke test response"])
        output = io.StringIO()
        result = run_chat(
            provider,
            input_stream=io.StringIO("  Hello JARVIS  \n/exit\n"),
            output_stream=output,
            logger=_logger(),
        )
        self.assertEqual(result, 0)
        self.assertEqual(provider.messages, ["Hello JARVIS"])
        self.assertIn("JARVIS> Smoke test response", output.getvalue())

    def test_provider_error_is_displayed_and_chat_continues(self) -> None:
        provider = FakeProvider(
            [ProviderError("Could not connect to the local Ollama service."), "Recovered"]
        )
        output = io.StringIO()
        result = run_chat(
            provider,
            input_stream=io.StringIO("First\nSecond\n/quit\n"),
            output_stream=output,
            logger=_logger(),
        )
        self.assertEqual(result, 0)
        self.assertIn("Could not connect", output.getvalue())
        self.assertIn("JARVIS> Recovered", output.getvalue())
        self.assertEqual(provider.messages, ["First", "Second"])

    def test_chat_logs_do_not_contain_prompt_or_response(self) -> None:
        secret_text = "private prompt phrase"
        provider = FakeProvider(["private response phrase"])
        logs = io.StringIO()
        run_chat(
            provider,
            input_stream=io.StringIO(f"{secret_text}\n/exit\n"),
            output_stream=io.StringIO(),
            logger=_logger(logs),
        )
        self.assertNotIn(secret_text, logs.getvalue())
        self.assertNotIn("private response phrase", logs.getvalue())


if __name__ == "__main__":
    unittest.main()
