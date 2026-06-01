from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from artist.adapter import list_style_loras
from dispatcher.config import BASE_DIR, QUEUE_DIR
from dispatcher.locks import atomic_write_json, file_lock
from dispatcher.logger import now_iso

from .previews import preview_for_style

BRIDGE_DB_PATH_ENV = "VESPER_STYLE_SELECTION_DB_PATH"
BRIDGE_SECRET_KEY_ENV = "VESPER_STYLE_SELECTION_SECRET_KEY"
BRIDGE_TTL_SECONDS_ENV = "VESPER_STYLE_SELECTION_TTL_SECONDS"
BRIDGE_PUBLIC_PATH_ENV = "VESPER_STYLE_SELECTION_PUBLIC_PATH"
DEFAULT_BRIDGE_TTL_SECONDS = 600
REQUEST_ID_PREFIX = "VSP"


@dataclass(frozen=True)
class BridgeRequest:
    request_id: str
    secret: str
    url: str
    expires_at: str


def bridge_db_path() -> Path:
    return Path(os.environ.get(BRIDGE_DB_PATH_ENV, str(BASE_DIR / "vesper_bridge.db")))


def bridge_secret_key() -> bytes:
    value = os.environ.get(BRIDGE_SECRET_KEY_ENV)
    if value:
        return value.encode("utf-8")
    return b"instagram-studio-local-dev-style-selection"


def bridge_ttl_seconds() -> int:
    try:
        return max(60, int(os.environ.get(BRIDGE_TTL_SECONDS_ENV, str(DEFAULT_BRIDGE_TTL_SECONDS))))
    except ValueError:
        return DEFAULT_BRIDGE_TTL_SECONDS


def bridge_public_path() -> str:
    value = os.environ.get(BRIDGE_PUBLIC_PATH_ENV, "/style").strip() or "/style"
    return "/" + value.strip("/")


def _digest(value: str, *, purpose: str) -> str:
    return hmac.new(bridge_secret_key(), f"{purpose}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()


def secret_hash(secret: str) -> str:
    return _digest(secret, purpose="style-secret")


def requester_hash(label: str | None) -> str | None:
    clean = " ".join(str(label or "").casefold().split())
    return _digest(clean, purpose="requester") if clean else None


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or bridge_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path | None = None) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS style_requests (
                request_id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL,
                secret_hash TEXT NOT NULL UNIQUE,
                requester_hash TEXT,
                prompt_summary TEXT,
                selected_style TEXT,
                status TEXT NOT NULL CHECK (status IN ('waiting', 'completed', 'expired', 'cancelled')),
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                completed_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS style_request_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                detail_json TEXT,
                created_at TEXT NOT NULL
            )
            """
        )


def _new_request_id(db_path: Path | None = None) -> str:
    init_db(db_path)
    for _ in range(20):
        candidate = f"{REQUEST_ID_PREFIX}-{secrets.token_hex(2).upper()}"
        with _connect(db_path) as conn:
            row = conn.execute("SELECT 1 FROM style_requests WHERE request_id = ?", (candidate,)).fetchone()
        if row is None:
            return candidate
    return f"{REQUEST_ID_PREFIX}-{secrets.token_hex(6).upper()}"


def _prompt_summary(job: dict[str, Any]) -> str | None:
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    brief = payload.get("sanitized_brief") if isinstance(payload.get("sanitized_brief"), dict) else {}
    for key in ("dynamic_context", "summary"):
        value = str(brief.get(key) or "").strip()
        if value:
            return value[:500]
    return None


def _target_label(job: dict[str, Any]) -> str | None:
    delivery = job.get("delivery") if isinstance(job.get("delivery"), dict) else {}
    source = job.get("source") if isinstance(job.get("source"), dict) else {}
    thread = source.get("browser_thread") if isinstance(source.get("browser_thread"), dict) else {}
    value = delivery.get("target_label") or thread.get("label")
    return str(value) if value else None


def _record_event(conn: sqlite3.Connection, request_id: str, event_type: str, detail: dict[str, Any] | None = None) -> None:
    conn.execute(
        "INSERT INTO style_request_events (request_id, event_type, detail_json, created_at) VALUES (?, ?, ?, ?)",
        (request_id, event_type, json.dumps(detail or {}, ensure_ascii=False, sort_keys=True), now_iso()),
    )


def create_bridge_request(job: dict[str, Any], *, base_url: str, db_path: Path | None = None) -> BridgeRequest:
    init_db(db_path)
    existing_selection = job.get("style_selection") if isinstance(job.get("style_selection"), dict) else {}
    request_id = str(existing_selection.get("request_id") or _new_request_id(db_path))
    secret = secrets.token_urlsafe(24)
    created_at = now_iso()
    expires_at = (datetime.fromisoformat(created_at) + timedelta(seconds=bridge_ttl_seconds())).isoformat(timespec="seconds")
    job_id = str(job.get("job_id") or "")
    if not job_id:
        raise ValueError("missing_job_id")
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO style_requests
            (request_id, job_id, secret_hash, requester_hash, prompt_summary, selected_style, status, created_at, expires_at, completed_at)
            VALUES (?, ?, ?, ?, ?, NULL, 'waiting', ?, ?, NULL)
            """,
            (request_id, job_id, secret_hash(secret), requester_hash(_target_label(job)), _prompt_summary(job), created_at, expires_at),
        )
        _record_event(conn, request_id, "created", {"job_id": job_id})
    url = f"{base_url.rstrip()}{bridge_public_path()}/{request_id}?secret={secret}"
    return BridgeRequest(request_id=request_id, secret=secret, url=url, expires_at=expires_at)


def get_request(request_id: str, *, db_path: Path | None = None) -> dict[str, Any] | None:
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM style_requests WHERE request_id = ?", (request_id,)).fetchone()
    return dict(row) if row is not None else None


def _mark_expired(request_id: str, *, db_path: Path | None = None) -> None:
    with _connect(db_path) as conn:
        conn.execute("UPDATE style_requests SET status = 'expired' WHERE request_id = ? AND status = 'waiting'", (request_id,))
        _record_event(conn, request_id, "expired")


def _is_expired(record: dict[str, Any]) -> bool:
    try:
        expires_at = datetime.fromisoformat(str(record.get("expires_at") or ""))
    except ValueError:
        return True
    now = datetime.now(expires_at.tzinfo) if expires_at.tzinfo else datetime.now()
    return now >= expires_at


def verify_request(request_id: str, secret: str, *, db_path: Path | None = None) -> tuple[dict[str, Any] | None, str | None]:
    record = get_request(request_id, db_path=db_path)
    if record is None:
        return None, "not_found"
    if not hmac.compare_digest(str(record.get("secret_hash") or ""), secret_hash(secret)):
        return None, "bad_secret"
    if str(record.get("status")) != "waiting":
        return record, str(record.get("status") or "inactive")
    if _is_expired(record):
        _mark_expired(request_id, db_path=db_path)
        record = get_request(request_id, db_path=db_path) or record
        return record, "expired"
    return record, None


def _read_job_by_id(job_id: str, *, queue_dir: Path = QUEUE_DIR) -> tuple[Path, dict[str, Any]] | None:
    for state in ("incoming", "pending", "retry"):
        path = queue_dir / state / f"{job_id}.json"
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict):
            return path, data
    return None


def styles_for_request(request_id: str, secret: str, *, db_path: Path | None = None, queue_dir: Path = QUEUE_DIR) -> tuple[list[dict[str, Any]], dict[str, Any] | None, str | None]:
    record, error = verify_request(request_id, secret, db_path=db_path)
    if error is not None:
        return [], record, error
    assert record is not None
    found = _read_job_by_id(str(record["job_id"]), queue_dir=queue_dir)
    job = found[1] if found is not None else {}
    options = job.get("generation_options") if isinstance(job.get("generation_options"), dict) else {}
    avoid = {str(name).casefold() for name in options.get("avoid_style_lora_names", []) if str(name).strip()} if isinstance(options.get("avoid_style_lora_names"), list) else set()
    styles = []
    for lora in list_style_loras():
        if lora.name.casefold() in avoid:
            continue
        preview = preview_for_style(lora.name, queue_dir=queue_dir)
        styles.append({"name": lora.name, "preview_url": preview.url, "preview_source": preview.source})
    return styles, record, None


def complete_selection(
    request_id: str,
    secret: str,
    style_name: str,
    *,
    db_path: Path | None = None,
    queue_dir: Path = QUEUE_DIR,
) -> tuple[dict[str, Any] | None, str | None]:
    record, error = verify_request(request_id, secret, db_path=db_path)
    if error is not None:
        return record, error
    assert record is not None
    selected = str(style_name or "").strip()
    if not selected:
        return record, "missing_style"
    available = {item["name"] for item in styles_for_request(request_id, secret, db_path=db_path, queue_dir=queue_dir)[0]}
    if selected not in available:
        return record, "unknown_style"
    found = _read_job_by_id(str(record["job_id"]), queue_dir=queue_dir)
    if found is None:
        return record, "job_not_found"
    completed_at = now_iso()
    with _connect(db_path) as conn:
        cursor = conn.execute(
            "UPDATE style_requests SET status = 'completed', selected_style = ?, completed_at = ? WHERE request_id = ? AND status = 'waiting'",
            (selected, completed_at, request_id),
        )
        if cursor.rowcount != 1:
            return get_request(request_id, db_path=db_path), "inactive"
        _record_event(conn, request_id, "completed", {"selected_style": selected})
    path, job = found
    with file_lock(path):
        current = _read_job_by_id(str(record["job_id"]), queue_dir=queue_dir)
        if current is None:
            return record, "job_not_found"
        path, job = current
        job.setdefault("generation_options", {})["force_style_lora_name"] = selected
        selection = job.setdefault("style_selection", {})
        selection.update(
            {
                "required": True,
                "status": "selected",
                "request_id": request_id,
                "selected_style_lora": selected,
                "selected_at": now_iso(),
            }
        )
        job["updated_at"] = now_iso()
        atomic_write_json(path, job)
    return get_request(request_id, db_path=db_path), None
