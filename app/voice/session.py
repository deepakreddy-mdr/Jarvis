"""One-turn coordinator that reuses the existing text ChatService."""

from __future__ import annotations

from dataclasses import dataclass
import logging

from app.chat import ChatService
from app.voice.base import EmptyTranscriptionError, SpeechRecognizer, TextToSpeechEngine


@dataclass(frozen=True, slots=True)
class VoiceSessionResult:
    """In-memory result for display; callers must not persist the transcript."""

    transcript: str
    response: str
    speech_played: bool


class VoiceSession:
    """Coordinate one STT → existing chat service → TTS turn."""

    def __init__(
        self,
        *,
        recognizer: SpeechRecognizer,
        chat_service: ChatService,
        tts_engine: TextToSpeechEngine,
        logger: logging.Logger | None = None,
    ) -> None:
        self._recognizer = recognizer
        self._chat = chat_service
        self._tts = tts_engine
        self._logger = logger or logging.getLogger(__name__)

    def run_once(self) -> VoiceSessionResult:
        """Process one spoken utterance without logging audio or transcript text."""

        self._logger.info("Voice input started", extra={"event": "voice_turn", "status": "started"})
        transcript = self._recognizer.recognize_once().strip()
        if not transcript:
            self._logger.info("No speech detected", extra={"event": "voice_turn", "status": "empty"})
            raise EmptyTranscriptionError("No speech was detected. Please try again.")

        response = self._chat.respond(transcript)
        try:
            self._tts.speak(response)
        except Exception:
            self._logger.warning(
                "Voice response playback failed",
                extra={"event": "voice_turn", "status": "tts_failed"},
            )
            return VoiceSessionResult(transcript, response, False)

        self._logger.info("Voice turn completed", extra={"event": "voice_turn", "status": "completed"})
        return VoiceSessionResult(transcript, response, True)
