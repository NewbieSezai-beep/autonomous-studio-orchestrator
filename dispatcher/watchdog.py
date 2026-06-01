from __future__ import annotations

from datetime import datetime, timezone


def is_stale(updated_at: str | None, timeout_seconds: int) -> bool:
    if not updated_at:
        return False
    try:
        dt = datetime.fromisoformat(updated_at)
    except ValueError:
        return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - dt).total_seconds() > timeout_seconds
