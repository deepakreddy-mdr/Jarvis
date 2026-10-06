# JARVIS

JARVIS is a Windows-first personal AI desktop agent developed in phases. The
repository currently implements **Phase 1 – JARVIS Text Assistant**. It accepts
terminal text, sends one message to a configured local LLM provider, and prints
the response. Phase 1 does not execute tools or retain conversation history.

## Requirements

- Windows 10 or later, 64-bit.
- Python 3.13.x. Phase 0 and Phase 1 use the existing Python 3.13.16 `.venv`.
- Git.
- Ollama 0.32.5 or compatible, with the approved `tinyllama:latest` model
  already available locally. Phase 1 does not download models.

## Set up

From the repository root in PowerShell:

```powershell
if (-not (Test-Path .venv\Scripts\python.exe)) { python -m venv .venv }
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

The current implementation needs no additional Python packages beyond those
listed in `requirements.txt`; HTTP and JSON use Python's standard library. The
existing `python-dotenv` dependency loads `.env`. If you need to install the
manifest into the environment:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Check that Ollama is installed and the model is already cached:

```powershell
ollama --version
ollama list
```

Confirm the list includes `tinyllama:latest`. Do not run `ollama pull`; this
project's Phase 1 setup is intended to use the existing cached model. Ollama
must be running locally before chat requests can succeed. If needed, start the
Ollama Windows application or run `ollama serve` in a separate terminal.

## Configuration

`.env.example` lists the Phase 1 variables. Copy it to `.env` if `.env` does
not exist, then review the values:

- `JARVIS_LLM_PROVIDER`: currently `ollama`.
- `JARVIS_OLLAMA_BASE_URL`: local HTTP endpoint; remote endpoints are rejected.
- `JARVIS_OLLAMA_MODEL`: model identifier available in the local Ollama cache.
- `JARVIS_LLM_TIMEOUT_SECONDS`: request timeout from 1 through 600 seconds.
- `JARVIS_SYSTEM_PROMPT`: instructions that define JARVIS's assistant behavior.
- `JARVIS_LLM_NUM_PREDICT`: maximum generated tokens; defaults to `256` and
  accepts values from 1 through 8192.
- `JARVIS_LLM_TEMPERATURE`: sampling temperature; defaults to `0.25` and
  accepts values from 0 through 2.
- `JARVIS_ENV`, `JARVIS_LOG_LEVEL`, `JARVIS_LOG_FILE`: existing Phase 0 settings.

Process environment variables take precedence over `.env`. Never put API keys,
passwords, or other credentials in source files. Phase 1's local Ollama provider
does not use an API key. The default system prompt asks JARVIS to be helpful and
professional, answer directly, keep simple replies concise, avoid invented
dialogue and human claims, state uncertainty, and never claim to execute
computer actions. The token limit bounds response length. Temperature affects
sampling but does not overcome a model's capability limits.

## Run JARVIS

```powershell
.\.venv\Scripts\python.exe -m app.main
```

Enter a message at `You>`; JARVIS prints the model response at `JARVIS>`. Enter
`/exit` or `/quit` to leave. Ctrl+C also stops the current terminal session.
If Ollama cannot be reached, JARVIS displays a safe error and continues
accepting input. It does not log the user's message or provider configuration.
Structured JSON logs continue to be written to the configured log path.

## Verify

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe -m compileall -q app tests
.\.venv\Scripts\python.exe -m pip check
```

The Phase 1 unit and workflow smoke tests use mocks/fakes and do not require a
running Ollama server. The real local endpoint can be checked separately with
`ollama list`; model inference requires the local Ollama service to be running.

## Safety and scope

The Phase 0 default-deny policy remains in `app/safety/policy.py`. Phase 1 only
performs text conversation; it does not call that policy to execute actions,
and it adds no computer-control tools. See [`docs/SAFETY.md`](docs/SAFETY.md).
Voice, RAG, persistent memory, browser automation, screen understanding, and
autonomous planning are future phases and are not included.

## Project layout

```text
app/             Configuration, logging, safety, text chat, and LLM providers
docs/            Safety documentation
tests/           Standard-library Phase 0 and Phase 1 tests
requirements.txt Python runtime dependencies
```

See [`DEVELOPMENT.md`](DEVELOPMENT.md) for the architecture and progress log.
