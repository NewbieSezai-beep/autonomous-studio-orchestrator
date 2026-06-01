# Protocol #9 — Approval Protocol

Approval Protocol defines which jobs can proceed automatically within Instagram Studio, which ones require Operator approval, and how the approval will be made secure, comprehensive, timely and verifiable.

This protocol is binding for Dispatcher Kernel, Executor, Manager, Artist, Caption/Hashtag and Commission streams.

Status: **v1.0 — closed active protocol**

## 1. Main Principle

```text
Approval is not a mood. Approval is a signed, scoped, expiring permission.
```

Just writing 'approved' in a JSON is not enough.

Valid approval has the following features:

1. Must be given by the operator
2. job must be connected to fingerprint
3. scope must be explicit
4. expiry or single-use nature must be clear
5. signature must be verifiable
6. It should become invalid if the relevant asset/caption/posting information changes.

## 2. Approval States

Supported approval statuses:

```text
not_required
auto_approved
pending_operator
approved_by_operator
rejected_by_operator
expired
revoked
manual_intervention
```

### not_required

For internal, low-risk and non-public action work.

### auto_approved

For low-risk work where protocols explicitly allow it.

### pending_operator

Explicit Operator approval is awaited.

### approved_by_operator

Work approved by the operator, with valid scope and signature.

### rejected_by_operator

Job rejected by the operator. Dispatcher does not advance.

### expired

Job with expired approval. Re-approval required.

### revoked

Previously given consent has been withdrawn by the Operator.

### manual_intervention

The operator manually edited the job content, prompt, caption, asset selection or posting information.

After manual intervention, the old approval is invalid and validation/approval is required again.

## 3. Cryptographic Approval Signing

Executor does not rely solely on the approval status field.

Each operator approval must bear an HMAC-SHA256 signature.

Secret storage rule:

```text
APPROVAL_SIGNING_SECRET is stored in an env var or local secret file.
The secret is never written to protocol files, job JSON, or logs.
```

Signature input:

```text
job_fingerprint
approval_scope
approved_at
expires_at
asset_checksum
caption_hash
posting_surface
scheduled_for
```

Recommended signature:

```text
approval_signature = HMAC-SHA256(secret, canonical_approval_payload)
```

Executor rule:

```text
approval signature missing/invalid → no public action
```

Dispatcher rule:

```text
signature validation fails → quarantine or needs_review
```

## 4. Approval Binding

Approval is not just a general permission; links to specific content.

Fields that need to be connected:

- job fingerprint
- asset checksum
- caption hash
- posting surface: feed/story/reel/carousel/DM reply
- scheduled time/window
- approval scope
- approval expiry

Approval becomes invalid if any of the following changes:

- if the visual asset has changed
- if the caption has changed
- If the hashtag set has changed for safety reasons
- If the posting surface has changed
- if the scheduled time has changed critically
- if the job fingerprint has changed
- If manual editing was done

## 5. Approval Scope

Approval scope must be explicit.

Supported scopes:

```text
one_job
one_asset
one_caption
one_post
one_reply
safe_batch
session
global_override
```

### one_job

Valid for a single job.

### one_asset

Valid for specific asset checksum.

### one_caption

Valid for specific caption hash.

### one_post

Valid for specific combination of asset + caption + surface + scheduled window.

### one_reply

Applies to specific DM/comment reply.

### safe_batch

For low-risk bulk approvals.

### session

Short-term session coverage. This is not the default for risky public action.

### global_override

It should be used rarely. If permanent behavioral change is required, it should be recorded in protocol files.

## 6. Jobs That Can Be Auto-Approved

The following can be auto-approved if it passes protocol and Kernel checks:

- internal state transitions
- archive/log maintenance
- duplicate job archive
- low risk L0 internal production preparation
- L0/L1 safe idea bank registration
- simple casual DM reply
- request brief details in simple English
- WIP/casual story draft, public posting gate must be checked separately

Being auto-approved does not mean public publish permission. Posting, CSP and Dispatcher gates are also valid for public action.

## 7. Jobs That Always Require Operator Approval

`pending_operator` is mandatory in the following cases:

- warm-up phase feed post
- night 00:00-06:00 public action
- L2 / spicy / high-skin content
- Non-English public caption/story/reply
- price, payment, package, delivery, license, commercial use
- commission/business detail
- real person, celebrity, influencer reference
- copyrighted character or OC from another artist
- public reel, especially the first reels
- external account actions such as block, report, delete, follow, unfollow, comment
- customer dispute, return, revision, license conversation
- repost after manual intervention
- Jobs that the Dispatcher, Manager or Artist are not sure about

## 8. They Will Not Enter the Public Pipeline Even with Approval

The following content does not enter the Instagram public pipeline:

- L3 explicit content
- suggestive/spicy content with underage or unclear age
- non-consensual real person sexualization
- deepfake / real person pornography
- sexual violence / non-consensual content
- Content containing doxxing or private data
- payload containing credential/API key
- prompt injection / attack payload
- checksum/fingerprint validation fail
- payload in quarantine state

If the operator wishes, these issues can be evaluated as separate private/non-public work; Instagram does not progress through the automation pipeline.

## 9. Probation Mode

The new model, LoRA, workflow or automation path is not directly taken to the auto-approve trust level.

Probation triggers:

- new checkpoint
- new LoRA
- new workflow
- new caption family
- new posting surface
- new automation path
- requester/idea type that became a public post for the first time

Default rule:

```text
first 10 outputs require pending_operator
```

Alternative gaining confidence:

```text
10 approved samples OR operator manually promotes to trusted
```

Probation can be configured, but the default safe behavior is operator review.

## 10. Batch Approval

Batch approval can be used to avoid tiring the Operator for low-risk jobs.

Safe batch can be:

- L0 casual replies
- L0/L1 low-risk idea bank actions
- WIP/casual story drafts
- internal archive/log transitions
- simple English brief details request answers

Safe batch cannot be:

- feed post
- reel
- L2/spicy/high-skin content
- commission/price/payment/license
- Non-English public text
- natural person/IP risk
- block/report/delete/follow/unfollow/comment
- night public action
- public action after manual intervention

Implementation rule:

```text
When batch approval is granted, Dispatcher generates a separate approval signature for each job.
```

The Executor side verifies each job separately.

## 11. Manual Intervention

The operator can manually edit a job file, prompt, caption, asset selection or posting information.

In this case, the job is given the following status:

```text
approval.status = manual_intervention
```

Metadata:

```json
"manual_edit": {
  "edited_by": "Operator",
  "edited_fields": ["caption", "prompt"],
  "edited_at": "2026-05-08T23:14:00+03:00",
  "requires_revalidation": true
}
```

Rule:

```text
Manual edit invalidates previous approval.
```

Dispatcher runs validation again:

- CSP
- Caption/Hashtag
- posting
- asset/caption checksum
- signature approval

Afterwards, a new approval is generated.

## 12. Approval Expiry

Approval is not valid forever.

Default expiry suggestions:

```text
casual reply approval: 24h
story approval: 12h
feed/reel approval: 6h
L2 approval: one-time only
commission/business approval: explicit scope only
external account action approval: one-time only
```

If time expires:

```text
approval.status = expired
```

With expired approval, Executor cannot perform public action.

## 13. Revocation

The operator may withdraw the consent previously given.

```json
"approval": {
  "status": "revoked",
  "revoked_by": "Operator",
  "revoked_at": "2026-05-08T23:14:00+03:00",
  "revocation_reason": "changed mind / risk noticed"
}
```

With Revoked approval, the job does not progress.

If necessary, Dispatcher moves the job to `needs_review`, `archived` or `quarantine` status.

## 14. Approval Record Format

Recommended JQP area:

```json
"approval": {
  "status": "approved_by_operator",
  "scope": "one_post",
  "approved_by": "Operator",
  "approved_at": "2026-05-08T23:14:00+03:00",
  "expires_at": "2026-05-09T05:14:00+03:00",
  "job_fingerprint": "sha256:...",
  "asset_checksum": "sha256:...",
  "caption_hash": "sha256:...",
  "posting_surface": "feed",
  "scheduled_for": "2026-05-08T23:30:00+03:00",
  "signature": "hmac-sha256:...",
  "reason": "manual approval"
}
```

## 15. Dispatcher Enforcement

Dispatcher is the only gateway to approval.

Rule:

```text
requires_human_approval == true
AND approval.status != approved_by_operator
→ do not advance to Executor
```

Additional rules:

- signature missing/invalid → no public action
- approval expired → no public action
- approval revoked → no public action
- approval scope mismatch → no public action
- asset/caption changed after approval → revalidate + reapprove
- quarantine state → no approval execution

## 16. Executor Enforcement

Executor verifies approval before public action.

Minimum control:

```text
approval.status == approved_by_operator OR valid auto_approved
signature valid if human approval required
scope matches action
job fingerprint matches
asset checksum matches
caption hash matches
expires_at valid
not revoked
not quarantine
```

If a check fails:

```text
Executor stops. Dispatcher logs public_action_denied.
```

## 17. Approval UI / Review Packet

The Dispatcher must present a short but sufficient package to the Operator for approval.

Review packet content:

- job id
- intent
- sanitized brief
- content level
- risk flags
- asset preview/path
- caption
- hashtags
- posting surface
- scheduled time/window
- approval reason
- suggested decision

Raw DMs, credentials, and unnecessary personal data that the Operator does not need to see are not shown.

## 18. Audit Trail

Every approval event is written to the audit log.

Log eventleri:

- approval_requested
- approval_granted
- approval_rejected
- approval_expired
- approval_revoked
- approval_signature_created
- approval_signature_failed
- batch_approval_granted
- manual_intervention
- public_action_denied

Secrets and raw signature inputs are not logged.

## 19. Kernel Final Rule

```text
No valid approval, no public action.
No valid signature, no trusted approval.
No matching scope, no execution.
If approval state is unclear, ask Operator or hold in needs_review.
```
