"""Terminal chat loop; all model interaction stays behind ChatProvider."""

from __future__ import annotations

import logging
from typing import TextIO

from app.chat import ChatService
from app.providers.base import ChatProvider, ProviderError


def run_chat(
    provider: ChatProvider,
    *,
    input_stream: TextIO,
    output_stream: TextIO,
    logger: logging.Logger,
) -> int:
    """Run an interactive text session until EOF or an explicit exit command."""

    chat = ChatService(provider)
    print("JARVIS text assistant. Type /exit or /quit to leave.", file=output_stream)
    while True:
        print("You> ", end="", flush=True, file=output_stream)
        message = input_stream.readline()
        if message == "":
            print("", file=output_stream)
            return 0

        message = message.strip()
        if message.casefold() in {"/exit", "/quit"}:
            return 0
        if not message:
            print("JARVIS> Please enter a message.", file=output_stream)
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
