"""Provider abstraction for text chat models."""

from __future__ import annotations

from typing import Protocol


class ProviderError(Exception):
    """A safe, user-displayable LLM provider failure."""


class ChatProvider(Protocol):
    """Contract implemented by providers that can answer one user message."""

    def generate_response(
        self, message: str, *, system_prompt: str | None = None
    ) -> str:
        """Return a model response, or raise :class:`ProviderError`."""
