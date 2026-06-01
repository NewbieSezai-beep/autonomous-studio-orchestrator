# Protocol #7 — Dispatcher Kernel Protocol

Dispatcher Kernel Protocol is the central kernel standard that manages all job flow, agent routing, state transitions, security gates, source control and system integrity within Instagram Studio.

Dispatcher does not produce art, does not write captions, does not talk to the user and does not take public action. The Dispatcher's job is to move work safely, stop it when necessary, and protect system integrity.

Status: **v1.0 — closed active protocol**

## 1. Main Principle

```text
Dispatcher does not create art, write captions, or talk to users.
Dispatcher protects system integrity and moves jobs safely.
```

Dispatcher is the Kernel layer of the Vesper OS / Instagram Studio architecture.

Order of priority:

1. System integrity
2. Operator's machine/resources
3. Account/platform security
4. Data security
5. Correct approval flow
6. Production speed

Production is never more important than security or system integrity.

## 2. Single Writer Rule

Job state is changed only by the Dispatcher.

Agents produce their own results, but cannot advance the job's official status.

Example:

```text
Manager → writes triage_result
Artist → writes generation_result
Caption Agent → writes text_result
Executor → writes post_result
Dispatcher → changes job.status
```

Rule:

```text
No direct agent-to-agent free pass.
Every transition goes through Dispatcher.
```

This rule prevents race conditions, double posts, double DM replies and unauthorized state transitions.

## 3. State Machine Ownership

Dispatcher is the owner of JQP state machine.

Normal flow:

```text
incoming
→ triaged
→ approved / needs_approval / rejected
→ generating
→ generated
→ safety_check
→ captioning
→ ready
→ scheduled
→ posting
→ posted
→ archived
```

Side cases:

```text
paused
needs_review
quarantine
failed
incident
lockdown
```

Each state transition is logged with the following information:

```json
"state_transition": {
  "from": "generated",
  "to": "safety_check",
  "by": "dispatcher",
  "reason": "generation_complete",
  "timestamp": "2026-05-08T22:51:00+03:00"
}
```

## 4. Protocol Router

Dispatcher activates the relevant protocols for each job.

Routing examples:

- DM/comment arrived → `REQUEST_TRIAGE_PROTOCOL.md`
- job order created → `JOB_QUEUE_PROTOCOL.md`
- content at risk → `CONTENT_SAFETY_PROTOCOL.md`
- image will be generated → `ARTIST_GENERATION_PROTOCOL.md`
- if caption/hashtagtag is required → `CAPTION_HASHTAG_PROTOCOL.md`
- If it will be public post/story/reel → `POSTING_PROTOCOL.md`
- if approval is required → `APPROVAL_PROTOCOL.md`
- if there is money/commission signal → `COMMISSION_PROTOCOL.md`
- If there is a log/privacy field → `LOGGING_PRIVACY_PROTOCOL.md`
- if there is an error/warning/attack → `INCIDENT_PROTOCOL.md`

If there is a missing protocol, Dispatcher applies the default secure behavior:

```text
Do not advance. Ask Operator or hold in needs_review.
```

## 5. Agent Routing

Dispatcher calls agents according to the job's status.

Example routing:

```text
incoming → Manager
qualified request → Artist
image generated → Dispatcher safety/quality gate
safe generated asset → Caption Agent
ready + approved → Executor
posted → Logger/Archive
```

Agent calls must be idempotent.

Dispatcher checks action history before initiating the same agent action twice for the same job.

## 6. Safety Gate

CSP is just a rules file; it is the Dispatcher who makes it mandatory.

Minimum conditions for public action:

```text
safety.can_publish == true
content_level != L3_EXPLICIT
risk.flags contains no hard block
visual safety check passed
approval satisfied if required
```

Rules:

- `safety.can_publish != true` → No Executor.
- `content_level == L3_EXPLICIT` → No Instagram pipeline.
- `CSP hard fail` → quarantine or rejected.
- `unknown safety` → needs_review.
- `visual validation failed` → quarantine.

## 7. Approval Gate

Dispatcher understands and implements approval situations.

Approval states:

```text
not_required
auto_approved
pending_operator
approved_by_operator
rejected_by_operator
expired
revoked
```

Rule:

```text
requires_human_approval == true
AND approval.status not in [approved_by_operator]
→ no public action
```

Auto approval only applies if the relevant protocols allow it.

The operator approval scope must be on:

```json
"approval": {
  "status": "approved_by_operator",
  "scope": "one_job",
  "approved_by": "Operator",
  "reason": "manual approval",
  "expires_at": null
}
```

## 8. Resource Guard

Dispatcher checks system resources before assigning production work to the Artist agent.

Control areas:

- GPU VRAM total/free/used
- GPU active process list
- CPU load
- RAM free
- disk free
- Auto1111/backend availability
- gaming or heavy dev workload signal

In particular, the RTX 4060 VRAM is preserved.

Rule:

```text
If VRAM or system resources are insufficient, do not start Artist generation.
```

Decision examples:

```text
resources_ok → generation may start
vram_low → pause/defer Artist job
game_detected → defer generation and notify Operator if needed
backend_unavailable → start only if backend start is allowed; otherwise wait
```

It does not kill Dispatcher Operator's games, Steam or foreground jobs. It simply stops or delays the production pipeline.

## 9. Job Fingerprinting

Each job carries a SHA-256 fingerprint generated from its normalized content.

Fingerprint is generated from sanitized and normalized job extract, not from raw DM text.

Recommended areas:

```text
normalized sanitized_brief
source_type
requester_id_hash
content_level
intended_action
```

Example:

```json
"fingerprint": {
  "algo": "sha256",
  "value": "...",
  "source": "normalized_sanitized_job"
}
```

Rule:

```text
same fingerprint in active / recently_completed / quarantine → duplicate_or_replay
```

Duplicate/replay behavior:

- the same job is not run again
- messages are again transferred to the archive/quarantine line
- if it is a massive repeat attack, it will be escalated to Incident Protocol

## 10. Idempotency & Action History

Every external action and expensive transaction is recorded with action id.

Example:

```json
"actions": [
  {
    "action_id": "act_20260508_001_generate",
    "job_id": "ST-20260508-001",
    "agent": "artist",
    "status": "completed",
    "started_at": "2026-05-08T22:10:00+03:00",
    "finished_at": "2026-05-08T22:14:00+03:00"
  }
]
```

Rule:

```text
No duplicate post.
No duplicate DM reply.
No duplicate generation run unless retry policy explicitly allows it.
```

If a retry is made, the number of attempts increases and the reason is written.

## 11. Quarantine State

`quarantine` is different from failed.

- `failed`: The job did not happen due to technical or quality reasons.
- `quarantine`: security, integrity or attack is in doubt.

Quarantine reasons:

- `ATTACK_OR_INJECTION`
- checksum/fingerprint mismatch
- state corruption
- CSP visual hard fail
- metadata validation fail
- suspicious duplicate/replay attack
- tool/output tampering suspicion
- unknown unsafe payload

Rule:

```text
Quarantine is read-only by default.
No agent may execute quarantined payload.
Only operator review can release, archive, or delete.
```

Quarantined jobs can be stored as field intelligence data.

## 12. Heartbeat & Watchdog

Dispatcher waits for liveness signals from long-running agents.

Recommended heartbeat intervals:

```text
short tasks: 60s
generation tasks: 60-120s
```

No-progress threshold examples:

```text
Manager/Triage: 2-3 min
Caption Agent: 2-3 min
Executor Posting: 1-2 min
Artist Generation: 10-15 min
```

Recovery sequence:

```text
1. mark stalled
2. soft cancel
3. graceful stop
4. terminate
5. SIGKILL only as last resort
6. move job to failed/needs_review
```

Backend workers may be restarted; OpenClaw/Gateway/global service restarts are not automatic. Global restart requires Operator approval.

## 13. Atomic File Operations & Locking

Dispatcher performs atomic operations on file state transitions.

Standard writing flow:

```text
1. create job.json.lock
2. write job.json.tmp
3. fsync if possible
4. atomic rename job.json.tmp → job.json
5. release lock
```

Moving the State folder:

```text
same filesystem → atomic rename
cross filesystem → copy tmp → checksum verify → rename final → source cleanup only after verify
```

The lock file must contain owner information:

```json
"lock": {
  "owner": "dispatcher",
  "pid": 12345,
  "created_at": "2026-05-08T22:51:00+03:00"
}
```

Stale lock behavior:

```text
Do not overwrite blindly.
Move to needs_review or dispatcher recovery path.
```

## 14. Checksum & Validation

Dispatcher verifies job files and important artifacts.

Things to check:

- job JSON schema validity
- fingerprint consistency
- asset checksum
- metadata sanity
- expected state vs actual folder
- approval/safety field consistency

Rule:

```text
If checksum or validation hash fails → quarantine immediately.
```

## 15. Queue Priority

Dispatcher implements priority queue.

Recommended order of priority:

```text
1. incident / platform warning
2. operator manual command
3. commission signal
4. pending approval
5. qualified request
6. scheduled post due soon
7. idea bank
8. casual reply
9. archive/log maintenance
```

Priority cannot bypass any safety or approval gates.

## 16. Global Modes

Dispatcher maintains global working mode.

Modes:

```text
normal
review
paused
lockdown
dry_run
maintenance
```

### normal

Standard operation.

### review

Public action is limited; risky jobs are moved to the Operator.

### paused

New work does not advance. Only status/logs may be read.

##lockdown

Public action stops after a platform warning, login challenge or serious incident.

### dry_run

Test mode.

```text
No post.
No DM send.
No external action.
Only simulate and log intended actions.
```

### maintenance

Cleaning, log, file verification or system maintenance mode.

## 17. Circuit Breakers

Dispatcher stops public operations in the following cases:

- login challenge
action block
- platform policy warning
- repeated failed posts
- repeated CSP hard fail
- suspicious duplicate/replay burst
- resource exhaustion
- corrupted state or checksum mismatch
- operator manual pause

Circuit breaker result:

```text
mode = review / lockdown / paused
notify Operator if needed
trigger Incident Protocol
```

## 18. Human Override

Operator is the highest authority.

Manual override is possible, but its scope and duration must be clear.

Example:

```json
"override": {
  "by": "Operator",
  "scope": "one_job | session | global",
  "reason": "manual decision",
  "expires_at": null,
  "created_at": "2026-05-08T22:51:00+03:00"
}
```

If permanent behavioral change is desired, it should be recorded in the protocol file.

Override does not bypass the security log; Every override is recorded.

## 19. Logging Requirements

Dispatcher logs at least the following events:

- state transition
- agent dispatch
- approval decision
- safety decision
- resource guard decision
- duplicate/fingerprint decision
- action quarantine
- retry
circuit breaker
- human override
- public action permission/denial

Logs must comply with the Logging/Privacy Protocol.

Raw DM, credentials or unnecessary personal data are not logged.

## 20. Dispatcher Output Format

There is a Dispatcher field in JQP.

```json
"dispatcher": {
  "mode": "normal",
  "state": "ready",
  "fingerprint": {
    "algo": "sha256",
    "value": "..."
  },
  "locks": [],
  "resource_guard": {
    "status": "ok",
    "gpu_vram_free_mb": 5200,
    "decision": "allow_generation"
  },
  "last_transition": {
    "from": "captioning",
    "to": "ready",
    "reason": "caption_complete"
  },
  "next_action": "await_approval_or_schedule",
  "blocked_reason": null
}
```

## Final Rule 21 — Kernel Constitution

```text
If state, safety, approval, ownership, checksum, or resource availability is unclear: DO NOT advance.
If validation hash fails, state is corrupted, or payload is suspicious: QUARANTINE immediately.
The Kernel's first priority is system integrity, Operator's hardware, and account safety — production comes after.
```
