# JARVIS Safety and Permission Rules

These rules define the boundary for future tool integrations. Phase 0 stores the
policy; Phases 1–2 handle text and explicitly requested speech only. Neither
phase controls applications, files, terminals, or browsers.

## Default decision

- Known safe actions may be authorized automatically.
- Risky actions require explicit confirmation for that action and its arguments.
- Unknown actions are denied by default.
- Administrator-level actions are not supported by the Phase 0 policy.

## Safe action examples

- Open an application or folder.
- Read a normal file.
- Create a folder.

## Confirmation-required examples

- Delete or overwrite files.
- Execute an unknown script, install software, or run as administrator.
- Send email, submit a form, make a purchase, or change system settings.

## Logging and secrets

- Log action category, decision, and outcome when future tools are added.
- Do not log passwords, API keys, access tokens, or full secret-bearing
  configuration values.
- Keep `.env` local and untracked. Commit only `.env.example` with placeholders.

## Emergency stop

Any future automation loop must provide a user-visible stop/cancel path before
that loop is considered complete. Phase 0 has no automation loop to stop.

## Phase 2 voice privacy

- Microphone capture starts only after `/voice` and lasts for one utterance,
  bounded by the configured timeout.
- Captured audio and Piper output are held in memory and are not written as
  recordings or audio files.
- Logs record voice lifecycle status only. They do not contain captured audio,
  transcripts, or response text.
- Recognized speech uses the existing local Ollama provider and ChatService.
  No voice-specific tools or actions are available.
