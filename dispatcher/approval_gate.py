from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .approval import sign_job_approval, verify_approval
from .config import KernelConfig
from .locks import atomic_write_json, move_atomic
from .logger import now_iso


@dataclass(frozen=True)
class ApprovalItem:
    job_id: str
    path: Path
    status: str
    title: str
    risk: str
    next_action: str | None
    reason: str | None


def _read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"job_json_not_object:{path}")
    return data


def _job_id(job: dict[str, Any], path: Path) -> str:
    return str(job.get("job_id") or job.get("id") or path.stem)


def _brief_title(job: dict[str, Any]) -> str:
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    brief = payload.get("sanitized_brief") if isinstance(payload.get("sanitized_brief"), dict) else {}
    parts = [
        brief.get("character"),
        brief.get("dynamic_context"),
        payload.get("caption") if isinstance(payload.get("caption"), str) else None,
    ]
    title = " — ".join(str(p).strip() for p in parts if p)
    return title[:160] if title else "untitled job"


def _risk_label(job: dict[str, Any]) -> str:
    if job.get("requires_human_approval") is True:
        return "requires_human_approval"
    action = job.get("dispatcher", {}).get("next_action")
    if action:
        return str(action)
    return str(job.get("content_level") or "unknown")


def list_pending_approvals(config: KernelConfig | None = None) -> list[ApprovalItem]:
    config = config or KernelConfig()
    inbox = config.queue_dir / "needs_approval"
    if not inbox.exists():
        return []

    items: list[ApprovalItem] = []
    for path in sorted(inbox.glob("*.json")):
        try:
            job = _read_json(path)
        except Exception:
            items.append(ApprovalItem(path.stem, path, "unreadable", "unreadable job json", "bad_json", None, None))
            continue
        last = job.get("dispatcher", {}).get("last_transition", {})
        items.append(
            ApprovalItem(
                job_id=_job_id(job, path),
                path=path,
                status=str(job.get("status") or "needs_approval"),
                title=_brief_title(job),
                risk=_risk_label(job),
                next_action=job.get("dispatcher", {}).get("next_action"),
                reason=last.get("reason") if isinstance(last, dict) else None,
            )
        )
    return items


def list_pending_reviews(config: KernelConfig | None = None) -> list[ApprovalItem]:
    config = config or KernelConfig()
    inbox = config.queue_dir / "needs_review"
    if not inbox.exists():
        return []

    items: list[ApprovalItem] = []
    for path in sorted(inbox.glob("*.json")):
        try:
            job = _read_json(path)
        except Exception:
            items.append(ApprovalItem(path.stem, path, "unreadable", "unreadable job json", "bad_json", None, None))
            continue
        last = job.get("dispatcher", {}).get("last_transition", {})
        items.append(
            ApprovalItem(
                job_id=_job_id(job, path),
                path=path,
                status=str(job.get("status") or "needs_review"),
                title=_brief_title(job),
                risk=_risk_label(job),
                next_action=job.get("dispatcher", {}).get("next_action"),
                reason=last.get("reason") if isinstance(last, dict) else None,
            )
        )
    return items


def find_job(job_id: str, config: KernelConfig | None = None) -> tuple[Path, dict[str, Any]]:
    config = config or KernelConfig()
    candidates = [config.queue_dir / "needs_approval" / f"{job_id}.json"]
    candidates.extend(config.queue_dir.glob(f"*/{job_id}.json"))
    seen: set[Path] = set()
    for path in candidates:
        if path in seen:
            continue
        seen.add(path)
        if path.exists():
            return path, _read_json(path)
    raise FileNotFoundError(f"job_not_found:{job_id}")


def render_job_for_review(job: dict[str, Any], path: Path | None = None) -> str:
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    brief = payload.get("sanitized_brief") if isinstance(payload.get("sanitized_brief"), dict) else {}
    approval = job.get("approval") if isinstance(job.get("approval"), dict) else {}
    dispatcher = job.get("dispatcher") if isinstance(job.get("dispatcher"), dict) else {}
    fp = dispatcher.get("fingerprint", {}).get("value") if isinstance(dispatcher.get("fingerprint"), dict) else None
    check = verify_approval(job)

    lines = [
        f"Job: {_job_id(job, path or Path('job.json'))}",
        f"State: {job.get('status')}",
        f"Path: {path}" if path else None,
        f"Risk: {_risk_label(job)}",
        f"Next action: {dispatcher.get('next_action')}",
        f"Fingerprint: {fp}",
        "",
        "Brief:",
    ]
    for key in ("character", "core_identity", "dynamic_context", "style", "mood"):
        if brief.get(key):
            lines.append(f"- {key}: {brief.get(key)}")
    if payload.get("caption"):
        lines.extend(["", "Caption:", str(payload.get("caption"))])
    if payload.get("posting"):
        lines.extend(["", "Posting:", json.dumps(payload.get("posting"), ensure_ascii=False, indent=2, sort_keys=True)])
    lines.extend([
        "",
        "Approval:",
        f"- status: {approval.get('status')}",
        f"- scope: {approval.get('scope')}",
        f"- signature_ok: {check.ok}",
    ])
    if check.errors:
        lines.append(f"- errors: {', '.join(check.errors)}")
    return "\n".join(line for line in lines if line is not None)


def approve_job(job_id: str, *, scope: str = "one_job", reason: str = "operator approval", expires_at: str | None = None, config: KernelConfig | None = None) -> Path:
    config = config or KernelConfig()
    src, job = find_job(job_id, config)
    sign_job_approval(job, scope=scope, reason=reason, expires_at=expires_at)
    job["status"] = "pending"
    job["updated_at"] = now_iso()
    job.setdefault("dispatcher", {})["last_transition"] = {
        "from": src.parent.name,
        "to": "pending",
        "reason": "approved_by_operator",
        "by": "approval_gate",
    }
    dst = config.queue_dir / "pending" / src.name
    atomic_write_json(src, job)
    if src.resolve() != dst.resolve():
        move_atomic(src, dst)
    return dst


def reject_job(job_id: str, *, reason: str = "Operator rejected", config: KernelConfig | None = None) -> Path:
    config = config or KernelConfig()
    src, job = find_job(job_id, config)
    job["approval"] = {
        "status": "rejected_by_operator",
        "rejected_by": "Operator",
        "rejected_at": now_iso(),
        "reason": reason,
    }
    job["status"] = "needs_review"
    job["updated_at"] = now_iso()
    job.setdefault("dispatcher", {})["last_transition"] = {
        "from": src.parent.name,
        "to": "needs_review",
        "reason": "rejected_by_operator",
        "by": "approval_gate",
    }
    dst = config.queue_dir / "needs_review" / src.name
    atomic_write_json(src, job)
    if src.resolve() != dst.resolve():
        move_atomic(src, dst)
    return dst
