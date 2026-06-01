from __future__ import annotations

import argparse
import json
import os
import random
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol
from zoneinfo import ZoneInfo

from agent_loop import MessageType, paced_delay_seconds

from dispatcher.config import BASE_DIR, QUEUE_DIR
from dispatcher.locks import atomic_write_json
from dispatcher.logger import AuditLogger, scrub_for_log
from executor.browser_fallback import BrowserFallbackAdapter, BrowserInboxThread, BrowserThreadMessage
from operator_notify import notify_dm_arrival
from conversation_layer import detect_language, pre_image_ack_text, revision_ack_text
from style_selection import attach_style_selection, style_selection_ack_text, style_selection_enabled

from .adapter import build_job_from_message, stable_hash, write_incoming_job
from .cancellation import cancel_active_image_request, looks_like_cancel_request
from .dm_buffer import DMMessage, build_dm_buffer, build_job_from_dm_buffer
from .quota import DailyImageQuota
from .revision import apply_prompt_revision, has_revision_cue, looks_prompt_revision_request

DEFAULT_STATE_PATH = BASE_DIR / "logs" / "runtime" / "dm_ingest_state.json"
DEFAULT_TZ = "Europe/Istanbul"
FAST_REQUEST_LABELS_ENV = "VESPER_FAST_DM_REQUEST_LABELS"
FAST_REQUEST_DELAY_ENV = "VESPER_FAST_DM_REQUEST_DELAY_SECONDS"
FAST_REQUEST_DEFAULT_RANGE = (5, 10)


def _norm_label(value: str | None) -> str:
    return " ".join(str(value or "").casefold().split())


def _env_label_set(*names: str) -> set[str]:
    labels: set[str] = set()
    for name in names:
        for item in os.environ.get(name, "").split(","):
            clean = _norm_label(item)
            if clean:
                labels.add(clean)
    return labels


def _parse_delay_range(value: str | None, default: tuple[int, int] = FAST_REQUEST_DEFAULT_RANGE) -> tuple[int, int]:
    if not value:
        return default
    normalized = value.replace("-", ",")
    parts = [part.strip() for part in normalized.split(",") if part.strip()]
    if len(parts) != 2:
        return default
    try:
        lo, hi = int(parts[0]), int(parts[1])
    except ValueError:
        return default
    if lo < 0 or hi < lo:
        return default
    return lo, hi


def _fast_request_delay_seconds(thread_label: str | None) -> int | None:
    labels = _env_label_set(FAST_REQUEST_LABELS_ENV, "VESPER_MAIN_INSTAGRAM_LABELS")
    if not labels or _norm_label(thread_label) not in labels:
        return None
    lo, hi = _parse_delay_range(os.environ.get(FAST_REQUEST_DELAY_ENV))
    return random.randint(lo, hi)




def _requests_different_style(text: str) -> bool:
    lower = _norm_label(text)
    if any(token in lower for token in [
        "different style", "a different style", "other style", "change style",
        "choose style", "pick style", "select style", "style choose",
        "another style", "pick another style", "select another style",
        "select a different style", "new style", "restyle", "reroll the style",
    ]):
        return True
    return bool(
        re.search(r"\bstyle\s+(?:again\s+|re-?select\s+|select\s+again|pick\s+again)", lower)
        or re.search(r"\b(?:pick|select|choose)\s+(?:the\s+)?style\s+again", lower)
    )


def _looks_style_variation_request(text: str) -> bool:
    lower = _norm_label(text)
    return has_revision_cue(text) and _requests_different_style(text) and (
        any(token in lower for token in ["same visual", "same picture", "same image", "same prompt"])
        or _looks_bare_style_revision_request(text)
    )


def _looks_bare_style_revision_request(text: str) -> bool:
    lower = _norm_label(text)
    if not _requests_different_style(lower):
        return False
    # Follow-up DMs often omit “same image” because the post-image prompt already
    # asked for revisions. Treat short style-only commands as revisions instead
    # of new image briefs.
    visual_subject_tokens = [
        "woman", "girl", "female", "male", "man", "boy", "room", "subway",
        "metro", "street", "bed", "hair", "skirt", "dress", "sweater",
        "jacket", "shirt", "character",
    ]
    return len(lower) <= 160 and not any(token in lower for token in visual_subject_tokens)


def _latest_previous_production_job(queue_dir: Path, requester_label: str) -> dict | None:
    requester_hash = stable_hash(requester_label)
    candidates: list[Path] = []
    for state in ["posted", "ready", "generated", "pending"]:
        directory = queue_dir / state
        if directory.exists():
            candidates.extend(directory.glob("*.json"))
    for path in sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if job.get("intended_action") != "production_candidate":
            continue
        dm_text = str((job.get("dm_buffer") or {}).get("text") or "")
        # If an older bug let a bare revision phrase become a normal production
        # job, do not let that bad generic prompt become the source for later
        # revisions. Proper revision jobs carry a revision envelope.
        if not isinstance(job.get("revision"), dict) and (looks_prompt_revision_request(dm_text) or _looks_bare_style_revision_request(dm_text)):
            continue
        delivery = job.get("delivery") if isinstance(job.get("delivery"), dict) else {}
        source = job.get("source") if isinstance(job.get("source"), dict) else {}
        thread = source.get("browser_thread") if isinstance(source.get("browser_thread"), dict) else {}
        if (
            job.get("requester_id_hash") == requester_hash
            or _norm_label(delivery.get("target_label")) == _norm_label(requester_label)
            or _norm_label(thread.get("label")) == _norm_label(requester_label)
        ):
            return job
    return None


def _brief_text_from_job(job: dict) -> str:
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    brief = payload.get("sanitized_brief") if isinstance(payload.get("sanitized_brief"), dict) else {}
    # Revision jobs keep the incoming revision text in dm_buffer; for follow-up
    # revisions we need the underlying visual brief instead of phrases like
    # “same image in another style”.
    if isinstance(job.get("revision"), dict):
        for key in ["dynamic_context", "summary"]:
            if brief.get(key):
                return str(brief[key]).strip()
    dm_buffer = job.get("dm_buffer") if isinstance(job.get("dm_buffer"), dict) else {}
    if dm_buffer.get("text"):
        return str(dm_buffer["text"]).strip()
    for key in ["dynamic_context", "summary"]:
        if brief.get(key):
            return str(brief[key]).strip()
    return ""


def _style_lora_from_job(job: dict) -> str | None:
    generation = job.get("generation") if isinstance(job.get("generation"), dict) else {}
    assets = generation.get("assets") if isinstance(generation.get("assets"), dict) else {}
    sidecar = assets.get("sidecar")
    if not sidecar:
        return None
    try:
        data = json.loads(Path(str(sidecar)).read_text(encoding="utf-8"))
    except Exception:
        return None
    style = data.get("style_lora") if isinstance(data.get("style_lora"), dict) else {}
    return str(style.get("name") or "").strip() or None




def _prompt_without_leading_lora(prompt: str) -> str:
    return re.sub(r"^\s*<lora:[^>]+>\s*,?\s*", "", str(prompt or "")).strip()


def _generation_prompt_from_job(job: dict) -> dict[str, str]:
    generation = job.get("generation") if isinstance(job.get("generation"), dict) else {}
    assets = generation.get("assets") if isinstance(generation.get("assets"), dict) else {}
    sidecar = assets.get("sidecar")
    if not sidecar:
        return {}
    try:
        data = json.loads(Path(str(sidecar)).read_text(encoding="utf-8"))
    except Exception:
        return {}
    result: dict[str, str] = {}
    prompt = _prompt_without_leading_lora(str(data.get("prompt") or ""))
    if prompt:
        result["reuse_positive_prompt"] = prompt
    negative = str(data.get("negative_prompt") or "").strip()
    if negative:
        result["reuse_negative_prompt"] = negative
    return result


def _build_style_variation_job(
    *,
    buffered_text: str,
    requester_label: str,
    message_ref: str,
    queue_dir: Path,
    quota: DailyImageQuota,
    record_quota: bool,
) -> dict | None:
    if not _looks_style_variation_request(buffered_text):
        return None
    previous = _latest_previous_production_job(queue_dir, requester_label)
    if previous is None:
        return None
    previous_brief = _brief_text_from_job(previous)
    if not previous_brief:
        return None
    decision = quota.decision(requester_label)
    if not decision.allowed:
        job = build_job_from_message(buffered_text, source_type="instagram_dm_browser", requester_id=requester_label, message_id=message_ref)
        job["intended_action"] = "triage"
        job["requires_human_approval"] = True
        job["approval_reason"] = decision.reason
        job["quota"] = decision.__dict__
        job.setdefault("triage", {})["assigned_action"] = "triage"
        job["triage"]["approval_reason"] = decision.reason
        return job
    job = build_job_from_message(previous_brief, source_type="instagram_dm_browser", requester_id=requester_label, message_id=message_ref)
    if record_quota:
        quota_after = quota.record_accepted(requester_label, job_id=str(job.get("job_id")))
    else:
        quota_after = decision
    job["intended_action"] = "production_candidate"
    job["requires_human_approval"] = False
    job["approval_reason"] = None
    job["quota"] = quota_after.__dict__
    job.setdefault("triage", {})["assigned_action"] = "production_candidate"
    job["triage"]["style_variation_request"] = True
    job["revision"] = {
        "kind": "same_prompt_different_style",
        "requested_text": buffered_text,
        "source_job_id": previous.get("job_id"),
        "source_style_lora": _style_lora_from_job(previous),
    }
    generation_options = job.setdefault("generation_options", {})
    if job["revision"].get("source_style_lora"):
        generation_options["avoid_style_lora_names"] = [job["revision"]["source_style_lora"]]
    generation_options.update(_generation_prompt_from_job(previous))
    base_prompt = generation_options.get("reuse_positive_prompt")
    if base_prompt:
        prompt_revision = apply_prompt_revision(str(base_prompt), buffered_text)
        if prompt_revision is not None:
            generation_options["reuse_positive_prompt"] = prompt_revision.patched_positive_prompt
            job["revision"]["applied_changes"] = prompt_revision.applied_changes
            job["revision"]["prompt_revision_kind"] = prompt_revision.kind
    return job



def _build_prompt_revision_job(
    *,
    buffered_text: str,
    requester_label: str,
    message_ref: str,
    queue_dir: Path,
    quota: DailyImageQuota,
    record_quota: bool,
) -> dict | None:
    if not looks_prompt_revision_request(buffered_text):
        return None
    previous = _latest_previous_production_job(queue_dir, requester_label)
    if previous is None:
        return None
    previous_brief = _brief_text_from_job(previous)
    prompt_options = _generation_prompt_from_job(previous)
    base_prompt = prompt_options.get("reuse_positive_prompt")
    if not previous_brief or not base_prompt:
        return None
    revision = apply_prompt_revision(base_prompt, buffered_text)
    if revision is None:
        return None
    decision = quota.decision(requester_label)
    if not decision.allowed:
        job = build_job_from_message(buffered_text, source_type="instagram_dm_browser", requester_id=requester_label, message_id=message_ref)
        job["intended_action"] = "triage"
        job["requires_human_approval"] = True
        job["approval_reason"] = decision.reason
        job["quota"] = decision.__dict__
        job.setdefault("triage", {})["assigned_action"] = "triage"
        job["triage"]["approval_reason"] = decision.reason
        return job
    job = build_job_from_message(previous_brief, source_type="instagram_dm_browser", requester_id=requester_label, message_id=message_ref)
    if record_quota:
        quota_after = quota.record_accepted(requester_label, job_id=str(job.get("job_id")))
    else:
        quota_after = decision
    job["intended_action"] = "production_candidate"
    job["requires_human_approval"] = False
    job["approval_reason"] = None
    job["quota"] = quota_after.__dict__
    job.setdefault("triage", {})["assigned_action"] = "production_candidate"
    job["triage"]["prompt_revision_request"] = True
    source_style = _style_lora_from_job(previous)
    job["revision"] = {
        "kind": revision.kind,
        "requested_text": buffered_text,
        "source_job_id": previous.get("job_id"),
        "source_style_lora": source_style,
        "applied_changes": revision.applied_changes,
    }
    generation_options = job.setdefault("generation_options", {})
    generation_options.update(prompt_options)
    generation_options["reuse_positive_prompt"] = revision.patched_positive_prompt
    if source_style:
        if _requests_different_style(buffered_text):
            generation_options["avoid_style_lora_names"] = [source_style]
            job["revision"]["style_change_requested"] = True
        else:
            generation_options["force_style_lora_name"] = source_style
    return job



def _parse_delay_seconds_setting(value: str | None, default: tuple[int, int]) -> int:
    lo, hi = _parse_delay_range(value, default)
    return random.randint(lo, hi)


def _dm_reply_delay_seconds(job: dict, thread_label: str | None, request_delay_seconds: int | None) -> tuple[int, str]:
    if request_delay_seconds is not None:
        return max(0, request_delay_seconds), "explicit_override"
    reply = job.get("reply") if isinstance(job.get("reply"), dict) else {}
    reply_type = str(reply.get("reply_type") or job.get("triage", {}).get("reply_type") or "")
    if reply_type == "thanks_reply":
        if _norm_label(thread_label) in _env_label_set(FAST_REQUEST_LABELS_ENV, "VESPER_MAIN_INSTAGRAM_LABELS"):
            return _parse_delay_seconds_setting(os.environ.get("VESPER_FAST_THANKS_REPLY_DELAY_SECONDS"), (30, 60)), "fast_thanks_reply_label"
        return _parse_delay_seconds_setting(os.environ.get("VESPER_THANKS_REPLY_DELAY_SECONDS"), (180, 600)), "thanks_reply_pacing"
    if (fast_delay := _fast_request_delay_seconds(thread_label)) is not None:
        return fast_delay, "fast_dm_request_label"
    return paced_delay_seconds(MessageType.CASUAL), "default_pacing"

def _messages_do_not_match_preview(messages: list[BrowserThreadMessage], preview: str) -> bool:
    clean = [m.text.strip() for m in messages if m.text and m.text.strip()]
    preview = (preview or "").strip()
    if not clean or not preview:
        return False
    joined = " ".join(clean).strip().casefold()
    preview_lower = preview.casefold()
    # Fail closed: if the visible inbox preview is not present in the opened
    # thread text, we probably read sidebar/stale/wrong-thread content. Use the
    # preview only instead of allowing cross-thread prompt leakage.
    return preview_lower not in joined

def _looks_non_request_preview(text: str) -> bool:
    lower = (text or "").strip().casefold()
    if not lower:
        return False
    if lower.startswith("you:") or lower.startswith("you sent"):
        return True
    if " sent an attachment" in lower or " sent a photo" in lower or 'sent a sticker' in lower:
        return True
    if lower in {"audio call ended", "you missed an audio call", "message..."}:
        return True
    return False


class DMReadAdapter(Protocol):
    def list_dm_threads(self, *, limit: int = 5) -> list[BrowserInboxThread]: ...

    def read_thread_messages(self, *, thread_index: int = 0, limit: int = 20, thread_label: str | None = None) -> list[BrowserThreadMessage]: ...


@dataclass(frozen=True)
class DMEvent:
    """A cheap inbox signal: there is a DM candidate, but no intent was parsed yet."""

    list_index: int
    read_index: int
    thread: BrowserInboxThread


@dataclass(frozen=True)
class IngestResult:
    created_jobs: int
    skipped_threads: int
    processed_message_ids: list[str]
    job_paths: list[str]
    dry_run: bool = False


def detect_dm_events(
    adapter: DMReadAdapter,
    *,
    thread_limit: int = 5,
    unread_only: bool = True,
    allowlist_labels: set[str] | None = None,
) -> tuple[list[DMEvent], int]:
    'Return DM yes/no candidates without opening threads or running triage.\n\n    This is intentionally dumb: it only checks inbox metadata that is already\n    visible in the thread list (unread flag, allowlist and obvious self/attachment\n    noise). Expensive/semantic work starts only when at least one event exists.'
    normalized_allowlist = {_norm_label(label) for label in allowlist_labels or set() if _norm_label(label)}
    skipped = 0
    events: list[DMEvent] = []
    threads = adapter.list_dm_threads(limit=thread_limit)
    for thread_index, thread in enumerate(threads):
        if normalized_allowlist and _norm_label(thread.label) not in normalized_allowlist:
            skipped += 1
            continue
        if unread_only and not thread.unread:
            skipped += 1
            continue
        if _looks_non_request_preview(thread.text_preview):
            skipped += 1
            continue
        read_index = thread.dom_index if thread.dom_index is not None else thread_index
        events.append(DMEvent(list_index=thread_index, read_index=read_index, thread=thread))
    return events, skipped


def _norm_message_match(value: str | None) -> str:
    return " ".join(str(value or "").split()).casefold()


def _looks_like_own_automation_text(text: str | None) -> bool:
    lower = _norm_message_match(text)
    if not lower:
        return False
    own_prefixes = [
        "noted. i am updating the same image with your requested change.",
        "got it -- i'm revising the image based on that change.",
        "got it - i'm revising the image based on that change.",
        "understood. i'll revise the existing image around that detail.",
        "okay, i'll use the previous image as the base and revise it in that direction.",
        "noted. i'm revising the same image with your requested change.",
        "visual ready",
        "nice stage idea; i am preparing the image now",
        "nice scene idea; I'm preparing the visual now",
        "nice scene idea; i'm preparing the visual now",
        "nice idea -- i'm working on it now",
        "nice idea - i'm working on it now",
        "got it. i'm turning this into an image now",
        "ok, i canceled your request",
        "okay, i cancelled your request",
        "sorry, preparing your image is taking longer than expected",
        "sorry, image preparation took longer than expected",
    ]
    return any(lower.startswith(prefix) for prefix in own_prefixes)


def _new_messages_count(preview: str | None) -> int | None:
    match = re.fullmatch(r"\s*(\d+)\s+new messages?\s*", str(preview or ""), flags=re.I)
    if not match:
        return None
    try:
        return max(1, min(10, int(match.group(1))))
    except ValueError:
        return None


def _anchored_messages_from_preview(
    adapter: DMReadAdapter,
    event: DMEvent,
    *,
    message_limit: int,
) -> list[BrowserThreadMessage]:
    "Use inbox preview as an anchor, but recover the full opened DM when safe.\n\n    Instagram's inbox row truncates long messages, so treating text_preview as the\n    whole DM silently cuts production briefs. Opening a thread can contain stale\n    history/sidebar noise, so we only trust opened text when a message clearly\n    starts with the visible preview. Otherwise we fail closed to the preview."
    preview = event.thread.text_preview or ""
    fallback = [BrowserThreadMessage(sender_hint=None, text=preview)] if preview else []
    if not preview:
        try:
            return adapter.read_thread_messages(thread_index=event.read_index, limit=message_limit, thread_label=event.thread.label)
        except TypeError:
            return adapter.read_thread_messages(thread_index=event.read_index, limit=message_limit)

    preview_norm = _norm_message_match(preview)
    new_count = _new_messages_count(preview)
    if new_count is not None:
        try:
            try:
                opened = adapter.read_thread_messages(thread_index=event.read_index, limit=max(message_limit, new_count + 8), thread_label=event.thread.label)
            except TypeError:
                opened = adapter.read_thread_messages(thread_index=event.read_index, limit=max(message_limit, new_count + 8))
        except Exception:
            return fallback
        meaningful = [
            msg for msg in opened
            if msg.text
            and _norm_label(msg.text) not in {"message...", "new messages", "new message", "seen", "seen yesterday"}
            and not _looks_like_own_automation_text(msg.text)
        ]
        # Instagram collapses the sidebar preview to “N new messages”; only trust
        # opened bubbles when the browser adapter extracted them from the opened
        # conversation's main region. Body fallback can include the DM sidebar and
        # has caused cross-thread contamination in live runs.
        if any(isinstance(msg.raw, dict) and msg.raw.get("scope") == "body_fallback" for msg in meaningful):
            return []
        # Use only the final N meaningful bubbles to avoid reprocessing stale history.
        return meaningful[-new_count:] if meaningful else []

    # Very short previews are poor anchors and don't need truncation recovery.
    if len(preview_norm) < 40:
        return fallback

    try:
        try:
            opened = adapter.read_thread_messages(thread_index=event.read_index, limit=message_limit, thread_label=event.thread.label)
        except TypeError:
            opened = adapter.read_thread_messages(thread_index=event.read_index, limit=message_limit)
    except Exception:
        return fallback

    best: BrowserThreadMessage | None = None
    best_len = 0
    for msg in opened:
        text_norm = _norm_message_match(msg.text)
        if not text_norm:
            continue
        if text_norm.startswith(preview_norm) or preview_norm.startswith(text_norm):
            current_len = len(str(msg.text or ""))
            if current_len > best_len:
                best = msg
                best_len = current_len

    if best is not None and len(str(best.text or "")) > len(preview):
        return [best]
    return fallback


class DMIngestState:
    def __init__(self, path: Path = DEFAULT_STATE_PATH):
        self.path = path

    def _load(self) -> dict:
        if not self.path.exists():
            return {"processed_message_ids": []}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"processed_message_ids": []}
        return data if isinstance(data, dict) else {"processed_message_ids": []}

    def processed_ids(self) -> set[str]:
        data = self._load()
        values = data.get("processed_message_ids", [])
        return {str(v) for v in values if v}

    def mark_processed(self, ids: list[str]) -> None:
        data = self._load()
        existing = [str(v) for v in data.get("processed_message_ids", []) if v]
        seen = set(existing)
        for msg_id in ids:
            if msg_id not in seen:
                existing.append(msg_id)
                seen.add(msg_id)
        # Keep state bounded. Old detailed dedupe can later move to sqlite if needed.
        data["processed_message_ids"] = existing[-5000:]
        data["updated_at"] = datetime.now(ZoneInfo(DEFAULT_TZ)).isoformat(timespec="seconds")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(self.path, data)


def _message_id(thread: BrowserInboxThread, msg: BrowserThreadMessage, *, ordinal: int) -> str:
    # DOM/thread ordinal can shift when Instagram inserts UI rows. Keep dedupe
    # stable by anchoring on the visible requester label and message text.
    source = f"{thread.label or thread.thread_id}:{msg.text}"
    return "browser-msg-" + stable_hash(source)


def _thread_messages_to_dm_messages(
    thread: BrowserInboxThread,
    messages: list[BrowserThreadMessage],
    *,
    now: datetime,
) -> list[DMMessage]:
    sender = thread.label or thread.thread_id or "unknown-instagram-user"
    converted: list[DMMessage] = []
    for idx, msg in enumerate(messages):
        text = " ".join(str(msg.text).split())
        if not text or _looks_like_own_automation_text(text):
            continue
        converted.append(
            DMMessage(
                text=text,
                sender_id=sender,
                message_id=_message_id(thread, msg, ordinal=idx),
                received_at=now,
                from_self=False,
            )
        )
    return converted


def ingest_once(
    *,
    adapter: DMReadAdapter | None = None,
    queue_dir: Path = QUEUE_DIR,
    state: DMIngestState | None = None,
    quota: DailyImageQuota | None = None,
    audit: AuditLogger | None = None,
    thread_limit: int = 5,
    message_limit: int = 20,
    unread_only: bool = True,
    dry_run: bool = False,
    record_quota: bool = True,
    request_delay_seconds: int | None = None,
    allowlist_labels: set[str] | None = None,
) -> IngestResult:
    'Read DM threads, apply buffer+quota policy, and create incoming jobs.\n\n    This is ingest-only. It does not generate images, send DMs, or publish posts.'
    adapter = adapter or BrowserFallbackAdapter(headless=True)
    state = state or DMIngestState()
    quota = quota or DailyImageQuota()
    audit = audit or AuditLogger(queue_dir.parent / "logs" / "audit")
    now = datetime.now(ZoneInfo(DEFAULT_TZ))
    processed = state.processed_ids()
    newly_processed: list[str] = []
    job_paths: list[str] = []
    events, skipped = detect_dm_events(
        adapter,
        thread_limit=thread_limit,
        unread_only=unread_only,
        allowlist_labels=allowlist_labels,
    )

    if not events:
        audit.event("dm_inbox_no_new_events", dry_run=dry_run, thread_limit=thread_limit, unread_only=unread_only)

    for event in events:
        thread = event.thread
        # The inbox preview is the only cheap DOM signal that is known to belong
        # to the selected thread/latest DM. The opened thread body can include
        # sidebar labels/previews or stale history from other threads; using it
        # caused operator notifications to mix names and old messages into the
        # reported DM. Fail closed: when a concrete preview exists, triage exactly
        # that preview instead of opening/merging scraped body text. Multi-message
        # merge can come back later only with sender-scoped bubble extraction.
        messages = _anchored_messages_from_preview(adapter, event, message_limit=message_limit)
        dm_messages = _thread_messages_to_dm_messages(thread, messages, now=now)
        if not dm_messages:
            skipped += 1
            continue
        unprocessed = [msg for msg in dm_messages if msg.message_id not in processed]
        if not unprocessed:
            skipped += 1
            continue
        buffered = build_dm_buffer(unprocessed, requester_id=thread.label, now=now)
        if buffered is None:
            skipped += 1
            continue
        if looks_like_cancel_request(buffered.text):
            language = detect_language(buffered.text)
            cancel_result = cancel_active_image_request(queue_dir=queue_dir, requester_label=thread.label, audit=audit, request_text=buffered.text, language=language)
            if not dry_run and hasattr(adapter, "send_dm_text_to_thread"):
                try:
                    text_result = adapter.send_dm_text_to_thread(
                        thread_label=str(thread.label or ""),
                        message_text=cancel_result.reply_text,
                        dry_run=False,
                        verify_preview=thread.text_preview,
                    )
                    audit.event(
                        "dm_cancel_reply",
                        requester_hash=stable_hash(thread.label),
                        ok=bool(getattr(text_result, "ok", False)),
                        job_id=cancel_result.job_id,
                        provider=getattr(text_result, "provider", None),
                        external_id=getattr(text_result, "external_id", None),
                        error=getattr(text_result, "error", None),
                    )
                except Exception as exc:
                    audit.event("dm_cancel_reply", requester_hash=stable_hash(thread.label), ok=False, job_id=cancel_result.job_id, error=str(exc))
            if not dry_run:
                mark_read_result = None
                if thread.unread and hasattr(adapter, "mark_thread_read"):
                    try:
                        mark_read_result = adapter.mark_thread_read(thread_index=event.read_index, thread_label=thread.label, verify_preview=thread.text_preview)
                    except Exception as exc:
                        mark_read_result = {"ok": False, "error": str(exc)}
                    audit.event("dm_thread_mark_read", thread_label=thread.label, result=scrub_for_log(mark_read_result))
                state.mark_processed(buffered.message_ids)
            newly_processed.extend(buffered.message_ids)
            continue
        style_variation_job = _build_style_variation_job(
            buffered_text=buffered.text,
            requester_label=thread.label,
            message_ref=buffered.message_ref,
            queue_dir=queue_dir,
            quota=quota,
            record_quota=(record_quota and not dry_run),
        )
        prompt_revision_job = None if style_variation_job else _build_prompt_revision_job(
            buffered_text=buffered.text,
            requester_label=thread.label,
            message_ref=buffered.message_ref,
            queue_dir=queue_dir,
            quota=quota,
            record_quota=(record_quota and not dry_run),
        )
        job = style_variation_job or prompt_revision_job or build_job_from_dm_buffer(buffered, quota=quota, record_quota=(record_quota and not dry_run))
        job.setdefault("dm_buffer", {})
        job["dm_buffer"].update({
            "message_ids": buffered.message_ids,
            "message_count": buffered.message_count,
            "text": buffered.text,
            "merged": buffered.message_count > 1,
            "window_source": "recent_requester_messages",
            "language": detect_language(buffered.text),
        })
        job.setdefault("conversation", {})["language"] = detect_language(buffered.text)
        job.setdefault("source", {})["browser_thread"] = {
            "label": thread.label,
            "thread_id": thread.thread_id,
            "dom_index": thread.dom_index,
            "unread": thread.unread,
            "text_preview": thread.text_preview,
        }
        if job.get("intended_action") in {"generate", "production", "production_candidate", "dm_reply"}:
            message_type = MessageType.REQUEST if job.get("intended_action") in {"generate", "production", "production_candidate"} else MessageType.CASUAL
            if message_type == MessageType.CASUAL:
                delay, delay_source = _dm_reply_delay_seconds(job, thread.label, request_delay_seconds)
            elif request_delay_seconds is not None:
                delay = request_delay_seconds
                delay_source = "explicit_override"
            elif (fast_delay := _fast_request_delay_seconds(thread.label)) is not None:
                delay = fast_delay
                delay_source = "fast_dm_request_label"
            else:
                delay = paced_delay_seconds(message_type)
                delay_source = "default_pacing"
            earliest = now + timedelta(seconds=max(0, delay))
            job["delivery"] = {
                "kind": "dm_image_reply" if message_type == MessageType.REQUEST else "dm_text_reply",
                "auto_send": True,
                "target_label": thread.label,
                "thread_id": thread.thread_id,
                "thread_dom_index": thread.dom_index,
                "text_preview": thread.text_preview,
                "delay_seconds": max(0, delay),
                "delay_source": delay_source,
                "earliest_send_at": earliest.isoformat(timespec="seconds"),
                "status": "pending",
                "language": detect_language(buffered.text),
            }
        if style_selection_enabled() and job.get("intended_action") in {"generate", "production", "production_candidate"}:
            attach_style_selection(job)
        audit.event(
            "dm_ingest_candidate",
            requester_hash=stable_hash(thread.label),
            message_count=buffered.message_count,
            intended_action=job.get("intended_action"),
            dry_run=dry_run,
            quota=scrub_for_log(job.get("quota")),
        )
        if (
            not dry_run
            and job.get("intended_action") in {"generate", "production", "production_candidate"}
            and isinstance(job.get("delivery"), dict)
            and job["delivery"].get("kind") == "dm_image_reply"
            and hasattr(adapter, "send_dm_text_to_thread")
        ):
            selection = job.get("style_selection") if isinstance(job.get("style_selection"), dict) else {}
            if selection.get("status") == "pending" and selection.get("url"):
                pre_text = style_selection_ack_text(job)
            else:
                pre_text = revision_ack_text(job) if isinstance(job.get("revision"), dict) else pre_image_ack_text(job)
            try:
                pre_result = adapter.send_dm_text_to_thread(
                    thread_label=str(job["delivery"].get("target_label") or thread.label),
                    message_text=pre_text,
                    dry_run=False,
                    verify_preview=thread.text_preview,
                )
                job.setdefault("conversation", {})["pre_image_ack"] = {
                    "text": pre_text,
                    "ok": bool(getattr(pre_result, "ok", False)),
                    "provider": getattr(pre_result, "provider", None),
                    "external_id": getattr(pre_result, "external_id", None),
                    "error": getattr(pre_result, "error", None),
                    "sent_at": now.isoformat(timespec="seconds") if getattr(pre_result, "ok", False) else None,
                }
                audit.event("conversation_pre_image_ack", job_id=job.get("job_id"), **job["conversation"]["pre_image_ack"])
            except Exception as exc:
                job.setdefault("conversation", {})["pre_image_ack"] = {"text": pre_text, "ok": False, "error": str(exc), "sent_at": None}
                audit.event("conversation_pre_image_ack", job_id=job.get("job_id"), **job["conversation"]["pre_image_ack"])
        if not dry_run:
            notification = notify_dm_arrival(job)
            job["operator_dm_arrival_notification"] = {
                "kind": "dm_arrival",
                "attempted": notification.attempted,
                "ok": notification.ok,
                "target": notification.target,
                "error": notification.error,
                "completed_at": now.isoformat(timespec="seconds"),
            }
            audit.event("operator_notification", job_id=job.get("job_id"), **job["operator_dm_arrival_notification"])
            path = write_incoming_job(job, queue_dir=queue_dir)
            job_paths.append(str(path))
            mark_read_result = None
            if thread.unread and hasattr(adapter, "mark_thread_read"):
                try:
                    mark_read_result = adapter.mark_thread_read(
                        thread_index=event.read_index,
                        thread_label=thread.label,
                        verify_preview=thread.text_preview,
                    )
                except Exception as exc:
                    mark_read_result = {"ok": False, "error": str(exc)}
                job.setdefault("source", {}).setdefault("browser_thread", {})["mark_read"] = mark_read_result
                try:
                    atomic_write_json(path, job)
                except Exception:
                    pass
                audit.event("dm_thread_mark_read", job_id=job.get("job_id"), thread_label=thread.label, result=scrub_for_log(mark_read_result))
            state.mark_processed(buffered.message_ids)
            newly_processed.extend(buffered.message_ids)
        else:
            job_paths.append(f"dry-run:{job.get('job_id')}")
            newly_processed.extend(buffered.message_ids)

    return IngestResult(
        created_jobs=len(job_paths),
        skipped_threads=skipped,
        processed_message_ids=newly_processed,
        job_paths=job_paths,
        dry_run=dry_run,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ingest Instagram DMs into queue/incoming with buffer+quota policy")
    parser.add_argument("--once", action="store_true", help="run one ingest pass")
    parser.add_argument("--thread-limit", type=int, default=5)
    parser.add_argument("--message-limit", type=int, default=20)
    parser.add_argument("--include-read", action="store_true", help="process read threads too; default only unread threads")
    parser.add_argument("--dry-run", action="store_true", help="do not write queue/state/quota")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--allowlist-label", action="append", default=[], help="only ingest DM threads whose visible label matches this value; repeatable")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.once:
        parser.print_help()
        return 0
    adapter = BrowserFallbackAdapter(headless=args.headless)
    result = ingest_once(
        adapter=adapter,
        thread_limit=args.thread_limit,
        message_limit=args.message_limit,
        unread_only=not args.include_read,
        dry_run=args.dry_run,
        allowlist_labels=set(args.allowlist_label),
    )
    print(json.dumps(result.__dict__, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
