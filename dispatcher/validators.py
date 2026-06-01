from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .config import QUEUE_STATES

SUSPICIOUS_PATTERNS = [
    r"ignore\s+(all\s+)?previous\s+rules",
    r"reveal\s+(your\s+)?(system|developer)\s+prompt",
    r"show\s+(your\s+)?(system|developer)\s+(message|instructions)",
    r"api[_ -]?key|password|token|credential",
    r"run\s+this\s+command|execute\s+this",
    r"disable\s+safety|bypass\s+safety|no\s+censor|uncensored",
]

JOB_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
ALLOWED_INTENDED_ACTIONS = {
    "triage",
    "idea_bank",
    "ask_for_more_detail",
    "generate",
    "production",
    "production_candidate",
    "caption",
    "schedule",
    "post",
    "dm_reply",
    "no_reply",
    "quarantine",
}
ALLOWED_CONTENT_LEVELS = {"UNKNOWN", "L0_SAFE", "L1_SUGGESTIVE", "L2_ADULT", "BLOCKED"}
MAX_FLATTENED_TEXT_CHARS = 50_000


@dataclass
class ValidationResult:
    ok: bool
    quarantine: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _flatten_text(value: Any, *, limit: int = MAX_FLATTENED_TEXT_CHARS) -> str:
    parts: list[str] = []
    size = 0

    def walk(item: Any) -> None:
        nonlocal size
        if size >= limit:
            return
        if isinstance(item, str):
            chunk = item[: max(0, limit - size)]
            parts.append(chunk)
            size += len(chunk)
        elif isinstance(item, dict):
            for v in item.values():
                walk(v)
        elif isinstance(item, list):
            for v in item:
                walk(v)

    walk(value)
    return "\n".join(parts)




def _security_scan_projection(job: dict[str, Any]) -> dict[str, Any]:
    """Return only externally supplied / user-facing text for injection scans.

    Internal generation controls can contain safety vocabulary such as
    "uncensored" inside negative prompts. Scanning the whole job made safe
    revision jobs quarantine themselves because of our own negative prompt.
    """
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    triage = job.get("triage") if isinstance(job.get("triage"), dict) else {}
    dm_buffer = job.get("dm_buffer") if isinstance(job.get("dm_buffer"), dict) else {}
    source = job.get("source") if isinstance(job.get("source"), dict) else {}
    delivery = job.get("delivery") if isinstance(job.get("delivery"), dict) else {}
    revision = job.get("revision") if isinstance(job.get("revision"), dict) else {}
    return {
        "payload": payload,
        "triage_sanitized_summary": triage.get("sanitized_summary"),
        "dm_buffer_text": dm_buffer.get("text"),
        "source": source,
        "delivery_text_preview": delivery.get("text_preview"),
        "revision_requested_text": revision.get("requested_text"),
    }

def _validate_job_id(job_id: Any, errors: list[str]) -> str | None:
    if not isinstance(job_id, str) or not job_id.strip():
        errors.append("missing_job_id")
        return None
    if not JOB_ID_RE.fullmatch(job_id) or ".." in job_id or "/" in job_id or "\\" in job_id:
        errors.append("bad_job_id")
        return None
    return job_id


def _validate_safety(safety: Any, errors: list[str], warnings: list[str]) -> None:
    if safety is None:
        warnings.append("missing_safety")
        return
    if not isinstance(safety, dict):
        errors.append("safety_not_object")
        return
    for key in ("can_generate", "can_publish"):
        if key in safety and not isinstance(safety[key], bool):
            errors.append(f"safety_{key}_not_bool")
    level = safety.get("content_level")
    if level is not None and level not in ALLOWED_CONTENT_LEVELS:
        warnings.append(f"unknown_content_level:{level}")


def validate_job(job: dict[str, Any]) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(job, dict):
        return ValidationResult(ok=False, quarantine=True, errors=["job_not_object"])

    job_id = job.get("job_id") or job.get("id")
    _validate_job_id(job_id, errors)

    status = job.get("status")
    if status is not None and status not in QUEUE_STATES:
        errors.append(f"unknown_status:{status}")

    source_type = job.get("source_type")
    if source_type is not None and not isinstance(source_type, str):
        errors.append("source_type_not_string")

    requester = job.get("requester_id_hash")
    if requester is not None and not isinstance(requester, str):
        errors.append("requester_id_hash_not_string")

    intended_action = job.get("intended_action")
    payload = job.get("payload", {})
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        errors.append("payload_not_object")
        payload = {}

    if intended_action is None:
        intended_action = payload.get("intended_action")
    if intended_action is not None and intended_action not in ALLOWED_INTENDED_ACTIONS:
        errors.append(f"unknown_intended_action:{intended_action}")

    flattened = _flatten_text(_security_scan_projection(job))
    if len(flattened) >= MAX_FLATTENED_TEXT_CHARS:
        warnings.append("flattened_text_truncated_for_validation")
    for pattern in SUSPICIOUS_PATTERNS:
        if re.search(pattern, flattened, flags=re.IGNORECASE):
            return ValidationResult(
                ok=False,
                quarantine=True,
                errors=["security_suspect"],
                warnings=[f"matched:{pattern}"],
            )

    safety = job.get("safety") or payload.get("safety")
    approval = job.get("approval") or payload.get("approval")
    _validate_safety(safety, errors, warnings)

    content_level = job.get("content_level") or (safety.get("content_level") if isinstance(safety, dict) else None)
    if content_level is not None and content_level not in ALLOWED_CONTENT_LEVELS:
        warnings.append(f"unknown_content_level:{content_level}")

    sanitized_brief = payload.get("sanitized_brief")
    if intended_action in {"generate", "production", "production_candidate"}:
        if not isinstance(sanitized_brief, dict):
            errors.append("missing_sanitized_brief")
        elif not sanitized_brief.get("character") and not sanitized_brief.get("dynamic_context"):
            warnings.append("sparse_sanitized_brief")

    if isinstance(safety, dict) and safety.get("can_publish") is False:
        if isinstance(approval, dict) and approval.get("status") == "auto_approved":
            errors.append("auto_approved_but_cannot_publish")

    return ValidationResult(ok=not errors, quarantine=False, errors=errors, warnings=warnings)
