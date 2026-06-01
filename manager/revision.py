from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class PromptRevision:
    kind: str
    patched_positive_prompt: str
    applied_changes: list[str]


def has_revision_cue(text: str) -> bool:
    lower = _norm(text)
    cue_patterns = [
        r"\bagain\b",
        r"\bretry\b",
        r"\bredo\b",
        r"\brevise\b",
        r"\brevision\b",
        r"\brecreate\b",
        r"\breconstruct\b",
        r"\bregenerate\b",
        r"\bre-render\b",
        r"\brerender\b",
        r"\brework\b",
        r"\bremake\b",
        r"try\s+(?:it\s+)?(?:again|with|in)",
        r"another\s+(?:version|style|try|one)",
        r"different\s+style\s+(?:again|version)?",
    ]
    return any(re.search(pattern, lower, flags=re.I) for pattern in cue_patterns)


def looks_prompt_revision_request(text: str) -> bool:
    lower = _norm(text)
    if not lower or len(lower) > 280:
        return False
    if not (has_revision_cue(lower) or _has_direct_change_command(lower)):
        return False
    if _looks_like_new_visual_brief(lower):
        return False

    if any(target in lower for target in _SIZE_TARGETS) and (
        _wants_bigger(lower) or _wants_smaller(lower) or _wants_body_shape_change(lower)
    ):
        return True

    if _extract_color(lower) and any(target in lower for target in _COLOR_TARGETS) and (
        has_revision_cue(lower) or any(cue in lower for cue in _COLOR_CHANGE_CUES)
    ):
        return True

    if any(target in lower for target in _EXPRESSION_TARGETS) and any(cue in lower for cue in _CHANGE_CUES):
        return True

    if _wants_closer_crop(lower):
        return True

    if _pose_revision_tag(lower) or _camera_revision_tags(lower) or _environment_revision_tag(lower):
        return True

    if _style_mood_revision_tag(lower):
        return True

    return False


def apply_prompt_revision(base_positive_prompt: str, instruction: str) -> PromptRevision | None:
    prompt = _strip_lora(base_positive_prompt)
    lower = _norm(instruction)
    changes: list[str] = []

    if any(token in lower for token in ["breast", "breasts", "boob", "boobs", "chest", "bust"]):
        if _wants_bigger(lower):
            prompt, change = _increase_scale_tag(
                prompt,
                ["flat chest", "small breasts", "medium breasts", "large breasts", "big breasts", "huge breasts"],
                default="large breasts",
            )
            changes.append(f"breasts:{change}")
        elif _wants_smaller(lower):
            prompt, change = _decrease_scale_tag(
                prompt,
                ["flat chest", "small breasts", "medium breasts", "large breasts", "big breasts", "huge breasts"],
                default="small breasts",
            )
            changes.append(f"breasts:{change}")

    if any(token in lower for token in ["hip", "hips"]):
        if _wants_bigger(lower):
            prompt, change = _increase_scale_tag(
                prompt,
                ["narrow hips", "medium hips", "wide hips", "large hips", "huge hips"],
                default="wide hips",
            )
            changes.append(f"hips:{change}")
        elif _wants_smaller(lower):
            prompt, change = _decrease_scale_tag(
                prompt,
                ["narrow hips", "medium hips", "wide hips", "large hips", "huge hips"],
                default="narrow hips",
            )
            changes.append(f"hips:{change}")

    if any(token in lower for token in ["thigh", "thighs", "leg", "legs"]):
        if _wants_bigger(lower):
            prompt, change = _increase_scale_tag(
                prompt,
                ["slender thighs", "medium thighs", "thick thighs", "very thick thighs"],
                default="thick thighs",
            )
            changes.append(f"thighs:{change}")
        elif _wants_smaller(lower):
            prompt, change = _decrease_scale_tag(
                prompt,
                ["slender thighs", "medium thighs", "thick thighs", "very thick thighs"],
                default="slender thighs",
            )
            changes.append(f"thighs:{change}")

    if "waist" in lower and any(token in lower for token in ["thin", "slim", "narrow", "smaller", "tighter"]):
        prompt = _replace_or_append(prompt, ["wide waist", "medium waist", "slim waist", "thin waist", "narrow waist"], "thin waist")
        changes.append("waist:thin waist")

    hair_color = _extract_color(lower)
    if hair_color and "hair" in lower:
        prompt = _replace_or_append(prompt, _hair_color_tags(), f"{hair_color} hair")
        changes.append(f"hair_color:{hair_color} hair")

    clothing_color = _extract_color(lower)
    clothing_targets = {
        "skirt": "skirt",
        "dress": "dress",
        "sweater": "sweater",
        "top": "top",
        "jacket": "jacket",
        "shirt": "shirt",
        "tie": "tie",
    }
    for needle, item in clothing_targets.items():
        if clothing_color and needle in lower:
            prompt = _replace_clothing_color(prompt, item, clothing_color)
            changes.append(f"{item}_color:{clothing_color} {item}")
            break

    if any(token in lower for token in ["smile", "smiling", "grin"]):
        prompt = _replace_or_append(
            prompt,
            ["not smiling", "serious expression", "neutral expression", "smile", "smiling", "big smile"],
            "smile",
        )
        changes.append("expression:smile")
    elif any(token in lower for token in ["surprised", "wide eyes", "shock", "shocked"]):
        prompt = _replace_or_append(
            prompt,
            ["neutral expression", "smile", "smiling", "surprised expression", "wide eyes"],
            "surprised expression, wide eyes",
        )
        changes.append("expression:surprised")

    body_shape = _body_shape_revision_tag(lower)
    if body_shape:
        prompt = _replace_or_append(prompt, _body_shape_tags(), body_shape)
        changes.append(f"body:{body_shape}")

    pose = _pose_revision_tag(lower)
    if pose:
        prompt = _replace_or_append(prompt, _pose_tags(), pose)
        changes.append(f"pose:{pose}")

    if _wants_closer_crop(lower):
        prompt = _apply_closeup_crop(prompt)
        changes.append("composition:close-up portrait crop")

    for tag in _camera_revision_tags(lower):
        prompt = _apply_camera_revision(prompt, tag)
        changes.append(f"composition:{tag}")

    environment = _environment_revision_tag(lower)
    if environment:
        prompt = _replace_or_append(prompt, _environment_tags(), environment)
        changes.append(f"environment:{environment}")

    style_mood = _style_mood_revision_tag(lower)
    if style_mood:
        prompt = _replace_or_append(prompt, _style_mood_tags(), style_mood)
        changes.append(f"style_mood:{style_mood}")

    if not changes:
        return None
    return PromptRevision("prompt_parameter_revision", _dedupe_commas(prompt), changes)


_SIZE_TARGETS = [
    "breast",
    "breasts",
    "boob",
    "boobs",
    "chest",
    "bust",
    "hip",
    "hips",
    "thigh",
    "thighs",
    "leg",
    "legs",
    "waist",
    "body shape",
    "body",
    "curvy",
    "muscular",
    "fit",
]
_COLOR_TARGETS = ["hair", "skirt", "dress", "sweater", "top", "jacket", "shirt", "tie"]
_COLOR_CHANGE_CUES = ["be", "make", "change", "color", "recolor", "turn", "use"]
_CHANGE_CUES = ["be", "make", "change", "more", "less", "turn"]
_EXPRESSION_TARGETS = ["expression", "smile", "smiling", "grin", "surprised", "wide eyes"]


def _norm(text: str) -> str:
    return " ".join(str(text or "").casefold().split())


def _strip_lora(prompt: str) -> str:
    return re.sub(r"^\s*<lora:[^>]+>\s*,?\s*", "", str(prompt or "")).strip()


def _looks_like_new_visual_brief(lower: str) -> bool:
    if len(lower) <= 120:
        return False
    draw_terms = ["draw", "create", "generate", "make an image", "make a picture", "can you draw"]
    visual_terms = ["background", "young woman", "character", "wearing", "profile", "standing", "sitting", "scene"]
    return any(term in lower for term in draw_terms) and any(term in lower for term in visual_terms)


def _has_direct_change_command(lower: str) -> bool:
    return any(
        token in lower
        for token in [
            "make her",
            "make him",
            "make it",
            "make the",
            "change the",
            "turn her",
            "turn him",
            "put her",
            "put him",
            "add ",
            "get ",
            "use a ",
            "zoom ",
            "let her",
            "let him",
            "pose ",
        ]
    )


def _wants_bigger(lower: str) -> bool:
    return any(
        token in lower
        for token in ["larger", "bigger", "increase", "huge", "wider", "thicker", "longer", "more busty", "enlarge", "large"]
    )


def _wants_smaller(lower: str) -> bool:
    return any(token in lower for token in ["smaller", "decrease", "reduce", "small", "tiny", "narrower", "slimmer", "less"])


def _wants_body_shape_change(lower: str) -> bool:
    return any(token in lower for token in ["thin", "slim", "narrow", "fit", "muscular", "curvy", "body shape", "more defined"])


def _wants_closer_crop(lower: str) -> bool:
    return any(
        token in lower
        for token in [
            "closer shot",
            "close-up",
            "close up",
            "closer",
            "portrait crop",
            "tight crop",
            "zoom in",
            "upper body",
        ]
    )


def _apply_closeup_crop(prompt: str) -> str:
    prompt = _remove_tags(
        prompt,
        [
            "full body shot",
            "full-body shot",
            "full body",
            "whole body",
            "long shot",
            "wide shot",
            "distant shot",
            "far shot",
            "detailed background",
            "atmospheric perspective",
            "environmental shot",
        ],
    )
    prompt = _replace_or_append(
        prompt,
        ["close-up portrait", "upper body framing", "tight crop"],
        "close-up portrait, upper body framing, tight crop, subject fills the frame",
    )
    return _move_prefix(prompt, "close-up portrait, upper body framing, tight crop, subject fills the frame")


def _body_shape_revision_tag(lower: str) -> str | None:
    if "curvy" in lower:
        return "curvy body"
    if "muscular" in lower:
        return "muscular body"
    if any(token in lower for token in ["thin", "slim", "narrow"]):
        return "slim body"
    if "fit" in lower or "defined" in lower:
        return "fit body"
    return None


def _pose_revision_tag(lower: str) -> str | None:
    mapping = [
        (["sitting down", "sit down", "sitting pose", "seated"], "sitting pose"),
        (["standing", "stand up", "standing pose"], "standing pose"),
        (["lying down", "lying on", "reclining"], "lying pose"),
        (["kneeling"], "kneeling pose"),
        (["crouching", "squatting"], "crouching pose"),
        (["looking back", "over the shoulder"], "looking back over shoulder"),
    ]
    for needles, tag in mapping:
        if any(needle in lower for needle in needles):
            return tag
    return None


def _camera_revision_tags(lower: str) -> list[str]:
    tags: list[str] = []
    if "low angle" in lower:
        tags.append("low angle")
    if "high angle" in lower:
        tags.append("high angle")
    if "side view" in lower:
        tags.append("side view")
    if "front view" in lower:
        tags.append("front view")
    if "full body" in lower or "whole body" in lower:
        tags.append("full body shot")
    if "dutch angle" in lower:
        tags.append("dutch angle")
    return tags


def _environment_revision_tag(lower: str) -> str | None:
    mapping = [
        (["beach", "seaside", "shore"], "beach setting"),
        (["studio"], "studio setting"),
        (["city", "street"], "city street"),
        (["bedroom", "bed"], "bedroom setting"),
        (["forest"], "forest setting"),
        (["subway", "metro"], "subway setting"),
        (["classroom"], "classroom setting"),
    ]
    for needles, tag in mapping:
        if any(needle in lower for needle in needles):
            return tag
    return None


def _style_mood_revision_tag(lower: str) -> str | None:
    mapping = [
        (["cinematic"], "cinematic lighting"),
        (["dramatic"], "dramatic lighting"),
        (["moody"], "moody atmosphere"),
        (["soft lighting"], "soft lighting"),
        (["neon"], "neon lighting"),
        (["warm lighting"], "warm lighting"),
        (["dark mood", "darker"], "dark mood"),
    ]
    for needles, tag in mapping:
        if any(needle in lower for needle in needles):
            return tag
    return None


def _replace_or_append(prompt: str, existing_tags: list[str], new_tag: str) -> str:
    parts = _split_tags(prompt)
    lowered_existing = {tag.casefold() for tag in existing_tags}
    replaced = False
    result: list[str] = []
    for part in parts:
        if part.casefold() in lowered_existing:
            if not replaced:
                result.extend(_split_tags(new_tag))
                replaced = True
            continue
        result.append(part)
    if not replaced:
        result.extend(_split_tags(new_tag))
    return ", ".join(result)


def _increase_scale_tag(prompt: str, scale: list[str], default: str) -> tuple[str, str]:
    parts = _split_tags(prompt)
    scale_keys = [item.casefold() for item in scale]
    for part in parts:
        key = part.casefold()
        if key in scale_keys:
            idx = scale_keys.index(key)
            replacement = scale[min(idx + 1, len(scale) - 1)]
            return _replace_or_append(prompt, scale, replacement), f"{part}->{replacement}"
    return _replace_or_append(prompt, scale, default), f"added->{default}"


def _decrease_scale_tag(prompt: str, scale: list[str], default: str) -> tuple[str, str]:
    parts = _split_tags(prompt)
    scale_keys = [item.casefold() for item in scale]
    for part in parts:
        key = part.casefold()
        if key in scale_keys:
            idx = scale_keys.index(key)
            replacement = scale[max(idx - 1, 0)]
            return _replace_or_append(prompt, scale, replacement), f"{part}->{replacement}"
    return _replace_or_append(prompt, scale, default), f"added->{default}"


def _replace_clothing_color(prompt: str, item: str, color: str) -> str:
    pattern = re.compile(rf"\b(?:{'|'.join(map(re.escape, _colors()))})\s+{re.escape(item)}\b", flags=re.I)
    replacement = f"{color} {item}"
    if pattern.search(prompt):
        return pattern.sub(replacement, prompt, count=1)
    return _replace_or_append(prompt, [item], replacement)


def _apply_camera_revision(prompt: str, tag: str) -> str:
    if tag == "full body shot":
        prompt = _remove_tags(prompt, ["close-up portrait", "upper body framing", "tight crop", "subject fills the frame"])
        return _replace_or_append(prompt, ["full body shot", "close-up portrait"], tag)
    if tag in {"low angle", "high angle"}:
        return _replace_or_append(prompt, ["low angle", "high angle"], tag)
    if tag in {"side view", "front view"}:
        return _replace_or_append(prompt, ["side view", "front view"], tag)
    return _replace_or_append(prompt, ["dutch angle"], tag)


def _remove_tags(prompt: str, remove_tags: list[str]) -> str:
    remove = {tag.casefold() for tag in remove_tags}
    return ", ".join(part for part in _split_tags(prompt) if part.casefold() not in remove)


def _move_prefix(prompt: str, prefix: str) -> str:
    prefix_parts = _split_tags(prefix)
    prefix_keys = {part.casefold() for part in prefix_parts}
    rest = [part for part in _split_tags(prompt) if part.casefold() not in prefix_keys]
    return ", ".join(prefix_parts + rest)


def _dedupe_commas(prompt: str) -> str:
    seen: set[str] = set()
    result: list[str] = []
    for part in _split_tags(prompt):
        key = part.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(part)
    return ", ".join(result)


def _split_tags(prompt: str) -> list[str]:
    return [part.strip() for part in str(prompt or "").split(",") if part.strip()]


def _extract_color(lower: str) -> str | None:
    for color in _colors():
        if re.search(rf"\b{re.escape(color)}\b", lower):
            return color
    return None


def _colors() -> list[str]:
    return [
        "black",
        "white",
        "red",
        "blue",
        "green",
        "pink",
        "purple",
        "yellow",
        "orange",
        "brown",
        "blonde",
        "silver",
        "gray",
        "grey",
        "neon blue",
        "dark black",
    ]


def _hair_color_tags() -> list[str]:
    return [f"{color} hair" for color in _colors()]


def _body_shape_tags() -> list[str]:
    return ["slim body", "curvy body", "muscular body", "fit body"]


def _pose_tags() -> list[str]:
    return [
        "standing pose",
        "sitting pose",
        "lying pose",
        "kneeling pose",
        "crouching pose",
        "looking back over shoulder",
    ]


def _environment_tags() -> list[str]:
    return [
        "beach setting",
        "studio setting",
        "city street",
        "bedroom setting",
        "forest setting",
        "subway setting",
        "classroom setting",
    ]


def _style_mood_tags() -> list[str]:
    return [
        "cinematic lighting",
        "dramatic lighting",
        "moody atmosphere",
        "soft lighting",
        "neon lighting",
        "warm lighting",
        "dark mood",
    ]
