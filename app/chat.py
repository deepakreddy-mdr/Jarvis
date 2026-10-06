"""Single-turn text chat orchestration for Phase 1."""

from __future__ import annotations

from app.providers.base import ChatProvider


class ChatService:
    """Validate user messages and delegate text generation to a provider."""

    def __init__(self, provider: ChatProvider) -> None:
        self._provider = provider

    def respond(self, message: str) -> str:
        """Return an answer for a non-empty user message."""

        normalized_message = message.strip()
        if not normalized_message:
            raise ValueError("Message must not be empty")
        return self._provider.generate_response(normalized_message)
