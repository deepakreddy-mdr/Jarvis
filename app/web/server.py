"""Local-only dashboard API and static frontend using Python's stdlib."""

from __future__ import annotations

import hmac
import json
import logging
import re
import secrets
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from app.chat import ChatService
from app.providers.base import ProviderError
from app.rag.pdf import DocumentError
from app.rag.service import RagError, RagService
from app.tools.registry import ToolRegistry
from app.tools.router import CommandRouter

_STATIC_DIR = Path(__file__).resolve().parent / "static"
_MAX_PDF_BYTES = 25 * 1024 * 1024
_MAX_JSON_BYTES = 64 * 1024
_MAX_CHAT_HISTORY = 12
_MAX_CHAT_MESSAGE_CHARS = 8000
_MAX_ACTION_CHARS = 2000
_SAFE_FILENAME = re.compile(r"[^A-Za-z0-9._() -]+")
_JSON_CONTENT_TYPE = "application/json"


class JarvisHttpServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    csrf_token: str


def create_server(
    rag_service: RagService,
    *,
    logger: logging.Logger,
    port: int = 8765,
    chat_service: ChatService | None = None,
    tool_registry: ToolRegistry | None = None,
    command_router: CommandRouter | None = None,
) -> JarvisHttpServer:
    """Create a loopback-only dashboard API with shared assistant services."""

    csrf_token = secrets.token_urlsafe(32)

    def secure_equal(actual: str, expected: str) -> bool:
        return hmac.compare_digest(actual.encode("utf-8"), expected.encode("utf-8"))

    class Handler(BaseHTTPRequestHandler):
        server_version = "JARVISLocal/1"

        def log_message(self, format_string: str, *args: object) -> None:
            # BaseHTTPRequestHandler's arguments include the URL and may contain
            # user-provided data. Keep access logs free of prompts and filenames.
            logger.info("HTTP request", extra={"event": "web_request"})

        @property
        def _expected_authority(self) -> str:
            return f"127.0.0.1:{self.server.server_port}"

        def _json(self, status: HTTPStatus, body: dict[str, object]) -> None:
            encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(encoded)

        def _has_expected_host(self) -> bool:
            host = self.headers.get("Host", "")
            return secure_equal(host.casefold(), self._expected_authority.casefold())

        def _authorize_mutation(self) -> bool:
            expected_origin = f"http://{self._expected_authority}"
            origin = self.headers.get("Origin", "")
            token = self.headers.get("X-JARVIS-CSRF", "")
            fetch_site = self.headers.get("Sec-Fetch-Site", "").casefold()
            if (
                not self._has_expected_host()
                or not secure_equal(origin, expected_origin)
                or not secure_equal(token, csrf_token)
                or (fetch_site and fetch_site != "same-origin")
            ):
                self._json(HTTPStatus.FORBIDDEN, {"error": "This request is not authorized."})
                return False
            return True

        def _read_body(self, limit: int) -> bytes:
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) != 1 or self.headers.get("Transfer-Encoding") is not None:
                raise ValueError("Request size is missing or invalid.")
            raw_length = lengths[0]
            if not raw_length.isascii() or not raw_length.isdecimal():
                raise ValueError("Request size is missing or invalid.")
            length = int(raw_length)
            if length > limit:
                raise ValueError("The uploaded request is too large.")
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError("The request ended before the full file was received.")
            return body

        def _read_json(self) -> dict[str, object]:
            if self.headers.get_content_type() != _JSON_CONTENT_TYPE:
                raise ValueError("Expected a JSON request.")
            try:
                body = json.loads(self._read_body(_MAX_JSON_BYTES).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ValueError("The request body was invalid JSON.") from None
            if not isinstance(body, dict):
                raise ValueError("The request body must be a JSON object.")
            return body

        def do_GET(self) -> None:  # noqa: N802 - stdlib handler interface
            if not self._has_expected_host():
                self._json(HTTPStatus.FORBIDDEN, {"error": "This request is not authorized."})
                return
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
            if static_name == "index.html":
                content = content.replace(b"__JARVIS_CSRF_TOKEN__", csrf_token.encode("ascii"))
            content_type = (
                "text/html; charset=utf-8"
                if static_name.endswith(".html")
                else "text/css; charset=utf-8"
                if static_name.endswith(".css")
                else "text/javascript; charset=utf-8"
            )
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store" if static_name == "index.html" else "public, max-age=300")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; connect-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:",
            )
            self.end_headers()
            self.wfile.write(content)

        def do_POST(self) -> None:  # noqa: N802 - stdlib handler interface
            if not self._authorize_mutation():
                return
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
                    {
                        "document": {
                            "id": info.document_id,
                            "name": info.name,
                            "pages": info.page_count,
                            "chunks": info.chunk_count,
                        }
                    },
                )
                return
            if route == "/api/ask":
                try:
                    body = self._read_json()
                    question = body.get("question")
                    if not isinstance(question, str):
                        raise ValueError("Enter a question first.")
                    answer = rag_service.ask(question)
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
            if route == "/api/chat":
                if chat_service is None:
                    self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "AI chat is unavailable."})
                    return
                try:
                    body = self._read_json()
                    message = body.get("message")
                    if not isinstance(message, str) or not message.strip():
                        raise ValueError("Enter a message first.")
                    if len(message) > _MAX_CHAT_MESSAGE_CHARS:
                        raise ValueError("The message is too long.")
                    history = _validate_chat_history(body.get("history", []))
                    prompt = _build_chat_prompt(history, message)
                    answer = chat_service.respond(prompt)
                except ValueError as error:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                    return
                except ProviderError as error:
                    self._json(HTTPStatus.BAD_GATEWAY, {"error": str(error)})
                    return
                except Exception:
                    logger.error("Web chat failed", extra={"event": "web_chat_error"})
                    self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "JARVIS chat failed. Try again."})
                    return
                self._json(HTTPStatus.OK, {"answer": answer})
                return
            if route == "/api/action":
                if tool_registry is None or command_router is None:
                    self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Computer actions are unavailable."})
                    return
                try:
                    body = self._read_json()
                    command = body.get("command")
                    if not isinstance(command, str) or not command.strip():
                        raise ValueError("Enter a computer-action request.")
                    if len(command) > _MAX_ACTION_CHARS:
                        raise ValueError("The action request is too long.")
                except ValueError as error:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                    return

                route_result = command_router.route(command)
                if route_result.kind == "clarify":
                    self._json(
                        HTTPStatus.OK,
                        {"status": "clarification", "message": route_result.message},
                    )
                    return
                if route_result.kind == "unsupported":
                    self._json(
                        HTTPStatus.OK,
                        {"status": "denied", "message": route_result.message},
                    )
                    return
                if route_result.kind != "action" or route_result.tool_name is None:
                    self._json(
                        HTTPStatus.OK,
                        {
                            "status": "clarification",
                            "message": "I couldn't match that to a supported computer action.",
                        },
                    )
                    return
                result = tool_registry.execute(route_result.tool_name, route_result.arguments)
                status = "success" if result.success else "denied" if "not authorized" in result.message.casefold() else "failure"
                self._json(
                    HTTPStatus.OK,
                    {
                        "status": status,
                        "tool": result.tool,
                        "message": result.message,
                        "data": dict(result.data),
                    },
                )
                return
            if route == "/api/clear":
                rag_service.clear()
                self._json(HTTPStatus.OK, {"status": "empty"})
                return
            self._json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})

    server = JarvisHttpServer(("127.0.0.1", port), Handler)
    server.csrf_token = csrf_token
    return server


def _validate_chat_history(value: object) -> list[tuple[str, str]]:
    if not isinstance(value, list) or len(value) > _MAX_CHAT_HISTORY:
        raise ValueError("The conversation history is invalid or too long.")
    history: list[tuple[str, str]] = []
    for item in value:
        if not isinstance(item, dict) or set(item) != {"role", "content"}:
            raise ValueError("The conversation history is invalid.")
        role = item.get("role")
        content = item.get("content")
        if not isinstance(role, str) or role not in {"user", "assistant"} or not isinstance(content, str):
            raise ValueError("The conversation history is invalid.")
        if len(content) > _MAX_CHAT_MESSAGE_CHARS:
            raise ValueError("A conversation message is too long.")
        history.append((role, content))
    return history


def _build_chat_prompt(history: list[tuple[str, str]], message: str) -> str:
    if not history:
        return message.strip()
    turns = [f"{'User' if role == 'user' else 'JARVIS'}: {content}" for role, content in history]
    turns.append(f"User: {message.strip()}")
    return "Conversation context follows. Respond to the latest user message.\n\n" + "\n".join(turns)
