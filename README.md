# JARVIS — Local AI Desktop Assistant

JARVIS is a Windows-first, local AI desktop assistant built as a final-year engineering project. It combines local Ollama chat, an optional CLI voice interface, tightly scoped computer actions, local PDF retrieval-augmented generation (RAG), and a localhost web dashboard.

The dashboard has three independent modes: **AI Chat**, **Document Q&A**, and **Computer Actions**. Computer actions use a fixed deterministic router and tool registry; the LLM cannot invent or execute commands. Document questions use a separate RAG path and cite source pages.

## Project overview

JARVIS is designed to demonstrate how local language models can be combined with retrieval, speech, and controlled desktop tools while retaining explicit boundaries around computer actions. Chat and document processing use a local Ollama service. PDF files and the active vector index are held in memory for the running process and are not saved into the repository.

## Features

- Local text chat through Ollama and the configured `llama3:latest` model.
- Browser dashboard served only from `127.0.0.1`.
- Document Q&A for selectable-text PDFs, including page-aware retrieval and source-page badges.
- Computer Actions mode for a small fixed set of supported, validated operations.
- CLI-only, explicit one-turn voice mode using Sherpa-ONNX and Piper; no always-listening behavior.
- Configurable settings in `.env`, with `.env.example` containing examples only.
- Privacy-conscious logs that omit prompts, document text, transcripts, and sensitive filenames.

## Architecture

```text
Terminal text ──┐
                ├── ChatService ── ChatProvider ── local Ollama
Dashboard chat ─┘

Dashboard PDF ── RAG service ── pypdf extraction ── page-aware chunks
                                  └── Ollama embeddings ── NumPy similarity index
                                                          └── ChatService ── answer + pages

Dashboard action / terminal command ── CommandRouter ── ToolRegistry
                                                        └── safety policy + fixed handlers

CLI /voice ── Sherpa-ONNX STT ── ChatService ── Piper TTS
```

The web server reuses the existing chat, RAG, router, registry, and safety components. It does not expose shell execution or arbitrary executable paths. Mutating web requests require loopback Host/origin checks and a per-process CSRF token. These browser protections do not authenticate malicious local processes running as the same Windows user.

## Technologies

- Python 3.13.x
- Ollama with `llama3:latest` and `all-minilm:latest`
- NumPy and pypdf
- Sherpa-ONNX, sounddevice, and Piper TTS for the optional CLI voice interface
- Python standard-library `urllib`, `http.server`, and JSON support
- HTML, CSS, and JavaScript frontend

## Installation

### Prerequisites

- Windows 10 or later, 64-bit.
- Python 3.13.x.
- Ollama installed and running locally for chat and RAG.
- Enough disk space and memory for the Ollama models you choose to run. Model resources depend on the selected Ollama model and quantization.

### Create the environment

From the project directory in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

If `.env` already exists, keep it; do not overwrite local configuration. The `.env` file is ignored by Git. Edit it locally only, and never place credentials in tracked source files.

Install or start Ollama separately, then obtain the configured models if they are not already present:

```powershell
ollama pull llama3:latest
ollama pull all-minilm:latest
ollama list
```

The embedding model is used for local PDF retrieval. No cloud API key is required by the current configuration. Ollama model downloads can be large; check the model requirements before downloading.

### Optional voice assets

Voice is not used by the web dashboard. The CLI `/voice` command also requires the configured Sherpa-ONNX English model files and Piper `en_US-lessac-medium` voice files under the ignored `data/models/` directory. These model assets are intentionally not included in Git. See the paths in `.env.example` and use the respective upstream project/model distribution instructions.

## Setup and configuration

`.env.example` contains non-secret defaults for the local Ollama endpoint and model names, generation settings, speech asset paths, and the approved Downloads and folder-creation roots. Copy it to `.env` and adjust only the values you need. Environment variables take precedence over `.env` values.

The Ollama endpoint is restricted to loopback HTTP. The computer-action filesystem roots default to the current user's Downloads and Documents folders and are validated when used. Read [docs/SAFETY.md](docs/SAFETY.md) before using computer actions.

## Run JARVIS

Start the Ollama desktop app or service first. Then start the dashboard:

```powershell
.\.venv\Scripts\python.exe -m app.web
```

JARVIS prints its local URL and opens the browser. The server binds only to `127.0.0.1`. Keep the terminal open while using the dashboard; press `Ctrl+C` there to stop it.

The terminal assistant is available separately:

```powershell
.\.venv\Scripts\python.exe -m app.main
```

Type a chat message or enter `/voice` for one explicit voice turn. Enter `/exit` or `/quit` to leave.

## Dashboard modes

### AI Chat

Select **AI Chat**, enter a question, and send it to the configured local Ollama model. Recent turns are kept temporarily in browser memory for conversation context; they are not persistent memory.

### Document Q&A

Select **Document Q&A**, upload a selectable-text PDF, and wait until the document is ready. Ask one or more questions without re-uploading. Relevant answers show source-page badges. Uploading another PDF replaces the active document; **Clear current document** clears it. PDFs and the vector index are held in memory until JARVIS exits.

### Computer Actions

Select **Computer Actions** and request one supported operation at a time. Supported operations are:

- Report local time.
- Open Notepad or Calculator, or open VS Code/Chrome when found in approved system-wide installation locations.
- List regular files directly inside the configured Downloads directory.
- Create one folder, by name only, inside the configured folder-creation directory.

Unsupported or ambiguous requests ask for clarification or are denied. This mode does not use the LLM to choose an action. It cannot run arbitrary commands, delete files, or accept executable paths from the user.

## Project structure

```text
app/
  providers/   Chat provider interface and Ollama client
  rag/         PDF extraction, chunking, embeddings, index, and service
  safety/      Default-deny action policy
  tools/       Fixed computer-tool registry and deterministic router
  voice/       Sherpa-ONNX STT, Piper TTS, and voice coordinator
  web/         Local HTTP server and static dashboard
  chat.py      Shared ChatService
  cli.py       Terminal workflow
  config.py    Environment-based configuration
  main.py      CLI entry point
docs/          Safety and development documentation
tests/         Phase 0–5 unit and API tests
```

Local-only `.env`, virtual environment, logs, temporary data, and model files are excluded by `.gitignore`.

## Completed phases

| Phase | Scope | Status |
| --- | --- | --- |
| 0 | Project foundation, configuration, logging, and safety rules | Complete |
| 1 | Local Ollama text chat | Complete |
| 2 | CLI voice interface with Sherpa-ONNX and Piper | Implemented; recognition accuracy/live validation remains limited |
| 3 | Fixed, safety-checked basic computer control | Complete |
| 4 | Local PDF RAG with page citations | Complete |
| 5 | Unified localhost dashboard | Complete; committed as `201de32` |

## Verification status

The latest recorded full test run executed 95 tests: **93 passed and 2 failed**. The failures were `test_loads_dotenv_and_resolves_relative_log_path` and `test_all_recognized_computer_commands_bypass_the_llm`, both associated with Windows temporary-path canonicalization in test expectations/fixtures. They have not been hidden or disabled. Re-run the suite in your environment before relying on those behaviors:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe -m compileall app tests
.\.venv\Scripts\python.exe -m pip check
```

Automated model tests use fakes; a working dashboard chat/RAG session also needs the Ollama service and configured models available locally.

## Current limitations

- Scanned/image-only PDFs are unsupported; there is no OCR.
- One active PDF is supported. Uploads and vectors are not persisted between runs.
- PDF upload is limited to 25 MB, 500 pages, and 3,000 chunks.
- Local model response time and quality depend on the host hardware and selected models. RAG answers can still be imperfect; review the cited pages.
- Voice remains CLI-only, and the current Sherpa transcription quality is not reliable enough for command-critical use.
- Computer control is limited to the fixed allowlist. Windows path checks reduce risk but cannot eliminate local filesystem race conditions; browser controls do not stop hostile local processes running as the same user.
- Phases 6–10 are not implemented.

## Roadmap

- Phase 6: Agent planning and multi-step tasks.
- Phase 7: Browser and web automation.
- Phase 8: Screen understanding.
- Phase 9: Advanced memory and personalization.
- Phase 10: Final testing, security review, documentation, and demo hardening.

## Author and contributors

- **Author:** [Deepak Reddy](https://github.com/deepakreddy-mdr)
- Contributions and future-phase work are welcome through GitHub issues and pull requests.

## GitHub topics

Suggested repository topics: `artificial-intelligence`, `python`, `ollama`, `rag`, `llm`, `voice-assistant`, `desktop-assistant`, `sherpa-onnx`.

## License

No license file is currently included. Public visibility allows people to view the project, but reuse and redistribution are not granted until a license is chosen.
