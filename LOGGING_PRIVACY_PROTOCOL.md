# Protocol #10 — Logging & Privacy Protocol

Logging & Privacy Protocol defines what data Instagram Studio can log, what data it will never log, who can read the logs, how long they will be stored, and how to reduce the risk of leakage.

This protocol binds the Dispatcher Kernel, Manager, Artist, Caption/Hashtag, Executor, Approval and Incident streams.

Status: **v1.0 — closed active protocol**

## 1. Main Principle

```text
Logs are for accountability, not surveillance.
Store enough to act and audit. Never store enough to harm.
```

Purpose of logs:

- control system behavior
- debug
- reviewing security incidents
- keep evidence of state transition
- Ensuring the Operator can understand the system

The purpose of logs is not:

- archive users' private conversations
- storing secret/key/token
- collect unnecessary personal data
- giving agents context they don't need

## 2. Data Classification Matrix

### PUBLIC

Examples:

- published post
- public caption
- public hashtag
- public story/reel assets

Storage:

```text
May be kept as portfolio/archive material; removed if the Operator deletes it or project policy changes.
```

Access:

```text
Anyone on the public surface; local archive access depends on Operator/Kernel policy.
```

### INTERNAL

Examples:

- job id
- state transition
- decision log
- resource guard result
- approval status
- fingerprint
- checksum

Storage:

```text
Default audit retention: 30 days
Runtime/success logs: 7 days
```

Access:

```text
Least privilege. Dispatcher/Kernel full audit; worker agents only job-local context.
```

### PERSONAL

Examples:

- user DM content
- username/handle
- message id
- requester id hash
- personal data such as email/phone/address

Storage:

```text
Sanitized only. Raw DMs should be transient; under normal conditions, purge within 24 hours at the latest.
```

Access:

```text
Manager and Dispatcher with the minimum necessary scope. Artist/Caption/Executor do not see raw personal data.
```

### SECRET

Examples:

- API key
- HMAC approval signing secret
- password
- bearer token
- session cookie
- OAuth token
- private credential

Storage:

```text
ASLA LOGLANMAZ.
```

Access:

```text
Only the relevant process/env/local secret store. Never write it into job JSON, audit logs, protocol files, or metadata.
```

## 3. Audit Trail Standard

Dispatcher Kernel writes every important event to the audit trail.

Required fields:

```json
{
  "timestamp": "2026-05-08T23:37:00+03:00",
  "event": "state_transition",
  "job_id": "ST-20260508-001",
  "agent_id": "dispatcher",
  "state_from": "pending",
  "state_to": "processing",
  "status_code": "ok",
  "action_summary": "Job moved after validation and lock acquisition."
}
```

Critical rule:

```text
Action summaries cannot contain raw DMs, secrets, or unnecessary personal data.
```

Bad:

```text
User said: My password is 123
```

Good:

```text
User submitted request triage; sanitized summary created.
```

## 4. Audit Event Types

Minimum event types:

- `state_transition`
- `agent_dispatch`
- `resource_guard`
- `validation`
- `fingerprint`
- `duplicate_detected`
- `quarantine`
- `approval_requested`
- `approval_granted`
- `approval_rejected`
- `approval_revoked`
- `public_action_denied`
- `incident_opened`
- `incident_resolved`
- `manual_override`
- `manual_intervention`
- `retry`
- `cleanup_purge`

Every event must go through the log scrubber.

## 5. Raw DM and Sanitization

Raw messages from users are considered untrusted and personal data.

Stream:

```text
Raw DM/comment → Manager transient read → Sanitization → JQP sanitized brief → Raw purge
```

Manager:

- reads the message
- classifies intent
- performs security scans
- outputs sanitized summary/brief

Sanitization cleans or masks:

- email
- phone
- address
- payment information
- password-like strings
- token/key-like arrays
- unnecessary private conversation detail

Data entering JQP:

```text
sanitized brief/summary, not the raw message
```

Raw purge rule:

```text
Normally raw DMs are not retained permanently; if retained, they are purged within 24 hours at the latest.
```

Exceptions:

incident
- attack/prompt injection analysis
commission dispute
- Operator's manual storage decision

In these exceptions, the data falls within the scope of quarantine/sensitive retention.

## 6. Log Scrubber Standard

Scrubber runs before the log is written.

Examples to be redacted:

```text
API keys
Bearer tokens
Authorization headers
password=...
token=...
secret=...
sk-...
HMAC secrets
session cookies
email addresses
phone numbers
address-like strings
payment/card info
private URLs with tokens
```

Instead of:

```text
[REDACTED_SECRET]
[REDACTED_PERSONAL]
[REDACTED_TOKEN]
```

If Scrubber fails:

```text
Do not write the log line. Send sanitized failure event instead.
```

## 7. Secret & Env Isolation

Secrets are kept only in env or local secret file.

Rule:

```text
No secrets in protocol files.
No secrets in job JSON.
No secrets in audit logs.
No secrets in image metadata.
No secrets in error tracebacks.
```

Example secret sources:

```text
APPROVAL_SIGNING_SECRET
Instagram/API credentials
Auto1111 auth if any
OAuth/session tokens
```

If the secret is detected by mistake:

```text
redact → incident note → rotate secret if needed
```

## 8. Access Control / Least Privilege

Agents see only the data they need.

### Dispatcher / Kernel

Access:

- full audit metadata
- job status
- fingerprint/checksum
- approval fields
- sanitized brief
- quarantine metadata

Raw DM only with the required transient/sensitive scope.

### Manager

Access:

- raw DM transient processing
- sanitized summary
- triage metadata

Manager raw does not log DM permanently.

### Artist

Access:

- sanitized brief
- visual direction
- safety level
- allowed model/LoRA info

The artist does not see username, raw DM, payment information or secret.

### Caption/Hashtag Agent

Access:

- sanitized caption context
- posting surface
- language/tone rules

No raw DM or personal details.

### Executor

Access:

- publish packets
- asset path
- caption/hashtagtags
- valid approval/signature
- posting target

Executor does not see unnecessary triage/raw data.

### Operator

Local full owner access. However, the system should still not write secrets to the log.

## 9. Quarantine & Incident Logs

Quarantine is for security analysis; it is different from the failed folder.

Quarantine can store:

- job id
- timestamp
- source type
- requester id hash
- sanitized summary
- security flags
- matched attack pattern
- fingerprint
- relevant metadata

Raw payload retention rule:

```text
Only if required for attack analysis, access-restricted, marked sensitive, and not exposed to worker agents.
```

Very sensitive metadata like IP:

```text
Even if present, it is kept only for necessary security analysis; it does not enter normal job logs.
```

Quarantine retention:

```text
Manual Operator decision.
```

The release/delete/archive operation from Quarantine is written to the audit log.

## 10. Debug Logs

Debug mode should be temporary.

Rule:

```text
Debug mode must not stay permanently enabled.
```

Retention:

```text
DEBUG logs: 24-72h max
```

Secret/personal scrubber works even in debug logs.

When the debug is finished, cleanup is performed and the `cleanup_purge` event is written to the audit.

## 11. Metadata Privacy — Image Privacy

Metadata is cleared before public images are released.

Before Executor public export:

- Clears EXIF
- Clears GPS/device metadata
- clears prompt metadata
- clears seed metadata
- clears local path/user path
- clears model/backend private info

Prompt/seed/privacy rule:

```text
Prompt and seed are not embedded in public image files.
```

Where to keep prompt/seed:

```text
archived job sidecar JSON
Operator-accessible local archive
```

Public assets:

```text
clean export copy
```

Archive assets:

```text
may retain generation metadata if sanitized
```

## 12. Retention Policy

Default retention periods:

| Data Type | Duration | Transaction |
|---|---:|---|
| Runtime/success logs | 7 days | purge |
| Audit trail | 30 days | purge |
| Raw DM transient | max 24 hours | purge |
| Debug logs | 24-72 hours | purge |
| Draft images | 3 days | purge |
| Generated winners/archive | Operator/project decision | archive or purge |
| Quarantine | manual Operator decision | hold/release/delete |
| Approval records | 90 days or until the relevant work is completed | archive/purge |
| Commission records | Depends on Commission Protocol | separate policy |

Note:

```text
The best deletion method for secrets is never writing them in the first place.
```

Secure delete may not be guaranteed on SSD; That's why secret logging prevention is the primary defense.

## 13. Data Minimization

Every module should ask the question:

```text
Is this data truly needed to perform this job?
```

If the answer is no:

- logging
- job write to JSON
- send to agent
- embedding in metadata

## 14. Public Action Privacy Gate

Executor checks the following before public action:

```text
asset metadata stripped
caption contains no personal data
hashtags safe
approval valid
no raw DM leakage
no local path leakage
no prompt/seed embedded in public file
```

If any of these checks fail:

```text
public_action_denied
needs_review
```

## 15. Cleanup Jobs

Dispatcher can run periodic cleanup job.

Cleanup scope:

- expired runtime logs
- old debug logs
- raw transient files
- old draft images
- stale lock files with review

Cleanup operations are written to audit.

Cleanup never deletes:

- active jobs
- pending approval jobs
- quarantine without Operator decision
- commission records before policy allows
- current public assets

## 16. Incident Escalation

Incident Protocol is triggered when:

- secret may have been written in the log
- raw personal data may have been leaked to public asset/caption
- signing approval secret may be exposed
- may have been read by quarantine payload worker agent
- There may be private metadata in the public post

First action:

```text
stop public action
enter review/lockdown if needed
notify Operator
preserve minimal evidence
redact/rotate/cleanup
```

## 17. Final Rule

```text
If a log line would be dangerous if leaked, do not write it.
If data is not needed for action, audit, or safety, do not store it.
```
