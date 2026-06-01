from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from artist.adapter import API_BASE
from dispatcher.config import QUEUE_DIR
from dispatcher.locks import atomic_write_json, file_lock, move_atomic
from dispatcher.logger import AuditLogger, now_iso
from dispatcher.state_machine import assert_transition

from .adapter import stable_hash
from conversation_layer import detect_language, normalize_language


CANCELLED_REPLY_TEXTS = {
    "en": "Okay, I cancelled your request. If you have another request, feel free to send it.",
    "tr": "Tamam, isteğinizi iptal ettim. Başka bir isteğiniz varsa söyleyebilirsiniz.",
}
NO_ACTIVE_CANCEL_REPLY_TEXTS = {
    "en": "I couldn’t find an active request to cancel.",
    "tr": "İptal edilecek aktif bir isteğinizi bulamadım.",
}
ALREADY_COMPLETED_CANCEL_REPLY_TEXTS = {
    "en": "Your request already seems to be completed, so I couldn’t cancel it.",
    "tr": "İsteğiniz zaten tamamlanmış görünüyor, bu yüzden iptal edemedim.",
}
# Backward-compatible defaults: English is the system default.
CANCELLED_REPLY_TEXT = CANCELLED_REPLY_TEXTS["en"]
NO_ACTIVE_CANCEL_REPLY_TEXT = NO_ACTIVE_CANCEL_REPLY_TEXTS["en"]
ALREADY_COMPLETED_CANCEL_REPLY_TEXT = ALREADY_COMPLETED_CANCEL_REPLY_TEXTS["en"]


def cancelled_reply_text(language: str | None = None) -> str:
    return CANCELLED_REPLY_TEXTS[normalize_language(language)]


def no_active_cancel_reply_text(language: str | None = None) -> str:
    return NO_ACTIVE_CANCEL_REPLY_TEXTS[normalize_language(language)]

CANCEL_INTENT_REASONS = [
    "iptal",
    "vazgeçtim",
    "vazgectim",
    "durdur",
    "stop",
    "cancel",
    "abort",
]
ACTIVE_IMAGE_STATES = ["incoming", "pending", "processing", "generated", "safety_check", "captioning", "ready", "scheduled", "posting", "needs_approval", "needs_review"]
RACEY_STATES = {"processing", "captioning", "posting"}


@dataclass(frozen=True)
class CancellationResult:
    ok: bool
    reply_text: str
    job_id: str | None = None
    state: str | None = None
    interrupt_attempted: bool = False
    interrupt_ok: bool | None = None
    reason: str | None = None


def looks_like_cancel_request(text: str) -> bool:
    lower = " ".join(str(text or "").casefold().split())
    return bool(lower) and any(token in lower for token in CANCEL_INTENT_REASONS)


def _norm_label(value: str | None) -> str:
    return " ".join(str(value or "").casefold().split())


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _is_image_job(job: dict) -> bool:
    delivery = job.get("delivery") if isinstance(job.get("delivery"), dict) else {}
    intended = str(job.get("intended_action") or "")
    return intended in {"generate", "production", "production_candidate"} or delivery.get("kind") == "dm_image_reply"


def _belongs_to_requester(job: dict, requester_label: str) -> bool:
    requester_hash = stable_hash(requester_label)
    delivery = job.get("delivery") if isinstance(job.get("delivery"), dict) else {}
    source = job.get("source") if isinstance(job.get("source"), dict) else {}
    thread = source.get("browser_thread") if isinstance(source.get("browser_thread"), dict) else {}
    return (
        job.get("requester_id_hash") == requester_hash
        or _norm_label(delivery.get("target_label")) == _norm_label(requester_label)
        or _norm_label(thread.get("label")) == _norm_label(requester_label)
    )


def _find_active_job(queue_dir: Path, requester_label: str) -> tuple[Path, str, dict] | None:
    candidates: list[tuple[float, Path, str, dict]] = []
    for state in ACTIVE_IMAGE_STATES:
        directory = queue_dir / state
        if not directory.exists():
            continue
        for path in directory.glob("*.json"):
            job = _read_json(path)
            if not job or job.get("status") != state or not _is_image_job(job):
                continue
            if not _belongs_to_requester(job, requester_label):
                continue
            if isinstance(job.get("cancellation"), dict) and job["cancellation"].get("status") in {"cancelled", "cancel_requested"}:
                continue
            candidates.append((path.stat().st_mtime, path, state, job))
    if not candidates:
        return None
    _mtime, path, state, job = sorted(candidates, key=lambda item: item[0], reverse=True)[0]
    return path, state, job


def _interrupt_auto1111() -> bool:
    try:
        req = urllib.request.Request(API_BASE + "/sdapi/v1/interrupt", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5):
            return True
    except Exception:
        return False


def _mark_cancelled(queue_dir: Path, path: Path, job: dict, src: str, requester_label: str, *, racey: bool, language: str) -> tuple[Path, bool, bool | None]:
    now = now_iso()
    cancel = job.setdefault("cancellation", {})
    cancel.update({
        "requested_by_label": requester_label,
        "requested_by_hash": stable_hash(requester_label),
        "requested_at": now,
        "reply_text": cancelled_reply_text(language),
        "language": language,
    })
    if isinstance(job.get("delivery"), dict):
        job["delivery"]["status"] = "cancelled"
        job["delivery"]["cancelled_at"] = now
        job["delivery"]["suppress_send"] = True

    interrupt_attempted = src == "processing"
    interrupt_ok = _interrupt_auto1111() if interrupt_attempted else None
    cancel["interrupt_attempted"] = interrupt_attempted
    cancel["interrupt_ok"] = interrupt_ok

    if racey:
        cancel["status"] = "cancel_requested"
        job["updated_at"] = now
        atomic_write_json(path, job)
        return path, interrupt_attempted, interrupt_ok

    assert_transition(src, "cancelled")
    cancel["status"] = "cancelled"
    job["status"] = "cancelled"
    job["updated_at"] = now
    job.setdefault("dispatcher", {})["last_transition"] = {"from": src, "to": "cancelled", "reason": "requester_cancelled", "by": "dm_ingest_cancel"}
    atomic_write_json(path, job)
    dst_path = queue_dir / "cancelled" / path.name
    move_atomic(path, dst_path)
    return dst_path, interrupt_attempted, interrupt_ok


def cancel_active_image_request(*, queue_dir: Path = QUEUE_DIR, requester_label: str, audit: AuditLogger | None = None, request_text: str | None = None, language: str | None = None) -> CancellationResult:
    audit = audit or AuditLogger(queue_dir.parent / "logs" / "audit")
    language = normalize_language(language or detect_language(request_text))
    found = _find_active_job(queue_dir, requester_label)
    if found is None:
        audit.event("dm_cancel_request", requester_hash=stable_hash(requester_label), ok=False, reason="no_active_image_job")
        return CancellationResult(False, no_active_cancel_reply_text(language), reason="no_active_image_job")
    path, state, _job = found
    with file_lock(path):
        latest = _read_json(path)
        if latest is None:
            return CancellationResult(False, no_active_cancel_reply_text(language), reason="job_disappeared")
        if not _belongs_to_requester(latest, requester_label):
            audit.event("dm_cancel_request", requester_hash=stable_hash(requester_label), ok=False, reason="requester_mismatch")
            return CancellationResult(False, no_active_cancel_reply_text(language), reason="requester_mismatch")
        dst_path, interrupt_attempted, interrupt_ok = _mark_cancelled(queue_dir, path, latest, state, requester_label, racey=state in RACEY_STATES, language=language)
    audit.event(
        "dm_cancel_request",
        requester_hash=stable_hash(requester_label),
        ok=True,
        job_id=latest.get("job_id") or path.stem,
        state=state,
        cancelled_path=str(dst_path),
        interrupt_attempted=interrupt_attempted,
        interrupt_ok=interrupt_ok,
    )
    return CancellationResult(True, cancelled_reply_text(language), str(latest.get("job_id") or path.stem), state, interrupt_attempted, interrupt_ok)


def cancellation_requested(job: dict) -> bool:
    cancel = job.get("cancellation") if isinstance(job.get("cancellation"), dict) else {}
    delivery = job.get("delivery") if isinstance(job.get("delivery"), dict) else {}
    return cancel.get("status") in {"cancel_requested", "cancelled"} or delivery.get("suppress_send") is True or delivery.get("status") == "cancelled"
