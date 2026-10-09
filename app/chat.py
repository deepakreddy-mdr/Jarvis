"""Single-turn text chat orchestration for Phase 1."""

from __future__ import annotations

from app.providers.base import ChatProvider


class ChatService:
    """Validate user messages and delegate text generation to a provider."""

    def __init__(self, provider: ChatProvider) -> None:
        self._provider = provider

    def respond(self, message: str, *, system_prompt: str | None = None) -> str:
        """Return an answer for a non-empty user message."""

        normalized_message = message.strip()
        if not normalized_message:
            raise ValueError("Message must not be empty")
        if system_prompt is None:
            return self._provider.generate_response(normalized_message)
        if not system_prompt.strip():
            raise ValueError("System prompt must not be empty")
        return self._provider.generate_response(
            normalized_message, system_prompt=system_prompt
        )
