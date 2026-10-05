"""Validated application configuration loaded from environment variables."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

_ALLOWED_ENVIRONMENTS = frozenset({"development", "test", "production"})
_ALLOWED_LOG_LEVELS = frozenset(logging.getLevelNamesMapping())


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Configuration values used by the Phase 0 application skeleton."""

    environment: str
    log_level: str
    log_file: Path
    project_root: Path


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

    log_file = Path(raw_log_file).expanduser()
    if not log_file.is_absolute():
        log_file = root / log_file

    return AppConfig(
        environment=environment,
        log_level=log_level,
        log_file=log_file.resolve(),
        project_root=root,
    )
