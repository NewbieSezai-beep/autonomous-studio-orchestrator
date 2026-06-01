from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from dispatcher.approval import verify_approval
from dispatcher.config import QUEUE_DIR
from dispatcher.locks import atomic_write_json, file_lock, move_atomic
from dispatcher.logger import AuditLogger, now_iso
from dispatcher.state_machine import assert_transition
from operator_notify import notify_autonomous_delivery
from conversation_layer import post_image_followup_text
from manager.cancellation import cancellation_requested

from .reply_llm import compose_executor_reply
from .export_package import create_export_package
from .fake_adapter import FakeExecutorAdapter
from .browser_fallback import BrowserFallbackAdapter
from .interface import ExecutorAdapter, ExternalAction, ExternalActionType


def _read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("job_json_not_object")
    return data


def _transition(queue_dir: Path, path: Path, job: dict, src: str, dst: str, reason: str, audit: AuditLogger) -> Path:
    assert_transition(src, dst)
    job["status"] = dst
    job["updated_at"] = now_iso()
    job.setdefault("dispatcher", {})["last_transition"] = {"from": src, "to": dst, "reason": reason, "by": "executor_worker"}
    atomic_write_json(path, job)
    dst_path = queue_dir / dst / path.name
    move_atomic(path, dst_path)
    audit.event("state_transition", job_id=job.get("job_id") or path.stem, from_state=src, to_state=dst, reason=reason, actor="executor_worker")
    return dst_path


def _asset_path(job: dict) -> Path | None:
    generation = job.get("generation", {}) if isinstance(job.get("generation"), dict) else {}
    assets = generation.get("assets", {}) if isinstance(generation.get("assets"), dict) else {}
    winner = assets.get("winner")
    return Path(str(winner)) if winner else None


def _reply_text(job: dict) -> str:
    reply = job.get("reply", {}) if isinstance(job.get("reply"), dict) else {}
    return str(reply.get("reply_text") or "")


def _caption_and_hashtags(job: dict) -> tuple[str, list[str]]:
    text_content = job.get("text_content", {}) if isinstance(job.get("text_content"), dict) else {}
    caption = str(text_content.get("caption") or "")
    hashtags = text_content.get("hashtags") if isinstance(text_content.get("hashtags"), list) else []
    return caption, [str(tag) for tag in hashtags]


def _delivery_due_error(job: dict) -> str | None:
    delivery = job.get("delivery", {}) if isinstance(job.get("delivery"), dict) else {}
    earliest = delivery.get("earliest_send_at")
    if not earliest:
        return None
    try:
        due_at = datetime.fromisoformat(str(earliest))
    except ValueError:
        return "delivery_bad_earliest_send_at"
    now = datetime.now(due_at.tzinfo) if due_at.tzinfo else datetime.now()
    if now < due_at:
        return "delivery_not_due"
    return None


def _action_type(job: dict) -> ExternalActionType:
    if job.get("intended_action") == "dm_reply" or (isinstance(job.get("delivery"), dict) and job.get("delivery", {}).get("kind") == "dm_text_reply"):
        return ExternalActionType.SEND_DM_TEXT
    if job.get("source_type") == "instagram_dm_browser" or isinstance(job.get("source"), dict) and job.get("source", {}).get("browser_thread"):
        return ExternalActionType.SEND_DM_IMAGE
    posting = job.get("posting", {}) if isinstance(job.get("posting"), dict) else {}
    surface = str(posting.get("surface") or "feed")
    if surface == "story":
        return ExternalActionType.PUBLISH_STORY
    if surface == "reel":
        return ExternalActionType.PUBLISH_REEL
    return ExternalActionType.PUBLISH_FEED


def _requires_approval(job: dict) -> bool:
    posting = job.get("posting", {}) if isinstance(job.get("posting"), dict) else {}
    text_content = job.get("text_content", {}) if isinstance(job.get("text_content"), dict) else {}
    return bool(
        job.get("requires_human_approval") is True
        or posting.get("requires_human_approval") is True
        or text_content.get("requires_human_approval") is True
    )




def _is_dm_job(job: dict) -> bool:
    delivery = job.get("delivery", {}) if isinstance(job.get("delivery"), dict) else {}
    source = job.get("source", {}) if isinstance(job.get("source"), dict) else {}
    return (
        str(delivery.get("kind") or "").startswith("dm_")
        or job.get("source_type") == "instagram_dm_browser"
        or (isinstance(source.get("browser_thread"), dict))
    )

def _recipient_id(job: dict) -> str | None:
    posting = job.get("posting", {}) if isinstance(job.get("posting"), dict) else {}
    source = job.get("source", {}) if isinstance(job.get("source"), dict) else {}
    browser_thread = source.get("browser_thread", {}) if isinstance(source.get("browser_thread"), dict) else {}
    delivery = job.get("delivery", {}) if isinstance(job.get("delivery"), dict) else {}
    recipient = posting.get("recipient_id") or delivery.get("target_label") or browser_thread.get("label")
    return str(recipient) if recipient else None


def build_external_action(job: dict, *, dry_run: bool = True) -> ExternalAction:
    job_id = str(job.get("job_id") or job.get("id") or "unknown-job")
    caption, hashtags = _caption_and_hashtags(job)
    posting = job.get("posting", {}) if isinstance(job.get("posting"), dict) else {}
    recipient_id = _recipient_id(job)
    return ExternalAction(
        action_type=_action_type(job),
        job_id=job_id,
        caption=caption,
        message_text=_reply_text(job),
        hashtags=hashtags,
        asset_path=_asset_path(job),
        recipient_id=recipient_id,
        surface=posting.get("surface") or "feed",
        dry_run=dry_run,
    )




def _dm_preview_summary_mismatch(job: dict) -> bool:
    delivery = job.get("delivery", {}) if isinstance(job.get("delivery"), dict) else {}
    preview = str(delivery.get("text_preview") or "").strip()
    if len(preview) < 15:
        return False
    revision = job.get("revision", {}) if isinstance(job.get("revision"), dict) else {}
    if revision.get("kind") in {"same_prompt_different_style", "prompt_parameter_revision"}:
        requested = str(revision.get("requested_text") or "").strip().casefold()
        if requested and (preview.casefold() in requested or requested in preview.casefold()):
            return False
    payload = job.get("payload", {}) if isinstance(job.get("payload"), dict) else {}
    brief = payload.get("sanitized_brief", {}) if isinstance(payload.get("sanitized_brief"), dict) else {}
    summary = str(brief.get("summary") or "").casefold()
    return preview.casefold() not in summary

def validate_ready_for_external_action(job: dict) -> list[str]:
    errors: list[str] = []
    payload = job.get("payload", {}) if isinstance(job.get("payload"), dict) else {}
    safety = job.get("safety") or payload.get("safety")
    if isinstance(safety, dict) and safety.get("can_publish") is False:
        errors.append("safety_can_publish_false")
    action_type = _action_type(job)
    if action_type == ExternalActionType.SEND_DM_IMAGE and _dm_preview_summary_mismatch(job):
        errors.append("dm_preview_summary_mismatch")
    if action_type == ExternalActionType.SEND_DM_TEXT:
        if not _reply_text(job).strip():
            errors.append("missing_reply_text")
        if not _recipient_id(job):
            errors.append("missing_dm_recipient")
    else:
        asset = _asset_path(job)
        if asset is None:
            errors.append("missing_generation_asset")
        elif not asset.exists():
            errors.append("generation_asset_missing_on_disk")
        caption, _hashtags = _caption_and_hashtags(job)
        if not caption.strip():
            errors.append("missing_caption")
    if _requires_approval(job):
        approval_check = verify_approval(job)
        if not approval_check.ok:
            errors.extend(f"approval:{err}" for err in approval_check.errors)
    return errors


def prepare_pending_dm_reply_job(
    path: Path,
    *,
    queue_dir: Path = QUEUE_DIR,
    audit: AuditLogger | None = None,
) -> Path | None:
    audit = audit or AuditLogger(queue_dir.parent / "logs" / "audit")
    with file_lock(path):
        job = _read_json(path)
        job_id = str(job.get("job_id") or path.stem)
        if job.get("status") != "pending" or job.get("intended_action") != "dm_reply":
            audit.event("agent_dispatch", job_id=job_id, action="dm_reply_prepare_skip", reason="not_pending_dm_reply")
            return None
        if job.get("requires_human_approval") is True:
            return _transition(queue_dir, path, job, "pending", "needs_approval", "dm_reply_requires_approval", audit)
        processing_path = _transition(queue_dir, path, job, "pending", "processing", "dm_reply_prepare_started", audit)

    with file_lock(processing_path):
        job = _read_json(processing_path)
        llm_reply = compose_executor_reply(job)
        if llm_reply is not None:
            job.setdefault("reply", {})["reply_text"] = str(llm_reply.get("reply_text") or "").strip()
            job.setdefault("executor_reply", {})["llm"] = llm_reply
        if not _reply_text(job).strip():
            job.setdefault("executor", {})["validation_errors"] = ["missing_reply_text"]
            return _transition(queue_dir, processing_path, job, "processing", "needs_review", "dm_reply_validation_failed", audit)
        job.setdefault("text_content", {})["reply_text"] = _reply_text(job)
        return _transition(queue_dir, processing_path, job, "processing", "ready", "dm_reply_ready", audit)


def process_ready_job(
    path: Path,
    *,
    queue_dir: Path = QUEUE_DIR,
    adapter: ExecutorAdapter | None = None,
    audit: AuditLogger | None = None,
    dry_run: bool = True,
    export_on_safe_mode: bool = False,
) -> Path | None:
    audit = audit or AuditLogger(queue_dir.parent / "logs" / "audit")
    adapter = adapter or FakeExecutorAdapter()
    with file_lock(path):
        job = _read_json(path)
        job_id = str(job.get("job_id") or path.stem)
        if job.get("status") != "ready":
            audit.event("agent_dispatch", job_id=job_id, action="executor_skip", reason="not_ready")
            return None
        if cancellation_requested(job):
            job.setdefault("cancellation", {})["status"] = "cancelled"
            return _transition(queue_dir, path, job, "ready", "cancelled", "executor_cancelled_before_send", audit)
        delivery_due_error = _delivery_due_error(job)
        if delivery_due_error == "delivery_not_due":
            audit.event("agent_dispatch", job_id=job_id, action="executor_defer", reason=delivery_due_error, earliest_send_at=job.get("delivery", {}).get("earliest_send_at"))
            return None
        errors = validate_ready_for_external_action(job)
        if delivery_due_error is not None:
            errors.append(delivery_due_error)
        if errors:
            job.setdefault("executor", {})["validation_errors"] = errors
            return _transition(queue_dir, path, job, "ready", "needs_review", "executor_validation_failed", audit)
        posting_path = _transition(queue_dir, path, job, "ready", "posting", "executor_started", audit)

    with file_lock(posting_path):
        job = _read_json(posting_path)
        if export_on_safe_mode:
            result = create_export_package(job, export_dir=queue_dir.parent / "exports" / "manual")
        else:
            action = build_external_action(job, dry_run=dry_run)
            result = adapter.execute(action)
        job["executor"] = {
            "provider": result.provider,
            "action_type": result.action_type.value,
            "ok": result.ok,
            "external_id": result.external_id,
            "package_dir": str(result.package_dir) if result.package_dir else None,
            "error": result.error,
            "incident": result.incident,
            "completed_at": now_iso(),
            "dry_run": dry_run,
        }
        if isinstance(job.get("delivery"), dict):
            job["delivery"]["status"] = "sent" if result.ok else ("incident" if result.incident else "failed")
            job["delivery"]["sent_at"] = now_iso() if result.ok else None
        audit.event("external_action", job_id=job.get("job_id") or posting_path.stem, **job["executor"])
        if result.incident:
            return _transition(queue_dir, posting_path, job, "posting", "needs_review", "executor_incident_safe_halt", audit)
        if not result.ok:
            return _transition(queue_dir, posting_path, job, "posting", "failed", "executor_failed", audit)
        if (
            not dry_run
            and result.action_type == ExternalActionType.SEND_DM_IMAGE
            and isinstance(job.get("delivery"), dict)
            and job["delivery"].get("auto_send") is True
            and hasattr(adapter, "send_dm_text_to_thread")
        ):
            post_text = post_image_followup_text(job)
            try:
                post_result = adapter.send_dm_text_to_thread(
                    thread_label=str(_recipient_id(job) or ""),
                    message_text=post_text,
                    dry_run=False,
                    verify_preview=job["delivery"].get("text_preview"),
                )
                job.setdefault("conversation", {})["post_image_followup"] = {
                    "text": post_text,
                    "ok": bool(getattr(post_result, "ok", False)),
                    "provider": getattr(post_result, "provider", None),
                    "external_id": getattr(post_result, "external_id", None),
                    "error": getattr(post_result, "error", None),
                    "sent_at": now_iso() if getattr(post_result, "ok", False) else None,
                }
                audit.event("conversation_post_image_followup", job_id=job.get("job_id"), **job["conversation"]["post_image_followup"])
            except Exception as exc:
                job.setdefault("conversation", {})["post_image_followup"] = {"text": post_text, "ok": False, "error": str(exc), "sent_at": None}
                audit.event("conversation_post_image_followup", job_id=job.get("job_id"), **job["conversation"]["post_image_followup"])
        if not dry_run and isinstance(job.get("delivery"), dict) and job["delivery"].get("auto_send") is True:
            notification = notify_autonomous_delivery(job)
            job["operator_notification"] = {
                "kind": "autonomous_delivery",
                "attempted": notification.attempted,
                "ok": notification.ok,
                "target": notification.target,
                "error": notification.error,
                "completed_at": now_iso(),
            }
            audit.event("operator_notification", job_id=job.get("job_id") or posting_path.stem, **job["operator_notification"])
        return _transition(queue_dir, posting_path, job, "posting", "posted", "executor_complete", audit)


def run_once(*, queue_dir: Path = QUEUE_DIR, limit: int = 1, dry_run: bool = True, export_on_safe_mode: bool = False, adapter: ExecutorAdapter | None = None, dm_only: bool = False) -> int:
    audit = AuditLogger(queue_dir.parent / "logs" / "audit")
    adapter = adapter or FakeExecutorAdapter()
    handled = 0
    for path in sorted((queue_dir / "pending").glob("*.json")):
        if handled >= limit:
            break
        result = prepare_pending_dm_reply_job(path, queue_dir=queue_dir, audit=audit)
        if result is not None:
            handled += 1
    for path in sorted((queue_dir / "ready").glob("*.json")):
        if handled >= limit:
            break
        if dm_only:
            try:
                if not _is_dm_job(_read_json(path)):
                    continue
            except Exception:
                continue
        result = process_ready_job(path, queue_dir=queue_dir, adapter=adapter, audit=audit, dry_run=dry_run, export_on_safe_mode=export_on_safe_mode)
        if result is not None:
            handled += 1
    return handled


def main() -> None:
    parser = argparse.ArgumentParser(description="Process ready jobs with Executor Worker")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--live", action="store_true", help="disable dry-run flag; real adapters still require explicit binding")
    parser.add_argument("--export", action="store_true", help="safe-mode manual export package")
    parser.add_argument("--browser-dm", action="store_true", help="use browser fallback adapter for DM image send; combine with --live for real send")
    parser.add_argument("--headless", action="store_true", help="run browser DM executor without opening a visible window")
    parser.add_argument("--dm-only", action="store_true", help="only execute Instagram DM delivery jobs; leave public ready jobs untouched")
    args = parser.parse_args()
    adapter = BrowserFallbackAdapter(headless=args.headless) if args.browser_dm else None
    handled = run_once(limit=args.limit, dry_run=not args.live, export_on_safe_mode=args.export, adapter=adapter, dm_only=args.dm_only)
    print(f"executor_worker handled={handled}")


if __name__ == "__main__":
    main()
