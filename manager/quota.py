from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from dispatcher.config import BASE_DIR
from dispatcher.locks import atomic_write_json
from .adapter import stable_hash

DEFAULT_DAILY_IMAGE_LIMIT = 3
DEFAULT_TZ = "Europe/Istanbul"
DEFAULT_QUOTA_PATH = BASE_DIR / "logs" / "runtime" / "dm_daily_quota.json"
UNLIMITED_ACCOUNTS_ENV = "VESPER_DAILY_IMAGE_QUOTA_UNLIMITED_ACCOUNTS"


def _env_set(name: str) -> set[str]:
    return {part.strip() for part in os.environ.get(name, "").split(",") if part.strip()}


@dataclass(frozen=True)
class QuotaDecision:
    allowed: bool
    account_hash: str
    day: str
    used: int
    limit: int
    remaining: int
    reason: str | None = None


class DailyImageQuota:
    """Per-account daily image request quota.

    Counts accepted generation jobs, not casual messages. State is stored in the
    runtime logs directory, which is excluded from git.
    """

    def __init__(self, path: Path = DEFAULT_QUOTA_PATH, *, limit: int = DEFAULT_DAILY_IMAGE_LIMIT, tz: str = DEFAULT_TZ):
        self.path = path
        self.limit = limit
        self.tz = ZoneInfo(tz)

    def day_key(self, now: datetime | None = None) -> str:
        now = now or datetime.now(self.tz)
        if now.tzinfo is None:
            now = now.replace(tzinfo=self.tz)
        return now.astimezone(self.tz).date().isoformat()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"days": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"days": {}}
        return data if isinstance(data, dict) else {"days": {}}

    def _save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(self.path, data)

    def _is_unlimited_account(self, account_id: str, account_hash: str) -> bool:
        configured = _env_set(UNLIMITED_ACCOUNTS_ENV)
        folded = {item.casefold() for item in configured}
        return account_id.casefold() in folded or account_hash.casefold() in folded

    def decision(self, account_id: str, *, now: datetime | None = None) -> QuotaDecision:
        day = self.day_key(now)
        account_hash = stable_hash(account_id)
        data = self._load()
        used = int(data.get("days", {}).get(day, {}).get(account_hash, {}).get("count", 0))
        if self._is_unlimited_account(account_id, account_hash):
            return QuotaDecision(
                allowed=True,
                account_hash=account_hash,
                day=day,
                used=used,
                limit=0,
                remaining=999999,
                reason="unlimited_account_override",
            )
        remaining = max(0, self.limit - used)
        allowed = used < self.limit
        return QuotaDecision(
            allowed=allowed,
            account_hash=account_hash,
            day=day,
            used=used,
            limit=self.limit,
            remaining=remaining if allowed else 0,
            reason=None if allowed else "daily_image_quota_exceeded",
        )

    def record_accepted(self, account_id: str, *, job_id: str, now: datetime | None = None) -> QuotaDecision:
        decision = self.decision(account_id, now=now)
        if not decision.allowed:
            return decision
        data = self._load()
        days = data.setdefault("days", {})
        day_bucket = days.setdefault(decision.day, {})
        account_bucket = day_bucket.setdefault(decision.account_hash, {"count": 0, "jobs": []})
        account_bucket["count"] = int(account_bucket.get("count", 0)) + 1
        jobs = account_bucket.setdefault("jobs", [])
        if job_id not in jobs:
            jobs.append(job_id)
        self._save(data)
        return self.decision(account_id, now=now)
