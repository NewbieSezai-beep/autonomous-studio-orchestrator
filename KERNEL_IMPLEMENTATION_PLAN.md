# Protocol #8 — Kernel Implementation Plan

Kernel Implementation Plan defines how to separate the Vesper OS / Dispatcher Kernel rules in `DISPATCHER_KERNEL_PROTOCOL.md` into modules on the Python side and stand them up as an MVP.

This file is not policy, it is implementation roadmap. Kernel's constitutional rules are based on `DISPATCHER_KERNEL_PROTOCOL.md`.

Status: **v0.1 — MVP skeleton created**

## 1. Main Principle

```text
Markdown protocols define the law.
Python Kernel enforces the law.
Queue JSON files are the filesystem database.
Agents are workers, not state owners.
```

The initial goal of the Python Kernel is not full automation; to ensure secure state transition, file integrity, source awareness and audit trail.

## 2. Target File Structure

```text
instagram_studio/
  agent_loop.py
  setup.py

  dispatcher/
    __init__.py
    config.py
    kernel.py
    state_machine.py
    router.py
    resource_guard.py
    locks.py
    validators.py
    fingerprint.py
    approval.py
    logger.py
    watchdog.py

  executor/
    __init__.py
    interface.py
    instagram_private.py
    browser_fallback.py
    graph_api.py
    export_package.py

  queue/
    incoming/
    pending/
    processing/
    generated/
    safety_check/
    captioning/
    ready/
    scheduled/
    posting/
    posted/
    needs_approval/
    needs_review/
    quarantine/
    failed/
    archived/

  logs/
    audit/
    runtime/
```

## 3. Module Responsibilities

### `setup.py`

Bootstrapping script.

Duties:

- creates queue folders
- creates log folders
- verifies dispatcher package skeleton
- Smoke checks sample config/path for testing

### `agent_loop.py`

Main heartbeat loop.

Duties:

- Runs Dispatcher ticks at regular intervals
- may evolve into a watchdog-based event loop in the future
- can do filesystem polling for now

### `dispatcher/config.py`

Central path and threshold settings.

Includes:

- `BASE_DIR`
- `QUEUE_DIR`
- `LOG_DIR`
- queue state list
- Resource Guard thresholds
- watchdog timeouts

### `dispatcher/kernel.py`

Dispatcher's central decision engine.

Duties:

- selects next job
- takes lock
- validates
- fingerprint checks
- Runs Resource Guard
- implements state transition
- decides the route
- audit event writer

Kernel does not produce art, does not write captions, does not send DMs and does not make public posts.

### `dispatcher/state_machine.py`

Valid state transition rules.

Example:

```text
incoming → pending
pending → processing
processing → generated / needs_review / failed / quarantine
generated → safety_check
ready → scheduled / posting / needs_approval
```

Invalid transitions generate a quarantine or needs_review signal.

### `dispatcher/router.py`

It selects the next action according to the results of state + payload + protocol.

Example actions:

```text
run_manager_triage
run_artist_generation
run_safety_check
run_caption_agent
await_approval
run_executor_post
archive_job
```

In the MVP, actions may be placeholders; state safety is the priority.

### `dispatcher/resource_guard.py`

Hardware protector.

Duties:

- Reads VRAM usage with `nvidia-smi`
- `psutil` reads CPU/RAM load if present
- sniffs game/heavy workload processes
- Generates decision `OK`, `THROTTLED`, `BLOCKED`, `UNKNOWN`

Critical rule:

```text
If the Operator is gaming or VRAM is low, Artist generation does not start.
```

Example heavy trading signals:

```text
TheBazaar.exe
Sekiro
EldenRing
eldenring.exe
renpy
code
godot
unity
```

### `dispatcher/locks.py`

OS-level locking and atomic write/move.

Duties:

- Creates `.lock` file
- Linux gets exclusive lock with `fcntl.flock()`
- Writes to `.tmp` file
- implements atomic rename within the same filesystem
- Provides way to verify checksum for cross-filesystem move

### `dispatcher/validators.py`

Schema, security and consistency validation.

Duties:

- job checks JSON base fields
- looks for injection/security suspect pattern
- Catches approval/safety inconsistencies
- returns validation result

Stdlib validation can be used to reduce dependency in MVP. `jsonschema` or `pydantic` can be added in the future.

### `dispatcher/approval.py`

Approval signing and verification module.

Duties:

- `APPROVAL_SIGNING_SECRET` installs HMAC secret via env var or local secret file
- If there is no secret, it generates a secure local secret
- makes approval payload canonical
- Generates HMAC-SHA256 signature
- signature approval verifies
- Performs expiry, fingerprint and status checks

Secret path:

```text
~/.config/instagram-studio/secrets/instagram_studio_approval_signing_secret
```

Note:

```text
Secrets are not kept inside the project/media mount; mounts without chmod support may have weak permissions.
```

### `dispatcher/fingerprint.py`

Generates job signature.

Rule:

- Variable fields such as timestamp, job_id, attempt_count are not included in the hash
- sanitized core areas are normalized
- SHA-256 is generated

Hash input candidates:

```text
sanitized_brief
source_type
requester_id_hash
content_level
intended_action
```

### `executor/`

External action layer governed by `EXECUTOR_PROTOCOL.md`.

Duties:

- Taking DM inbox reading and DM reply flows behind the adapter
- Connecting public post/story/reel publish operations to Kernel/Approval/Posting guardrails
- running the primary autonomous Instagram adapter risk-gated
- use browser fallback only in explicit risk/failover situations
- Supporting Graph API as an optional low-risk channel
- Keeping the manual export package as safe-mode, not product path
- Fail-closed + incident escalation in challenge/warning/rate-limit situations

Critical product decision:

```text
The studio vision is autonomy. Manual export is safe-mode, not the default architecture.
```

### `dispatcher/logger.py`

Audit trail.

Debug produces an audit trail, not a log.

Event types:

```text
state_transition
agent_dispatch
resource_guard
validation
fingerprint
duplicate_detected
quarantine
retry
approval
incident
manual_override
public_action_denied
```

### `dispatcher/watchdog.py`

Detects long running/stuck jobs.

Provides timeout control in MVP; It will be expanded with real heartbeat events in the future.

## 4. MVP Boot Sequence

### Step 1 — Filesystem Database

`setup.py` runs:

```text
queue/* folders are created
logs/audit and logs/runtime are created
dispatcher package is verified
```

### Step 2 — Safe Move

Basic movement with `locks.py + state_machine.py`:

```text
incoming/job.json
→ lock acquire
→ validate
→ fingerprint
→ pending/job.json
→ audit log
```

### Step 3 — Heartbeat Loop

`agent_loop.py`:

```text
while true:
  Dispatcher.tick()
  sleep(interval)
```

### Step 4 — Resource-Aware Dispatch

Before routing artist generation:

```text
resource_guard.check()
OK → allow
THROTTLED → defer
BLOCKED → pause job
UNKNOWN → needs_review or conservative defer
```

## 5. MVP Safety Boundaries

MVP Kernel can:

- set up queue folder
- job read/write JSON
- make a state transition
- get lock
- write audit log
- checking duplicate/fingerprint
- generate/verify approval HMAC signature
- making resource guard decisions
- move to quarantine

MVP Kernel does not:

- Does not post on Instagram
- Does not send DMs
- Does not auto force start Auto1111
- Does not close Operator's games
- OpenClaw/Gateway does not restart
- Does not bypass approval

## 6. First Useful Tick

Target for first working version:

```text
valid job in incoming folder → safely moved to pending.
attack/suspicious job → moved to quarantine.
duplicate job → archived or moved to quarantine.
everything is written to the audit log.
```

When this is achieved, the Kernel's heart is considered to have started beating.

## 7. Final Rule

```text
Start small, but enforce the Kernel laws from day one.
A weak MVP is acceptable; unsafe state mutation is not.
```
