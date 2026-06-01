from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SECRET_KEY_RE = re.compile(
    r"(api[_-]?key|auth|bearer|cookie|credential|jwt|password|secret|session|signature|token)",
    re.IGNORECASE,
)
SECRET_VALUE_PATTERNS = [
    re.compile(r"bot\d{6,}:[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"(?i)((?:api[_-]?key|password|secret|token)\s*[=:]\s*)[^\s,;]+"),
]
MAX_LOG_STRING = 1200
REDACTED = "[REDACTED]"


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def scrub_for_log(value: Any) -> Any:
    """Return a JSON-safe, privacy-preserving copy for audit logs.

    Audit logs are accountability records, not raw data dumps. This scrubber
    redacts obvious secrets by key and value pattern, recursively scrubs nested
    structures, and truncates oversized strings so raw DMs/prompts cannot bloat
    persistent logs.
    """
    if isinstance(value, dict):
        clean: dict[str, Any] = {}
        for key, item in value.items():
            key_s = str(key)
            if SECRET_KEY_RE.search(key_s):
                clean[key_s] = REDACTED
            else:
                clean[key_s] = scrub_for_log(item)
        return clean
    if isinstance(value, list):
        return [scrub_for_log(item) for item in value[:200]]
    if isinstance(value, tuple):
        return [scrub_for_log(item) for item in value[:200]]
    if isinstance(value, str):
        scrubbed = value
        for pattern in SECRET_VALUE_PATTERNS:
            scrubbed = pattern.sub(lambda m: (m.group(1) if m.groups() else "") + REDACTED, scrubbed)
        if len(scrubbed) > MAX_LOG_STRING:
            scrubbed = scrubbed[:MAX_LOG_STRING] + "…[truncated]"
        return scrubbed
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    return str(value)


class AuditLogger:
    def __init__(self, audit_dir: Path):
        self.audit_dir = audit_dir
        self.audit_dir.mkdir(parents=True, exist_ok=True)

    def event(self, event_type: str, **payload: Any) -> None:
        day = datetime.now().strftime("%Y-%m-%d")
        path = self.audit_dir / f"{day}.jsonl"
        record = scrub_for_log(
            {
                "timestamp": now_iso(),
                "event": event_type,
                **payload,
            }
        )
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
