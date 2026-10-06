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
| 2–10 | Later project phases | Not started |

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
- Phase 2 and all later features remain unimplemented.
