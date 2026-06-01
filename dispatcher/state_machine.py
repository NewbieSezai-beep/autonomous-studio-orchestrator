from __future__ import annotations

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "incoming": {"pending", "needs_review", "quarantine", "failed", "cancelled", "archived"},
    "pending": {"processing", "retry", "needs_approval", "needs_review", "quarantine", "failed", "cancelled", "archived"},
    "retry": {"pending", "needs_review", "quarantine", "failed", "cancelled", "archived"},
    "processing": {"generated", "ready", "retry", "needs_review", "quarantine", "failed", "cancelled"},
    "generated": {"safety_check", "captioning", "needs_review", "quarantine", "failed", "cancelled"},
    "safety_check": {"captioning", "ready", "needs_approval", "needs_review", "quarantine", "failed", "cancelled"},
    "captioning": {"ready", "needs_review", "quarantine", "failed", "cancelled"},
    "ready": {"scheduled", "posting", "needs_approval", "needs_review", "quarantine", "failed", "cancelled", "archived"},
    "scheduled": {"posting", "needs_review", "quarantine", "failed", "cancelled"},
    "posting": {"posted", "needs_review", "quarantine", "failed", "cancelled"},
    "posted": {"archived", "needs_review"},
    "needs_approval": {"pending", "ready", "rejected", "archived", "quarantine", "cancelled"},
    "needs_review": {"pending", "failed", "archived", "quarantine", "cancelled"},
    "failed": {"archived", "quarantine"},
    "cancelled": {"archived"},
    "quarantine": set(),
    "archived": set(),
}


def can_transition(src: str, dst: str) -> bool:
    return dst in ALLOWED_TRANSITIONS.get(src, set())


def assert_transition(src: str, dst: str) -> None:
    if not can_transition(src, dst):
        raise ValueError(f"invalid_transition:{src}->{dst}")
