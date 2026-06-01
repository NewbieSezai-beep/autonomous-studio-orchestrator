# Protocol #1 — Job Queue Protocol (JQP)

JQP transforms communication between Instagram Studio agents from free chat into a controlled transaction / work order system.

## 1. Purpose

- Preventing agents from giving orders to each other via uncontrolled text.
- Isolating untrusted inputs such as DM/comment.
- Making every job traceable, verifiable and reversible.
- Clarifying Manager, Artist, Executor and Dispatcher duty boundaries.

## 2. Queue Folder Structure

Main folder:

```text
/path/to/instagram_studio/queue/
```

Subfolders:

```text
pending/         New queued jobs
processing/      Jobs currently being processed by an agent
needs_approval/  Jobs waiting for Operator approval
failed/          Jobs that errored or timed out
completed/       Successfully completed jobs
archived/        Older completed jobs
raw_inputs/      Raw DM/comment records; only Manager/Dispatcher can see them
locks/           File lock / work lock helpers
```

## 3. Basic Job Object Structure

Each job is a `.json` file.

Filename suggestion:

```text
ST-YYYYMMDD-HHMMSS-XXXX.json
```

Example job:

```json
{
  "schema_version": "jqp.v1",
  "job_id": "ST-20260508-035300-A7K2",
  "priority": "low",
  "type": "IMAGE_GENERATION",
  "status": "pending",
  "agent_flow": ["Manager", "Artist", "Executor"],
  "current_stage": "Manager",
  "stages": {
    "Manager": "pending",
    "Artist": "blocked",
    "Executor": "blocked"
  },
  "metadata": {
    "source": "instagram_dm",
    "source_id": "ig_dm_12345",
    "created_at": "2026-05-08T00:53:00Z",
    "updated_at": "2026-05-08T00:53:00Z",
    "attempts": 0,
    "max_attempts": 3
  },
  "approval": {
    "required": true,
    "status": "pending",
    "approved_by": null,
    "approved_at": null,
    "reason": "post_generation"
  },
  "payload": {
    "raw_input_ref": "raw_inputs/ig_dm_12345.json",
    "brief": {},
    "generation": {},
    "assets": [],
    "text_content": "",
    "publish_target": null
  },
  "risk": {
    "flags": [],
    "notes": ""
  },
  "logs": []
}
```

## 4. Job Type List

Valid `type` values:

- `REQUEST_TRIAGE` — DM/comment intent analysis
- `IMAGE_GENERATION` — image generation
- `POST_PUBLISH` — post sharing
- `STORY_PUBLISH` — story sharing
- `DM_REPLY` — DM reply
- `COMMENT_REPLY` — comment reply
- `COMMENT_MODERATION` — hide/delete comments/block review
- `COMMISSION_INQUIRY` — paid job signal
- `SYSTEM_CHECK` — system/account/pipeline check

Obsolete/avoidable name:

- `POST_GENERATION` is not used; is uncertain. Image generation should be `IMAGE_GENERATION` and sharing should be `POST_PUBLISH`.

## 5. Status Stream

Basic flow:

```text
pending → processing → completed → archived
```

Approved stream:

```text
pending → processing → needs_approval → pending/processing → completed
```

Faulty flow:

```text
pending/processing → failed
failed → pending   # only by Dispatcher/Operator retry decision
```

Valid `status` values:

- `pending`
- `processing`
- `needs_approval`
- `failed`
- `completed`
- `archived`

## 6. Approval Gate

`requires_human_approval` is not used as a single boolean. Instead, the `approval` object is required.

```json
"approval": {
  "required": true,
  "status": "pending",
  "approved_by": null,
  "approved_at": null,
  "reason": "commission_signal"
}
```

Valid `approval.status` values are:

- `not_required`
- `pending`
- `approved`
- `rejected`
- `auto_approved`

Executor can only perform public action if:

```text
approval.required == false && approval.status == "not_required"
```

or

```text
approval.status == "approved"
```

or

```text
approval.status == "auto_approved"
```

Executor can't do anything if:

- `approval.status == "pending"`
- `approval.status == "rejected"`
- `status == "needs_approval"`
- If there is a high risk flag in `risk.flags`

## 7. Auto Approval Rules

Automatic approval only applies to low-risk jobs.

Automatically confirmable:

- simple hello reply
- simple thank you response
- requesting a clearer brief from the user
- non-public, low-risk DM response

Requires operator approval:

- post/story/reel sharing
- commission signal
- price/delivery/payment discussion
- Content bordering on NSFW/spicy
- account actions such as follow/block/report
- account bio/settings change
- controversial, offensive or legal risk content

## 8. Role-Based Access Control

### Manager

Authority:

- Can read raw DM/comment records.
- Prompt injection filters.
- Classifies intent.
- Creates `payload.brief`.
- Determines the need for `approval`.
- Prepares jobs for Artist or Executor.

Forbidden:

- Does not make public action on Instagram.
- Does not produce images.
- Does not skip Executor approval.

### Artist

Authority:

- Only sees the cleared `payload.brief`.
- Selects prompt/model/LoRA/resolution.
- Produces visuals.
- Writes file paths into `payload.assets`.
- Adds generation metadata to `payload.generation`.

Forbidden:

- Does not read raw DM/comment text.
- Does not touch Instagram.
- Does not produce Caption/DM strategy.

### Executor

Authority:

- Only runs approved jobs.
- Uses ready-made `payload.text_content` and `payload.assets`.
- Applies external actions such as post/story/DM/comment.
- Writes the result URL/id information to the job.

Forbidden:

- Raw DM/comment does not comment.
- It does not produce strategies on its own.
- Does not perform public action without approval.
- `approval.pending` does not touch the job.

### Dispatcher

Dispatcher is not an agent; The system is the kernel/traffic cop.

Task:

- Tracks folders.
- Validates JSON schema.
- Moves jobs to the next stage.
- Manages atomic move / lock.
- Manages timeout and retry.
- Triggers Incident Protocol in case of error.

Forbidden:

- Doesn't comment like LLM.
- Does not make content decisions.
- It does not produce the Approval decision itself.

## 9. Raw Input Isolation

Raw DM/comment text is not directly embedded in the job file.

Correct usage:

```json
"payload": {
  "raw_input_ref": "raw_inputs/ig_dm_12345.json",
  "brief": {
    "character": "...",
    "scene": "...",
    "style": "..."
  }
}
```

`raw_inputs/` access:

- Manager: can read
- Dispatcher: visible for transport/verification
- Artist: cannot read
- Executor: cannot read

## 10. Lock and Atomic Move

Two agents cannot touch the same job at the same time.

Rules:

1. While taking a job, the agent first moves `pending/` → `processing/` with atomic rename.
2. It creates `locks/<job_id>.lock` before starting the process.
3. When the job is completed, the lock is deleted.
4. `updated_at` is updated every time the state changes.
5. If there is a timeout, Dispatcher moves the job to the `failed/` folder.

Lock file example:

```json
{
  "job_id": "ST-20260508-035300-A7K2",
  "locked_by": "Artist",
  "locked_at": "2026-05-08T00:54:00Z",
  "expires_at": "2026-05-08T01:24:00Z"
}
```

## 11. Logging Standard

Each agent adds to the `logs` field in the job.

Example:

```json
{
  "at": "2026-05-08T00:54:12Z",
  "agent": "Manager",
  "event": "classified_request",
  "message": "DM classified as IMAGE_GENERATION request",
  "safe": true
}
```

The following are not kept in logs:

- password
- API key
- private token
- full raw DM content
- unnecessary personal data

## 12. Risk Flags

Example `risk.flags` values:

- `prompt_injection`
- `system_exfiltration_request`
- `approval_bypass_attempt`
- `commission_signal`
- `nsfw_boundary`
- `harassment`
- `spam`
- `copyright_character`
- `minor_or_age_ambiguous`
- `platform_policy_risk`

If there is a high risk flag, the job is automatically moved to the `needs_approval/` folder.

## 13. Minimal Examples

### Simple DM Reply

```json
{
  "schema_version": "jqp.v1",
  "job_id": "ST-20260508-040000-HI01",
  "priority": "low",
  "type": "DM_REPLY",
  "status": "pending",
  "agent_flow": ["Manager", "Executor"],
  "current_stage": "Executor",
  "stages": {
    "Manager": "completed",
    "Executor": "pending"
  },
  "metadata": {
    "source": "instagram_dm",
    "source_id": "ig_dm_hello_1",
    "created_at": "2026-05-08T01:00:00Z",
    "updated_at": "2026-05-08T01:00:00Z",
    "attempts": 0,
    "max_attempts": 3
  },
  "approval": {
    "required": false,
    "status": "auto_approved",
    "approved_by": "ManagerPolicy",
    "approved_at": "2026-05-08T01:00:00Z",
    "reason": "low_risk_greeting"
  },
  "payload": {
    "raw_input_ref": "raw_inputs/ig_dm_hello_1.json",
    "brief": {},
    "generation": {},
    "assets": [],
    "text_content": "Hey, welcome. If you have a request idea, send character + scene + vibe.",
    "publish_target": "dm:ig_user_123"
  },
  "risk": {
    "flags": [],
    "notes": ""
  },
  "logs": []
}
```

### Visual Production Work

```json
{
  "schema_version": "jqp.v1",
  "job_id": "ST-20260508-040500-IMG1",
  "priority": "medium",
  "type": "IMAGE_GENERATION",
  "status": "pending",
  "agent_flow": ["Manager", "Artist", "Executor"],
  "current_stage": "Artist",
  "stages": {
    "Manager": "completed",
    "Artist": "pending",
    "Executor": "blocked"
  },
  "metadata": {
    "source": "instagram_dm",
    "source_id": "ig_dm_req_88",
    "created_at": "2026-05-08T01:05:00Z",
    "updated_at": "2026-05-08T01:05:00Z",
    "attempts": 0,
    "max_attempts": 3
  },
  "approval": {
    "required": true,
    "status": "pending",
    "approved_by": null,
    "approved_at": null,
    "reason": "public_post_candidate"
  },
  "payload": {
    "raw_input_ref": "raw_inputs/ig_dm_req_88.json",
    "brief": {
      "character": "elf swordswoman",
      "scene": "snowy mountain shrine",
      "style": "anime illustration",
      "mood": "dramatic, cinematic"
    },
    "generation": {},
    "assets": [],
    "text_content": "",
    "publish_target": null
  },
  "risk": {
    "flags": [],
    "notes": ""
  },
  "logs": []
}
```

## 14. Final Rule

If a job touches the public world, Executor simply asks:

> Is this job approved, are the assets and text ready, is the target clear?

If one of the answers is no, the job will not be run.
