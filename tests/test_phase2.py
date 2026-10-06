from __future__ import annotations

import io
import logging
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

from app.chat import ChatService
from app.cli import run_chat
from app.config import load_config
from app.voice.base import EmptyTranscriptionError, SpeechRecognitionError, TextToSpeechError
from app.voice.piper import PiperTextToSpeech
from app.voice.session import VoiceSession
from app.voice.sherpa import SherpaOnnxRecognizer


class FakeProvider:
    def __init__(self, answer: str = "Hello from JARVIS.") -> None:
        self.answer = answer
        self.messages: list[str] = []

    def generate_response(self, message: str) -> str:
        self.messages.append(message)
        return self.answer


def test_logger(stream: io.StringIO | None = None) -> logging.Logger:
    logger = logging.getLogger(f"jarvis.test.phase2.{id(stream)}")
    logger.handlers.clear()
    logger.propagate = False
    logger.setLevel(logging.INFO)
    logger.addHandler(logging.StreamHandler(stream) if stream is not None else logging.NullHandler())
    return logger


class Phase2ConfigTests(unittest.TestCase):
    def test_loads_speech_configuration(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "JARVIS_STT_NUM_THREADS": "3",
                "JARVIS_VOICE_TIMEOUT_SECONDS": "22",
                "JARVIS_VOICE_INPUT_DEVICE": "1",
                "JARVIS_STT_ENCODER_PATH": "models/encoder.onnx",
            },
        ):
            config = load_config(env_file=Path("missing.env"), project_root=Path.cwd())
        self.assertEqual(config.stt_num_threads, 3)
        self.assertEqual(config.voice_timeout_seconds, 22)
        self.assertEqual(config.voice_input_device, 1)
        self.assertEqual(config.stt_encoder_path, (Path.cwd() / "models/encoder.onnx").resolve())
        self.assertEqual(config.tts_model_path, (Path.cwd() / "data/models/piper/en_US-lessac-medium.onnx").resolve())

    def test_rejects_invalid_speech_settings(self) -> None:
        with patch.dict("os.environ", {"JARVIS_STT_NUM_THREADS": "0"}):
            with self.assertRaisesRegex(ValueError, "JARVIS_STT_NUM_THREADS"):
                load_config(env_file=Path("missing.env"))
        with patch.dict("os.environ", {"JARVIS_VOICE_TIMEOUT_SECONDS": "121"}):
            with self.assertRaisesRegex(ValueError, "JARVIS_VOICE_TIMEOUT_SECONDS"):
                load_config(env_file=Path("missing.env"))


class VoiceSessionTests(unittest.TestCase):
    def test_stt_chat_and_tts_share_the_existing_chat_service(self) -> None:
        provider = FakeProvider("Hello there.")
        chat = ChatService(provider)
        recognizer = MagicMock()
        recognizer.recognize_once.return_value = "  Hello JARVIS  "
        tts = MagicMock()
        session = VoiceSession(recognizer=recognizer, chat_service=chat, tts_engine=tts)

        result = session.run_once()

        self.assertEqual(provider.messages, ["Hello JARVIS"])
        tts.speak.assert_called_once_with("Hello there.")
        self.assertEqual(result.transcript, "Hello JARVIS")
        self.assertEqual(result.response, "Hello there.")
        self.assertTrue(result.speech_played)

    def test_empty_transcription_skips_chat_and_tts(self) -> None:
        provider = FakeProvider()
        recognizer = MagicMock()
        recognizer.recognize_once.return_value = "  "
        tts = MagicMock()
        session = VoiceSession(
            recognizer=recognizer,
            chat_service=ChatService(provider),
            tts_engine=tts,
        )
        with self.assertRaises(EmptyTranscriptionError):
            session.run_once()
        self.assertEqual(provider.messages, [])
        tts.speak.assert_not_called()

    def test_speech_output_failure_preserves_text_response(self) -> None:
        provider = FakeProvider("Readable response")
        recognizer = MagicMock()
        recognizer.recognize_once.return_value = "Question"
        tts = MagicMock()
        tts.speak.side_effect = TextToSpeechError("speaker unavailable")
        result = VoiceSession(
            recognizer=recognizer,
            chat_service=ChatService(provider),
            tts_engine=tts,
        ).run_once()
        self.assertFalse(result.speech_played)
        self.assertEqual(result.response, "Readable response")

    def test_transcript_and_response_are_not_written_to_logs(self) -> None:
        transcript = "distinctive private transcript"
        answer = "distinctive private answer"
        logs = io.StringIO()
        VoiceSession(
            recognizer=MagicMock(**{"recognize_once.return_value": transcript}),
            chat_service=ChatService(FakeProvider(answer)),
            tts_engine=MagicMock(),
            logger=test_logger(logs),
        ).run_once()
        self.assertNotIn(transcript, logs.getvalue())
        self.assertNotIn(answer, logs.getvalue())


class FakeAudioInputStream:
    def __init__(self, callback, **_kwargs) -> None:
        self.callback = callback

    def __enter__(self):
        for _ in range(2):
            self.callback(np.zeros((1600, 1), dtype=np.float32), 1600, None, None)
        return self

    def __exit__(self, *_args) -> None:
        return None


class FakeOnlineRecognizer:
    def __init__(
        self,
        endpoint_after: int = 1,
        transcript: str = "Hello JARVIS",
        results: list[str] | None = None,
    ) -> None:
        self.accepted: list[tuple[int, np.ndarray]] = []
        self.endpoint_after = endpoint_after
        self.transcript = transcript
        self.results = list(results or [])

    def create_stream(self):
        return MagicMock()

    def is_ready(self, _stream) -> bool:
        return False

    def decode_stream(self, _stream) -> None:
        return None

    def is_endpoint(self, _stream) -> bool:
        return len(self.accepted) >= self.endpoint_after

    def get_result(self, _stream):
        return self.results.pop(0) if self.results else self.transcript

    def reset(self, _stream) -> None:
        return None

    def _accept_waveform(self, sample_rate: int, samples: np.ndarray) -> None:
        self.accepted.append((sample_rate, samples))


class SherpaRecognizerTests(unittest.TestCase):
    def test_captures_one_utterance_in_memory(self) -> None:
        recognizer = FakeOnlineRecognizer()
        recognizer.create_stream = lambda: FakeStream(recognizer)
        audio = MagicMock()
        audio.InputStream.side_effect = FakeAudioInputStream
        stt = SherpaOnnxRecognizer(
            encoder_path=Path("encoder"),
            decoder_path=Path("decoder"),
            joiner_path=Path("joiner"),
            tokens_path=Path("tokens"),
            timeout_seconds=2,
            recognizer=recognizer,
            audio_module=audio,
        )
        self.assertEqual(stt.recognize_once(), "Hello JARVIS")
        sample_rate, samples = recognizer.accepted[0]
        self.assertEqual(sample_rate, 16000)
        self.assertEqual(samples.shape, (1600,))
        audio.InputStream.assert_called_once()

    def test_silence_endpoint_does_not_end_the_listening_window(self) -> None:
        recognizer = FakeOnlineRecognizer(results=["", "Hello JARVIS"])
        recognizer.create_stream = lambda: FakeStream(recognizer)
        recognizer.is_endpoint = lambda _stream: len(recognizer.accepted) <= 2
        audio = MagicMock()
        audio.InputStream.side_effect = FakeAudioInputStream
        stt = SherpaOnnxRecognizer(
            encoder_path=Path("encoder"),
            decoder_path=Path("decoder"),
            joiner_path=Path("joiner"),
            tokens_path=Path("tokens"),
            timeout_seconds=2,
            recognizer=recognizer,
            audio_module=audio,
        )
        self.assertEqual(stt.recognize_once(), "Hello JARVIS")
        self.assertEqual(len(recognizer.accepted), 2)


class FakeStream:
    def __init__(self, recognizer: FakeOnlineRecognizer) -> None:
        self.recognizer = recognizer

    def accept_waveform(self, sample_rate: int, samples: np.ndarray) -> None:
        self.recognizer._accept_waveform(sample_rate, samples)


class PiperTests(unittest.TestCase):
    def test_synthesizes_and_plays_without_writing_audio(self) -> None:
        chunk = MagicMock(sample_rate=22050, audio_float_array=np.array([0.1, 0.2], dtype=np.float32))
        voice = MagicMock()
        voice.synthesize.return_value = iter([chunk])
        audio = MagicMock()
        tts = PiperTextToSpeech(
            model_path=Path("voice.onnx"),
            config_path=Path("voice.json"),
            voice=voice,
            audio_module=audio,
        )
        tts.speak("Hello.")
        voice.synthesize.assert_called_once_with("Hello.")
        audio.play.assert_called_once()
        self.assertEqual(audio.play.call_args.kwargs["samplerate"], 22050)
        self.assertTrue(audio.play.call_args.kwargs["blocking"])

    def test_audio_playback_failure_is_reported(self) -> None:
        voice = MagicMock()
        voice.synthesize.return_value = iter(
            [MagicMock(sample_rate=22050, audio_float_array=np.array([0.1], dtype=np.float32))]
        )
        audio = MagicMock()
        audio.play.side_effect = RuntimeError("device failure")
        tts = PiperTextToSpeech(
            model_path=Path("voice.onnx"),
            config_path=Path("voice.json"),
            voice=voice,
            audio_module=audio,
        )
        with self.assertRaises(TextToSpeechError):
            tts.speak("Hello.")


class Phase2CliTests(unittest.TestCase):
    def test_voice_failure_does_not_disable_text_mode(self) -> None:
        provider = FakeProvider("Text response remains available")
        session = MagicMock()
        session.run_once.side_effect = SpeechRecognitionError("microphone failed")
        output = io.StringIO()
        result = run_chat(
            provider,
            input_stream=io.StringIO("/voice\nType normally\n/exit\n"),
            output_stream=output,
            logger=test_logger(),
            voice_session_factory=lambda _chat: session,
        )
        self.assertEqual(result, 0)
        self.assertIn("Voice input error", output.getvalue())
        self.assertIn("JARVIS> Text response remains available", output.getvalue())
        self.assertEqual(provider.messages, ["Type normally"])

    def test_voice_factory_receives_the_existing_chat_service(self) -> None:
        provider = FakeProvider("Spoken answer")
        session = MagicMock()
        session.run_once.return_value = MagicMock(
            transcript="Hello JARVIS", response="Spoken answer", speech_played=True
        )
        created_with = []

        def make_session(chat):
            created_with.append(chat)
            return session

        output = io.StringIO()
        run_chat(
            provider,
            input_stream=io.StringIO("/voice\n/exit\n"),
            output_stream=output,
            logger=test_logger(),
            voice_session_factory=make_session,
        )
        self.assertEqual(len(created_with), 1)
        self.assertIsInstance(created_with[0], ChatService)
        self.assertEqual(provider.messages, [])
        self.assertIn("You (voice)> Hello JARVIS", output.getvalue())


if __name__ == "__main__":
    unittest.main()
