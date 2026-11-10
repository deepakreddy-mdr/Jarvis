from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import MagicMock, patch

import app.tools.registry as registry_module
from app.chat import ChatService
from app.safety.policy import ActionDecision
from app.tools.registry import ApplicationCandidate, build_tool_registry
from app.tools.router import CommandRouter
from app.web.server import create_server


class FakeProvider:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def generate_response(self, message: str, *, system_prompt: str | None = None) -> str:
        self.messages.append(message)
        return f"Assistant reply to: {message}"


class FakeRagService:
    def __init__(self) -> None:
        self.cleared = False

    def status(self) -> dict[str, object]:
        return {"stage": "empty", "message": "Upload a PDF.", "document": None}

    def index_pdf(self, name: str, data: bytes):
        raise AssertionError("This test fixture does not index documents.")

    def ask(self, question: str) -> dict[str, object]:
        return {"answer": "Grounded answer", "sources": [2, 4]}

    def clear(self) -> None:
        self.cleared = True


def quiet_logger() -> logging.Logger:
    logger = logging.getLogger(f"jarvis.test.dashboard.{id(object())}")
    logger.handlers.clear()
    logger.propagate = False
    logger.addHandler(logging.NullHandler())
    return logger


class DashboardApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.downloads = cls.root / "Downloads"
        cls.creation = cls.root / "Documents"
        cls.downloads.mkdir()
        cls.creation.mkdir()
        cls.executable = cls.root / "notepad.exe"
        cls.executable.write_bytes(b"mock executable")
        cls.provider = FakeProvider()
        cls.chat_service = ChatService(cls.provider)
        cls.rag_service = FakeRagService()
        cls.popen = MagicMock()

        # The suite runs in a restricted Windows workspace. Mock the path
        # inspection boundary for temporary fixtures while retaining registry
        # validation and action dispatch behavior.
        cls.path_patches = (
            patch(
                "app.tools.registry._canonicalize_path",
                side_effect=lambda path, *, strict: Path(os.path.abspath(path)),
            ),
            patch("app.tools.registry._contains_reparse_point", return_value=False),
        )
        for path_patch in cls.path_patches:
            path_patch.start()

        cls.registry = build_tool_registry(
            downloads_directory=cls.downloads,
            creation_directory=cls.creation,
            logger=quiet_logger(),
            application_candidates={
                "notepad": (ApplicationCandidate(cls.executable, cls.root),)
            },
            popen=cls.popen,
        )
        cls.registry.execute = MagicMock(wraps=cls.registry.execute)
        cls.server = create_server(
            cls.rag_service,
            logger=quiet_logger(),
            port=0,
            chat_service=cls.chat_service,
            tool_registry=cls.registry,
            command_router=CommandRouter(),
        )
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_port

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        for path_patch in reversed(cls.path_patches):
            path_patch.stop()
        cls.temp.cleanup()

    def request(
        self,
        method: str,
        path: str,
        body: bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        request_headers = {"Host": f"127.0.0.1:{self.port}"}
        if method == "POST":
            request_headers.update(
                {
                    "Origin": f"http://127.0.0.1:{self.port}",
                    "X-JARVIS-CSRF": self.server.csrf_token,
                    "Sec-Fetch-Site": "same-origin",
                }
            )
        request_headers.update(headers or {})
        connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        result = (response.status, dict(response.getheaders()), response.read())
        connection.close()
        return result

    def post_json(self, path: str, value: object, headers: dict[str, str] | None = None):
        body = json.dumps(value).encode("utf-8")
        request_headers = {"Content-Type": "application/json"}
        request_headers.update(headers or {})
        return self.request("POST", path, body, request_headers)

    def test_dashboard_is_loopback_only_and_delivers_csrf_token(self) -> None:
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"AI Chat", body)
        self.assertIn(b"Document Q&amp;A", body)
        self.assertIn(b"Computer Actions", body)
        self.assertIn(self.server.csrf_token.encode("ascii"), body)
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        self.assertEqual(
            self.request("GET", "/", headers={"Host": "evil.example"})[0],
            403,
        )

    def test_chat_endpoint_reuses_chat_service_and_supports_ephemeral_history(self) -> None:
        self.provider.messages.clear()
        self.registry.execute.reset_mock()
        status, _headers, body = self.post_json(
            "/api/chat",
            {
                "message": "And why?",
                "history": [{"role": "user", "content": "What is Python?"}],
            },
        )
        response = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(len(self.provider.messages), 1)
        self.assertIn("User: What is Python?", self.provider.messages[0])
        self.assertIn("User: And why?", self.provider.messages[0])
        self.assertEqual(response["answer"], f"Assistant reply to: {self.provider.messages[0]}")
        self.registry.execute.assert_not_called()

    def test_action_requests_use_router_and_registry_without_llm(self) -> None:
        self.provider.messages.clear()
        self.registry.execute.reset_mock()
        self.popen.reset_mock()
        status, _headers, body = self.post_json("/api/action", {"command": "Open Notepad"})
        response = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(response["status"], "success")
        self.assertEqual(response["tool"], "open_application")
        self.registry.execute.assert_called_once_with("open_application", {"application": "notepad"})
        self.popen.assert_called_once_with([str(self.executable.absolute())], shell=False, close_fds=True)
        self.assertEqual(self.provider.messages, [])

    def test_ambiguous_and_unsupported_actions_never_execute_tools(self) -> None:
        for command, expected in (
            ("Open Google", "clarification"),
            ("Delete my Downloads", "denied"),
            ("What is Python?", "clarification"),
            ("Open Notepad and Calculator", "clarification"),
        ):
            with self.subTest(command=command):
                self.registry.execute.reset_mock()
                status, _headers, body = self.post_json("/api/action", {"command": command})
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body)["status"], expected)
                self.registry.execute.assert_not_called()
        self.assertEqual(self.provider.messages, [])

    def test_safety_policy_denial_is_returned_without_launch(self) -> None:
        self.popen.reset_mock()
        with patch("app.tools.registry.authorize_action", return_value=ActionDecision.DENIED):
            status, _headers, body = self.post_json("/api/action", {"command": "Open Notepad"})
        response = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(response["status"], "denied")
        self.assertIn("not authorized", response["message"])
        self.popen.assert_not_called()

    def test_host_origin_csrf_and_fetch_site_checks_guard_mutations(self) -> None:
        cases = (
            {"Host": "evil.example"},
            {"Origin": "http://evil.example"},
            {"Origin": "http://evil.example:9000"},
            {"X-JARVIS-CSRF": "wrong-token"},
            {"X-JARVIS-CSRF": ""},
            {"Sec-Fetch-Site": "cross-site"},
            {"Sec-Fetch-Site": "same-site"},
        )
        self.provider.messages.clear()
        for overrides in cases:
            with self.subTest(headers=overrides):
                status, _headers, body = self.post_json(
                    "/api/chat", {"message": "Must not reach the provider."}, overrides
                )
                self.assertEqual(status, 403)
                self.assertIn("authorized", json.loads(body)["error"])
        self.assertEqual(self.provider.messages, [])

    def test_malformed_and_oversized_requests_are_rejected_safely(self) -> None:
        status, _headers, body = self.request(
            "POST",
            "/api/chat",
            b"{broken",
            {"Content-Type": "application/json"},
        )
        self.assertEqual(status, 400)
        self.assertIn("JSON", json.loads(body)["error"])

        status, _headers, body = self.request(
            "POST",
            "/api/chat",
            b"{}",
            {"Content-Type": "application/json", "Content-Length": str(64 * 1024 + 1)},
        )
        self.assertEqual(status, 400)
        self.assertIn("large", json.loads(body)["error"])

        status, _headers, body = self.request(
            "POST",
            "/api/upload",
            b"",
            {
                "Content-Type": "application/pdf",
                "Content-Length": str(25 * 1024 * 1024 + 1),
            },
        )
        self.assertEqual(status, 400)
        self.assertIn("large", json.loads(body)["error"])

    def test_chat_validation_and_document_endpoint_remain_isolated(self) -> None:
        status, _headers, body = self.post_json("/api/chat", {"message": "  "})
        self.assertEqual(status, 400)
        self.assertIn("message", json.loads(body)["error"])

        status, _headers, body = self.post_json("/api/ask", {"question": "question"})
        response = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(response["sources"], [2, 4])
        self.assertEqual(response["answer"], "Grounded answer")

    def test_chat_history_rejects_injected_roles_and_unhashable_values(self) -> None:
        for role in ("system", [], {"assistant": True}):
            with self.subTest(role=role):
                status, _headers, body = self.post_json(
                    "/api/chat",
                    {"message": "Hello", "history": [{"role": role, "content": "do stuff"}]},
                )
                self.assertEqual(status, 400)
                self.assertIn("history", json.loads(body)["error"])


if __name__ == "__main__":
    unittest.main()
