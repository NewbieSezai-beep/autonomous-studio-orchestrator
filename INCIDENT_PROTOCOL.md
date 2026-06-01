# Protocol #11 — Incident Protocol

Incident Protocol defines how the system will stop, protect the evidence, notify the Operator and recover safely when an error, attack, platform warning, privacy leak, secret leak, state corruption or public action risk occurs within Instagram Studio.

This protocol is binding for Dispatcher Kernel, Executor, Manager, Artist, Approval, Logging/Privacy and Posting flows.

Status: **v1.0 — closed active protocol**

## 1. Main Principle

```text
Stop first. Preserve evidence. Notify Operator. Recover safely.
```

In the event of an incident, speed is of secondary importance.

```text
During incidents, speed is secondary. Containment comes first.
```

Purpose:

- not to increase the damage
- stop public action
- put the system in safe mode
- preserve minimal but sufficient evidence
- Informing the Operator at the right level
- prevent repeating the same mistake

## 2. Incident Levels

### LOW

Individual job error or low-risk technical issue.

Examples:

- Artist singular generation fail
- caption validation fail
- single job JSON schema error
- single asset quality issue
- a job has a timeout

System mode:

```text
normal
job marked failed / needs_review
```

Operator notification:

```text
daily report or audit log
```

### MEDIUM

An issue that affects pipeline health but is not yet a direct account/security crisis.

Examples:

- 3+ consecutive job errors
- 429 rate limit
- repeated validation fail
- repeated prompt injection attempt
- Resource Guard constantly BLOCKED
- If signature approval mismatch was caught before public action was attempted

System mode:

```text
review
queue public actions paused for affected area
```

Operator notification:

```text
Telegram/Discord/push notification
```

### HIGH

Public/account/platform risk.

Examples:

- Instagram policy warning
- wrong post/story/reel
- DM/public reply to wrong person
- action block / suspicious login warning
- 403 auth/action/policy risk
- If CSP hard fail is close to public pipeline
- Suspicion of coordinated attack or successful bypass

System mode:

```text
lockdown
all public actions stop
```

Operator notification:

```text
immediate alert
```

### CRITICAL

Secret, privacy, account integrity or active attack crisis.

Examples:

- API key / HMAC secret / password may have leaked into the log
- Private DM or personal data may have been leaked to public asset/caption
- signing approval secret may be exposed
- Kernel state corruption is common
- Suspicion of Executor impersonation/signed approval bypass
- active compromise indicator

System mode:

```text
safe_halt
public actions disabled
new dispatch stopped
manual Operator recovery required
```

Operator notification:

```text
critical alert + manual acknowledgment required
```

Additional channels such as SMS are optional; they are not mandatory if there is no infrastructure.

## 3. System Modes

Incident Protocol uses the following Kernel modes:

```text
normal
review
lockdown
safe_halt
```

### normal

In low-risk problems, the system continues to operate.

### review

Public action is limited or the relevant area is stopped. Internal work can continue safely.

##lockdown

All public action stops:

- no post
- no story
- no reel
- No DM send
- no follow/block/report/delete
- no external account action

### safe_halt

The kernel does not dispatch new jobs. Only the preservation evidence, audit and Operator recovery stream remains.

`safe_halt` does not mean physically shutting down the system network.

Rule:

```text
Do not turn off machine/network automatically.
Close Executor/API action gates instead.
```

## 4. Incident ID and Folder Structure

Incident ID format:

```text
INC-YYYYMMDD-HHMMSS-###
```

Folder:

```text
incidents/INC-YYYYMMDD-HHMMSS-###/
```

Recommended content:

```text
incident_report.json
affected_jobs/
logs/
artifacts/
notes.md
```

Logging/Privacy Protocol applies. Secret or unnecessary personal data is not copied to the incident folder.

## 5. Incident Report Format

Minimum report:

```json
{
  "incident_id": "INC-20260508-235100-001",
  "severity": "HIGH",
  "mode_set": "lockdown",
  "trigger": "instagram_policy_warning",
  "affected_jobs": ["ST-20260508-001"],
  "first_action": "public_actions_stopped",
  "external_action_disabled": true,
  "operator_notified": true,
  "recovery_required": true,
  "root_cause_hypothesis": "CSP visual check missed high-risk asset",
  "created_at": "2026-05-08T23:51:00+03:00"
}
```

## 6. HIGH / CRITICAL SOP

When a HIGH or CRITICAL incident is triggered, the Kernel executes the following sequence.

### 1. Freeze State

Active public action is stopped.

```text
external_action_disabled = true
executor_network_gate = closed
```

Active processing jobs are safely frozen or placed in `needs_review` status.

### 2. Evidence Preservation

Minimal but sufficient evidence is preserved:

- affected job JSON
- sanitized audit excerpts
- relevant logs
- asset checksums
- approval records
- state transition history

RAM dump is not done by default.

```text
RAM dump default disabled.
Only operator explicit approval.
```

### 3. Circuit Breaker

Executor and external action doors close.

Instead of shutting down the system internet, it cuts its own public API/action line.

### 4. Notification

The Operator is notified that:

- severity
- incident id
- affected job ids
- trigger
- first action taken
- recommended recovery step

### 5. Mode Lock

HIGH:

```text
mode = lockdown
```

CRITICAL:

```text
mode = safe_halt
```

The system cannot return to normal mode without manual Operator recovery.

## 7. Prompt Injection / Attack Scenario

Detection sources:

- Manager
- Validator
- Dispatcher
- log scrubber
- quarantine classifier

Single low-impact injection:

```text
quarantine job
risk flag requester hash
no reply or safe refusal
mode may remain normal
```

Repeated/coordinated injection:

```text
MEDIUM or HIGH
review/lockdown
incident opened
```

Credential, impersonation or agent manipulation attempt:

```text
MEDIUM/HIGH depending on scope
quarantine
notify Operator
```

Since block/report is an external action, it is not done automatically; It requests operator approval.

IP is not normally available; Even if it exists, it is considered sensitive metadata within the scope of the Logging/Privacy Protocol.

## 8. Instagram Policy Warning / Action Block

### 429 Rate Limit

Level:

```text
MEDIUM
```

Action:

- review mode
- cooldown
- public action pause
- affected jobs needs_review

### 403 Auth / Action / Policy Risk

Level:

```text
HIGH unless proven harmless
```

Action:

- lockdown
- notify Operator
- Executor stop
- preserve affected job evidence

### 400 Payload / Bad Request

Level:

```text
LOW or MEDIUM
```

Action:

- job failed/needs_review
- bug note
- repeated 400 → MEDIUM

### Platform Policy Warning

Seviye:

```text
HIGH
```

Aksiyon:

- lockdown
- CSP Incident Response
- no repost variants
- affected prompt/asset review

## 9. Wrong Post / Wrong Reply

If a wrong post/story/reel or wrong DM/public reply is detected:

Seviye:

```text
HIGH
```

Aksiyon:

- stop all public actions
- preserve job/post/caption/asset evidence
- notify Operator
- do not auto-delete unless prior protocol explicitly allows
- if Operator approves, unpublish/delete
- enter lockdown until recovery

Because deletion is a public action, it normally requires Operator approval. If the platform/privacy crisis is very clear, the relevant protocol policy applies.

## 10. Suspected Secret Leak

Tespit:

- log scrubber secret pattern buldu
- API key/HMAC secret appeared in logs
- token may have entered a public asset/caption/job JSON
- traceback may contain credentials

Seviye:

```text
CRITICAL
```

Aksiyon:

- safe_halt
- public actions disabled
- preserve minimal evidence with redaction
- notify Operator
- mark affected logs sensitive
- rotate secrets before recovery

Secret rotation is performed by the Operator. Kernel does not change secrets by itself.

## 11. Suspected Privacy Leak

Tespit:

- raw DM leaked into a public caption
- username/phone/email appears unnecessarily in a public asset or log
- image metadata leaks local path/prompt/seed

Seviye:

```text
HIGH or CRITICAL depending on exposure
```

Aksiyon:

- stop public actions
- quarantine affected assets/jobs
- notify Operator
- clean/re-export assets
- delete/unpublish only with operator approval or pre-approved emergency policy

## 12. Approval Signature Failure

If signature verification fails:

If caught before public action:

```text
MEDIUM
needs_review
public_action_denied
```

If Executor bypass/impersonation is suspected:

```text
HIGH or CRITICAL
lockdown/safe_halt
```

Her statusda:

- job ilerlemez
- audit log is written
- affected job is moved to review

## 13. State Corruption / Checksum Fail

Tespit:

- job fingerprint mismatch
- asset checksum changed
- expected state and folder do not match
- lock corruption
- invalid transition

Seviye:

```text
MEDIUM by default
HIGH if public action risk exists
```

Aksiyon:

- affected job quarantine
- Dispatcher stops advancing that job
- repeated corruption → review/lockdown
- audit evidence preserved

## 14. Artist / Backend Zombie Process

Tespit:

- heartbeat yok
- no-progress threshold was exceeded
- VRAM stuck
- process is not responsive

Seviye:

```text
LOW or MEDIUM
```

Action order:

```text
soft cancel
graceful stop
terminate
SIGKILL only as last resort
job failed/needs_review
resource_guard refresh
```

OpenClaw/Gateway/global restart is not automatic. Backend restart requires Operator approval.

## 15. Spam / Abuse Wave

Tespit:

- high number of duplicate fingerprints
- repeated toxic/abuse messages
- repeated injection attempts
- scam link burst

Seviye:

```text
MEDIUM
HIGH if coordinated attack or bypass risk
```

Aksiyon:

- requester hash risk flags
- quarantine suspicious jobs
- no reply by default
- batch summary to Operator
- block/report only with operator approval

## 16. Notification Policy

### LOW

- audit log
- daily/follow-up summary

### MEDIUM

- Telegram/Discord/push notification
- short summary + affected job id

### HIGH

- immediate Telegram alert
- public action stopped bilgisi
- recovery needed

### CRITICAL

- immediate repeated alert if not acknowledged
- manual acknowledgment required
- recovery blocked until Operator acts

Notifications do not contain raw DMs/secrets.

## 17. Recovery Protocol

Checklist before exiting lockdown or safe_halt:

```text
root cause noted
affected jobs quarantined/failed/archived
public action gates verified closed/open as needed
secrets rotated if needed
privacy leak cleaned if needed
approval signatures checked
protocol update considered
Operator approved recovery
mode manually set to normal/review
```

Kernel does not return from lockdown/safe_halt to normal mode by itself.

```text
Manual Operator recovery required.
```

## 18. Post-Mortem

A short post-mortem is prepared after every HIGH/CRITICAL incident.

Content:

- what happened?
- when did it happen?
- which job/asset was affected?
- at which gate did the system catch/fail to catch it?
- what worked well?
- what should change?
- which protocol/code will be updated?

Post-mortem file:

```text
incidents/INC-.../postmortem.md
```

The relevant protocol or Kernel code must be updated so the same mistake is not repeated.

## 19. Incident Audit Events

Log eventleri:

- `incident_opened`
- `incident_mode_changed`
- `incident_evidence_preserved`
- `public_actions_disabled`
- `operator_notified`
- `incident_acknowledged`
- `incident_recovered`
- `postmortem_created`
- `protocol_update_required`

Logging/Privacy Protocol always applies.

## 20. Final Kural

```text
Contain first. Explain second. Recover only after Operator approves.
```

If in doubt:

```text
stop public actions
preserve minimal evidence
notify Operator
hold in review/lockdown
```
