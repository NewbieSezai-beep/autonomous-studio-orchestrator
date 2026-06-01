from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SECRET_DIR = Path(os.environ.get("INSTAGRAM_STUDIO_SECRET_DIR", "~/.config/instagram-studio/secrets")).expanduser()
DEFAULT_ENV_FILE = SECRET_DIR / "vesper_inbox_bot.env"
BOT_TOKEN_ENV = "VESPER_INBOX_BOT_TOKEN"
ALLOWLIST_ENV = "VESPER_INBOX_TELEGRAM_ALLOWLIST"
NOTIFY_ENABLED_ENV = "VESPER_OPERATOR_NOTIFY_ENABLED"
NOTIFY_DM_ARRIVAL_ENV = "VESPER_NOTIFY_ON_DM_ARRIVAL"
NOTIFY_DM_CASUAL_ENV = "VESPER_NOTIFY_DM_ARRIVAL_CASUAL"
DEFAULT_ALLOWLIST = "1266873025"


@dataclass(frozen=True)
class OperatorNotificationResult:
    attempted: bool
    ok: bool
    target: str | None = None
    error: str | None = None


def _load_env_file(path: Path = DEFAULT_ENV_FILE) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _first_operator_chat_id() -> str | None:
    raw = os.environ.get(ALLOWLIST_ENV, DEFAULT_ALLOWLIST)
    for part in raw.split(","):
        chat_id = part.strip()
        if chat_id:
            return chat_id
    return None


def _job_summary(job: dict[str, Any]) -> str:
    payload = job.get("payload", {}) if isinstance(job.get("payload"), dict) else {}
    brief = payload.get("sanitized_brief", {}) if isinstance(payload.get("sanitized_brief"), dict) else {}
    triage = job.get("triage", {}) if isinstance(job.get("triage"), dict) else {}
    summary = brief.get("summary") or triage.get("sanitized_summary") or ""
    return " ".join(str(summary).split())[:700]


def _dm_arrival_text(job: dict[str, Any]) -> str:
    dm_buffer = job.get("dm_buffer", {}) if isinstance(job.get("dm_buffer"), dict) else {}
    source = job.get("source", {}) if isinstance(job.get("source"), dict) else {}
    browser_thread = source.get("browser_thread", {}) if isinstance(source.get("browser_thread"), dict) else {}
    text = dm_buffer.get("text") or browser_thread.get("text_preview") or _job_summary(job)
    return " ".join(str(text).split())[:700]


def _target_label(job: dict[str, Any]) -> str:
    delivery = job.get("delivery", {}) if isinstance(job.get("delivery"), dict) else {}
    source = job.get("source", {}) if isinstance(job.get("source"), dict) else {}
    browser_thread = source.get("browser_thread", {}) if isinstance(source.get("browser_thread"), dict) else {}
    return str(delivery.get("target_label") or browser_thread.get("label") or "unknown")


def _env_enabled(name: str, default: str = "1") -> bool:
    return os.environ.get(name, default).strip().lower() not in {"0", "false", "no", "off"}


def _arrival_should_notify(job: dict[str, Any]) -> bool:
    if not _env_enabled(NOTIFY_DM_ARRIVAL_ENV, "1"):
        return False
    intended = str(job.get("intended_action") or "")
    triage = job.get("triage", {}) if isinstance(job.get("triage"), dict) else {}
    intent = str(triage.get("intent") or "")
    if intended in {"production_candidate", "generate", "production", "triage", "quarantine", "ask_for_more_detail"}:
        return True
    if job.get("requires_human_approval") is True:
        return True
    if intent in {"QUALIFIED_REQUEST", "GENERAL_REQUEST", "ATTACK_OR_INJECTION", "SPAM_OR_BOT", "COMMISSION_SIGNAL"}:
        return True
    if intended == "dm_reply":
        return _env_enabled(NOTIFY_DM_CASUAL_ENV, "0")
    return False


def format_dm_arrival_message(job: dict[str, Any]) -> str:
    triage = job.get("triage", {}) if isinstance(job.get("triage"), dict) else {}
    delivery = job.get("delivery", {}) if isinstance(job.get("delivery"), dict) else {}
    lines = [
        'Vesper caught a new Instagram DM.',
        f"Job: {job.get('job_id') or 'unknown'}",
        f"Sender: {_target_label(job)}",
        f"Intent: {triage.get('intent') or 'unknown'}",
        f"Action: {job.get('intended_action') or triage.get('assigned_action') or 'unknown'}",
    ]
    if delivery.get("delay_seconds") is not None:
        try:
            delay = int(delivery.get("delay_seconds") or 0)
            minutes = round(delay / 60, 1)
            lines.append(f"Delay: {minutes:g} min ({delivery.get('delay_source') or 'unknown'})")
        except (TypeError, ValueError):
            lines.append(f"Delay: {delivery.get('delay_seconds')} sec")
    if job.get("requires_human_approval") is True:
        lines.append(f"Onay: gerekli ({job.get('approval_reason') or 'reason_unknown'})")
    dm_text = _dm_arrival_text(job)
    if dm_text:
        lines.append(f"DM: {dm_text[:220]}")
    return "\n".join(lines)


def format_autonomous_delivery_message(job: dict[str, Any]) -> str:
    executor = job.get("executor", {}) if isinstance(job.get("executor"), dict) else {}
    delivery = job.get("delivery", {}) if isinstance(job.get("delivery"), dict) else {}
    generation = job.get("generation", {}) if isinstance(job.get("generation"), dict) else {}
    assets = generation.get("assets", {}) if isinstance(generation.get("assets"), dict) else {}
    action_type = executor.get("action_type") or delivery.get("kind") or job.get("intended_action") or "external_action"
    lines = [
        'Vesper completed autonomous delivery.',
        f"Job: {job.get('job_id') or 'unknown'}",
        f"Target: {_target_label(job)}",
        f"Action: {action_type}",
    ]
    summary = _job_summary(job)
    if summary:
        lines.append(f"Request: {summary}")
    winner = assets.get("winner")
    if winner:
        lines.append(f"Image: {winner}")
    status = delivery.get("status") or ("sent" if executor.get("ok") else "unknown")
    sent_at = delivery.get("sent_at") or executor.get("completed_at")
    lines.append(f"Status: {status}" + (f" ({sent_at})" if sent_at else ""))
    return "\n".join(lines)


def format_generation_needs_review_message(job: dict[str, Any]) -> str:
    retry = job.get("retry", {}) if isinstance(job.get("retry"), dict) else {}
    generation = job.get("generation", {}) if isinstance(job.get("generation"), dict) else {}
    lines = [
        'Vesper could not complete image generation; the job moved to needs_review.',
        f"Job: {job.get('job_id') or 'unknown'}",
        f"Target: {_target_label(job)}",
        f"Retry: {retry.get('attempts', 0)}/{retry.get('max_attempts', 3)}",
        f"Hata: {generation.get('error') or retry.get('last_error') or 'unknown'}",
    ]
    summary = _job_summary(job)
    if summary:
        lines.append(f"Request: {summary[:220]}")
    return "\n".join(lines)


def send_telegram_message(token: str, chat_id: str, text: str, *, timeout: int = 15) -> None:
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode("utf-8")
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "vesper-operator-notify/0.1"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        parsed = json.loads(response.read().decode("utf-8"))
    if not parsed.get("ok"):
        raise RuntimeError(f"telegram_api_error:{parsed}")


def _notify_text(text: str, *, env_file: Path = DEFAULT_ENV_FILE) -> OperatorNotificationResult:
    _load_env_file(env_file)
    if not _env_enabled(NOTIFY_ENABLED_ENV, "1"):
        return OperatorNotificationResult(attempted=False, ok=False, error="disabled")
    token = os.environ.get(BOT_TOKEN_ENV, "").strip()
    chat_id = _first_operator_chat_id()
    if not token:
        return OperatorNotificationResult(attempted=False, ok=False, error=f"missing_{BOT_TOKEN_ENV}")
    if not chat_id:
        return OperatorNotificationResult(attempted=False, ok=False, error=f"missing_{ALLOWLIST_ENV}")
    try:
        send_telegram_message(token, chat_id, text)
    except Exception as exc:  # notification must never block/rollback work
        return OperatorNotificationResult(attempted=True, ok=False, target=chat_id, error=str(exc))
    return OperatorNotificationResult(attempted=True, ok=True, target=chat_id)


def notify_dm_arrival(job: dict[str, Any], *, env_file: Path = DEFAULT_ENV_FILE) -> OperatorNotificationResult:
    _load_env_file(env_file)
    if not _arrival_should_notify(job):
        return OperatorNotificationResult(attempted=False, ok=False, error="dm_arrival_notification_skipped")
    return _notify_text(format_dm_arrival_message(job), env_file=env_file)


def notify_autonomous_delivery(job: dict[str, Any], *, env_file: Path = DEFAULT_ENV_FILE) -> OperatorNotificationResult:
    return _notify_text(format_autonomous_delivery_message(job), env_file=env_file)


def notify_generation_needs_review(job: dict[str, Any], *, env_file: Path = DEFAULT_ENV_FILE) -> OperatorNotificationResult:
    return _notify_text(format_generation_needs_review_message(job), env_file=env_file)
