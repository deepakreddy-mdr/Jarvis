# JARVIS

JARVIS is a Windows-first local AI assistant. Its dashboard has separate AI
Chat, Document Q&A, and Computer Actions modes. PDF extraction, embeddings,
and vector search run locally. The dashboard reuses `ChatService`,
`RagService`, `CommandRouter`, and `ToolRegistry`; document text cannot trigger
computer actions, and computer actions are never sent to the LLM. Voice remains
CLI-only.

## Requirements

- Windows 10 or later, 64-bit; Python 3.13.x (existing `.venv` uses 3.13.16).
- Ollama running locally with cached `llama3:latest` and
  `all-minilm:latest` models.
- A text-based PDF, at most 25 MB and 500 pages. Image-only/scanned PDFs are not
  supported because OCR is outside this demo.
- Microphone/speakers and local speech assets are only needed for the separate
  Phase 2 `/voice` CLI command, not for the PDF demo.

## Setup

In PowerShell from the repository root:

```powershell
if (-not (Test-Path .venv\Scripts\python.exe)) { python -m venv .venv }
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Confirm Ollama and the cached models:

```powershell
ollama --version
ollama list
```

If `all-minilm:latest` is not in the local list, download this one small
embedding model once with `ollama pull all-minilm:latest` (about 46 MB). No
cloud service or API key is used. Keep the existing Llama3 model; do not pull a
replacement model for this demo. Start the Ollama Windows app or `ollama serve`
before JARVIS.

## Start the local dashboard

```powershell
.\.venv\Scripts\python.exe -m app.web
```

JARVIS binds only to `127.0.0.1` and opens the browser. Use the dashboard
navigation to switch between AI Chat, Document Q&A, and Computer Actions.
Document Q&A preserves PDF upload, indexing progress, document replacement,
and source-page badges. The same PDF uploaded again during a run reuses its
index. Uploaded bytes and the active vector index stay in memory and disappear
when JARVIS exits; PDF files are not copied into the project.

Mutating requests require the expected loopback `Host`, same-origin `Origin`,
the per-process `X-JARVIS-CSRF` token supplied in the dashboard page, and a
same-origin `Sec-Fetch-Site` value when that browser header is present. CORS is
not enabled. These browser protections do not authenticate malicious local
processes running as the same Windows user.

## Existing terminal interface

```powershell
.\.venv\Scripts\python.exe -m app.main
```

Type a message for Phase 1 chat. `/voice` explicitly starts one Phase 2 voice
turn. JARVIS captures one utterance through the configured microphone, sends
the transcript through the same ChatService, and plays the answer through the
configured speakers. The microphone is not always listening and audio is not
saved. Enter `/exit` or `/quit` to close the CLI. Voice remains available and
its implementation was not modified by the PDF demo work.

The voice command requires the configured local Sherpa Zipformer and Piper
assets under `data/models/`, plus a working microphone and speakers. Device,
model paths, and time limit are configurable in `.env.example`. Voice assets
are unnecessary for the browser dashboard.

## Terminal computer commands (Phase 3)

The terminal assistant supports a fixed set of single actions: report the
current local time; open Notepad, Calculator, VS Code, or Chrome; list regular
files directly inside the configured Downloads directory; and create one
folder inside the configured creation directory. Example requests include
`What time is it?`, `Open Notepad`, `List files in Downloads`, and
`Create a folder named Course Notes`.

Computer actions are routed deterministically before normal chat. They do not
go through the LLM, and the LLM cannot select or invent executable commands.
Only the fixed application mappings are launchable. VS Code and Chrome are
reported unavailable unless found at one of the supported system-wide Windows
install locations under Program Files. Per-user installs are intentionally not
discovered because their executable directories are user-writable. Every
candidate must remain inside its mapped installation root, and candidates
whose path chain contains a symbolic link, junction, or other detectable
reparse point are rejected. Launches use argument lists with `shell=False`.
The checks do not authenticate binary signatures or prevent replacement of a
binary after validation; they reduce exposure by restricting discovery to
fixed system-wide locations and do not claim to eliminate local TOCTOU attacks.

`JARVIS_DOWNLOADS_DIRECTORY` and `JARVIS_FOLDER_CREATION_DIRECTORY` in `.env`
set the approved filesystem roots. They default to the current user's
`Downloads` and `Documents` directories. JARVIS resolves and checks each root
before use, lists only direct regular files (not subdirectories or links), and
creates a single validated folder name without overwriting an existing item.
The configured roots are pinned to their canonical startup paths and checked
for reparse points on each operation. Folder creation rechecks the root before
and after `mkdir`; Windows path-based operations still have a narrow concurrent
path-replacement race because Python does not bind this operation to a verified
directory handle. No files are deleted or overwritten. The same tools are
available in the dashboard's Computer Actions mode. It accepts deterministic
supported requests only; unsupported or ambiguous requests do not execute
tools or fall through to chat.

## Configuration

`.env.example` lists the non-secret settings. Copy it to `.env`; process
environment values take precedence. Never add secrets to source files.

- `JARVIS_LLM_PROVIDER`, `JARVIS_OLLAMA_BASE_URL`, `JARVIS_OLLAMA_MODEL`,
  `JARVIS_LLM_TIMEOUT_SECONDS`: existing local chat settings. Endpoint
  validation accepts loopback HTTP only.
- `JARVIS_OLLAMA_EMBEDDING_MODEL`: Ollama embedding model used for RAG
  (default `all-minilm:latest`).
- `JARVIS_SYSTEM_PROMPT`, `JARVIS_LLM_NUM_PREDICT`,
  `JARVIS_LLM_TEMPERATURE`: existing text assistant prompt and sampling.
- `JARVIS_DOWNLOADS_DIRECTORY`, `JARVIS_FOLDER_CREATION_DIRECTORY`: approved
  Phase 3 filesystem roots used by terminal computer actions.
- Phase 0 logging and Phase 2 local speech paths/device settings remain as
  documented in `.env.example`.

## Local RAG behavior and limits

`pypdf` extracts selectable text page by page. Chunks retain the PDF's display
name, document hash, and 1-based page number. Ollama creates local embeddings;
NumPy performs normalized cosine similarity. Relevant passages are passed to
the existing local ChatService with a system instruction to answer only from
the supplied document and cite page markers. If retrieval does not meet the
minimum relevance threshold, JARVIS says that it could not find enough
information and does not ask Llama3 to answer from general knowledge.

The demo supports one active document, up to 25 MB/500 pages, with no OCR and no
persistent index. Answers from Llama3 are generated and may still be imperfect;
check the cited PDF pages during the faculty demo.

## Verification

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe -m compileall -q app tests
.\.venv\Scripts\python.exe -m pip check
```

Automated tests use fakes for LLM and embeddings, so they do not need audio
hardware or Ollama. A real RAG test requires the two cached local models, a
running Ollama service, and a text-based PDF.

See [DEVELOPMENT.md](DEVELOPMENT.md) for architecture and progress notes.
