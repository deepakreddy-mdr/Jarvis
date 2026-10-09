"""Terminal chat loop; all model interaction stays behind ChatProvider."""

from __future__ import annotations

import logging
from typing import Callable, TextIO

from app.chat import ChatService
from app.providers.base import ChatProvider, ProviderError
from app.tools.registry import ToolRegistry, ToolResult
from app.tools.router import CommandRouter
from app.voice import VoiceSession
from app.voice.base import SpeechRecognitionError


def run_chat(
    provider: ChatProvider,
    *,
    input_stream: TextIO,
    output_stream: TextIO,
    logger: logging.Logger,
    voice_session_factory: Callable[[ChatService], VoiceSession] | None = None,
    tool_registry: ToolRegistry | None = None,
    command_router: CommandRouter | None = None,
) -> int:
    """Run an interactive text session until EOF or an explicit exit command."""

    chat = ChatService(provider)
    print(
        "JARVIS assistant. Type /voice for one voice turn, or /exit or /quit to leave. "
        "Computer commands: ask the time, open an approved app, list Downloads, or create a folder.",
        file=output_stream,
    )
    voice_session: VoiceSession | None = None
    while True:
        print("You> ", end="", flush=True, file=output_stream)
        message = input_stream.readline()
        if message == "":
            print("", file=output_stream)
            return 0

        message = message.strip()
        if message.casefold() in {"/exit", "/quit"}:
            return 0
        if message.casefold() == "/voice":
            if voice_session_factory is None:
                print("JARVIS> Voice mode is unavailable in this configuration.", file=output_stream)
                continue
            logger.info("Voice command received", extra={"event": "voice_command", "status": "started"})
            try:
                if voice_session is None:
                    voice_session = voice_session_factory(chat)
                print("JARVIS> Listening for one utterance...", file=output_stream)
                result = voice_session.run_once()
            except SpeechRecognitionError as error:
                logger.warning(
                    "Voice input failed",
                    extra={"event": "voice_command", "status": "failed"},
                )
                print(f"JARVIS> Voice input error: {error}", file=output_stream)
                continue
            except ProviderError as error:
                logger.warning(
                    "Voice chat request failed",
                    extra={"event": "voice_command", "status": "chat_failed"},
                )
                print(f"JARVIS> Error: {error}", file=output_stream)
                continue
            except Exception:
                logger.exception(
                    "Voice session could not start",
                    extra={"event": "voice_command", "status": "failed"},
                )
                print(
                    "JARVIS> Voice mode could not start. Check the local audio devices and model files.",
                    file=output_stream,
                )
                continue
            print(f"You (voice)> {result.transcript}", file=output_stream)
            print(f"JARVIS> {result.response}", file=output_stream)
            if not result.speech_played:
                print("JARVIS> Speech playback failed; the text response is available above.", file=output_stream)
            logger.info(
                "Voice command completed",
                extra={"event": "voice_command", "status": "completed" if result.speech_played else "tts_failed"},
            )
            continue
        if not message:
            print("JARVIS> Please enter a message.", file=output_stream)
            continue

        route = command_router.route(message) if command_router is not None else None
        if route is not None and route.kind in {"clarify", "unsupported"}:
            print(f"JARVIS> {route.message}", file=output_stream)
            continue
        if route is not None and route.kind == "action":
            if tool_registry is None or route.tool_name is None:
                print(
                    "JARVIS> Computer actions are unavailable in this configuration.",
                    file=output_stream,
                )
                continue
            result = tool_registry.execute(route.tool_name, route.arguments)
            logger.info(
                "Computer action completed",
                extra={
                    "event": "computer_action",
                    "tool": result.tool,
                    "status": "completed" if result.success else "failed",
                },
            )
            print(f"JARVIS> {_format_tool_result(result)}", file=output_stream)
            continue

        logger.info(
            "Chat request received",
            extra={"event": "chat_request", "status": "started"},
        )
        try:
            answer = chat.respond(message)
        except ProviderError as error:
            logger.warning(
                "Chat provider request failed",
                extra={"event": "chat_request", "status": "failed"},
            )
            print(f"JARVIS> Error: {error}", file=output_stream)
            continue
        except ValueError as error:
            print(f"JARVIS> Error: {error}", file=output_stream)
            continue

        logger.info(
            "Chat response received",
            extra={"event": "chat_request", "status": "completed"},
        )
        print(f"JARVIS> {answer}", file=output_stream)


def _format_tool_result(result: ToolResult) -> str:
    """Render structured tool results without sending them to the LLM."""

    if not result.success:
        return result.message
    if result.tool == "get_local_time":
        return f"The current local time is {result.data['time']} ({result.data['timezone']})."
    if result.tool == "open_application":
        labels = {
            "notepad": "Notepad",
            "calculator": "Calculator",
            "vscode": "VS Code",
            "chrome": "Chrome",
        }
        application = str(result.data.get("application", "application"))
        return f"Launch request sent for {labels.get(application, 'application')}."
    if result.tool == "list_downloads":
        files = result.data.get("files", [])
        if not files:
            return "The configured Downloads directory contains no regular files."
        return "Files in the configured Downloads directory:\n" + "\n".join(
            f"- {name}" for name in files if isinstance(name, str)
        )
    if result.tool == "create_folder":
        return f"Created folder: {result.data['name']}"
    return result.message
