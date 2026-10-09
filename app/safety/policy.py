"""Default-deny action policy definitions; this module executes no actions."""

from __future__ import annotations

from enum import Enum


class ActionDecision(str, Enum):
    """Authorization result for a proposed action."""

    ALLOWED = "allowed"
    CONFIRMATION_REQUIRED = "confirmation_required"
    DENIED = "denied"


_SAFE_ACTIONS = frozenset(
    {
        "open_application",
        "open_folder",
        "read_file",
        "list_directory",
        "create_folder",
        "get_local_time",
    }
)
_CONFIRMATION_ACTIONS = frozenset(
    {
        "delete_file",
        "overwrite_file",
        "run_unknown_script",
        "send_email",
        "submit_form",
        "make_purchase",
        "change_system_settings",
        "install_software",
        "run_as_admin",
    }
)


def authorize_action(action: str, *, confirmed: bool = False) -> ActionDecision:
    """Classify known actions; unknown action names are denied by default."""

    normalized_action = action.strip().lower()
    if normalized_action in _SAFE_ACTIONS:
        return ActionDecision.ALLOWED
    if normalized_action in _CONFIRMATION_ACTIONS:
        return (
            ActionDecision.ALLOWED
            if confirmed
            else ActionDecision.CONFIRMATION_REQUIRED
        )
    return ActionDecision.DENIED
