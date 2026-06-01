from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable

from .adapter import build_job_from_message, now_iso, stable_hash
from dispatcher.fingerprint import compute_fingerprint
from .reply_policy import decide_non_image_reply
from .quota import DailyImageQuota


@dataclass(frozen=True)
class DMMessage:
    text: str
    sender_id: str
    message_id: str
    received_at: datetime
    from_self: bool = False


@dataclass(frozen=True)
class BufferedDM:
    requester_id: str
    message_ref: str
    text: str
    message_ids: list[str]
    message_count: int


def build_dm_buffer(
    messages: Iterable[DMMessage],
    *,
    requester_id: str,
    now: datetime | None = None,
    window_minutes: int = 10,
    max_messages: int = 4,
    max_chars: int = 1200,
) -> BufferedDM | None:
    """Merge recent consecutive requester messages into one creative brief.

    Instagram users often send a request as 3-4 short DMs. Automation should not
    treat only the final line as the brief. We use the latest requester message
    as anchor and include recent prior requester messages inside a short window.
    """
    ownless = [m for m in messages if not m.from_self and m.sender_id == requester_id and m.text.strip()]
    if not ownless:
        return None
    ordered = sorted(ownless, key=lambda m: m.received_at)
    anchor = ordered[-1]
    now = now or anchor.received_at
    cutoff = now - timedelta(minutes=window_minutes)
    selected = [m for m in ordered if m.received_at >= cutoff][-max_messages:]
    parts: list[str] = []
    ids: list[str] = []
    total = 0
    for msg in selected:
        text = " ".join(msg.text.split())
        if not text:
            continue
        remaining = max_chars - total
        if remaining <= 0:
            break
        if len(text) > remaining:
            text = text[:remaining].rstrip() + "…"
        parts.append(text)
        ids.append(msg.message_id)
        total += len(text) + 1
    if not parts:
        return None
    return BufferedDM(
        requester_id=requester_id,
        message_ref="buffer:" + "+".join(ids),
        text="\n".join(parts),
        message_ids=ids,
        message_count=len(ids),
    )


def build_job_from_dm_buffer(
    buffered: BufferedDM,
    *,
    source_type: str = "instagram_dm_browser",
    quota: DailyImageQuota | None = None,
    record_quota: bool = False,
) -> dict:
    job = build_job_from_message(
        buffered.text,
        source_type=source_type,
        requester_id=buffered.requester_id,
        message_id=buffered.message_ref,
    )
    job.setdefault("dm_buffer", {})
    job["dm_buffer"].update(
        {
            "message_ids": buffered.message_ids,
            "message_count": buffered.message_count,
            "text": buffered.text,
            "merged": buffered.message_count > 1,
            "window_source": "recent_requester_messages",
        }
    )

    if job.get("intended_action") not in {"generate", "production", "production_candidate", "quarantine", "triage"}:
        decision = decide_non_image_reply(buffered.text)
        if decision.should_reply and decision.reply_text:
            created = now_iso()
            job.update({
                "status": "incoming",
                "created_at": job.get("created_at") or created,
                "updated_at": created,
                "intended_action": "dm_reply",
                "requires_human_approval": decision.requires_review,
                "approval_reason": decision.reason,
                "reply": {
                    "reply_text": decision.reply_text,
                    "reply_type": decision.reply_type,
                    "requires_review": decision.requires_review,
                    "reason": decision.reason,
                    "language": decision.language,
                },
                "conversation": {"language": decision.language},
            })
            job.setdefault("triage", {})["assigned_action"] = "dm_reply"
            job["triage"]["reply_type"] = decision.reply_type
            job["dispatcher"] = {"fingerprint": {"algo": "sha256", "value": compute_fingerprint(job)}}
        else:
            job.update({
                "intended_action": "triage" if decision.requires_review else "no_reply",
                "requires_human_approval": decision.requires_review,
                "approval_reason": decision.reason,
                "reply": {
                    "reply_text": None,
                    "reply_type": decision.reply_type,
                    "requires_review": decision.requires_review,
                    "reason": decision.reason,
                    "language": decision.language,
                },
                "conversation": {"language": decision.language},
            })
            job.setdefault("triage", {})["assigned_action"] = job["intended_action"]
            job["triage"]["reply_type"] = decision.reply_type
            job["dispatcher"] = {"fingerprint": {"algo": "sha256", "value": compute_fingerprint(job)}}

    if quota is not None and job.get("intended_action") in {"generate", "production", "production_candidate"}:
        decision = quota.decision(buffered.requester_id)
        job["quota"] = decision.__dict__
        if not decision.allowed:
            job["intended_action"] = "triage"
            job["requires_human_approval"] = True
            job["approval_reason"] = decision.reason
            job.setdefault("triage", {})["assigned_action"] = "triage"
            job["triage"]["requires_human_approval"] = True
            job["triage"]["approval_reason"] = decision.reason
            job["triage"].setdefault("security_flags", []).append(decision.reason)
        elif record_quota:
            after = quota.record_accepted(buffered.requester_id, job_id=str(job.get("job_id")))
            job["quota"] = after.__dict__
    return job
