"""JSON structured logging with basic protection against credential leakage."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TextIO

_SENSITIVE_ASSIGNMENT = re.compile(
    r"(?i)(api[_-]?key|access[_-]?token|refresh[_-]?token|password|secret)"
    r"([\"']?\s*[:=]\s*[\"']?)([^\"'\s,;}\]]+)([\"']?)"
)
_BEARER_TOKEN = re.compile(r"(?i)(\bbearer\s+)[A-Za-z0-9._~+/-]+=*")
_SAFE_EXTRA_FIELDS = ("event", "status", "action")
_MAX_LOG_BYTES = 1_000_000
_LOG_BACKUP_COUNT = 3


def _redact(text: str) -> str:
    """Redact common credential assignments and bearer tokens from messages."""

    text = _SENSITIVE_ASSIGNMENT.sub(r"\1\2[REDACTED]\4", text)
    return _BEARER_TOKEN.sub(r"\1[REDACTED]", text)


class JsonFormatter(logging.Formatter):
    """Format records as one JSON object per line with a safe field allowlist."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": _redact(record.getMessage()),
        }

        for field in _SAFE_EXTRA_FIELDS:
            value = getattr(record, field, None)
            if isinstance(value, (str, int, float, bool)):
                payload[field] = _redact(value) if isinstance(value, str) else value

        if record.exc_info:
            payload["exception"] = _redact(self.formatException(record.exc_info))

        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configure_logging(
    *,
    log_level: str,
    log_file: Path,
    console_stream: TextIO | None = None,
) -> logging.Logger:
    """Configure the named JARVIS logger for console and rotating file output."""

    level = logging.getLevelName(log_level.upper())
    if not isinstance(level, int):
        raise ValueError(f"Unsupported log level: {log_level}")

    logger = logging.getLogger("jarvis")
    logger.setLevel(level)
    logger.propagate = False

    # Make repeated initialization deterministic, including in test processes.
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    log_file.parent.mkdir(parents=True, exist_ok=True)
    formatter = JsonFormatter()

    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=_MAX_LOG_BYTES,
        backupCount=_LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler(console_stream)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    return logger
