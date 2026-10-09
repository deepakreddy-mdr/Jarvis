"""Fixed tool definitions, validation, policy checks, and safe handlers."""

from __future__ import annotations

import logging
import os
import re
import stat
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import Callable, Mapping

from app.safety.policy import ActionDecision, authorize_action


class ToolArgumentError(ValueError):
    """Raised when a tool receives arguments outside its fixed schema."""


class ToolUnavailableError(RuntimeError):
    """Raised when a configured target is unavailable or cannot be used."""


@dataclass(frozen=True, slots=True)
class ToolResult:
    """Serializable result of one registered tool execution."""

    tool: str
    success: bool
    message: str
    data: Mapping[str, object]


Arguments = Mapping[str, object]
Validator = Callable[[Arguments], dict[str, object]]
Handler = Callable[[dict[str, object]], Mapping[str, object]]


@dataclass(frozen=True, slots=True)
class ApplicationCandidate:
    """An executable and the fixed installation root that is allowed to contain it."""

    executable: Path
    approved_root: Path


@dataclass(frozen=True, slots=True)
class ApprovedDirectory:
    """A configured directory pinned to its canonical startup location."""

    configured_path: Path
    expected_path: Path

    @classmethod
    def from_path(cls, path: Path) -> "ApprovedDirectory":
        configured = path.expanduser()
        try:
            expected = _canonicalize_path(configured, strict=False)
        except OSError as error:
            raise ValueError("The approved directory configuration is invalid.") from error
        return cls(configured, expected)

    def resolve(self) -> Path:
        if _contains_reparse_point(self.configured_path):
            raise ToolUnavailableError(
                "The configured directory uses a reparse point and cannot be verified safely."
            )
        try:
            resolved = _canonicalize_path(self.configured_path, strict=True)
        except OSError as error:
            raise ToolUnavailableError("The configured directory is unavailable.") from error
        if resolved != self.expected_path or not resolved.is_dir():
            raise ToolUnavailableError(
                "The configured directory changed or is unavailable. Check its approved path."
            )
        if _contains_reparse_point(resolved):
            raise ToolUnavailableError(
                "The configured directory uses a reparse point and cannot be verified safely."
            )
        return resolved


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    """A registered tool's fixed name, policy action, validator, and handler."""

    name: str
    safety_action: str
    validate: Validator
    handler: Handler
    success_message: str


class ToolRegistry:
    """Execute only explicitly registered tools after policy and schema checks."""

    def __init__(
        self,
        definitions: list[ToolDefinition],
        *,
        logger: logging.Logger | None = None,
    ) -> None:
        tools: dict[str, ToolDefinition] = {}
        for definition in definitions:
            if not definition.name or definition.name in tools:
                raise ValueError("Tool names must be unique and non-empty.")
            tools[definition.name] = definition
        self._tools = MappingProxyType(tools)
        self._logger = logger or logging.getLogger(__name__)

    @property
    def tool_names(self) -> tuple[str, ...]:
        """Return registered names without exposing mutable registry state."""

        return tuple(self._tools)

    def execute(self, name: str, arguments: Arguments | None = None) -> ToolResult:
        """Validate, authorize, and execute one fixed tool."""

        definition = self._tools.get(name)
        if definition is None:
            self._log_result("unknown", "denied")
            return ToolResult("unknown", False, "That action is not available.", {})

        decision = authorize_action(definition.safety_action)
        if decision is not ActionDecision.ALLOWED:
            status = (
                "confirmation_required"
                if decision is ActionDecision.CONFIRMATION_REQUIRED
                else "denied"
            )
            self._log_result(name, status)
            return ToolResult(name, False, "JARVIS is not authorized to perform that action.", {})

        try:
            validated = definition.validate(arguments or {})
        except ToolArgumentError as error:
            self._log_result(name, "invalid_arguments")
            return ToolResult(name, False, str(error), {})

        self._logger.info(
            "Computer tool started",
            extra={"event": "tool_execution", "tool": name, "status": "started"},
        )
        try:
            data = dict(definition.handler(validated))
        except ToolArgumentError as error:
            self._log_result(name, "invalid_arguments")
            return ToolResult(name, False, str(error), {})
        except ToolUnavailableError as error:
            self._log_result(name, "unavailable")
            return ToolResult(name, False, str(error), {})
        except (OSError, subprocess.SubprocessError):
            self._log_result(name, "failed")
            return ToolResult(name, False, "JARVIS could not complete that action.", {})
        except Exception as error:
            # Record a useful error class without exposing paths or argument data.
            self._logger.error(
                "Computer tool failed unexpectedly",
                extra={
                    "event": "tool_execution",
                    "tool": name,
                    "status": "failed",
                    "error_type": type(error).__name__,
                },
            )
            return ToolResult(name, False, "JARVIS could not complete that action.", {})

        self._log_result(name, "completed")
        return ToolResult(name, True, definition.success_message, data)

    def _log_result(self, name: str, status: str) -> None:
        self._logger.info(
            "Computer tool finished",
            extra={"event": "tool_execution", "tool": name, "status": status},
        )


def _expect_no_arguments(arguments: Arguments) -> dict[str, object]:
    if arguments:
        raise ToolArgumentError("This action does not accept arguments.")
    return {}


def _validate_application(arguments: Arguments) -> dict[str, object]:
    if set(arguments) != {"application"}:
        raise ToolArgumentError("Choose one supported application.")
    application = arguments["application"]
    if not isinstance(application, str) or application not in _APPLICATIONS:
        raise ToolArgumentError("Choose Notepad, Calculator, VS Code, or Chrome.")
    return {"application": application}


def _validate_folder_name(arguments: Arguments) -> dict[str, object]:
    if set(arguments) != {"name"}:
        raise ToolArgumentError("Provide one folder name.")
    name = arguments["name"]
    if not isinstance(name, str):
        raise ToolArgumentError("Provide one folder name.")
    name = name.strip()
    if (
        not name
        or len(name) > 64
        or name in {".", ".."}
        or name.endswith((".", " "))
        or any(char in name for char in '<>:"/\\|?*')
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._()-]*", name)
        or name.split(".", 1)[0].upper() in _WINDOWS_RESERVED_NAMES
    ):
        raise ToolArgumentError(
            "Use a single folder name without a path, traversal, or Windows-reserved characters."
        )
    return {"name": name}


_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)
_APPLICATIONS = frozenset({"notepad", "calculator", "vscode", "chrome"})


def _canonicalize_path(path: Path, *, strict: bool) -> Path:
    """Canonicalize a path; strict resolution fails closed for required targets."""

    return path.resolve(strict=strict)


def _contains_reparse_point(path: Path) -> bool:
    """Reject symlinks/junctions anywhere in a candidate's existing path chain."""

    try:
        absolute = Path(os.path.abspath(path))
        components = [*absolute.parents, absolute]
        for component in reversed(components):
            if component == Path(component.anchor):
                continue
            try:
                component_stat = os.lstat(component)
            except FileNotFoundError:
                continue
            reparse_attribute = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            if (
                getattr(component_stat, "st_file_attributes", 0) & reparse_attribute
                or component.is_symlink()
                or component.is_junction()
            ):
                return True
    except (OSError, NotImplementedError):
        # If Windows cannot inspect a component, treat the candidate as unsafe.
        return True
    return False


def _windows_application_candidates() -> dict[str, tuple[ApplicationCandidate, ...]]:
    try:
        windows, program_files, program_files_x86 = _windows_installation_paths()
    except OSError:
        # Failure to obtain OS-defined roots must not fall back to environment
        # variables, which can be overridden to point into user-writable paths.
        return {application: () for application in _APPLICATIONS}
    system32 = windows / "System32"
    vscode_roots = (
        program_files / "Microsoft VS Code",
        program_files_x86 / "Microsoft VS Code",
    )
    chrome_roots = (
        program_files / "Google" / "Chrome" / "Application",
        program_files_x86 / "Google" / "Chrome" / "Application",
    )
    return {
        "notepad": (ApplicationCandidate(system32 / "notepad.exe", system32),),
        "calculator": (ApplicationCandidate(system32 / "calc.exe", system32),),
        "vscode": (
            *(ApplicationCandidate(root / "Code.exe", root) for root in vscode_roots),
        ),
        "chrome": (
            *(ApplicationCandidate(root / "chrome.exe", root) for root in chrome_roots),
        ),
    }


def _windows_installation_paths() -> tuple[Path, Path, Path]:
    """Read Windows and Program Files roots from OS APIs, not process env vars."""

    if os.name != "nt":
        raise OSError("Windows installation paths are only available on Windows.")

    import ctypes
    from ctypes import wintypes

    buffer_length = 32768
    windows_buffer = ctypes.create_unicode_buffer(buffer_length)
    get_windows_directory = ctypes.WinDLL("kernel32", use_last_error=True).GetWindowsDirectoryW
    get_windows_directory.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    get_windows_directory.restype = wintypes.UINT
    windows_length = get_windows_directory(windows_buffer, buffer_length)
    if windows_length == 0 or windows_length >= buffer_length:
        raise OSError("Could not retrieve the Windows directory.")

    get_special_folder = ctypes.WinDLL("shell32", use_last_error=True).SHGetFolderPathW
    get_special_folder.argtypes = [
        wintypes.HWND,
        ctypes.c_int,
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
    ]
    get_special_folder.restype = ctypes.c_long

    def special_folder(csidl: int) -> Path:
        folder_buffer = ctypes.create_unicode_buffer(buffer_length)
        result = get_special_folder(None, csidl, None, 0, folder_buffer)
        if result != 0 or not folder_buffer.value:
            raise OSError(result, "Could not retrieve an approved Windows folder.")
        return Path(folder_buffer.value)

    # CSIDL_PROGRAM_FILES and CSIDL_PROGRAM_FILESX86 from the Windows Shell API.
    return Path(windows_buffer.value), special_folder(0x0026), special_folder(0x002A)


def _resolve_application(
    application: str,
    candidates: Mapping[str, tuple[ApplicationCandidate, ...]],
) -> Path:
    for candidate in candidates.get(application, ()):
        try:
            candidate.executable.relative_to(candidate.approved_root)
            if _contains_reparse_point(candidate.approved_root) or _contains_reparse_point(
                candidate.executable
            ):
                continue
            resolved_root = _canonicalize_path(candidate.approved_root, strict=True)
            resolved_executable = _canonicalize_path(candidate.executable, strict=True)
            resolved_executable.relative_to(resolved_root)
            if resolved_executable.is_file():
                return resolved_executable
        except (OSError, ValueError):
            continue
    raise ToolUnavailableError(
        f"{_APPLICATION_LABELS[application]} is unavailable or cannot be verified safely."
    )


_APPLICATION_LABELS = {
    "notepad": "Notepad",
    "calculator": "Calculator",
    "vscode": "VS Code",
    "chrome": "Chrome",
}


def _open_application_factory(
    candidates: Mapping[str, tuple[ApplicationCandidate, ...]],
    popen: Callable[..., object],
) -> Handler:
    def open_application(arguments: dict[str, object]) -> Mapping[str, object]:
        application = str(arguments["application"])
        executable = _resolve_application(application, candidates)
        popen([str(executable)], shell=False, close_fds=True)
        return {"application": application}

    return open_application


def _list_downloads_factory(downloads_directory: Path) -> Handler:
    approved_root = ApprovedDirectory.from_path(downloads_directory)

    def list_downloads(_arguments: dict[str, object]) -> Mapping[str, object]:
        root = approved_root.resolve()
        files: list[str] = []
        try:
            for entry in root.iterdir():
                try:
                    if _contains_reparse_point(entry) or not entry.is_file():
                        continue
                    resolved = _canonicalize_path(entry, strict=True)
                    resolved.relative_to(root)
                    files.append(entry.name)
                except (OSError, ValueError):
                    continue
        except OSError as error:
            raise ToolUnavailableError(
                "JARVIS could not list the configured Downloads directory."
            ) from error
        # Discard results if the approved root changed while it was enumerated.
        if approved_root.resolve() != root:
            raise ToolUnavailableError("The configured Downloads directory changed during listing.")
        files.sort(key=str.casefold)
        return {"files": files, "count": len(files)}

    return list_downloads


def _create_folder_factory(creation_directory: Path) -> Handler:
    approved_root = ApprovedDirectory.from_path(creation_directory)

    def create_folder(arguments: dict[str, object]) -> Mapping[str, object]:
        root = approved_root.resolve()
        name = str(arguments["name"])
        target = root / name
        try:
            resolved_target = _canonicalize_path(target, strict=False)
            resolved_target.relative_to(root)
        except (OSError, ValueError) as error:
            raise ToolArgumentError("That folder name resolves outside the approved directory.") from error
        if _contains_reparse_point(target) or target.exists():
            raise ToolUnavailableError("A file or folder with that name already exists.")
        # Recheck immediately before mutation. This narrows, but cannot close,
        # the race between path validation and a path-based Windows mkdir call.
        if approved_root.resolve() != root:
            raise ToolUnavailableError("The configured creation directory changed before folder creation.")
        try:
            target.mkdir(exist_ok=False)
        except FileExistsError as error:
            raise ToolUnavailableError("A file or folder with that name already exists.") from error
        try:
            created = _canonicalize_path(target, strict=True)
            current_root = approved_root.resolve()
            created.relative_to(current_root)
            if current_root != root or _contains_reparse_point(created):
                raise ToolUnavailableError(
                    "The folder was created, but the approved directory changed during verification."
                )
        except (OSError, ValueError) as error:
            raise ToolUnavailableError(
                "The folder was created, but its final location could not be verified."
            ) from error
        return {"name": name}

    return create_folder


def _local_time(_arguments: dict[str, object]) -> Mapping[str, object]:
    now = datetime.now().astimezone()
    return {"time": now.strftime("%I:%M:%S %p"), "timezone": now.tzname() or "local time"}


def build_tool_registry(
    *,
    downloads_directory: Path,
    creation_directory: Path,
    logger: logging.Logger | None = None,
    application_candidates: Mapping[str, tuple[ApplicationCandidate, ...]] | None = None,
    popen: Callable[..., object] | None = None,
) -> ToolRegistry:
    """Build the fixed Phase 3 tools with injectable launch dependencies."""

    candidates = application_candidates or _windows_application_candidates()
    launch = popen or subprocess.Popen
    return ToolRegistry(
        [
            ToolDefinition(
                "get_local_time",
                "get_local_time",
                _expect_no_arguments,
                _local_time,
                "The current local time is available.",
            ),
            ToolDefinition(
                "open_application",
                "open_application",
                _validate_application,
                _open_application_factory(candidates, launch),
                "Application launch requested.",
            ),
            ToolDefinition(
                "list_downloads",
                "list_directory",
                _expect_no_arguments,
                _list_downloads_factory(downloads_directory),
                "Downloads listing is ready.",
            ),
            ToolDefinition(
                "create_folder",
                "create_folder",
                _validate_folder_name,
                _create_folder_factory(creation_directory),
                "Folder created successfully.",
            ),
        ],
        logger=logger,
    )
