"""Minimal Phase 0 entry point; no LLM or computer-control features."""

from __future__ import annotations

from app.config import load_config
from app.logging_config import configure_logging


def main() -> int:
    """Load configuration and report that the Phase 0 skeleton starts."""

    config = load_config()
    logger = configure_logging(log_level=config.log_level, log_file=config.log_file)
    logger.info("JARVIS Phase 0 project skeleton initialized", extra={"event": "startup"})
    print("JARVIS Phase 0 project skeleton initialized.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
