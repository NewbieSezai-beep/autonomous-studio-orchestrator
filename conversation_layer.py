from __future__ import annotations

from typing import Any

SUPPORTED_LANGUAGES = {"en"}
DEFAULT_LANGUAGE = "en"


def detect_language(text: str | None) -> str:
    """Public build uses English-only replies."""
    return DEFAULT_LANGUAGE


def normalize_language(language: str | None) -> str:
    return language if language in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE


def job_language(job: dict[str, Any]) -> str:
    conversation = job.get("conversation") if isinstance(job.get("conversation"), dict) else {}
    delivery = job.get("delivery") if isinstance(job.get("delivery"), dict) else {}
    dm_buffer = job.get("dm_buffer") if isinstance(job.get("dm_buffer"), dict) else {}
    for value in [conversation.get("language"), delivery.get("language")]:
        if value in SUPPORTED_LANGUAGES:
            return str(value)
    return detect_language(str(dm_buffer.get("text") or delivery.get("text_preview") or ""))


def _text_seed(job_or_text: dict[str, Any] | str) -> int:
    text = job_or_text if isinstance(job_or_text, str) else str(job_or_text.get("job_id") or job_or_text.get("message_ref") or "")
    return sum(ord(ch) for ch in text)


def _pick(job_or_text: dict[str, Any] | str, variants: list[str]) -> str:
    return variants[_text_seed(job_or_text) % len(variants)]


def pre_image_ack_text(job: dict[str, Any], language: str | None = None) -> str:
    """Short warm acknowledgement sent after accepting an image request."""
    lang = normalize_language(language or job_language(job))
    variants = {
        "en": [
            "Nice idea — I’m working on it now and I’ll send the image shortly.",
            "Got it. I’m turning this into an image now and I’ll send it when it’s ready.",
            "I have the brief. I’ll focus on making it look good and send it soon.",
            "Cool scene idea. I’m preparing the image now.",
        ],
    }
    return _pick(job, variants[lang])


def post_image_followup_text(job: dict[str, Any], language: str | None = None) -> str:
    """Short follow-up sent after a successful image delivery."""
    lang = normalize_language(language or job_language(job))
    variants = {
        "en": [
            "Hope you like it. If you want a revision, just tell me what to change in your next message.",
            "I sent the image. Let me know if you’d like anything adjusted.",
            "Done — I sent it. Tell me what you think.",
            "The image is ready. If you want to try a different vibe, just say so.",
        ],
    }
    return _pick(job, variants[lang])


def revision_ack_text(job: dict[str, Any], language: str | None = None) -> str:
    """Short acknowledgement sent when an existing image is being revised."""
    lang = normalize_language(language or job_language(job))
    variants = {
        "en": [
            "Got it — I’m revising the image based on that change.",
            "Understood. I’ll revise the existing image around that detail.",
            "Okay, I’ll use the previous image as the base and revise it in that direction.",
            "Noted. I’m revising the same image with your requested change.",
        ],
    }
    return _pick(job, variants[lang])


def thanks_reply_text(language: str | None = None) -> str:
    lang = normalize_language(language)
    variants = {
        "en": [
            "You’re welcome. Send another idea whenever you want.",
            "Anytime — feel free to send another scene idea.",
            "No problem. If another scene comes to mind, send it over.",
        ],
    }
    return variants[lang][0]
