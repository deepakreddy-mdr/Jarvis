# JARVIS

JARVIS is a Windows-first personal AI desktop agent developed in phases. The
repository currently implements **Phase 2 – Text and Voice Assistant**. It
accepts terminal text and an explicit one-turn `/voice` request, sends recognized
speech through the same local chat service, and can speak the response. It does
not always listen, save audio, execute tools, or retain conversation history.

## Requirements

- Windows 10 or later, 64-bit.
- Python 3.13.x and Git. The project uses the existing Python 3.13.16 `.venv`.
- Ollama 0.32.5 or compatible with the approved cached `llama3:latest` model.
- Sherpa-ONNX streaming Zipformer English 20M int8 model files and Piper
  `en_US-lessac-medium` voice files in the configured local paths below.
- A working microphone and speakers supported by PortAudio/sounddevice.

## Setup

From the repository root in PowerShell:

```powershell
if (-not (Test-Path .venv\Scripts\python.exe)) { python -m venv .venv }
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Phase 2 adds `sounddevice`, `sherpa-onnx`, `sherpa-onnx-bin`, `piper-tts`, and
`numpy`; pip installs their required package dependencies. Speech recognition
and synthesis run locally. The application never downloads models. The
approved model and voice assets use about 107 MB and live under `data/models/`,
which is ignored by Git.

Place only these approved files at the paths shown:

- `data/models/sherpa-onnx-streaming-zipformer-en-20M-2023-02-17/`
  - `encoder-epoch-99-avg-1.int8.onnx`
  - `decoder-epoch-99-avg-1.int8.onnx`
  - `joiner-epoch-99-avg-1.int8.onnx`
  - `tokens.txt`
- `data/models/piper/`
  - `en_US-lessac-medium.onnx`
  - `en_US-lessac-medium.onnx.json`

Official asset repositories: [Sherpa-ONNX streaming Zipformer model](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-en-20M-2023-02-17)
and [Piper Lessac medium voice](https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/lessac/medium).
CPU inference is supported; GPU acceleration is optional and is not configured.

Check Ollama and confirm the model is already cached:

```powershell
ollama --version
ollama list
```

The list should include `llama3:latest`. Do not run `ollama pull`; the Phase 1
model is expected to be cached. Ollama must be running locally. Start the
Ollama Windows application or `ollama serve` in another terminal if needed.

## Configuration

Copy `.env.example` to `.env`. Process environment variables take precedence.
Never put credentials in source files. Ollama remains restricted to a local
HTTP endpoint and requires no API key.

- `JARVIS_LLM_PROVIDER`, `JARVIS_OLLAMA_BASE_URL`, `JARVIS_OLLAMA_MODEL`,
  `JARVIS_LLM_TIMEOUT_SECONDS`: Phase 1 local LLM settings.
- `JARVIS_SYSTEM_PROMPT`, `JARVIS_LLM_NUM_PREDICT`,
  `JARVIS_LLM_TEMPERATURE`: assistant instructions and generation settings.
- `JARVIS_STT_ENCODER_PATH`, `JARVIS_STT_DECODER_PATH`,
  `JARVIS_STT_JOINER_PATH`, `JARVIS_STT_TOKENS_PATH`: local Zipformer assets.
- `JARVIS_STT_NUM_THREADS`: CPU worker count (default `2`).
- `JARVIS_TTS_MODEL_PATH`, `JARVIS_TTS_CONFIG_PATH`: local Piper voice and
  voice configuration.
- `JARVIS_VOICE_INPUT_DEVICE`: sounddevice input device name or ID. The
  example is set to device ID `1` (`Microphone Array (Senary Audio)`) based on
  the verified Windows device; change it if that device ID differs locally.
- `JARVIS_VOICE_TIMEOUT_SECONDS`: wait limit for one utterance (default `15`,
  range 1–120 seconds).
- `JARVIS_ENV`, `JARVIS_LOG_LEVEL`, `JARVIS_LOG_FILE`: Phase 0 settings.

## Run

```powershell
.\.venv\Scripts\python.exe -m app.main
```

Type at `You>`. Enter `/voice` to capture and transcribe one utterance, send it
through the same ChatService as typed messages, print the response, and play it
through the default speakers. The microphone opens only for that explicit
command and closes after one utterance. JARVIS then returns to the text prompt.
Enter `/exit` or `/quit` to leave; Ctrl+C also stops the session.

Audio is processed in memory and is not saved. If the listening timeout occurs
without an endpoint, JARVIS finalizes the Sherpa stream and returns its result
when it contains recognized text. Input-device overflow is reported separately
from processing-queue overflow. Logs contain lifecycle events only, never
captured audio, transcripts, answers, or sensitive configuration.
If speech initialization, capture, Ollama, synthesis, or playback fails, JARVIS
reports the issue and keeps typed chat available. Voice assets and device access
are needed only for `/voice`.

## Verification

```powershell
\.venv\Scripts\python.exe -m unittest discover -v
\.venv\Scripts\python.exe -m compileall -q app tests
\.venv\Scripts\python.exe -m pip check
```

Unit tests use fakes and do not require audio hardware, local models, or a
running Ollama server. A physical voice turn requires the model assets, a
working microphone/speakers, and local Ollama.

## Scope and layout

The Phase 0 default-deny policy remains in `app/safety/policy.py`. Phase 2 only
adds an explicitly requested speech interface; it does not execute actions.
RAG, persistent memory, computer control, browser automation, screen
understanding, and autonomous planning remain future phases.

```text
app/             Configuration, logging, safety, chat, and speech providers
data/models/     Ignored local model and voice assets
docs/            Safety policy
tests/           Phase 0, Phase 1, and mocked Phase 2 tests
requirements.txt Pinned Python dependencies
```

See [DEVELOPMENT.md](DEVELOPMENT.md) for architecture and progress notes.
