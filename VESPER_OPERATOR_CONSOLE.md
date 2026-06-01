# Vesper OS Operator Console

This file defines where the Operator will talk to Vesper OS and see the jobs that fall through the approval gate.

Status: **v0.3 — local CLI cockpit + Telegram Vesper Inbox bot active; There is read-only natural language support**

## Main Principle

```text
Vesper Inbox is an operator terminal, not an autonomous agent.
```

Telegram bot is an out-of-band management channel. Even if Instagram DM/comment traffic is under spam, prompt injection or rate-limit pressure, the operator channel remains separate.

## Main Cockpit

The basic operator cockpit is still the CLI in the project root:

```bash
cd /path/to/instagram_studio
python3 vesperctl.py approvals
```

This command lists jobs under `queue/needs_approval/` as Operator inbox.

## Approval Inbox

Jobs pending approval stop here:

```text
queue/needs_approval/
```

If the kernel sees that a job will move to public action, posting, scheduling, DM/comment reply, or another stage that requires human approval, it moves the job there if there is no valid signed approval.

## CLI Commands

### List pending approvals

```bash
python3 vesperctl.py approvals
```

Alias:

```bash
python3 vesperctl.py inbox
```

### Review a job

```bash
python3 vesperctl.py show JOB_ID
```

This output shows:

- job state/path
- risk/next action
- fingerprint
- sanitized brief
- If there are caption/posting fields, they are
- current approval status and signature check result

### Confirm

```bash
python3 vesperctl.py approve JOB_ID
```

The default scope is `one_job`. Scope/reason/expiry can be given if desired:

```bash
python3 vesperctl.py approve JOB_ID --scope one_post --reason "looks good" --expires-at "2026-05-10T23:59:00+03:00"
```

Approval flow:

1. Approval payload is signed with HMAC-SHA256.
2. The job returns to `queue/pending/`.
3. Dispatcher performs signature verification on the next tick.

### Reject

```bash
python3 vesperctl.py reject JOB_ID --reason "revise caption"
```

The rejected job is moved to `queue/needs_review/` and does not proceed to public action.

## Telegram Vesper Inbox Bot

Bot file:

```text
vesper_inbox_bot.py
```

Initialization:

```bash
cd /path/to/instagram_studio
export VESPER_INBOX_BOT_TOKEN="<BotFather token>"
export VESPER_INBOX_TELEGRAM_ALLOWLIST="1266873025"
python3 vesper_inbox_bot.py
```

To test the configuration:

```bash
python3 vesper_inbox_bot.py --once
```

Telegram commands:

```text
/inbox
/approvals
/show JOB_ID
/approve JOB_ID
/reject JOB_ID reason
/status
/help
```

Natural language support is only for read-only operations:

```text
show inbox
pending approvals
status
help
show JOB_ID
show JOB_ID
```

Security rule: State-changing operations such as approval/rejection are not received in natural language. These require an explicit `/approve JOB_ID` or `/reject JOB_ID reason` command.

## Security Limits

- Plain fields such as `approved: true` are not trusted.
- A valid HMAC signature is required for public action.
- The secret is kept in the workspace secret file, not in the project/mount:

```text
~/.config/instagram-studio/secrets/instagram_studio_approval_signing_secret
```

- Approval is linked to job fingerprint.
- If the job content changes, the old approval becomes invalid.
- Telegram bot does not write `queue/` files directly.
- Telegram bot does not directly import `dispatcher.approval_gate` and use authority.
- Telegram bot only calls `vesperctl.py`.
- Natural language parser only connects to read-only `approvals`, `show`, `status`, `help` paths.
- Natural language for approval/rejection is rejected; An explicit `/approve` or `/reject` command is required.
- `vesperctl.py` is called with the argument list, not with the shell; The command injection surface is reduced.
- JOB_ID is delimited by regex; path traversal is rejected.
- Senders outside the Telegram allowlist will not be responded to. The existence of the bot is not disclosed.

## Architecture

```text
Telegram Bot
   ↓ allowlist + command parser
Vesper Inbox Bridge
   ↓ subprocess arg list, no shell
vesperctl.py
   ↓ approval_gate.py
queue/needs_approval → queue/pending / queue/needs_review
   ↓
Dispatcher Kernel
```

## Next Interfaces

1. **Systemd user service:** automatic starting and logging of the bot.
2. **Notification mode:** Passive notification to Telegram for new approval.
3. **TUI:** more visual approval panel in the terminal.
4. **Web dashboard:** local-only small panel.

Recommended sequence: systemd user service + notification mode after bot token is received.
