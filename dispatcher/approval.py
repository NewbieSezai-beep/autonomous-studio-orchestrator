from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .fingerprint import compute_fingerprint

SECRET_ENV = "APPROVAL_SIGNING_SECRET"
# Keep secrets off the project/media mount because chmod may not be enforceable there.
SECRET_DIR = Path(os.environ.get("INSTAGRAM_STUDIO_SECRET_DIR", "~/.config/instagram-studio/secrets")).expanduser()
SECRET_FILE = SECRET_DIR / "instagram_studio_approval_signing_secret"
SIGNATURE_PREFIX = "hmac-sha256:"

APPROVED_STATUS = "approved_by_operator"
AUTO_STATUS = "auto_approved"

PUBLIC_ACTION_STATES = {"posting", "scheduled", "posted"}
PUBLIC_ACTIONS = {"schedule_or_post", "run_executor_post", "post", "publish"}

@dataclass
class ApprovalCheck:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def ensure_signing_secret() -> str:
    """Return signing secret, creating a local one if no env/file secret exists.

    The secret is never printed by this function. The local file is chmod 600.
    """
    env_secret = os.environ.get(SECRET_ENV)
    if env_secret:
        return env_secret.strip()

    SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
    if SECRET_FILE.exists():
        return SECRET_FILE.read_text(encoding="utf-8").strip()

    secret = secrets.token_urlsafe(48)
    SECRET_FILE.write_text(secret + "\n", encoding="utf-8")
    os.chmod(SECRET_FILE, 0o600)
    return secret


def load_signing_secret() -> str | None:
    env_secret = os.environ.get(SECRET_ENV)
    if env_secret:
        return env_secret.strip()
    if SECRET_FILE.exists():
        return SECRET_FILE.read_text(encoding="utf-8").strip()
    return None


def canonical_approval_payload(job: dict[str, Any], approval: dict[str, Any] | None = None) -> dict[str, Any]:
    approval = approval or job.get("approval", {})
    dispatcher_fp = job.get("dispatcher", {}).get("fingerprint", {}).get("value")
    job_fingerprint = approval.get("job_fingerprint") or dispatcher_fp or compute_fingerprint(job)
    if isinstance(job_fingerprint, str) and job_fingerprint.startswith("sha256:"):
        job_fingerprint = job_fingerprint.removeprefix("sha256:")

    return {
        "job_fingerprint": job_fingerprint,
        "scope": approval.get("scope"),
        "approved_at": approval.get("approved_at"),
        "expires_at": approval.get("expires_at"),
        "asset_checksum": approval.get("asset_checksum"),
        "caption_hash": approval.get("caption_hash"),
        "posting_surface": approval.get("posting_surface"),
        "scheduled_for": approval.get("scheduled_for"),
    }


def _canonical_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign_payload(payload: dict[str, Any], secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), _canonical_bytes(payload), hashlib.sha256).hexdigest()
    return SIGNATURE_PREFIX + digest


def sign_job_approval(job: dict[str, Any], *, scope: str, approved_by: str = "Operator", expires_at: str | None = None, reason: str = "manual approval", **bindings: Any) -> dict[str, Any]:
    """Create/update approval block with valid HMAC signature."""
    secret = ensure_signing_secret()
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    dispatcher_fp = job.get("dispatcher", {}).get("fingerprint", {}).get("value") or compute_fingerprint(job)
    approval = {
        "status": APPROVED_STATUS,
        "scope": scope,
        "approved_by": approved_by,
        "approved_at": now,
        "expires_at": expires_at,
        "job_fingerprint": f"sha256:{dispatcher_fp}",
        "reason": reason,
        **bindings,
    }
    approval["signature"] = sign_payload(canonical_approval_payload(job, approval), secret)
    job["approval"] = approval
    return approval


def verify_approval(job: dict[str, Any], *, require_signature: bool = True) -> ApprovalCheck:
    approval = job.get("approval")
    if not isinstance(approval, dict):
        return ApprovalCheck(False, ["missing_approval"])

    status = approval.get("status")
    if status == AUTO_STATUS:
        return ApprovalCheck(True, warnings=["auto_approved_no_signature_required"])
    if status != APPROVED_STATUS:
        return ApprovalCheck(False, [f"approval_status_not_approved:{status}"])

    expires_at = approval.get("expires_at")
    if expires_at:
        try:
            exp = datetime.fromisoformat(expires_at)
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) > exp.astimezone(timezone.utc):
                return ApprovalCheck(False, ["approval_expired"])
        except ValueError:
            return ApprovalCheck(False, ["approval_bad_expires_at"])

    signature = approval.get("signature")
    if not signature:
        if require_signature:
            return ApprovalCheck(False, ["approval_signature_missing"])
        return ApprovalCheck(True, warnings=["approval_signature_missing_but_not_required"])

    secret = load_signing_secret()
    if not secret:
        return ApprovalCheck(False, ["approval_signing_secret_missing"])

    expected = sign_payload(canonical_approval_payload(job, approval), secret)
    if not hmac.compare_digest(str(signature), expected):
        return ApprovalCheck(False, ["approval_signature_invalid"])

    dispatcher_fp = job.get("dispatcher", {}).get("fingerprint", {}).get("value") or compute_fingerprint(job)
    approval_fp = str(approval.get("job_fingerprint", "")).removeprefix("sha256:")
    if approval_fp != dispatcher_fp:
        return ApprovalCheck(False, ["approval_fingerprint_mismatch"])

    return ApprovalCheck(True)


def requires_approval_for_public_action(job: dict[str, Any], state: str | None = None, action: str | None = None) -> bool:
    if job.get("requires_human_approval") is True:
        return True
    if state in PUBLIC_ACTION_STATES:
        return True
    if action in PUBLIC_ACTIONS:
        return True
    posting = job.get("posting") or job.get("payload", {}).get("posting") if isinstance(job.get("payload"), dict) else None
    return isinstance(posting, dict) and posting.get("requires_human_approval") is True
