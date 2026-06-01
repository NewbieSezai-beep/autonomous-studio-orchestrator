from __future__ import annotations

import hashlib
import json
from typing import Any

FINGERPRINT_FIELDS = (
    "sanitized_brief",
    "source_type",
    "requester_id_hash",
    "content_level",
    "intended_action",
)


def canonical_payload(job: dict[str, Any]) -> dict[str, Any]:
    source = job.get("payload", job)
    canonical: dict[str, Any] = {}
    for field in FINGERPRINT_FIELDS:
        if field in source:
            canonical[field] = source[field]
        elif field in job:
            canonical[field] = job[field]
    # Same-prompt revisions are intentionally allowed to reuse the visual brief
    # while changing generation style. Include the revision envelope so they do
    # not get archived as duplicate base prompts.
    if isinstance(job.get("revision"), dict):
        canonical["revision"] = job["revision"]
    return canonical


def compute_fingerprint(job: dict[str, Any]) -> str:
    canonical = canonical_payload(job)
    raw = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
