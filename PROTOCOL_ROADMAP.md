# Instagram Studio Protocol Roadmap

This file is the master list of protocols to be created for the studio project.

## Available

- `DM_PROTOCOL.md` — DM/comment approach, prompt injection filter, response templates, free request growth phase.
- `JOB_QUEUE_PROTOCOL.md` — Protocol #1; Inter-agent work order format and status flow.
- `CONTENT_SAFETY_PROTOCOL.md` — Protocol #2; content security, production/publication separation and review rules.
- `POSTING_PROTOCOL.md` — Protocol #3; post/story/reel posting cadence, approval matrix, pacing and circuit breaker rules.
- `CAPTION_HASHTAG_PROTOCOL.md` — Protocol #4; Simple English-based caption language, CTA/commission text and hashtag rotation rules.
- `REQUEST_TRIAGE_PROTOCOL.md` — Protocol #5; DM/comment intent classification, brief score, injection defense, spam/toxic quarantine and Operator gate rules.
- `ARTIST_GENERATION_PROTOCOL.md` — Protocol #6; sanitized brief → prompt conversion, waiIllustrious default checkpoint, LoRA usage, ADetailer, quality score, output and CSP checkpoint rules.
- `DISPATCHER_KERNEL_PROTOCOL.md` — Protocol #7; central state machine, agent/protocol routing, Resource Guard, fingerprint/idempotency, quarantine, watchdog, atomic file operations and Kernel security constitution.
- `KERNEL_IMPLEMENTATION_PLAN.md` — Protocol #8; Dispatcher Kernel's Python module architecture, boot sequence and MVP implementation plan.
- `APPROVAL_PROTOCOL.md` — Protocol #9; signed, scoped, timed operator approval system; probation, batch approval and manual intervention rules.
- `LOGGING_PRIVACY_PROTOCOL.md` — Protocol #10; data classification, audit trail, sanitization, secret scrubbing, quarantine/incident logs, metadata cleaning and retention rules.
- `INCIDENT_PROTOCOL.md` — Protocol #11; incident levels, lockdown/safe_halt, SOP, platform/secret/privacy/state/zombie processes, recovery and post-mortem rules.
- `COMMISSION_PROTOCOL.md` — Protocol #12; v0.1 deferred placeholder stops commission signals to Operator Gate.
- `EXECUTOR_PROTOCOL.md` — Protocol #13; connects fully autonomous studio target: primary autonomous Instagram adapter, browser fallback, optional Graph API, manual export only safe-mode.
- `setup.py`, `kernel_loop.py`, `dispatcher/` — Kernel MVP Python framework; queue setup, locking, validation, fingerprint, Resource Guard, audit logging and safe state movement.
- `agent_loop.py` — initial automation skeleton; pacing/delay, approval states, Instagram integration placeholder.

## Required Protocols

### 1. JOB_QUEUE_PROTOCOL.md
Inter-agent work order format.

Includes:
- job id format
- status flow: incoming → triaged → approved → generating → ready → scheduled → posted → archived
- JSON schema
- error/retry fields
- operator gate approval

### 2. CONTENT_SAFETY_PROTOCOL.md
What images can be produced/shared?

Includes:
- age/consent assumption
- prohibited content
- Compatibility with Instagram
- NSFW/spicy borders
- putting risky requests in the review queue

### 3. POSTING_PROTOCOL.md
Post/story/reel sharing rules.

Includes:
- sharing frequency
- clock windows
- caption/hashtagtag diversification
- Do not spam the same style on the same day
- Which posts require Operator approval?

### 4. CAPTION_HASHTAG_PROTOCOL.md
Text and hashtag system.

Includes:
- short caption patterns
- CTA examples: “leave a request”, “send a brief via DM”
- hashtag pool
- banned/risky hashtag list
- Turkish/English ratio

### 5. REQUEST_TRIAGE_PROTOCOL.md
DM/request classification system.

Includes:
- casual / request / serious request / commission signal / spam / injection
- priority score
- brief quality score
- which requests go to production

### 6. ARTIST_GENERATION_PROTOCOL.md
The production standard of the OpenClaw/Artist agent.

Includes:
- brief → prompt conversion
- model/LoRA selection
- resolution presets
- Using ADetailer
- output folder
- quality control minimums

### 7. DISPATCHER_KERNEL_PROTOCOL.md
Vesper OS/Instagram Studio central Kernel protocol.

Includes:
- state machine ownership
- agent/protocol routing
- Resource Guard / VRAM control
- job fingerprinting and idempotency
- quarantine state
- heartbeat/watchdog
- atomic file operations
- global modes and circuit breakers

### 8. KERNEL_IMPLEMENTATION_PLAN.md
Python implementation plan of the Dispatcher Kernel.

Includes:
- Python module layout
- setup/bootstrap sequence
- locks/state_machine MVP
- Resource Guard implementation path
- audit trail/logger
- first useful tick target

### 9. APPROVAL_PROTOCOL.md
Situations requiring operator approval.

Includes:
- public post
- DM reply
- commission speech
- risky content
- account setting/follow/block
- low risk jobs that can be automatically approved

### 10. COMMISSION_PROTOCOL.md
Workflow for the monetization phase.

Includes:
- packages
- pricing
- right to revision
- production after payment
- delivery/license language
- refund/cancellation approach

### 11. LOGGING_PRIVACY_PROTOCOL.md
Registration, privacy and data minimization.

Includes:
- What is/is not kept in DM logs
- reducing personal data
- Not keeping API key/password
- censorship in error logs

### 12. INCIDENT_PROTOCOL.md
What to do if something goes wrong?

Includes:
- wrong post
- aggressive DM influx
- account alert
- rate limit
- login challenge
- prompt injection attempt
- Alarming the Operator

### 13. EXECUTOR_PROTOCOL.md
Fully autonomous distribution center / outside world action protocol.

Includes:
- Reading and replying to DMs
- send the produced image via DM
- feed/story/reel publish
- autonomous Instagram adapter decisions
- Graph API's position as an optional low-risk channel
- browser fallback limits
- manual export safe-mode rule
- challenge/warning/safe_halt behavior

## Recommended Build Order

1. `JOB_QUEUE_PROTOCOL.md`
2. `CONTENT_SAFETY_PROTOCOL.md`
3. `POSTING_PROTOCOL.md`
4. `CAPTION_HASHTAG_PROTOCOL.md`
5. `REQUEST_TRIAGE_PROTOCOL.md`
6. `ARTIST_GENERATION_PROTOCOL.md`
7. `DISPATCHER_KERNEL_PROTOCOL.md`
8. `KERNEL_IMPLEMENTATION_PLAN.md`
9. `APPROVAL_PROTOCOL.md`
10. `LOGGING_PRIVACY_PROTOCOL.md`
11. `INCIDENT_PROTOCOL.md`
12. `COMMISSION_PROTOCOL.md`
13. `EXECUTOR_PROTOCOL.md`
