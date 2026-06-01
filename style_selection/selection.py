from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from artist.adapter import list_style_loras
from conversation_layer import job_language
from dispatcher.config import QUEUE_DIR
from dispatcher.locks import atomic_write_json, file_lock
from dispatcher.logger import now_iso
from .bridge import create_bridge_request

STYLE_SELECTION_ENABLED_ENV = "VESPER_STYLE_SELECTION_ENABLED"
STYLE_SELECTION_PUBLIC_BASE_URL_ENV = "VESPER_STYLE_SELECTION_PUBLIC_BASE_URL"
STYLE_SELECTION_EXPIRES_HOURS_ENV = "VESPER_STYLE_SELECTION_EXPIRES_HOURS"
STYLE_SELECTION_DEFAULT_LOCAL_URL = "http://127.0.0.1:8000"
STYLE_SELECTION_SEARCH_STATES = ("incoming", "pending", "retry")


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().casefold() in {"1", "true", "yes", "on"}


def public_base_url() -> str:
    return os.environ.get(STYLE_SELECTION_PUBLIC_BASE_URL_ENV, STYLE_SELECTION_DEFAULT_LOCAL_URL).rstrip("/")


def style_selection_enabled() -> bool:
    default = bool(os.environ.get(STYLE_SELECTION_PUBLIC_BASE_URL_ENV))
    return _env_bool(STYLE_SELECTION_ENABLED_ENV, default)


def _expires_at() -> str:
    try:
        hours = max(1, int(os.environ.get(STYLE_SELECTION_EXPIRES_HOURS_ENV, "24")))
    except ValueError:
        hours = 24
    return (datetime.fromisoformat(now_iso()) + timedelta(hours=hours)).isoformat(timespec="seconds")


def _selection_url(token: str) -> str:
    return f"{public_base_url()}/select/{token}"


def _expired(expires_at: str | None) -> bool:
    if not expires_at:
        return False
    try:
        due = datetime.fromisoformat(str(expires_at))
    except ValueError:
        return True
    now = datetime.now(due.tzinfo) if due.tzinfo else datetime.now()
    return now >= due


def _existing_force_style(job: dict[str, Any]) -> str | None:
    options = job.get("generation_options") if isinstance(job.get("generation_options"), dict) else {}
    value = options.get("force_style_lora_name")
    return str(value).strip() if isinstance(value, str) and value.strip() else None


def attach_style_selection(job: dict[str, Any]) -> dict[str, Any]:
    """Add a one-time style selection token to a production job.

    The Artist layer already understands generation_options.force_style_lora_name.
    This function only makes the job wait until the web selector writes that field.
    """
    if job.get("intended_action") not in {"generate", "production", "production_candidate"}:
        return job
    if _existing_force_style(job):
        return job
    selection = job.setdefault("style_selection", {})
    if not isinstance(selection, dict):
        selection = {}
        job["style_selection"] = selection
    if selection.get("status") == "selected":
        return job
    if public_base_url():
        bridge = create_bridge_request(job, base_url=public_base_url())
        selection.update(
            {
                "required": True,
                "status": "pending",
                "request_id": bridge.request_id,
                "url": bridge.url,
                "created_at": selection.get("created_at") or now_iso(),
                "expires_at": bridge.expires_at,
            }
        )
        return job
    token = str(selection.get("token") or secrets.token_urlsafe(18))
    selection.update(
        {
            "required": True,
            "status": "pending",
            "token": token,
            "url": _selection_url(token),
            "created_at": selection.get("created_at") or now_iso(),
            "expires_at": selection.get("expires_at") or _expires_at(),
        }
    )
    return job


def style_selection_pending(job: dict[str, Any]) -> bool:
    selection = job.get("style_selection") if isinstance(job.get("style_selection"), dict) else {}
    if not selection.get("required"):
        return False
    if selection.get("status") == "selected":
        return False
    if _expired(selection.get("expires_at")):
        return False
    return not bool(_existing_force_style(job))


def style_selection_ack_text(job: dict[str, Any]) -> str:
    selection = job.get("style_selection") if isinstance(job.get("style_selection"), dict) else {}
    url = str(selection.get("url") or "").strip()
    if job_language(job) == "tr":
        return f"İsteğinizi aldım. Şimdi dilediğiniz art stilini seçmenizi istiyorum: {url}"
    return f"I have your request. Please choose the art style you want here: {url}"


def find_job_by_token(token: str, *, queue_dir: Path = QUEUE_DIR) -> tuple[Path, dict[str, Any]] | None:
    wanted = str(token or "").strip()
    if not wanted:
        return None
    for state in STYLE_SELECTION_SEARCH_STATES:
        for path in sorted((queue_dir / state).glob("*.json")):
            try:
                data = path.read_text(encoding="utf-8")
            except Exception:
                continue
            if wanted not in data:
                continue
            try:
                import json

                job = json.loads(data)
            except Exception:
                continue
            selection = job.get("style_selection") if isinstance(job.get("style_selection"), dict) else {}
            if selection.get("token") == wanted:
                return path, job
    return None


def _available_style_names(job: dict[str, Any]) -> set[str]:
    options = job.get("generation_options") if isinstance(job.get("generation_options"), dict) else {}
    avoid = {str(name).casefold() for name in options.get("avoid_style_lora_names", []) if str(name).strip()} if isinstance(options.get("avoid_style_lora_names"), list) else set()
    return {lora.name for lora in list_style_loras() if lora.name.casefold() not in avoid}


def apply_style_selection(token: str, style_name: str, *, queue_dir: Path = QUEUE_DIR) -> dict[str, Any]:
    found = find_job_by_token(token, queue_dir=queue_dir)
    if found is None:
        raise ValueError("style_selection_token_not_found")
    path, job = found
    selected = str(style_name or "").strip()
    if not selected:
        raise ValueError("missing_style_lora_name")
    available = _available_style_names(job)
    if selected not in available:
        raise ValueError("unknown_or_unavailable_style_lora")

    with file_lock(path):
        found_locked = find_job_by_token(token, queue_dir=queue_dir)
        if found_locked is None:
            raise ValueError("style_selection_token_not_found")
        locked_path, job = found_locked
        if locked_path != path:
            path = locked_path
        job.setdefault("generation_options", {})["force_style_lora_name"] = selected
        selection = job.setdefault("style_selection", {})
        selection.update(
            {
                "required": True,
                "status": "selected",
                "selected_style_lora": selected,
                "selected_at": now_iso(),
            }
        )
        job["updated_at"] = now_iso()
        atomic_write_json(path, job)
        return job
