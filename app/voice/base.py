"""Interfaces and safe errors for speech input and output."""

from __future__ import annotations

from typing import Protocol


class SpeechRecognitionError(RuntimeError):
    """Raised when microphone capture or speech recognition fails."""


class EmptyTranscriptionError(SpeechRecognitionError):
    """Raised when the recognizer did not detect any words."""


class TextToSpeechError(RuntimeError):
    """Raised when local speech generation or playback fails."""


class SpeechRecognizer(Protocol):
    """Convert one explicit microphone utterance to text."""

    def recognize_once(self) -> str:
        """Capture and transcribe one utterance without persisting audio."""


class TextToSpeechEngine(Protocol):
    """Speak one response through the current default output device."""

    def speak(self, text: str) -> None:
        """Synthesize and play text without persisting generated audio."""
