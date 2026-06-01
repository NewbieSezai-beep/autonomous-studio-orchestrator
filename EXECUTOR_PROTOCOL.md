# Protocol #13 — Executor Protocol

Executor Protocol defines how Vesper OS / Instagram Studio will take action to the outside world: DM reading, DM reply, sending the generated image to the user, post/story/reel publishing, comment/interaction actions and safe-halt behavior.

Status: **v1.0 — fully autonomous studio target active**

## 1. Main Principle

```text
Vesper OS is a fully autonomous studio and distribution center.
Manual export is not the product; it is only a fallback/safe-mode.
```

Executor's job is not just to deliver the ready package. The Executor must be able to take real action on the platform when protocols allow.

Full target stream:

```text
Instagram DM/comment/request
  → Manager triage
  → sanitized job
  → Artist generation
  → Safety + Caption
  → Approval / policy gate
  → DM reply with asset when appropriate
  → optional public post/story/reel
  → archive + audit
```

## 2. Adapter Strategy

### 2.1 Primary — Autonomous Instagram Adapter

The main product path is the fully autonomous Instagram adapter.

Candidate implementation:

```text
executor/instagram_private.py
```

Expected abilities:

- Reading DM inbox
- DM thread/message metadata retrieval
- Send DM reply
- Send the image via DM
- Media upload
- Feed/story/reel/carousel publish
- Comment/reply actions
- Reading basic account/checkpoint/challenge state

This adapter is designed as the primary autonomy layer due to the limitations of the official API. Ban/challenge risk is not hidden; risk is accepted at the protocol level and connected to guardrails.

### 2.2 Secondary — Browser Automation Adapter

Browser automation is not the primary way. There may be a risk-gated fallback only for certain UI flows that the private adapter cannot do or breaks.

```text
executor/browser_fallback.py
```

Rules:

- Stealth or ban-bypass engineering is not performed.
- If the login challenge, warning or suspicious activity screen is seen, the automatic action stops.
- Acts fail-closed if UI changes.
- Signed approval is required before high-risk public action.

### 2.3 Optional — Official Graph API Adapter

Official Graph API can be supported as a low-risk channel, but it is not the main backbone because it does not meet the core autonomy expectation on its own.

```text
executor/graph_api.py
```

Areas of use:

- Low-risk publish if possible
- Analytics/insights
- Compliance-friendly operations
- Future migration path

Limitation:

```text
If official API cannot support DM-driven autonomous studio flow, it cannot define the product boundary.
```

### 2.4 Safe Mode — Manual Export Package

Manual/semi-auto export is just safe-mode or emergency fallback.

```text
executor/export_package.py
```

Areas of use:

- Login challenge
- Platform warning
- Adapter breakage
- Incident mode
- Jobs where the operator especially requires manual control

## 3. Risk Acceptance and Limits

This project does not ignore risks; clearly names the risks.

```text
Operator accepts that a fully autonomous Instagram adapter can increase checkpoint, challenge, restriction, or ban risk.
The system must not hide this risk or pretend it is equivalent to official API usage.
```

But risk acceptance is not unlimited.

Prohibitions:

- Stealth/fingerprint-bypass engineering to bypass platform security mechanisms
- Spam, mass-follow, mass-like, engagement farming
- Rate-limit enforcement
- Trying to bypass CAPTCHA/challenge
- Automatic continuation after ban warning
- Keeping account passwords/session secrets in the repo
- Taking public action by bypassing the Approval/policy gate

## 4. Executor Guardrails

Executor passes every action through these gates:

1. **Kernel state ownership** — Executor does not own state; it only works on allowed jobs/states.
2. **Content Safety** — if `can_publish` is false, there is no public action.
3. **Approval Gate** — public post/story/reel, DM reply, or risky action may require signed approval.
4. **Posting Protocol** — pacing, warm-up, time windows, diversity, and circuit breakers are enforced.
5. **Incident Protocol** — if a warning/challenge/restriction is detected, enter `safe_halt`.
6. **Audit Logger** — every external action writes a scrubbed audit event.

## 5. Public Action Matrix

| Action | Default Mode | Approval |
| --- | --- | --- |
| Read DM inbox | autonomous | no, but privacy scrub required |
| Classify request | autonomous | no |
| Generate image | autonomous if Resource Guard OK | maybe, content dependent |
| Send generated image by DM | autonomous-risk-gated | yes during probation |
| Feed post | autonomous-risk-gated | yes during warm-up/probation |
| Story | autonomous-risk-gated | depends on content level |
| Reel | autonomous-risk-gated | yes during warm-up/probation |
| Reply to comment | autonomous-risk-gated | yes if boundary/commission/risk |
| Commission/price/payment reply | blocked to Operator Gate | always Operator |
| Account settings/follow/block/login | manual only unless explicitly scoped | always Operator |

## 6. Challenge / Warning Behavior

Executor must fail closed.

Triggers:

- login challenge
- checkpoint required
- suspicious activity warning
- temporary action block
- rate-limit warning
- platform policy warning
- repeated failed uploads/posts
- unexpected auth/session change

Required response:

```text
1. Stop external actions.
2. Move affected jobs to needs_review or failed as appropriate.
3. Set global mode safe_halt / review if available.
4. Notify Operator via Vesper Inbox.
5. Do not retry until Operator clears the incident.
```

## 7. Session and Secret Handling

- Credentials and session files stay outside repo.
- `.gitignore` must exclude `.env*`, `secrets/`, token/key/session-like files.
- Adapter modules must never print secrets.
- Audit logs must use `scrub_for_log`.
- Session refresh must be explicit and auditable.

## 8. Implementation Order

1. Define `executor/` package and adapter interface.
2. Implement `export_package.py` only as emergency baseline, not product endpoint.
3. Implement `instagram_private.py` with dry-run mode first.
4. Add Inbox notification for approvals/incidents.
5. Add public action tests with fake adapter.
6. Wire Kernel `ready → posting/posted` through Executor.
7. Add real private adapter credentials only after dry-run tests pass.
8. Keep `graph_api.py` optional for future low-risk channels.

## 9. Non-Negotiable Product Decision

```text
The studio vision is autonomy.
If an integration path cannot support DM-driven generation, DM delivery, and autonomous publish decisions, it is not the primary executor path.
```

Manual export remains useful, but it must never silently become the product's default architecture.

## 10. Account Binding Readiness

Instagram account binding must start read-only. No public action is allowed in the first binding step.

Read-only binding sequence:

```text
1. Install/verify optional private adapter dependency.
2. Store credentials/session outside repo under `~/.config/instagram-studio/secrets/` or `INSTAGRAM_STUDIO_SECRET_DIR`.
3. Run dependency/config check.
4. Bind session and read own profile.
5. Read a small DM thread sample.
6. Convert read-only DM sample to dry-run jobs.
7. Only after operator approval, enable one controlled write action.
```

Credential/session paths:

```text
~/.config/instagram-studio/secrets/instagram_studio_private_adapter.env
~/.config/instagram-studio/secrets/instagram_studio_private_adapter_session.json
```

Adapter utility commands:

```bash
python3 -m executor.instagram_private --check-dependency
python3 -m executor.instagram_private --check-config
python3 -m executor.instagram_private --profile
python3 -m executor.instagram_private --inbox --limit 5
```

Write actions remain disabled in `instagram_private.py` until the read-only binding phase succeeds and Operator explicitly approves the first controlled live action.

## 11. First Live Automation Readiness

Initial live automation is split into three explicit gates:

```text
1. Controlled ingest:
   python3 -m manager.dm_ingest_loop --once

2. Pipeline pass, dry-run executor by default:
   python3 -m automation.pipeline --once

3. Browser DM image send, explicit live gate only:
   python3 -m executor.worker --once --browser-dm --live
```

Rules:

- Ingest only writes `queue/incoming`; it never generates or sends.
- Pipeline defaults to fake/dry-run executor unless explicitly given browser adapter + live flag.
- Browser DM send verifies a target thread label and image file before upload.
- Real DM image send remains a deliberate public action gate; do not run `--live` accidentally.

## 12. DM Auto-delivery Contract

For accepted Instagram DM image requests, the Executor is the delivery endpoint, not a manual holding area. If a job reaches `ready` with:

```json
{
  "delivery": {
    "kind": "dm_image_reply",
    "auto_send": true,
    "target_label": "...",
    "earliest_send_at": "..."
  }
}
```

then the worker must send the generated image back to the target DM thread after `earliest_send_at` has passed. Before that time it defers and leaves the job in `ready`. It must not require the requester to send another DM to trigger delivery.

Failure modes are fail-closed: missing asset/caption, target mismatch, login/challenge, approval/safety failure, or bad delivery timestamp moves to review/failure instead of guessing.

## 13. DM Text Reply Execution

Safe non-image replies are first-class Executor actions. A job with `intended_action: dm_reply` or `delivery.kind: dm_text_reply` maps to:

```json
{ "action_type": "send_dm_text" }
```

The worker prepares pending reply jobs directly to `ready`, then applies the same due-time gate used by image replies. It sends `reply.reply_text` to `delivery.target_label` / browser thread label. Real sending still requires the browser adapter and explicit live gate; dry-run remains default.
