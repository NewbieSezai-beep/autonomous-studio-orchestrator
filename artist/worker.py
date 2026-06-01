from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from dispatcher.config import QUEUE_DIR
from dispatcher.locks import atomic_write_json, file_lock, move_atomic
from dispatcher.logger import AuditLogger, now_iso
from dispatcher.state_machine import assert_transition
from manager.cancellation import cancellation_requested
from operator_notify import notify_generation_needs_review
from style_selection.selection import style_selection_pending

from .adapter import GenerationResult, generate_from_raw_prompt

MAX_GENERATION_RETRIES = 3
RETRY_DELAY_SECONDS = 120


def _read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("job_json_not_object")
    return data


def _brief_to_prompt(job: dict) -> str:
    payload = job.get("payload", {}) if isinstance(job.get("payload"), dict) else {}
    brief = payload.get("sanitized_brief", {}) if isinstance(payload.get("sanitized_brief"), dict) else {}
    parts = [
        brief.get("character"),
        brief.get("core_identity"),
        brief.get("dynamic_context"),
        brief.get("summary"),
    ]
    seen: set[str] = set()
    clean_parts: list[str] = []
    for part in parts:
        if not part:
            continue
        item = str(part).strip()
        key = item.casefold()
        if item and key not in seen:
            seen.add(key)
            clean_parts.append(item)
    prompt = ", ".join(clean_parts)
    if not prompt:
        raise ValueError("missing_sanitized_brief_prompt")
    return prompt



def _call_generator(generator: Callable[..., GenerationResult], prompt: str, generation_options: dict[str, Any]) -> GenerationResult:
    kwargs: dict[str, Any] = {}
    avoid = generation_options.get("avoid_style_lora_names")
    if isinstance(avoid, list):
        kwargs["avoid_style_lora_names"] = [str(item) for item in avoid]
    for key in ["reuse_positive_prompt", "reuse_negative_prompt", "force_style_lora_name"]:
        value = generation_options.get(key)
        if isinstance(value, str) and value.strip():
            kwargs[key] = value.strip()
    if kwargs:
        try:
            return generator(prompt, **kwargs)
        except TypeError:
            if set(kwargs) <= {"avoid_style_lora_names"}:
                return generator(prompt)
            raise
    return generator(prompt)


def _style_selection_pending(job: dict) -> bool:
    return style_selection_pending(job)

def _transition(queue_dir: Path, path: Path, job: dict, src: str, dst: str, reason: str, audit: AuditLogger) -> Path:
    assert_transition(src, dst)
    job["status"] = dst
    job["updated_at"] = now_iso()
    job.setdefault("dispatcher", {})["last_transition"] = {
        "from": src,
        "to": dst,
        "reason": reason,
        "by": "artist_worker",
    }
    atomic_write_json(path, job)
    dst_path = queue_dir / dst / path.name
    move_atomic(path, dst_path)
    audit.event("state_transition", job_id=job.get("job_id") or path.stem, from_state=src, to_state=dst, reason=reason, actor="artist_worker")
    return dst_path


def _now_plus_seconds(seconds: int) -> str:
    return (datetime.fromisoformat(now_iso()) + timedelta(seconds=seconds)).isoformat(timespec="seconds")


def _retry_config(job: dict) -> tuple[int, int]:
    retry = job.get("retry", {}) if isinstance(job.get("retry"), dict) else {}
    max_attempts = int(retry.get("max_attempts") or MAX_GENERATION_RETRIES)
    delay_seconds = int(retry.get("delay_seconds") or RETRY_DELAY_SECONDS)
    return max_attempts, delay_seconds


def _failure_apology_text(job: dict) -> str:
    delivery = job.get("delivery", {}) if isinstance(job.get("delivery"), dict) else {}
    conversation = job.get("conversation", {}) if isinstance(job.get("conversation"), dict) else {}
    language = str(delivery.get("language") or conversation.get("language") or "").lower()
    if language == "tr":
        return "Üzgünüm, görsel hazırlığı beklenenden uzun sürdü ve şu anda tamamlayamadım. İsteğin incelemeye alındı; en kısa sürede kontrol edeceğiz."
    return "Sorry, preparing your image is taking longer than expected and I couldn't complete it right now. Your request has been sent for review and we'll check it as soon as possible."


def _target_label(job: dict) -> str | None:
    delivery = job.get("delivery", {}) if isinstance(job.get("delivery"), dict) else {}
    source = job.get("source", {}) if isinstance(job.get("source"), dict) else {}
    browser_thread = source.get("browser_thread", {}) if isinstance(source.get("browser_thread"), dict) else {}
    target = delivery.get("target_label") or browser_thread.get("label")
    return str(target) if target else None


def _notify_final_generation_failure(job: dict, audit: AuditLogger) -> None:
    job_id = str(job.get("job_id") or "unknown")
    # User-facing apology is best-effort; it must not prevent safe escalation.
    target = _target_label(job)
    if target and str(job.get("source_type") or "") == "instagram_dm_browser":
        try:
            from executor.browser_fallback import BrowserFallbackAdapter
            from executor.interface import ExternalAction, ExternalActionType

            action = ExternalAction(
                action_type=ExternalActionType.SEND_DM_TEXT,
                job_id=job_id,
                message_text=_failure_apology_text(job),
                recipient_id=target,
                dry_run=False,
            )
            result = BrowserFallbackAdapter().execute(action)
            job.setdefault("recovery", {})["user_apology"] = {
                "attempted": True,
                "ok": result.ok,
                "provider": result.provider,
                "external_id": result.external_id,
                "error": result.error,
                "sent_at": now_iso() if result.ok else None,
            }
            audit.event("generation_failure_user_apology", job_id=job_id, target=target, ok=result.ok, error=result.error)
        except Exception as exc:
            job.setdefault("recovery", {})["user_apology"] = {"attempted": True, "ok": False, "error": str(exc)}
            audit.event("generation_failure_user_apology", job_id=job_id, target=target, ok=False, error=str(exc))

    result = notify_generation_needs_review(job)
    job.setdefault("operator_notification", {})["generation_needs_review"] = {
        "attempted": result.attempted,
        "ok": result.ok,
        "target": result.target,
        "error": result.error,
        "completed_at": now_iso(),
    }
    audit.event("operator_notification", job_id=job_id, kind="generation_needs_review", attempted=result.attempted, ok=result.ok, target=result.target, error=result.error)


def _handle_generation_failure(queue_dir: Path, processing_path: Path, job: dict, error: str, audit: AuditLogger) -> Path:
    max_attempts, delay_seconds = _retry_config(job)
    retry = job.setdefault("retry", {})
    attempts = int(retry.get("attempts") or 0)
    retry["max_attempts"] = max_attempts
    retry["delay_seconds"] = delay_seconds
    retry["last_error"] = error
    retry.setdefault("history", [])
    if isinstance(retry.get("history"), list):
        retry["history"].append({"attempt": attempts + 1, "error": error, "failed_at": now_iso()})
    job.setdefault("generation", {})["error"] = error
    if attempts < max_attempts:
        retry["attempts"] = attempts + 1
        retry["next_retry_at"] = _now_plus_seconds(delay_seconds)
        return _transition(queue_dir, processing_path, job, "processing", "retry", "artist_generation_retry_scheduled", audit)

    retry["attempts"] = attempts
    retry["exhausted_at"] = now_iso()
    _notify_final_generation_failure(job, audit)
    return _transition(queue_dir, processing_path, job, "processing", "needs_review", "artist_generation_retries_exhausted", audit)


def process_pending_job(
    path: Path,
    *,
    queue_dir: Path = QUEUE_DIR,
    generator: Callable[[str], GenerationResult] = generate_from_raw_prompt,
    audit: AuditLogger | None = None,
) -> Path | None:
    audit = audit or AuditLogger(queue_dir.parent / "logs" / "audit")
    with file_lock(path):
        job = _read_json(path)
        job_id = str(job.get("job_id") or path.stem)
        if job.get("intended_action") != "production_candidate":
            audit.event("agent_dispatch", job_id=job_id, action="artist_skip", reason="not_production_candidate")
            return None
        if cancellation_requested(job):
            _transition(queue_dir, path, job, "pending", "cancelled", "artist_cancelled_before_start", audit)
            return None
        if job.get("requires_human_approval") is True:
            _transition(queue_dir, path, job, "pending", "needs_approval", "artist_requires_approval", audit)
            return None
        if _style_selection_pending(job):
            audit.event("agent_dispatch", job_id=job_id, action="artist_wait_style_selection")
            return None

        processing_path = _transition(queue_dir, path, job, "pending", "processing", "artist_worker_started", audit)

    # Generate outside the lock so other Kernel tasks are not blocked.
    prompt = _brief_to_prompt(job)
    audit.event("agent_dispatch", job_id=job_id, action="artist_generate", prompt_summary=prompt[:160])
    generation_options = job.get("generation_options") if isinstance(job.get("generation_options"), dict) else {}
    try:
        result = _call_generator(generator, prompt, generation_options)
    except Exception as exc:
        with file_lock(processing_path):
            job = _read_json(processing_path)
            return _handle_generation_failure(queue_dir, processing_path, job, str(exc), audit)

    with file_lock(processing_path):
        job = _read_json(processing_path)
        if cancellation_requested(job):
            job.setdefault("cancellation", {})["status"] = "cancelled"
            return _transition(queue_dir, processing_path, job, "processing", "cancelled", "artist_cancelled_after_generation", audit)
        job["generation"] = {
            "assets": {
                "winner": str(result.image_path),
                "sidecar": str(result.sidecar_path),
            },
            "checkpoint": result.checkpoint,
            "seed": result.seed,
            "resolution": f"{result.width}x{result.height}",
            "completed_at": now_iso(),
        }
        return _transition(queue_dir, processing_path, job, "processing", "generated", "artist_generation_complete", audit)


def run_once(*, queue_dir: Path = QUEUE_DIR, limit: int = 1) -> int:
    audit = AuditLogger(queue_dir.parent / "logs" / "audit")
    handled = 0
    for path in sorted((queue_dir / "pending").glob("*.json")):
        if handled >= limit:
            break
        result = process_pending_job(path, queue_dir=queue_dir, audit=audit)
        if result is not None:
            handled += 1
    return handled


def main() -> None:
    parser = argparse.ArgumentParser(description="Process pending production_candidate jobs with Artist Adapter")
    parser.add_argument("--once", action="store_true", help="process one batch and exit")
    parser.add_argument("--limit", type=int, default=1)
    args = parser.parse_args()

    handled = run_once(limit=args.limit)
    print(f"artist_worker handled={handled}")


if __name__ == "__main__":
    main()
