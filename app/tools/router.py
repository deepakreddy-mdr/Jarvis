"""Deterministic routing for the small, fixed Phase 3 command set."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal, Mapping


RouteKind = Literal["chat", "action", "clarify", "unsupported"]


@dataclass(frozen=True, slots=True)
class CommandRoute:
    """One chat fallback, fixed action, or user-facing clarification."""

    kind: RouteKind
    tool_name: str | None = None
    arguments: Mapping[str, object] = field(default_factory=dict)
    message: str = ""


_TIME_COMMANDS = frozenset(
    {
        "time",
        "time now",
        "current time",
        "current local time",
        "report current local time",
        "tell me the current time",
        "tell me current local time",
        "what time is it",
        "what is the time",
        "what's the time",
        "tell me the time",
        "tell me time",
    }
)
_APPLICATION_ALIASES = {
    "notepad": "notepad",
    "calculator": "calculator",
    "calc": "calculator",
    "vs code": "vscode",
    "visual studio code": "vscode",
    "vscode": "vscode",
    "chrome": "chrome",
    "google chrome": "chrome",
}
_OPEN_PREFIX = re.compile(r"^(?:please\s+)?(?:open|launch|start)(?:\s+(.*))?$", re.IGNORECASE)
_LIST_COMMAND = re.compile(
    r"^(?:please\s+)?(?:list|show)\s+(?:me\s+)?(?:(?:the|my)\s+)?files\s+"
    r"(?:directly\s+)?(?:in|inside|from)\s+(?:(?:my|the)\s+)?"
    r"(?:(?:configured|approved)\s+)?downloads"
    r"(?:\s+(?:folder|directory))?\s*[.!]?\s*$",
    re.IGNORECASE,
)
_DOWNLOADS_CONTENTS = re.compile(
    r"^(?:what(?:'s| is)\s+)?(?:in|inside)\s+(?:(?:my|the)\s+)?"
    r"(?:(?:configured|approved)\s+)?downloads"
    r"(?:\s+(?:folder|directory))?\s*[?!.]?\s*$",
    re.IGNORECASE,
)
_CREATE_FOLDER = re.compile(
    r"^(?:please\s+)?(?:create|make)\s+(?:a\s+)?folder"
    r"(?:\s+(?:named|called))?\s+(.+?)\s*[.!]?\s*$",
    re.IGNORECASE,
)
_SUPPORTED_FOLDER_NAME = re.compile(r"^(?:\"([^\"]+)\"|'([^']+)'|(.+))$")
_RISKY_ACTION = re.compile(
    r"^(?:please\s+)?(?:delete|remove|overwrite|execute|install|purchase|buy|submit)\b|"
    r"^(?:please\s+)?run\s+(?:an?\s+)?(?:script|command|program|installer|as\s+administrator)\b|"
    r"^(?:please\s+)?change\s+(?:my\s+)?(?:system|settings)\b|"
    r"^(?:please\s+)?send\s+(?:an?\s+)?(?:email|message|form|payment)\b",
    re.IGNORECASE,
)
_ACTION_START = re.compile(
    r"^(?:please\s+)?(?:open|launch|start|delete|remove|overwrite|execute|install|"
    r"purchase|buy|submit|change)\b|^(?:please\s+)?(?:list|show)\s+(?:files|downloads|"
    r"folders|directories|contents)\b|^(?:please\s+)?(?:create|make)\s+(?:a\s+)?"
    r"(?:folder|directory)\b|^(?:please\s+)?run\s+(?:an?\s+)?"
    r"(?:script|command|program|installer|as\s+administrator)\b",
    re.IGNORECASE,
)
_ACTION_CUE = re.compile(
    r"\b(?:open|launch|start|list|show|create|make|delete|remove|overwrite|execute|"
    r"install|send|purchase|buy|submit|change)\b|\b(?:what time|current time)\b",
    re.IGNORECASE,
)


class CommandRouter:
    """Recognize only explicitly supported single-action command patterns."""

    def route(self, message: str) -> CommandRoute:
        normalized = " ".join(message.strip().split())
        lowered = normalized.casefold().rstrip(".!?").strip()
        lowered = re.sub(r"^please\s+", "", lowered)
        if lowered in _TIME_COMMANDS:
            return CommandRoute("action", "get_local_time")

        if len(_ACTION_CUE.findall(normalized)) > 1 and re.search(
            r"\b(?:and|then)\b", normalized, re.IGNORECASE
        ):
            return self._clarify("Please request one computer action at a time.")

        if _RISKY_ACTION.match(normalized):
            return CommandRoute(
                "unsupported",
                message="That computer action is not available in this JARVIS phase.",
            )

        open_match = _OPEN_PREFIX.match(normalized)
        if open_match:
            target = (open_match.group(1) or "").strip().casefold().rstrip(".!?").strip()
            target = re.sub(r"\s+please$", "", target).strip()
            if not target:
                return self._clarify("Which application should I open?")
            if " and " in target or " then " in target or ";" in target:
                return self._clarify("Please request one application at a time.")
            if target in {"google", "google.com", "a website", "the browser", "browser"}:
                return self._clarify(
                    "Do you mean the Chrome application or a website? Website opening is not supported."
                )
            application = _APPLICATION_ALIASES.get(target)
            if application is None:
                return self._clarify(
                    "I can open Notepad, Calculator, VS Code, or Chrome. Which one do you mean?"
                )
            return CommandRoute("action", "open_application", {"application": application})

        if _LIST_COMMAND.match(normalized) or _DOWNLOADS_CONTENTS.match(normalized):
            return CommandRoute("action", "list_downloads")
        if lowered in {"list downloads", "show downloads", "list files", "show files"}:
            return self._clarify("Should I list files directly inside the configured Downloads directory?")

        create_match = _CREATE_FOLDER.match(normalized)
        if create_match:
            raw_name = create_match.group(1).strip()
            if re.search(
                r"\s+in\s+(?:my\s+)?(?:(?:downloads|documents|desktop)(?:\s+(?:folder|directory))?|"
                r"(?:the\s+)?(?:configured|approved)(?:\s+creation)?\s+(?:directory|folder|location))\b",
                raw_name,
                re.IGNORECASE,
            ):
                return self._clarify(
                    "Folder creation uses the configured approved directory. What single folder name should I use?"
                )
            name_match = _SUPPORTED_FOLDER_NAME.fullmatch(raw_name)
            if name_match is None:
                return self._clarify("What single folder name should I create?")
            name = next((group for group in name_match.groups() if group is not None), "").strip()
            if not name or any(separator in name for separator in ("/", "\\")):
                return self._clarify("Please provide one folder name without a path.")
            if " and " in name.casefold():
                return self._clarify("Please request one folder name at a time.")
            return CommandRoute("action", "create_folder", {"name": name})
        if lowered in {"create folder", "create a folder", "make folder", "make a folder"}:
            return self._clarify("What single folder name should I create?")

        if _ACTION_START.match(normalized):
            return self._clarify("Please clarify the one supported computer action you want.")
        return CommandRoute("chat")

    @staticmethod
    def _clarify(message: str) -> CommandRoute:
        return CommandRoute("clarify", message=message)
