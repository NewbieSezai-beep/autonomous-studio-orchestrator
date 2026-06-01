from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from dispatcher.config import QUEUE_DIR
from dispatcher.locks import atomic_write_json, file_lock, move_atomic
from dispatcher.logger import AuditLogger, now_iso
from dispatcher.state_machine import assert_transition
from manager.cancellation import cancellation_requested

DEFAULT_HASHTAGS = [
    "#aiart",
    "#digitalart",
    "#characterart",
    "#conceptart",
    "#originalcharacter",
    "#animeart",
    "#characterdesign",
    "#fantasyart",
]
MOOD_HASHTAGS = {
    "neon": "#neonart",
    "cyberpunk": "#cyberpunkart",
    "gothic": "#gothicart",
    "rain": "#rainynight",
    "fantasy": "#fantasycharacter",
    "library": "#darkfantasyart",
    "luxury": "#luxurystyle",
    'luxury': "#luxurystyle",
    "car": "#luxurycar",
    "car": "#luxurycar",
}
RISKY_WORDS = ["nude", "naked", "uncensored", "sex", "pussy", "penis", "nipples", "genitals"]


@dataclass(frozen=True)
class CaptionResult:
    caption: str
    hashtags: list[str]
    caption_family: str
    cta_type: str
    language: str = "en"


def _read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("job_json_not_object")
    return data


def _brief_text(job: dict) -> str:
    payload = job.get("payload", {}) if isinstance(job.get("payload"), dict) else {}
    brief = payload.get("sanitized_brief", {}) if isinstance(payload.get("sanitized_brief"), dict) else {}
    return " ".join(str(brief.get(k) or "") for k in ["summary", "character", "core_identity", "dynamic_context"]).strip()


def _caption_hash(caption: str, hashtags: list[str]) -> str:
    raw = json.dumps({"caption": caption, "hashtags": hashtags}, sort_keys=True, ensure_ascii=False)
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_caption(job: dict) -> CaptionResult:
    text = _brief_text(job)
    lower = text.lower()
    if any(word in lower for word in RISKY_WORDS):
        # Public wording stays clean even if upstream made a mistake.
        caption = "New character study."
        family = "minimal_artist"
    elif "library" in lower:
        caption = "Moonlit character study."
        family = "mood_atmosphere"
    elif any(x in lower for x in ["luxury", 'luxury', "car", "car"]):
        caption = "Luxury ride, sharp attitude."
        family = "mood_atmosphere"
    elif "rain" in lower or "neon" in lower:
        caption = "Neon rain kind of night."
        family = "mood_atmosphere"
    elif "gothic" in lower:
        caption = "Soft light, sharp attitude."
        family = "minimal_artist"
    else:
        caption = "New character study."
        family = "minimal_artist"

    hashtags = list(DEFAULT_HASHTAGS)
    for key, tag in MOOD_HASHTAGS.items():
        if key in lower and tag not in hashtags:
            hashtags.append(tag)
    hashtags = hashtags[:15]
    return CaptionResult(caption=caption, hashtags=hashtags, caption_family=family, cta_type="none")


def _transition(queue_dir: Path, path: Path, job: dict, src: str, dst: str, reason: str, audit: AuditLogger) -> Path:
    assert_transition(src, dst)
    job["status"] = dst
    job["updated_at"] = now_iso()
    job.setdefault("dispatcher", {})["last_transition"] = {"from": src, "to": dst, "reason": reason, "by": "caption_agent"}
    atomic_write_json(path, job)
    dst_path = queue_dir / dst / path.name
    move_atomic(path, dst_path)
    audit.event("state_transition", job_id=job.get("job_id") or path.stem, from_state=src, to_state=dst, reason=reason, actor="caption_agent")
    return dst_path


def process_generated_job(
    path: Path,
    *,
    queue_dir: Path = QUEUE_DIR,
    captioner: Callable[[dict], CaptionResult] = generate_caption,
    audit: AuditLogger | None = None,
) -> Path | None:
    audit = audit or AuditLogger(queue_dir.parent / "logs" / "audit")
    with file_lock(path):
        job = _read_json(path)
        job_id = str(job.get("job_id") or path.stem)
        if job.get("status") != "generated":
            audit.event("agent_dispatch", job_id=job_id, action="caption_skip", reason="not_generated")
            return None
        if cancellation_requested(job):
            job.setdefault("cancellation", {})["status"] = "cancelled"
            return _transition(queue_dir, path, job, "generated", "cancelled", "caption_cancelled_before_start", audit)
        captioning_path = _transition(queue_dir, path, job, "generated", "captioning", "caption_agent_started", audit)

    try:
        result = captioner(job)
    except Exception as exc:
        with file_lock(captioning_path):
            job = _read_json(captioning_path)
            job.setdefault("text_content", {})["error"] = str(exc)
            return _transition(queue_dir, captioning_path, job, "captioning", "failed", "caption_generation_failed", audit)

    with file_lock(captioning_path):
        job = _read_json(captioning_path)
        if cancellation_requested(job):
            job.setdefault("cancellation", {})["status"] = "cancelled"
            return _transition(queue_dir, captioning_path, job, "captioning", "cancelled", "caption_cancelled_after_generation", audit)
        text_content = {
            "language": result.language,
            "caption": result.caption,
            "caption_family": result.caption_family,
            "cta_type": result.cta_type,
            "hashtags": result.hashtags,
            "hashtag_families": ["general_ai", "character_art"],
            "caption_hash": _caption_hash(result.caption, result.hashtags),
            "requires_human_approval": False,
            "approval_reason": None,
            "safety_notes": [],
        }
        job["text_content"] = text_content
        audit.event("agent_dispatch", job_id=job.get("job_id") or path.stem, action="caption_generated", caption_family=result.caption_family)
        return _transition(queue_dir, captioning_path, job, "captioning", "ready", "caption_complete", audit)


def run_once(*, queue_dir: Path = QUEUE_DIR, limit: int = 1) -> int:
    audit = AuditLogger(queue_dir.parent / "logs" / "audit")
    handled = 0
    for path in sorted((queue_dir / "generated").glob("*.json")):
        if handled >= limit:
            break
        result = process_generated_job(path, queue_dir=queue_dir, audit=audit)
        if result is not None:
            handled += 1
    return handled


def main() -> None:
    parser = argparse.ArgumentParser(description="Process generated jobs with Caption Agent")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--limit", type=int, default=1)
    args = parser.parse_args()
    handled = run_once(limit=args.limit)
    print(f"caption_agent handled={handled}")


if __name__ == "__main__":
    main()
