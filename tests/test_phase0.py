from __future__ import annotations

import json
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.config import load_config
from app.logging_config import JsonFormatter
from app.safety.policy import ActionDecision, authorize_action


class ConfigTests(unittest.TestCase):
    def test_loads_dotenv_and_resolves_relative_log_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env_file = root / ".env"
            env_file.write_text(
                "JARVIS_ENV=test\n"
                "JARVIS_LOG_LEVEL=DEBUG\n"
                "JARVIS_LOG_FILE=logs/test.log\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=False):
                for key in ("JARVIS_ENV", "JARVIS_LOG_LEVEL", "JARVIS_LOG_FILE"):
                    os.environ.pop(key, None)
                config = load_config(env_file=env_file, project_root=root)

            self.assertEqual(config.environment, "test")
            self.assertEqual(config.log_level, "DEBUG")
            self.assertEqual(config.log_file, root / "logs" / "test.log")

    def test_process_environment_overrides_dotenv(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env_file = root / ".env"
            env_file.write_text("JARVIS_ENV=production\n", encoding="utf-8")
            with patch.dict(os.environ, {"JARVIS_ENV": "test"}):
                config = load_config(env_file=env_file, project_root=root)
            self.assertEqual(config.environment, "test")

    def test_rejects_invalid_log_level(self) -> None:
        with patch.dict(os.environ, {"JARVIS_LOG_LEVEL": "VERBOSE"}):
            with self.assertRaisesRegex(ValueError, "JARVIS_LOG_LEVEL"):
                load_config(env_file=Path("missing.env"), project_root=Path.cwd())


class SafetyPolicyTests(unittest.TestCase):
    def test_safe_actions_are_allowed_and_unknown_actions_are_denied(self) -> None:
        self.assertEqual(authorize_action("open_folder"), ActionDecision.ALLOWED)
        self.assertEqual(authorize_action("list_directory"), ActionDecision.ALLOWED)
        self.assertEqual(authorize_action("get_local_time"), ActionDecision.ALLOWED)
        self.assertEqual(authorize_action("unknown_action"), ActionDecision.DENIED)

    def test_risky_actions_need_explicit_confirmation(self) -> None:
        self.assertEqual(
            authorize_action("delete_file"), ActionDecision.CONFIRMATION_REQUIRED
        )
        self.assertEqual(
            authorize_action("delete_file", confirmed=True), ActionDecision.ALLOWED
        )


class LoggingTests(unittest.TestCase):
    def test_json_formatter_redacts_credentials_and_limits_extra_fields(self) -> None:
        record = logging.LogRecord(
            name="jarvis.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg=(
                'configured api_key=abc123, "password": "json-secret" '
                "Authorization: Bearer secret-token"
            ),
            args=(),
            exc_info=None,
        )
        record.event = "startup"
        record.user_content = "not-allowlisted"

        payload = json.loads(JsonFormatter().format(record))
        self.assertEqual(payload["event"], "startup")
        self.assertNotIn("user_content", payload)
        self.assertNotIn("abc123", payload["message"])
        self.assertNotIn("json-secret", payload["message"])
        self.assertNotIn("secret-token", payload["message"])


if __name__ == "__main__":
    unittest.main()
