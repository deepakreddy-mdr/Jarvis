"""Launch the local JARVIS document assistant web application."""

from __future__ import annotations

import logging
import webbrowser

from app.chat import ChatService
from app.config import load_config
from app.logging_config import configure_logging
from app.providers.ollama import OllamaChatProvider
from app.rag.embeddings import OllamaEmbedder
from app.rag.service import RagService
from app.tools.registry import build_tool_registry
from app.tools.router import CommandRouter
from app.web.server import create_server


def main() -> int:
    try:
        config = load_config()
    except ValueError as error:
        print(f"JARVIS configuration error: {error}")
        return 2
    logger = configure_logging(log_level=config.log_level, log_file=config.log_file)
    if not all((config.ollama_base_url, config.ollama_model, config.llm_timeout_seconds, config.ollama_embedding_model)):
        print("JARVIS configuration error: set local Ollama and embedding model settings in .env.")
        return 2
    provider = OllamaChatProvider(
        base_url=config.ollama_base_url or "",
        model=config.ollama_model or "",
        timeout_seconds=config.llm_timeout_seconds or 120,
        system_prompt=config.system_prompt,
        num_predict=config.llm_num_predict,
        temperature=config.llm_temperature,
    )
    chat_service = ChatService(provider)
    rag_service = RagService(
        chat_service=chat_service,
        embedder=OllamaEmbedder(
            base_url=config.ollama_base_url or "",
            model=config.ollama_embedding_model or "",
            timeout_seconds=config.llm_timeout_seconds or 120,
        ),
        logger=logger,
    )
    server = create_server(
        rag_service,
        logger=logger,
        chat_service=chat_service,
        tool_registry=build_tool_registry(
            downloads_directory=config.downloads_directory,
            creation_directory=config.folder_creation_directory,
            logger=logger,
        ),
        command_router=CommandRouter(),
    )
    address = f"http://127.0.0.1:{server.server_port}/"
    logger.info("JARVIS document assistant started", extra={"event": "web_startup"})
    print(f"JARVIS Document Assistant: {address}")
    print("Keep this window open while using JARVIS. Press Ctrl+C to stop.")
    webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nJARVIS stopped.")
    finally:
        server.server_close()
        logger.info("JARVIS document assistant stopped", extra={"event": "web_shutdown"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
