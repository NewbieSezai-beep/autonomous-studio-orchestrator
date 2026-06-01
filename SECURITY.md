# Security Policy

Instagram Studio handles untrusted social messages, local browser sessions, and optional API credentials. Treat every incoming DM, comment, prompt, and style-selection request as attacker-controlled input.

## Reporting

Please open a private security advisory or contact the maintainer privately for vulnerabilities that could expose credentials, browser sessions, private messages, generated media, or live social accounts.

## Local Secrets

Secrets must stay outside the repository. Use `INSTAGRAM_STUDIO_SECRET_DIR` or `~/.config/instagram-studio/secrets`.

Never commit:

- `.env` files
- browser profiles or cookies
- Instagram sessions
- approval signing secrets
- Telegram bot tokens
- generated queue data
- audit/runtime logs
- local SQLite databases

## Live Automation

Live Instagram actions are risky and platform-sensitive. Use dry-run paths first, keep approval gates enabled, and review executor protocol docs before enabling live delivery flags.
