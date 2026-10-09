from __future__ import annotations

import io
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.cli import run_chat
from app.config import load_config
from app.safety.policy import ActionDecision, authorize_action
import app.tools.registry as registry_module
from app.tools.registry import (
    ApplicationCandidate,
    ToolDefinition,
    ToolRegistry,
    build_tool_registry,
)
from app.tools.router import CommandRouter


def quiet_logger(stream: io.StringIO | None = None) -> logging.Logger:
    logger = logging.getLogger(f"jarvis.test.phase3.{id(stream)}")
    logger.handlers.clear()
    logger.propagate = False
    logger.setLevel(logging.INFO)
    logger.addHandler(logging.StreamHandler(stream) if stream else logging.NullHandler())
    return logger


class FakeProvider:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def generate_response(self, message: str) -> str:
        self.messages.append(message)
        return "Ordinary chat answer"


class CommandRouterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.router = CommandRouter()

    def test_supported_commands_route_to_fixed_tools(self) -> None:
        cases = {
            "What time is it?": ("get_local_time", {}),
            "Please tell me the current time": ("get_local_time", {}),
            "Open Notepad": ("open_application", {"application": "notepad"}),
            "Launch Calculator": ("open_application", {"application": "calculator"}),
            "Open VS Code": ("open_application", {"application": "vscode"}),
            "Open Chrome": ("open_application", {"application": "chrome"}),
            "List files directly inside Downloads": ("list_downloads", {}),
            "Show me files in the configured Downloads directory": ("list_downloads", {}),
            'Create a folder named "Course Notes"': (
                "create_folder",
                {"name": "Course Notes"},
            ),
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                route = self.router.route(command)
                self.assertEqual(route.kind, "action")
                self.assertEqual((route.tool_name, dict(route.arguments)), expected)

    def test_ambiguous_or_unsupported_action_requests_do_not_fall_back_to_chat(self) -> None:
        for command in (
            "Open Google",
            "Open Notepad and Calculator",
            "What time is it and open Notepad",
            "List files in Downloads then create a folder named Notes",
            "Open Paint",
            "List files",
            "Create a folder",
            "Delete the downloads folder",
        ):
            with self.subTest(command=command):
                self.assertIn(self.router.route(command).kind, {"clarify", "unsupported"})

    def test_ordinary_questions_fall_back_to_chat(self) -> None:
        self.assertEqual(self.router.route("Tell me a joke").kind, "chat")
        self.assertEqual(self.router.route("Show me a joke").kind, "chat")
        self.assertEqual(self.router.route("Send me a joke").kind, "chat")
        self.assertEqual(self.router.route("What is Python?").kind, "chat")


class Phase3ConfigTests(unittest.TestCase):
    def test_configured_approved_directories_are_loaded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            downloads = root / "approved-downloads"
            creation = root / "approved-create"
            with patch.dict(
                os.environ,
                {
                    "JARVIS_DOWNLOADS_DIRECTORY": str(downloads),
                    "JARVIS_FOLDER_CREATION_DIRECTORY": str(creation),
                },
            ):
                config = load_config(env_file=root / "missing.env", project_root=root)
        self.assertEqual(config.downloads_directory, downloads.resolve())
        self.assertEqual(config.folder_creation_directory, creation.resolve())


class ToolRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.downloads = self.root / "Downloads"
        self.creation = self.root / "Created"
        self.downloads.mkdir()
        self.creation.mkdir()
        self.popen = MagicMock()
        # Keep unit tests independent of Windows final-path handle access while
        # retaining the production path checks against stable temporary paths.
        self.canonicalize_patch = patch(
            "app.tools.registry._canonicalize_path",
            side_effect=lambda path, *, strict: Path(os.path.abspath(path)),
        )
        self.canonicalize_patch.start()
        self.reparse_patch = patch("app.tools.registry._contains_reparse_point", return_value=False)
        self.reparse_patch.start()
        self.candidates = {
            "notepad": (ApplicationCandidate(self.root / "notepad.exe", self.root),),
            "calculator": (ApplicationCandidate(self.root / "calc.exe", self.root),),
            "vscode": (ApplicationCandidate(self.root / "Code.exe", self.root),),
            "chrome": (ApplicationCandidate(self.root / "chrome.exe", self.root),),
        }
        for candidates in self.candidates.values():
            candidates[0].executable.write_bytes(b"mock executable")
        self.registry = build_tool_registry(
            downloads_directory=self.downloads,
            creation_directory=self.creation,
            logger=quiet_logger(),
            application_candidates=self.candidates,
            popen=self.popen,
        )

    def tearDown(self) -> None:
        self.reparse_patch.stop()
        self.canonicalize_patch.stop()
        self.temp.cleanup()

    def test_registry_contains_only_the_fixed_phase3_tools(self) -> None:
        self.assertEqual(
            set(self.registry.tool_names),
            {"get_local_time", "open_application", "list_downloads", "create_folder"},
        )
        self.assertFalse(self.registry.execute("run_shell", {"command": "whoami"}).success)
        self.popen.assert_not_called()

    def test_safety_policy_is_checked_before_handler(self) -> None:
        handler = MagicMock(return_value={})
        registry = ToolRegistry(
            [ToolDefinition("unapproved", "unknown_action", lambda args: dict(args), handler, "done")]
        )
        self.assertEqual(authorize_action("unknown_action"), ActionDecision.DENIED)
        result = registry.execute("unapproved")
        self.assertFalse(result.success)
        handler.assert_not_called()

    def test_local_time_returns_a_structured_result(self) -> None:
        result = self.registry.execute("get_local_time")
        self.assertTrue(result.success)
        self.assertTrue(result.data["time"])
        self.assertIn("timezone", result.data)

    def test_each_allowlisted_application_uses_argument_list_and_shell_false(self) -> None:
        for application, candidates in self.candidates.items():
            with self.subTest(application=application):
                result = self.registry.execute("open_application", {"application": application})
                self.assertTrue(result.success)
                args, kwargs = self.popen.call_args
                self.assertEqual(args[0], [str(candidates[0].executable.absolute())])
                self.assertIs(kwargs["shell"], False)
                self.assertTrue(kwargs["close_fds"])
        self.assertEqual(self.popen.call_count, 4)

    def test_unavailable_application_is_reported_without_launch(self) -> None:
        registry = build_tool_registry(
            downloads_directory=self.downloads,
            creation_directory=self.creation,
            application_candidates={
                "chrome": (ApplicationCandidate(self.root / "missing-chrome.exe", self.root),)
            },
            popen=self.popen,
        )
        result = registry.execute("open_application", {"application": "chrome"})
        self.assertFalse(result.success)
        self.assertIn("Chrome is unavailable", result.message)
        self.popen.assert_not_called()

    def test_application_discovery_checks_later_candidate_after_missing_first(self) -> None:
        missing = self.root / "program-files-x86" / "Code.exe"
        later_root = self.root / "program-files" / "VS Code"
        later_root.mkdir(parents=True)
        valid = later_root / "Code.exe"
        valid.write_bytes(b"mock executable")
        registry = build_tool_registry(
            downloads_directory=self.downloads,
            creation_directory=self.creation,
            application_candidates={
                "vscode": (
                    ApplicationCandidate(missing, missing.parent),
                    ApplicationCandidate(valid, later_root),
                )
            },
            popen=self.popen,
        )
        result = registry.execute("open_application", {"application": "vscode"})
        self.assertTrue(result.success)
        self.popen.assert_called_once_with([str(valid.absolute())], shell=False, close_fds=True)

    def test_all_missing_application_candidates_report_unavailable(self) -> None:
        first_root = self.root / "first"
        second_root = self.root / "second"
        registry = build_tool_registry(
            downloads_directory=self.downloads,
            creation_directory=self.creation,
            application_candidates={
                "chrome": (
                    ApplicationCandidate(first_root / "chrome.exe", first_root),
                    ApplicationCandidate(second_root / "chrome.exe", second_root),
                )
            },
            popen=self.popen,
        )
        result = registry.execute("open_application", {"application": "chrome"})
        self.assertFalse(result.success)
        self.assertIn("Chrome is unavailable", result.message)
        self.popen.assert_not_called()

    def test_executable_candidate_outside_approved_root_is_rejected(self) -> None:
        approved = self.root / "approved"
        approved.mkdir()
        outside = self.root / "outside.exe"
        outside.write_bytes(b"must not launch")
        registry = build_tool_registry(
            downloads_directory=self.downloads,
            creation_directory=self.creation,
            application_candidates={
                "chrome": (ApplicationCandidate(outside, approved),)
            },
            popen=self.popen,
        )
        result = registry.execute("open_application", {"application": "chrome"})
        self.assertFalse(result.success)
        self.popen.assert_not_called()

    def test_resolved_executable_escape_is_rejected(self) -> None:
        approved = self.root / "approved"
        approved.mkdir()
        executable = approved / "chrome.exe"
        executable.write_bytes(b"must not launch")
        outside = self.root / "redirected.exe"
        registry = build_tool_registry(
            downloads_directory=self.downloads,
            creation_directory=self.creation,
            application_candidates={
                "chrome": (ApplicationCandidate(executable, approved),)
            },
            popen=self.popen,
        )
        canonicalize = registry_module._canonicalize_path

        def redirected(path: Path, *, strict: bool) -> Path:
            if path == executable and strict:
                return outside
            return canonicalize(path, strict=strict)

        with patch("app.tools.registry._canonicalize_path", side_effect=redirected):
            result = registry.execute("open_application", {"application": "chrome"})
        self.assertFalse(result.success)
        self.popen.assert_not_called()

    def test_reparse_point_application_candidate_is_rejected(self) -> None:
        candidate = self.candidates["chrome"][0]
        registry = build_tool_registry(
            downloads_directory=self.downloads,
            creation_directory=self.creation,
            application_candidates={"chrome": (candidate,)},
            popen=self.popen,
        )
        with patch("app.tools.registry._contains_reparse_point", return_value=True):
            result = registry.execute("open_application", {"application": "chrome"})
        self.assertFalse(result.success)
        self.popen.assert_not_called()

    def test_application_roots_ignore_environment_path_overrides(self) -> None:
        windows = self.root / "Windows"
        program_files = self.root / "Program Files"
        program_files_x86 = self.root / "Program Files x86"
        with (
            patch.object(
                registry_module,
                "_windows_installation_paths",
                return_value=(windows, program_files, program_files_x86),
            ),
            patch.dict(
                os.environ,
                {
                    "WINDIR": str(self.root / "attacker-windows"),
                    "ProgramFiles": str(self.root / "attacker-program-files"),
                    "ProgramFiles(x86)": str(self.root / "attacker-program-files-x86"),
                },
            ),
        ):
            candidates = registry_module._windows_application_candidates()
        self.assertEqual(candidates["notepad"][0].approved_root, windows / "System32")
        self.assertEqual(
            candidates["vscode"][0].approved_root,
            program_files / "Microsoft VS Code",
        )
        self.assertNotIn("attacker", str(candidates["vscode"][0].approved_root))

    def test_configured_creation_root_change_is_rejected_before_mkdir(self) -> None:
        registry = build_tool_registry(
            downloads_directory=self.downloads,
            creation_directory=self.creation,
        )
        original = registry_module._canonicalize_path
        escaped = self.root / "outside"

        def redirected(path: Path, *, strict: bool) -> Path:
            if path == self.creation and strict:
                return escaped
            return original(path, strict=strict)

        with patch("app.tools.registry._canonicalize_path", side_effect=redirected):
            result = registry.execute("create_folder", {"name": "Must Not Be Created"})
        self.assertFalse(result.success)
        self.assertFalse((self.creation / "Must Not Be Created").exists())
        self.assertFalse((escaped / "Must Not Be Created").exists())

    def test_reparse_point_creation_root_is_rejected(self) -> None:
        with patch("app.tools.registry._contains_reparse_point", return_value=True):
            result = self.registry.execute("create_folder", {"name": "Must Not Be Created"})
        self.assertFalse(result.success)
        self.assertFalse((self.creation / "Must Not Be Created").exists())

    def test_application_argument_validation_rejects_unregistered_program(self) -> None:
        result = self.registry.execute("open_application", {"application": "powershell"})
        self.assertFalse(result.success)
        self.popen.assert_not_called()

    def test_folder_argument_validation_rejects_traversal_and_absolute_paths(self) -> None:
        invalid_names = ("..", "../escape", r"C:\outside", "/outside", "a/b", "CON")
        for name in invalid_names:
            with self.subTest(name=name):
                result = self.registry.execute("create_folder", {"name": name})
                self.assertFalse(result.success)
        self.assertEqual(list(self.creation.iterdir()), [])

    def test_folder_creation_is_contained_and_does_not_overwrite(self) -> None:
        result = self.registry.execute("create_folder", {"name": "Course Notes"})
        self.assertTrue(result.success)
        self.assertTrue((self.creation / "Course Notes").is_dir())
        self.assertFalse((self.root / "Course Notes").exists())
        second = self.registry.execute("create_folder", {"name": "Course Notes"})
        self.assertFalse(second.success)
        self.assertIn("already exists", second.message)

    def test_download_listing_is_direct_files_only_and_restricted_to_root(self) -> None:
        (self.downloads / "lecture.pdf").write_bytes(b"pdf")
        nested = self.downloads / "subfolder"
        nested.mkdir()
        (nested / "hidden.txt").write_text("nested", encoding="utf-8")
        result = self.registry.execute("list_downloads")
        self.assertTrue(result.success)
        self.assertEqual(result.data["files"], ["lecture.pdf"])
        self.assertEqual(result.data["count"], 1)

    def test_directory_root_must_exist_and_be_a_directory(self) -> None:
        registry = build_tool_registry(
            downloads_directory=self.root / "missing",
            creation_directory=self.creation,
        )
        result = registry.execute("list_downloads")
        self.assertFalse(result.success)
        self.assertIn("unavailable", result.message)
        file_root = self.root / "ordinary-file.txt"
        file_root.write_text("not a directory", encoding="utf-8")
        registry = build_tool_registry(
            downloads_directory=file_root,
            creation_directory=self.creation,
        )
        self.assertFalse(registry.execute("list_downloads").success)

    def test_logs_do_not_include_folder_names_or_listing_contents(self) -> None:
        sensitive = "private-course-folder"
        logs = io.StringIO()
        registry = build_tool_registry(
            downloads_directory=self.downloads,
            creation_directory=self.creation,
            logger=quiet_logger(logs),
        )
        registry.execute("create_folder", {"name": sensitive})
        self.assertNotIn(sensitive, logs.getvalue())


class Phase3CliTests(unittest.TestCase):
    def test_recognized_action_does_not_call_llm_and_chat_still_falls_back(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            provider = FakeProvider()
            registry = build_tool_registry(
                downloads_directory=root,
                creation_directory=root,
            )
            output = io.StringIO()
            run_chat(
                provider,
                input_stream=io.StringIO("What time is it?\nWhat is Python?\n/exit\n"),
                output_stream=output,
                logger=quiet_logger(),
                tool_registry=registry,
                command_router=CommandRouter(),
            )
        self.assertEqual(provider.messages, ["What is Python?"])
        self.assertIn("The current local time is", output.getvalue())
        self.assertIn("Ordinary chat answer", output.getvalue())

    def test_all_recognized_computer_commands_bypass_the_llm(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            downloads = root / "Downloads"
            creation = root / "Created"
            downloads.mkdir()
            creation.mkdir()
            (downloads / "lecture.pdf").write_bytes(b"pdf")
            executable = root / "notepad.exe"
            executable.write_bytes(b"mock")
            provider = FakeProvider()
            registry = build_tool_registry(
                downloads_directory=downloads,
                creation_directory=creation,
                application_candidates={
                    "notepad": (ApplicationCandidate(executable, root),)
                },
                popen=MagicMock(),
            )
            output = io.StringIO()
            with (
                patch("app.tools.registry._contains_reparse_point", return_value=False),
                patch(
                    "app.tools.registry._canonicalize_path",
                    side_effect=lambda path, *, strict: Path(os.path.abspath(path)),
                ),
            ):
                run_chat(
                    provider,
                    input_stream=io.StringIO(
                        "Open Notepad\nList files in Downloads\nCreate folder Notes\n"
                        "What time is it?\nWhat is Python?\n/exit\n"
                    ),
                    output_stream=output,
                    logger=quiet_logger(),
                    tool_registry=registry,
                    command_router=CommandRouter(),
                )
            self.assertTrue((creation / "Notes").is_dir())
        self.assertEqual(provider.messages, ["What is Python?"])
        self.assertIn("lecture.pdf", output.getvalue())

    def test_ambiguous_command_does_not_call_llm(self) -> None:
        provider = FakeProvider()
        output = io.StringIO()
        run_chat(
            provider,
            input_stream=io.StringIO("Open Google\n/exit\n"),
            output_stream=output,
            logger=quiet_logger(),
            tool_registry=MagicMock(),
            command_router=CommandRouter(),
        )
        self.assertEqual(provider.messages, [])
        self.assertIn("Do you mean the Chrome application or a website?", output.getvalue())

    def test_voice_path_and_normal_chat_remain_available_with_tools_enabled(self) -> None:
        provider = FakeProvider()
        voice = MagicMock()
        voice.run_once.return_value = MagicMock(
            transcript="voice question", response="voice response", speech_played=True
        )
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            registry = build_tool_registry(
                downloads_directory=Path(directory),
                creation_directory=Path(directory),
            )
            run_chat(
                provider,
                input_stream=io.StringIO("/voice\nordinary question\n/exit\n"),
                output_stream=output,
                logger=quiet_logger(),
                voice_session_factory=lambda _chat: voice,
                tool_registry=registry,
                command_router=CommandRouter(),
            )
        self.assertEqual(provider.messages, ["ordinary question"])
        self.assertIn("You (voice)> voice question", output.getvalue())
        self.assertIn("Ordinary chat answer", output.getvalue())


if __name__ == "__main__":
    unittest.main()
