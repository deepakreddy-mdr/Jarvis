# JARVIS Development Progress

## Project rules

- Complete and verify one phase before starting another.
- Preserve existing functionality and prefer local, free components.
- Do not commit secrets. Keep `.env` local; update `.env.example` with
  non-secret configuration examples only.
- Unknown tool actions are denied. Risky actions require explicit confirmation.
- Do not install future-phase packages or models before their phase is approved.

## Phase status

| Phase | Name | Status |
| --- | --- | --- |
| 0 | Project Setup and Rules | Complete |
| 1 | JARVIS Text Assistant | Complete |
| 2 | Voice Input and Voice Output | Implemented; live mic validation pending |
| 4 | RAG Knowledge System (local PDF demo) | Implemented; local end-to-end validated |
| 3–10 | Later project phases | Not started |

## Architecture

The terminal entry point (`app.main`) loads the existing validated
configuration and logging setup, constructs the selected configured provider,
and runs the terminal loop (`app.cli`). The CLI delegates one message at a time
to `ChatService` (`app.chat`), which calls the `ChatProvider` protocol. The
Ollama implementation (`app.providers.ollama`) posts a non-streaming chat
request using `urllib` and parses JSON using the Python standard library.

Provider endpoint, model identifier, provider selection, and request timeout
come from environment variables or `.env`; no endpoint/model is embedded in
provider logic. The configured endpoint must use loopback HTTP. The provider
also receives the configurable system prompt, `num_predict` token limit, and
temperature from application configuration. It does not execute tools, store
conversation history, or log prompts/responses. Provider errors are converted
to concise user-facing messages; the CLI remains available for another message
after an individual request fails.

The browser demo (`python -m app.web`) builds one configured
`OllamaChatProvider` and injects it into the existing `ChatService`. The RAG
service extracts text page by page with `pypdf`, chunks each page independently,
requests local vectors from the configured Ollama embedding model, and stores
normalized vectors and page metadata in an in-memory NumPy index. Questions are
embedded and ranked with cosine similarity. Relevant passages go through the
same ChatService with a document-only system prompt and explicit page markers.
Questions below the relevance threshold receive a fixed not-found answer
without an LLM call. A loopback-only standard-library HTTP server serves the
static interface and upload/status/ask/clear endpoints. Uploads and indexes are
not persisted.

Current limits: text-based PDFs only (no OCR), 25 MB and 500 pages maximum, one
active document per process, and the index is lost when JARVIS stops. The UI is
plain HTML/CSS/JavaScript with no frontend build step.

## Development log

### Phase 0 – Project Setup and Rules

- Created the Windows-first Python project skeleton.
- Added environment-based configuration, JSON logging, and a default-deny
  action policy.
- Added `.env.example`, dependency manifest, safety documentation, and smoke
  tests.
- Verified setup with Python 3.13.16 in an isolated `.venv`.
- Worked around the restricted terminal's protected default temporary folder by
  setting `TEMP` and `TMP` to the ignored project `.tmp/` directory for setup
  and tests.
- The base Python executable prints a path-resolution warning, but the isolated
  interpreter and package commands work.

### Phase 1 – JARVIS Text Assistant

- Added a `ChatProvider` protocol and an Ollama provider over the local HTTP
  API. No new Python dependency was required.
- Added a single-turn `ChatService` and text terminal loop. The provider is
  injectable, so tests can use a fake and do not require the Ollama service.
- Added configured local endpoint, model, provider name, and bounded request
  timeout variables. The config rejects non-loopback endpoints.
- Added a configurable JARVIS system prompt and Ollama generation options.
  Defaults are 256 predicted tokens and temperature 0.25; both are validated
  through the existing configuration loader.
- Preserved Phase 0 configuration, structured logging, and safety policy.
  Chat logs contain lifecycle events only, not prompts, responses, or provider
  settings.
- Configured `.env.example` for the approved cached `llama3:latest` model after
  direct user evaluation confirmed better Phase 1 response quality.
  No model download or Python package installation was performed.
- Added provider unit tests and a mocked CLI workflow smoke test.
- Phase 2 and all later features were not part of the Phase 1 implementation.

### Phase 2 – Voice Input and Voice Output

- Added `SpeechRecognizer` and `TextToSpeechEngine` protocols with local Sherpa
  Zipformer and Piper implementations using the existing `sounddevice` package.
- Added an explicit one-turn `/voice` command. It captures mono float samples
  from `sounddevice` at 16 kHz and feeds the approved int8 streaming Zipformer
  model until endpoint detection or timeout.
- The transcript goes to the same injected `ChatService` as typed messages.
  Piper synthesizes the response in memory and `sounddevice` plays it through
  the default output device. There is no always-listening mode or alternate LLM
  path.
- Audio is not recorded. Logs contain voice lifecycle events only, not audio,
  transcript, or response content. Initialization and speech failures leave
  normal text chat available; playback failures preserve the printed answer.
- Added paths, CPU worker count, configurable input device, and bounded listen-time
  configuration. The example selects device ID 1, `Microphone Array (Senary Audio)`.
  Added only the approved Sherpa model files and Piper
  `en_US-lessac-medium` model/config to ignored local model storage.
- Added mocked tests for configuration, STT capture, Piper playback, voice/chat
  coordination, privacy, failure handling, and continued typed chat.
- The local Ollama prompt check passed. The earlier live microphone test opened
  but produced no recognized speech. The STT reliability follow-up now returns a
  non-empty transcript, though the tested sentence was recognized inaccurately;
  a full physical voice-flow validation remains pending. Piper's real blocking
  playback call returned without an error; audible output was not independently
  confirmed.
- STT reliability update: timeout now finalizes the Sherpa stream, drains ready
  decoder work, and returns a non-empty final hypothesis. PortAudio input
  overflow is reported distinctly. `.env.example` and the active `.env` select
  the verified input device ID 1.
- Phase 3 and later features remain unimplemented.

### Local PDF RAG demo

- Added `pypdf` for in-memory text PDF extraction and configured the small local
  `all-minilm:latest` Ollama embedding model. No embedding framework or vector
  database dependency was added; cosine similarity uses the existing NumPy.
- Added page-aware chunk records, local embeddings, an in-memory similarity
  index, a grounded answer prompt, and source page reporting. The configured
  local Ollama chat provider and ChatService are reused.
- Added a loopback-only Python HTTP server and responsive static frontend with
  PDF upload, indexing progress, ready state, multiple questions, source
  badges, clear/replace controls, and friendly errors.
- Upload data remains in memory; document text and questions are not logged.
  PDF content is sent only to the configured local Ollama endpoint for
  embeddings and answer generation.
- This work does not implement persistent storage, OCR, computer control,
  browser automation, memory, or autonomous actions.
