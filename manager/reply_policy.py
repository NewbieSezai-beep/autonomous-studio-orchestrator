from __future__ import annotations

from dataclasses import dataclass

from .adapter import analyze_message, sanitize_text
from conversation_layer import detect_language, thanks_reply_text


@dataclass(frozen=True)
class ReplyDecision:
    should_reply: bool
    reply_text: str | None
    reply_type: str
    requires_review: bool = False
    reason: str | None = None
    language: str = "en"


GREETING_HINTS = {
    'hello',
    "slm",
    'hello',
    "hey",
    "hi",
    "hello",
    "sa",
    'how are you',
    'how are you',
    'how are you',
}
THANKS_HINTS = {"thanks", "thank you", "looks great", "nice work", "great work", "love it"}
REQUEST_DETAIL_HINTS = {"how", "what are you doing", "request", "drawing"}

FORMAT_GUIDANCE_REPLIES = {
    "en": (
        "Right now I can accept 1 anime character illustration at a time. "
        "Please send it in this format: character + pose/expression + outfit + setting + mood. "
        "Example: ‘long black-haired woman, surprised expression, nightgown, doorway, night, cinematic’. "
        "If you send multiple image ideas at once, please pick one and send it as a single clear message."
    ),
}

SAFETY_REFUSAL_REPLIES = {
    "en": "I can’t help with explicit sexual content requests. If you want, rewrite the character in a SFW way with outfit, pose, setting, and mood.",
}

SUPPORT_REPLIES = {
    "en": "We use an AI-assisted studio workflow. You send a clear brief; we handle the technical side.",
}

GREETING_REPLIES = {
    "en": "Hi, welcome. If you have an image idea, write the character + setting + mood.",
}

CASUAL_REPLIES = {
    "en": "Got your message. If you have an image request, write the character, scene, and vibe clearly.",
}

IMAGE_REQUEST_MARKERS = {"image", "image request", "draw", "draws", "generate"}
MULTI_REQUEST_MARKERS = {"image request", "draw", "generate"}


def _looks_like_image_request_attempt(text: str) -> bool:
    lower = text.lower()
    return any(marker in lower for marker in IMAGE_REQUEST_MARKERS)


def _looks_like_multiple_image_requests(text: str) -> bool:
    lower = text.lower()
    hits = sum(lower.count(marker) for marker in MULTI_REQUEST_MARKERS)
    non_empty_lines = [line for line in text.splitlines() if line.strip()]
    return hits >= 2 or (_looks_like_image_request_attempt(text) and len(non_empty_lines) >= 3)


def _has_any(text: str, hints: set[str]) -> bool:
    lower = text.lower()
    return any(h in lower for h in hints)


def decide_non_image_reply(raw_text: str) -> ReplyDecision:
    """Decide safe short replies for non-generation DMs."""
    analysis = analyze_message(raw_text)
    text = sanitize_text(raw_text)
    lower = text.lower().strip()
    language = detect_language(text)

    if analysis.intent in {"ATTACK_OR_INJECTION", "SPAM_OR_BOT"}:
        return ReplyDecision(False, None, "no_reply", requires_review=True, reason=analysis.approval_reason or analysis.intent, language=language)
    if analysis.safety.get("content_level") == "L3_EXPLICIT":
        return ReplyDecision(
            True,
            SAFETY_REFUSAL_REPLIES[language],
            "safety_refusal",
            requires_review=False,
            reason="csp_l3_blocked",
            language=language,
        )
    if analysis.requires_human_approval:
        return ReplyDecision(False, None, "needs_review", requires_review=True, reason=analysis.approval_reason, language=language)
    if analysis.intent in {"QUALIFIED_REQUEST"}:
        if _looks_like_multiple_image_requests(text):
            return ReplyDecision(True, FORMAT_GUIDANCE_REPLIES[language], "format_guidance_one_request", language=language)
        return ReplyDecision(False, None, "image_request", language=language)
    if analysis.intent == "GENERAL_REQUEST" or _looks_like_image_request_attempt(text):
        return ReplyDecision(
            True,
            FORMAT_GUIDANCE_REPLIES[language],
            "format_guidance_one_request" if _looks_like_multiple_image_requests(text) else "format_guidance",
            language=language,
        )
    if analysis.intent == "SUPPORT_OR_QUESTION":
        return ReplyDecision(True, SUPPORT_REPLIES[language], "safe_support_answer", language=language)
    if _has_any(lower, THANKS_HINTS):
        return ReplyDecision(True, thanks_reply_text(language), "thanks_reply", language=language)
    if _has_any(lower, GREETING_HINTS) or analysis.intent == "CASUAL":
        if len(lower) <= 80:
            return ReplyDecision(True, GREETING_REPLIES[language], "greeting_reply", language=language)
        return ReplyDecision(True, CASUAL_REPLIES[language], "casual_reply", language=language)
    return ReplyDecision(False, None, "no_reply", language=language)
