"""Sherpa-ONNX streaming Zipformer microphone recognizer."""

from __future__ import annotations

import logging
import queue
import time
from pathlib import Path
from typing import Any

import sherpa_onnx
import sounddevice as sd

from app.voice.base import SpeechRecognitionError


class SherpaOnnxRecognizer:
    """Recognize a single utterance while `/voice` is active."""

    _SAMPLE_RATE = 16000
    _BLOCK_SIZE = 1600
    _QUEUE_BLOCKS = 20

    def __init__(
        self,
        *,
        encoder_path: Path,
        decoder_path: Path,
        joiner_path: Path,
        tokens_path: Path,
        num_threads: int = 2,
        timeout_seconds: float = 15,
        input_device: str | int | None = None,
        logger: logging.Logger | None = None,
        recognizer: Any | None = None,
        audio_module: Any | None = None,
    ) -> None:
        self._logger = logger or logging.getLogger(__name__)
        self._timeout_seconds = timeout_seconds
        self._input_device = input_device
        self._audio = audio_module or sd
        try:
            self._recognizer = recognizer or sherpa_onnx.OnlineRecognizer.from_transducer(
                tokens=str(tokens_path),
                encoder=str(encoder_path),
                decoder=str(decoder_path),
                joiner=str(joiner_path),
                num_threads=num_threads,
                sample_rate=self._SAMPLE_RATE,
                feature_dim=80,
                enable_endpoint_detection=True,
            )
        except Exception as error:
            self._logger.warning(
                "Sherpa recognizer initialization failed",
                extra={"event": "voice_stt", "status": "failed"},
            )
            raise SpeechRecognitionError(
                "Speech recognition model is unavailable. Check the configured model files."
            ) from error

    def recognize_once(self) -> str:
        """Capture live float audio, decode it in memory, and return one transcript."""

        audio_queue: queue.Queue[Any] = queue.Queue(maxsize=self._QUEUE_BLOCKS)
        overflow = False
        input_overflow = False

        def on_audio(indata: Any, _frames: int, _time_info: Any, status: Any) -> None:
            nonlocal overflow, input_overflow
            if status:
                self._logger.warning(
                    "Microphone reported an audio status",
                    extra={"event": "voice_stt_audio_status"},
                )
                if getattr(status, "input_overflow", False):
                    input_overflow = True
            try:
                audio_queue.put_nowait(indata.copy())
            except queue.Full:
                overflow = True

        try:
            stream = self._recognizer.create_stream()
            deadline = time.monotonic() + self._timeout_seconds
            with self._audio.InputStream(
                samplerate=self._SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=self._BLOCK_SIZE,
                device=self._input_device,
                callback=on_audio,
            ):
                while time.monotonic() < deadline:
                    if input_overflow:
                        raise SpeechRecognitionError(
                            "Microphone input overflowed; please try again."
                        )
                    if overflow:
                        raise SpeechRecognitionError(
                            "Microphone processing fell behind; please try again."
                        )
                    try:
                        samples = audio_queue.get(timeout=min(0.25, max(0.01, deadline - time.monotonic())))
                    except queue.Empty:
                        continue
                    stream.accept_waveform(self._SAMPLE_RATE, samples[:, 0])
                    while self._recognizer.is_ready(stream):
                        self._recognizer.decode_stream(stream)
                    if self._recognizer.is_endpoint(stream):
                        result = self._recognizer.get_result(stream)
                        # sherpa-onnx's Python binding returns a string here;
                        # accept a result object too for compatible bindings.
                        transcript = result if isinstance(result, str) else result.text
                        transcript = str(transcript).strip()
                        if transcript:
                            return transcript
                        # Endpoint detection can fire on initial room silence.
                        # Keep the explicit listening window open for speech.
                        self._recognizer.reset(stream)
            if input_overflow:
                raise SpeechRecognitionError(
                    "Microphone input overflowed; please try again."
                )
            if overflow:
                raise SpeechRecognitionError(
                    "Microphone processing fell behind; please try again."
                )
            stream.input_finished()
            while self._recognizer.is_ready(stream):
                self._recognizer.decode_stream(stream)
            result = self._recognizer.get_result(stream)
            transcript = result if isinstance(result, str) else result.text
            transcript = str(transcript).strip()
            if transcript:
                return transcript
            raise SpeechRecognitionError(
                "No speech was detected before the listening timeout. Please try again."
            )
        except SpeechRecognitionError:
            raise
        except Exception as error:
            self._logger.warning(
                "Speech recognition failed",
                extra={"event": "voice_stt", "status": "failed"},
            )
            raise SpeechRecognitionError(
                "Microphone or speech recognition is unavailable. Check the microphone and model files."
            ) from error
