# JARVIS

JARVIS is a Windows-first personal AI desktop agent planned as a phased
final-year engineering project. This repository currently contains **Phase 0 –
Project Setup and Rules** only. It does not yet include an LLM, voice interface,
RAG, persistent memory, or computer-control tools.

## Requirements

- Windows 10 or later, 64-bit.
- Python 3.13.x. Phase 0 was verified with Python 3.13.13.
- Git.

## Set up the environment

From the repository root in PowerShell:

```powershell
python -m venv .venv
```

If a restricted development terminal reports access denied while pip is being
bootstrapped, direct its temporary files into the project and retry:

```powershell
New-Item -ItemType Directory .tmp -Force | Out-Null
$env:TEMP = (Resolve-Path .tmp).Path
$env:TMP = $env:TEMP
python -m venv .venv
```

If the `py` launcher does not detect your Python installation, invoke the
installed interpreter directly. Then install the pinned Phase 0 dependency:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

The `.env` file is local configuration and is ignored by Git. It contains no
credentials by default. Process environment variables take precedence over
values in `.env`.

## Run

```powershell
.\.venv\Scripts\python.exe -m app.main
```

JARVIS writes structured JSON logs to the console and to the path configured by
`JARVIS_LOG_FILE` (default: `data/logs/jarvis.log`).

## Verify Phase 0

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

The Phase 0 checks cover configuration parsing, logging redaction, safe/risky
action classification, and a basic interpreter smoke workflow.

## Configuration

See `.env.example` for the supported settings:

- `JARVIS_ENV`: `development`, `test`, or `production`.
- `JARVIS_LOG_LEVEL`: standard Python logging level.
- `JARVIS_LOG_FILE`: log output path; relative paths are rooted at this project.

## Safety

The action policy is in `app/safety/policy.py`; the rules are documented in
[`docs/SAFETY.md`](docs/SAFETY.md). The policy classifies actions only. It does
not execute them. Unknown actions are denied, and risky actions require explicit
confirmation.

## Project layout

```text
app/             Application skeleton, configuration, logging, safety policy
docs/            Safety and development documentation
tests/           Standard-library Phase 0 smoke tests
requirements.txt Pinned Phase 0 runtime dependency
```

See `DEVELOPMENT.md` for phase status and the development log.
