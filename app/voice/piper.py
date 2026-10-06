"""Piper local text-to-speech synthesis and sounddevice playback."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np
import sounddevice as sd
from piper import PiperVoice

from app.voice.base import TextToSpeechError


class PiperTextToSpeech:
    """Synthesize response audio in memory and play it through sounddevice."""

    def __init__(
        self,
        *,
        model_path: Path,
        config_path: Path,
        logger: logging.Logger | None = None,
        voice: Any | None = None,
        audio_module: Any | None = None,
    ) -> None:
        self._logger = logger or logging.getLogger(__name__)
        self._audio = audio_module or sd
        try:
            self._voice = voice or PiperVoice.load(str(model_path), config_path=str(config_path))
        except Exception as error:
            self._logger.warning(
                "Piper voice initialization failed",
                extra={"event": "voice_tts", "status": "failed"},
            )
            raise TextToSpeechError(
                "Piper voice is unavailable. Check the configured voice model files."
            ) from error

    def speak(self, text: str) -> None:
        """Generate speech and play it without creating audio files."""

        if not text.strip():
            return
        try:
            chunks = list(self._voice.synthesize(text))
            if not chunks:
                raise ValueError("Piper returned no audio")
            sample_rate = chunks[0].sample_rate
            audio = np.concatenate([chunk.audio_float_array for chunk in chunks])
            self._audio.play(audio, samplerate=sample_rate, blocking=True)
        except Exception as error:
            self._logger.warning(
                "Speech synthesis or playback failed",
                extra={"event": "voice_tts", "status": "failed"},
            )
            raise TextToSpeechError(
                "Speech output failed; the text response is still available above."
            ) from error
