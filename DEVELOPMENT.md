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
| 3 | Basic Computer Control | Implemented; 86 automated tests pass |
| 4 | RAG Knowledge System (local PDF demo) | Implemented; local end-to-end validated |
| 5 | Unified AI Assistant Dashboard | Complete; committed as `201de32` |
| 6–10 | Later project phases | Not started |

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

Phase 3 adds a reusable fixed `ToolRegistry` in `app.tools.registry` and a
deterministic `CommandRouter` in `app.tools.router`. The registry owns tool
schemas, argument validation, safety-policy checks, handlers, structured
results, and privacy-conscious lifecycle logs. Handlers are independent of the
CLI so a separately approved interface can reuse them later. The CLI routes
only recognized single actions to the registry; ordinary text continues
through the existing `ChatService`, and `/voice` retains its existing session
path. The RAG web routes do not invoke computer tools.

The initial tools report local time, open four allowlisted applications, list
direct regular files from the configured Downloads root, and create one folder
under the configured creation root. Application paths come only from fixed
Windows locations. VS Code and Chrome discovery checks each candidate under
Program Files and Program Files (x86); per-user installs are excluded because
their executable directories are user-writable. Resolved executable paths must
remain under their fixed installation root, and detectable reparse points in
the path chain are rejected. Launch uses `subprocess.Popen` with an argument
list and `shell=False`.

These checks do not authenticate executable signatures or prevent replacement
after validation. Fixed system-wide roots reduce exposure to standard-user
writable locations; local filesystem TOCTOU attacks are not claimed to be
eliminated.

Filesystem roots are pinned to their canonical paths when the registry is
built, then rechecked for directory identity and detectable reparse points on
each operation. Directory listing is non-recursive and skips links; folder
names must be one safe path component, and existing entries are never
overwritten. Folder creation rechecks the configured root immediately before
and after `mkdir`. This is defense-in-depth, not a complete defense against a
concurrent Windows junction/symlink replacement: `Path.resolve()` followed by
path-based `mkdir()` cannot atomically bind the mutation to the directory that
was verified. No claim is made that this closes TOCTOU or local filesystem
attacks.

Phase 5 extends that web server with separate `/api/chat` and `/api/action`
routes. The chat endpoint uses the same configured `ChatService` as RAG; recent
chat turns are held in browser memory and sent as validated user/assistant
context, not persisted. The action endpoint accepts command text only, routes
through the existing deterministic `CommandRouter`, and executes only through
the existing `ToolRegistry` and default-deny safety policy. General chat,
Document Q&A, and Computer Actions remain separate modes; no action request is
sent to the LLM. The CLI `/voice` path and Phase 2 speech modules are unchanged.

The server binds only to `127.0.0.1`. Every GET validates the expected Host;
every POST also validates same-origin Origin, the per-process CSRF token, and
rejects non-same-origin `Sec-Fetch-Site` values when provided. CORS is not
enabled. The token is embedded into the no-store dashboard response, and all
mutating routes require it, including upload, ask, action, and clear. These
browser controls do not authenticate malicious local processes running as the
same Windows user. Existing PDF byte/page/chunk limits and source-page results
are unchanged.

Phase 3 configuration uses `JARVIS_DOWNLOADS_DIRECTORY` and
`JARVIS_FOLDER_CREATION_DIRECTORY`. No new Python package is required.

Phase 5 adds no package dependencies. The dashboard remains plain HTML, CSS,
and JavaScript served by the Python standard-library server.

The most recent full test run reported 95 tests: 93 passed and 2 failed. The
failures are `test_loads_dotenv_and_resolves_relative_log_path` and
`test_all_recognized_computer_commands_bypass_the_llm`; both appear tied to
Windows temporary-path canonicalization in test expectations/fixtures. They
remain enabled and must be resolved before claiming a fully passing suite.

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

### Phase 3 – Basic Computer Control

- Added a fixed tool registry and deterministic terminal command router; no
  computer action is selected by the LLM.
- Reused the existing default-deny safety policy and added only the safe action
  classifications required for local time and directory listing.
- Added allowlisted application launching, direct Downloads listing, and
  single-folder creation under separately configured roots.
- The tool handlers remain independent from CLI routing for later interface
  reuse. The web/RAG endpoints remain document-only, and Phase 2 voice routing
  remains unchanged.
- All 86 automated tests pass, including existing Phase 0–2 and Phase 4 tests.
  Compile checks, `pip check`, and `git diff --check` pass. Controlled Notepad
  and Calculator launch requests returned successfully through the fixed
  registry; visible window interaction was not independently verified.

### Phase 5 – Unified AI Assistant Dashboard

- Added separate AI Chat and Computer Actions API routes while retaining the
  PDF status, upload, question, and clear endpoints. The dashboard has three
  distinct modes and reuses the existing `ChatService`, `RagService`,
  `CommandRouter`, `ToolRegistry`, and safety policy.
- Kept the server bound to `127.0.0.1`; added expected Host, same-origin
  Origin, per-process CSRF, and `Sec-Fetch-Site` validation for mutations,
  including document clearing. CORS is not enabled. These protections do not
  authenticate hostile local processes running as the same Windows user.
- Added dashboard API/security regression tests and updated the existing RAG
  HTTP test client to use the CSRF protection. No package dependencies or
  Phase 2 voice files were changed.
- The latest recorded full suite ran 95 tests: 93 passed and 2 failed in
  Windows temporary-path assertions/fixtures. See the test-status note above;
  the failures remain enabled.
- Committed as `201de32` (`feat: integrate JARVIS unified assistant dashboard`).
