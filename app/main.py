"""Phase 1 command-line entry point for the JARVIS text assistant."""

from __future__ import annotations

import sys
from typing import TextIO

from app.config import load_config
from app.cli import run_chat
from app.logging_config import configure_logging
from app.providers import OllamaChatProvider
from app.chat import ChatService
from app.voice.session import VoiceSession
from app.tools.registry import build_tool_registry
from app.tools.router import CommandRouter


def main(
    *, input_stream: TextIO | None = None, output_stream: TextIO | None = None
) -> int:
    """Load configuration and run the interactive local text assistant."""

    input_stream = input_stream or sys.stdin
    output_stream = output_stream or sys.stdout
    try:
        config = load_config()
    except ValueError as error:
        print(f"JARVIS configuration error: {error}", file=sys.stderr)
        return 2

    logger = configure_logging(log_level=config.log_level, log_file=config.log_file)
    if (
        config.llm_provider is None
        or config.ollama_base_url is None
        or config.ollama_model is None
        or config.llm_timeout_seconds is None
    ):
        print(
            "JARVIS configuration error: set JARVIS_LLM_PROVIDER, "
            "JARVIS_OLLAMA_BASE_URL, JARVIS_OLLAMA_MODEL, and "
            "JARVIS_LLM_TIMEOUT_SECONDS in .env.",
            file=output_stream,
        )
        return 2

    provider = OllamaChatProvider(
        base_url=config.ollama_base_url,
        model=config.ollama_model,
        timeout_seconds=config.llm_timeout_seconds,
        system_prompt=config.system_prompt,
        num_predict=config.llm_num_predict,
        temperature=config.llm_temperature,
    )
    logger.info("JARVIS text assistant started", extra={"event": "startup"})

    def create_voice_session(chat: ChatService) -> VoiceSession:
        # Import audio/model providers only after the user explicitly enters /voice.
        from app.voice.piper import PiperTextToSpeech
        from app.voice.sherpa import SherpaOnnxRecognizer

        assert config.stt_encoder_path is not None
        assert config.stt_decoder_path is not None
        assert config.stt_joiner_path is not None
        assert config.stt_tokens_path is not None
        assert config.tts_model_path is not None
        assert config.tts_config_path is not None
        return VoiceSession(
            recognizer=SherpaOnnxRecognizer(
                encoder_path=config.stt_encoder_path,
                decoder_path=config.stt_decoder_path,
                joiner_path=config.stt_joiner_path,
                tokens_path=config.stt_tokens_path,
                num_threads=config.stt_num_threads,
                timeout_seconds=config.voice_timeout_seconds,
                input_device=config.voice_input_device,
                logger=logger,
            ),
            chat_service=chat,
            tts_engine=PiperTextToSpeech(
                model_path=config.tts_model_path,
                config_path=config.tts_config_path,
                logger=logger,
            ),
            logger=logger,
        )

    return run_chat(
        provider,
        input_stream=input_stream,
        output_stream=output_stream,
        logger=logger,
        voice_session_factory=create_voice_session,
        tool_registry=build_tool_registry(
            downloads_directory=config.downloads_directory,
            creation_directory=config.folder_creation_directory,
            logger=logger,
        ),
        command_router=CommandRouter(),
    )


if __name__ == "__main__":
    raise SystemExit(main())
