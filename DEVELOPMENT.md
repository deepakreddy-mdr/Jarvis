# JARVIS Development Progress

## Project rules

- Complete and verify one phase before starting another.
- Preserve existing functionality and prefer local, free components.
- Do not commit secrets. Keep `.env` local; update `.env.example` with
  placeholders only.
- Unknown tool actions are denied. Risky actions require explicit confirmation.
- Do not install future-phase packages or models during Phase 0.

## Phase status

| Phase | Name | Status |
| --- | --- | --- |
| 0 | Project Setup and Rules | Complete |
| 1 | JARVIS Text Assistant | Not started |
| 2–10 | Later project phases | Not started |

## Development log

### Phase 0 – Project Setup and Rules

- Created the Windows-first Python project skeleton.
- Added environment-based configuration, JSON logging, and a default-deny
  action policy.
- Added `.env.example`, dependency manifest, safety documentation, and smoke
  tests.
- Verified setup with Python 3.13.13 in an isolated `.venv`.
- Worked around the restricted terminal's protected default temporary folder by
  setting `TEMP` and `TMP` to the ignored project `.tmp/` directory for setup.
- The base Python executable prints a path-resolution warning, but the isolated
  interpreter, pip, package import, application startup, and tests all run.
- No LLM, cloud API, RAG, memory store, voice, or computer-control features were
  added.
