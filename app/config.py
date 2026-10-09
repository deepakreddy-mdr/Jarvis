"""Validated application configuration loaded from environment variables."""

from __future__ import annotations

import ipaddress
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

_ALLOWED_ENVIRONMENTS = frozenset({"development", "test", "production"})
_ALLOWED_LOG_LEVELS = frozenset(logging.getLevelNamesMapping())
_DEFAULT_SYSTEM_PROMPT = (
    "You are JARVIS, a helpful and professional text assistant. "
    "Answer the user's request directly. Be concise for simple questions and "
    "greetings. Do not invent conversations, pretend to be multiple speakers, "
    "or claim to be human. Clearly state uncertainty when appropriate. Do not "
    "execute computer actions or claim that you have executed them."
)
_DEFAULT_LLM_NUM_PREDICT = 256
_DEFAULT_LLM_TEMPERATURE = 0.25


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Validated configuration values used by JARVIS."""

    environment: str
    log_level: str
    log_file: Path
    project_root: Path
    downloads_directory: Path
    folder_creation_directory: Path
    llm_provider: str | None = None
    ollama_base_url: str | None = None
    ollama_model: str | None = None
    llm_timeout_seconds: float | None = None
    system_prompt: str = _DEFAULT_SYSTEM_PROMPT
    llm_num_predict: int = _DEFAULT_LLM_NUM_PREDICT
    llm_temperature: float = _DEFAULT_LLM_TEMPERATURE
    ollama_embedding_model: str | None = None
    stt_encoder_path: Path | None = None
    stt_decoder_path: Path | None = None
    stt_joiner_path: Path | None = None
    stt_tokens_path: Path | None = None
    stt_num_threads: int = 2
    tts_model_path: Path | None = None
    tts_config_path: Path | None = None
    voice_input_device: str | int | None = None
    voice_timeout_seconds: float = 15.0


def _is_loopback_url(value: str) -> bool:
    """Accept only local HTTP endpoints to keep prompts on this computer."""

    try:
        parsed = urlsplit(value)
        if parsed.scheme != "http" or not parsed.hostname:
            return False
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            return False
        if parsed.path not in ("", "/"):
            return False
        port = parsed.port
        if port is not None and not 1 <= port <= 65535:
            return False
        hostname = parsed.hostname.casefold()
        return hostname == "localhost" or ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def load_config(
    *,
    env_file: Path | None = None,
    project_root: Path | None = None,
) -> AppConfig:
    """Load and validate configuration, preferring process variables over .env."""

    root = (project_root or Path(__file__).resolve().parents[1]).resolve()
    dotenv_path = env_file if env_file is not None else root / ".env"
    load_dotenv(dotenv_path=dotenv_path, override=False)

    environment = os.getenv("JARVIS_ENV", "development").strip().lower()
    if environment not in _ALLOWED_ENVIRONMENTS:
        allowed = ", ".join(sorted(_ALLOWED_ENVIRONMENTS))
        raise ValueError(f"JARVIS_ENV must be one of: {allowed}")

    log_level = os.getenv("JARVIS_LOG_LEVEL", "INFO").strip().upper()
    if log_level not in _ALLOWED_LOG_LEVELS:
        allowed = ", ".join(sorted(_ALLOWED_LOG_LEVELS))
        raise ValueError(f"JARVIS_LOG_LEVEL must be one of: {allowed}")

    raw_log_file = os.getenv("JARVIS_LOG_FILE", "data/logs/jarvis.log").strip()
    if not raw_log_file:
        raise ValueError("JARVIS_LOG_FILE must not be empty")

    raw_provider = os.getenv("JARVIS_LLM_PROVIDER", "").strip().lower()
    llm_provider = raw_provider or None
    if llm_provider is not None and llm_provider != "ollama":
        raise ValueError("JARVIS_LLM_PROVIDER must be 'ollama'")

    raw_ollama_url = os.getenv("JARVIS_OLLAMA_BASE_URL", "").strip()
    ollama_base_url = raw_ollama_url or None
    if ollama_base_url is not None and not _is_loopback_url(ollama_base_url):
        raise ValueError("JARVIS_OLLAMA_BASE_URL must be a local HTTP URL")

    raw_ollama_model = os.getenv("JARVIS_OLLAMA_MODEL", "").strip()
    ollama_model = raw_ollama_model or None

    raw_embedding_model = os.getenv("JARVIS_OLLAMA_EMBEDDING_MODEL", "all-minilm:latest").strip()
    if not raw_embedding_model:
        raise ValueError("JARVIS_OLLAMA_EMBEDDING_MODEL must not be empty")
    ollama_embedding_model = raw_embedding_model

    raw_timeout = os.getenv("JARVIS_LLM_TIMEOUT_SECONDS", "").strip()
    try:
        llm_timeout_seconds = float(raw_timeout) if raw_timeout else None
    except ValueError as error:
        raise ValueError("JARVIS_LLM_TIMEOUT_SECONDS must be a number") from error
    if llm_timeout_seconds is not None and not 1 <= llm_timeout_seconds <= 600:
        raise ValueError("JARVIS_LLM_TIMEOUT_SECONDS must be between 1 and 600")

    system_prompt = os.getenv("JARVIS_SYSTEM_PROMPT", _DEFAULT_SYSTEM_PROMPT).strip()
    if not system_prompt:
        raise ValueError("JARVIS_SYSTEM_PROMPT must not be empty")

    raw_num_predict = os.getenv(
        "JARVIS_LLM_NUM_PREDICT", str(_DEFAULT_LLM_NUM_PREDICT)
    ).strip()
    try:
        llm_num_predict = int(raw_num_predict)
    except ValueError as error:
        raise ValueError("JARVIS_LLM_NUM_PREDICT must be an integer") from error
    if not 1 <= llm_num_predict <= 8192:
        raise ValueError("JARVIS_LLM_NUM_PREDICT must be between 1 and 8192")

    raw_temperature = os.getenv(
        "JARVIS_LLM_TEMPERATURE", str(_DEFAULT_LLM_TEMPERATURE)
    ).strip()
    try:
        llm_temperature = float(raw_temperature)
    except ValueError as error:
        raise ValueError("JARVIS_LLM_TEMPERATURE must be a number") from error
    if not 0 <= llm_temperature <= 2:
        raise ValueError("JARVIS_LLM_TEMPERATURE must be between 0 and 2")

    def configured_path(name: str, default: str) -> Path:
        raw = os.getenv(name, default).strip()
        if not raw:
            raise ValueError(f"{name} must not be empty")
        path = Path(raw).expanduser()
        return (path if path.is_absolute() else root / path).resolve()

    sherpa_dir = "data/models/sherpa-onnx-streaming-zipformer-en-20M-2023-02-17"
    stt_encoder_path = configured_path(
        "JARVIS_STT_ENCODER_PATH", f"{sherpa_dir}/encoder-epoch-99-avg-1.int8.onnx"
    )
    stt_decoder_path = configured_path(
        "JARVIS_STT_DECODER_PATH", f"{sherpa_dir}/decoder-epoch-99-avg-1.int8.onnx"
    )
    stt_joiner_path = configured_path(
        "JARVIS_STT_JOINER_PATH", f"{sherpa_dir}/joiner-epoch-99-avg-1.int8.onnx"
    )
    stt_tokens_path = configured_path("JARVIS_STT_TOKENS_PATH", f"{sherpa_dir}/tokens.txt")
    tts_model_path = configured_path(
        "JARVIS_TTS_MODEL_PATH", "data/models/piper/en_US-lessac-medium.onnx"
    )
    tts_config_path = configured_path(
        "JARVIS_TTS_CONFIG_PATH", "data/models/piper/en_US-lessac-medium.onnx.json"
    )
    downloads_directory = configured_path(
        "JARVIS_DOWNLOADS_DIRECTORY", str(Path.home() / "Downloads")
    )
    folder_creation_directory = configured_path(
        "JARVIS_FOLDER_CREATION_DIRECTORY", str(Path.home() / "Documents")
    )

    raw_stt_threads = os.getenv("JARVIS_STT_NUM_THREADS", "2").strip()
    try:
        stt_num_threads = int(raw_stt_threads)
    except ValueError as error:
        raise ValueError("JARVIS_STT_NUM_THREADS must be an integer") from error
    if not 1 <= stt_num_threads <= 16:
        raise ValueError("JARVIS_STT_NUM_THREADS must be between 1 and 16")

    raw_voice_timeout = os.getenv("JARVIS_VOICE_TIMEOUT_SECONDS", "15").strip()
    try:
        voice_timeout_seconds = float(raw_voice_timeout)
    except ValueError as error:
        raise ValueError("JARVIS_VOICE_TIMEOUT_SECONDS must be a number") from error
    if not 1 <= voice_timeout_seconds <= 120:
        raise ValueError("JARVIS_VOICE_TIMEOUT_SECONDS must be between 1 and 120")

    raw_input_device = os.getenv("JARVIS_VOICE_INPUT_DEVICE", "").strip()
    voice_input_device: str | int | None = (
        int(raw_input_device) if raw_input_device.isdecimal() else raw_input_device or None
    )

    log_file = Path(raw_log_file).expanduser()
    if not log_file.is_absolute():
        log_file = root / log_file

    return AppConfig(
        environment=environment,
        log_level=log_level,
        log_file=log_file.resolve(),
        project_root=root,
        downloads_directory=downloads_directory,
        folder_creation_directory=folder_creation_directory,
        llm_provider=llm_provider,
        ollama_base_url=ollama_base_url,
        ollama_model=ollama_model,
        llm_timeout_seconds=llm_timeout_seconds,
        system_prompt=system_prompt,
        llm_num_predict=llm_num_predict,
        llm_temperature=llm_temperature,
        ollama_embedding_model=ollama_embedding_model,
        stt_encoder_path=stt_encoder_path,
        stt_decoder_path=stt_decoder_path,
        stt_joiner_path=stt_joiner_path,
        stt_tokens_path=stt_tokens_path,
        stt_num_threads=stt_num_threads,
        tts_model_path=tts_model_path,
        tts_config_path=tts_config_path,
        voice_input_device=voice_input_device,
        voice_timeout_seconds=voice_timeout_seconds,
    )
