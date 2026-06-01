# Instagram Studio

Instagram Studio is a local-first automation pipeline for turning Instagram DM requests into generated image jobs, captions, approval decisions, and controlled delivery actions.

The project is built around a filesystem job queue and small workers rather than a monolithic service. Incoming DM text is treated as untrusted input, normalized into a job, routed through safety and approval gates, then handed to generation, captioning, and executor adapters.

## Why This Exists

Most social automation demos skip the hard parts: prompt injection, account safety, human approval, retryable state, private credentials, and auditability. Instagram Studio focuses on those production edges.

The default posture is conservative:

- Credentials and browser sessions live outside the repository.
- Live external actions require explicit flags and approval state.
- Browser automation is isolated behind an adapter.
- Raw user messages are minimized or scrubbed before logs and review views.
- Jobs move through explicit queue states on disk, making recovery and inspection simple.

## Architecture

```text
Instagram DM
  -> manager DM ingest
  -> dispatcher kernel
  -> approval / safety / resource gates
  -> artist worker
  -> caption agent
  -> executor worker
  -> dry-run, DM reply, export package, or live adapter
```

Core modules:

- `manager/` ingests and buffers DM-like inputs.
- `dispatcher/` owns queue state, routing, approval checks, locks, logging, and resource guards.
- `artist/` builds and submits image-generation requests to a local Stable Diffusion WebUI API.
- `caption/` generates caption and hashtag metadata.
- `executor/` contains dry-run, browser fallback, package export, and private adapter shells.
- `style_selection/` provides a one-time local web flow for style choice.
- `tests/` covers the pipeline, adapters, safety checks, approval gates, and browser parsing.

## Current Status

This is an experimental research/maintenance project, not a turnkey Instagram bot.

Safe to run locally:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python setup.py
python -m unittest discover -s tests
```

Useful dry-run commands:

```bash
python kernel_loop.py --once
python -m manager.dm_ingest_loop --once --dry-run
python -m artist.worker --once --limit 1
python -m caption.agent --once --limit 3
python -m executor.worker --once --limit 3
```

## Configuration

Copy the example env file and adjust local paths:

```bash
mkdir -p ~/.config/instagram-studio/secrets
cp .env.example ~/.config/instagram-studio/secrets/instagram_studio.env
chmod 600 ~/.config/instagram-studio/secrets/instagram_studio.env
```

Important environment variables:

- `INSTAGRAM_STUDIO_SECRET_DIR`: directory for credentials, signing keys, and browser profiles.
- `AUTO1111_API_BASE`: Stable Diffusion WebUI API base URL.
- `AUTO1111_START_COMMAND`: optional command used to start the local WebUI API.
- `AUTO1111_STYLE_LORA_DIR`: optional directory for local style LoRAs.
- `VESPER_INSTAGRAM_BROWSER_PROFILE_DIR`: optional persistent Playwright browser profile.
- `VESPER_INSTAGRAM_USERNAME`, `VESPER_INSTAGRAM_PASSWORD`, `VESPER_INSTAGRAM_SESSION_FILE`: optional private adapter settings.

## Safety Notes

Do not commit real `.env` files, browser profiles, SQLite runtime databases, generated media, logs, or queue data. The included `.gitignore` excludes those by default.

The Instagram-facing adapters are intentionally guarded. Before using any live path, read `EXECUTOR_PROTOCOL.md`, `APPROVAL_PROTOCOL.md`, `LOGGING_PRIVACY_PROTOCOL.md`, and `INCIDENT_PROTOCOL.md`.

## License

MIT. See `LICENSE`.
