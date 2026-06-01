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
        r"\btekrar\b", r"\byeniden\b", r"bir\s+daha", r"baştan", r"bastan",
        r"revize", r"revizyon", r"yenisini", r"tekrar\s+(?:yap|oluştur|olustur|dene|çiz|ciz)",
        r"yeniden\s+(?:yap|oluştur|olustur|dene|çiz|ciz)",
        r"\bagain\b", r"\bretry\b", r"\bredo\b", r"\brevise\b", r"\brevision\b",
        r"\bregenerate\b", r"\bre-render\b", r"\brerender\b", r"\brework\b",
        r"try\s+(?:it\s+)?(?:again|with|in)", r"another\s+(?:version|style|try|one)",
        r"different\s+style\s+(?:again|version)",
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

    # Size/shape revisions need an explicit comparative/change verb.
    size_targets = [
        "göğüs", "gogus", "meme", "breast", "boob", "chest", "bust",
        "kalça", "kalca", "hip", "hips", "thigh", "uyluk", "bacak", "leg", "legs",
        "bel", "waist", "fit", "kaslı", "kasli", "muscular", "curvy", "kıvrımlı", "kivrimli",
        "vücut", "vucut", "body shape",
    ]
    if any(target in lower for target in size_targets) and (_wants_bigger(lower) or _wants_smaller(lower) or _wants_body_shape_change(lower)):
        return True

    # Color changes must be phrased as a change command, not merely a rich new
    # prompt containing colors such as “kısa kahverengi saçlı ... siyah etek”.
    color_targets = [
        "saç", "sac", "hair", "etek", "eteği", "etegi", "skirt",
        "elbise", "dress", "süveter", "suveter", "top", "ceket", "jacket",
    ]
    color_change_cues = ["olsun", "yap", "yapsana", "değiştir", "degistir", "rengini", "rengi"]
    if _extract_color(lower) and any(target in lower for target in color_targets) and any(cue in lower for cue in color_change_cues):
        return True

    expression_targets = ["ifade", "expression", "gül", "gul", "smile", "gülüms", "gulumse", "şaşır", "sasir", "saskin"]
    expression_change_cues = ["olsun", "yap", "yapsana", "değiştir", "degistir", "daha"]
    if any(target in lower for target in expression_targets) and any(cue in lower for cue in expression_change_cues):
        return True

    composition_targets = ["yakın çekim", "yakin cekim", "yakından", "yakindan", "close-up", "close up", "closer", "portrait", "crop", "kadraj"]
    if any(target in lower for target in composition_targets):
        return True

    if _pose_revision_tag(lower) or _camera_revision_tags(lower) or _environment_revision_tag(lower) or _style_mood_revision_tag(lower):
        return True

    return False


def _looks_like_new_visual_brief(lower: str) -> bool:
    if "çizer misin" in lower or "cizer misin" in lower or "çiz" in lower or "ciz" in lower:
        return len(lower) > 120 or any(token in lower for token in ["arka plan", "genç kadın", "genc kadin", "üzerindeki", "uzerindeki", "kombinasyon", "profil", "duruş", "durus"])
    return False


def apply_prompt_revision(base_positive_prompt: str, instruction: str) -> PromptRevision | None:
    prompt = _strip_lora(base_positive_prompt)
    lower = _norm(instruction)
    changes: list[str] = []

    if any(t in lower for t in ["göğüs", "gogus", "meme", "breast", "boob"]):
        if _wants_bigger(lower):
            prompt, change = _increase_scale_tag(prompt, ["flat chest", "small breasts", "medium breasts", "large breasts", "big breasts", "huge breasts"], default="large breasts")
            changes.append(f"breasts:{change}")
        elif _wants_smaller(lower):
            prompt, change = _decrease_scale_tag(prompt, ["flat chest", "small breasts", "medium breasts", "large breasts", "big breasts", "huge breasts"], default="small breasts")
            changes.append(f"breasts:{change}")

    if any(t in lower for t in ["kalça", "kalca", "hip", "hips"]):
        if _wants_bigger(lower):
            prompt, change = _increase_scale_tag(prompt, ["narrow hips", "medium hips", "wide hips", "large hips", "huge hips"], default="wide hips")
            changes.append(f"hips:{change}")
        elif _wants_smaller(lower):
            prompt, change = _decrease_scale_tag(prompt, ["narrow hips", "medium hips", "wide hips", "large hips", "huge hips"], default="narrow hips")
            changes.append(f"hips:{change}")

    if any(t in lower for t in ["uyluk", "thigh", "bacak"]):
        if _wants_bigger(lower):
            prompt, change = _increase_scale_tag(prompt, ["slender thighs", "medium thighs", "thick thighs", "very thick thighs"], default="thick thighs")
            changes.append(f"thighs:{change}")
        elif _wants_smaller(lower):
            prompt, change = _decrease_scale_tag(prompt, ["slender thighs", "medium thighs", "thick thighs", "very thick thighs"], default="slender thighs")
            changes.append(f"thighs:{change}")

    if any(t in lower for t in ["bel", "waist"]):
        if any(t in lower for t in ["ince", "thin", "slim", "narrow", "daha küçük", "daha kucuk"]):
            prompt = _replace_or_append(prompt, ["wide waist", "medium waist", "slim waist", "thin waist", "narrow waist"], "thin waist")
            changes.append("waist:thin waist")

    hair_color = _extract_color(lower)
    if hair_color and any(t in lower for t in ["saç", "sac", "hair"]):
        prompt = _replace_or_append(prompt, _hair_color_tags(), f"{hair_color} hair")
        changes.append(f"hair_color:{hair_color} hair")

    clothing_color = _extract_color(lower)
    clothing_targets = {
        "etek": "skirt", "skirt": "skirt", "elbise": "dress", "dress": "dress",
        "süveter": "sweater", "suveter": "sweater", "top": "top", "ceket": "jacket", "jacket": "jacket",
    }
    for needle, item in clothing_targets.items():
        if clothing_color and needle in lower:
            prompt = _replace_clothing_color(prompt, item, clothing_color)
            changes.append(f"{item}_color:{clothing_color} {item}")
            break

    if any(t in lower for t in ["gül", "gul", "smile", "gülüms", "gulumse"]):
        prompt = _replace_or_append(prompt, ["not smiling", "serious expression", "neutral expression", "smile", "smiling", "big smile"], "smile")
        changes.append("expression:smile")
    elif any(t in lower for t in ["şaşır", "sasir", "şaskın", "saskin", "surprised"]):
        prompt = _replace_or_append(prompt, ["neutral expression", "smile", "smiling", "surprised expression", "wide eyes"], "surprised expression, wide eyes")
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
    return PromptRevision(kind="prompt_parameter_revision", patched_positive_prompt=_dedupe_commas(prompt), applied_changes=changes)


def _norm(text: str) -> str:
    return " ".join(str(text or "").casefold().split())


def _strip_lora(prompt: str) -> str:
    return re.sub(r"^\s*<lora:[^>]+>\s*,?\s*", "", str(prompt or "")).strip()


def _has_direct_change_command(lower: str) -> bool:
    return any(t in lower for t in [
        "olsun", "yap", "yapsana", "versin", "değiştir", "degistir", "ekle", "çevir", "cevir",
        "make her", "make it", "change the", "turn her", "put her", "add ", "use a ", "zoom ",
    ])


def _wants_bigger(lower: str) -> bool:
    return any(t in lower for t in [
        "daha büyük", "daha buyuk", "büyüt", "buyut", "arttır", "artir", "daha geniş", "daha genis",
        "larger", "bigger", "increase", "huge", "büyük olsun", "buyuk olsun", "wider", "thicker",
        "longer", "more busty",
    ])


def _wants_smaller(lower: str) -> bool:
    return any(t in lower for t in ["daha küçük", "daha kucuk", "küçült", "kucult", "azalt", "smaller", "decrease", "small", "küçük olsun", "kucuk olsun"])


def _wants_body_shape_change(lower: str) -> bool:
    return any(t in lower for t in [
        "ince", "thin", "slim", "narrow", "fit", "kaslı", "kasli", "muscular",
        "kıvrımlı", "kivrimli", "curvy", "vücut hatları", "vucut hatlari", "body shape",
        "more defined", "belirgin",
    ])


def _wants_closer_crop(lower: str) -> bool:
    return any(t in lower for t in [
        "daha yakın çekim", "daha yakin cekim", "yakın çekim", "yakin cekim",
        "yakından", "yakindan", "close-up", "close up", "closer", "closer shot",
        "portrait crop", "tight crop", "yakın kadraj", "yakin kadraj",
    ])


def _apply_closeup_crop(prompt: str) -> str:
    remove_tags = [
        "full body shot", "full-body shot", "full body", "whole body", "long shot",
        "wide shot", "distant shot", "far shot", "detailed background",
        "atmospheric perspective", "environmental shot",
    ]
    prompt = _remove_tags(prompt, remove_tags)
    # Put framing first so the generator sees the composition constraint before
    # older scene/detail tags. Replacing alone is not enough; old prompts often
    # contain many background/cinematic tags that pull the camera back.
    return _prepend_tags(prompt, ["close-up portrait", "upper body framing", "tight crop", "subject fills the frame"])


def _apply_camera_revision(prompt: str, tag: str) -> str:
    if tag == "full body shot":
        prompt = _remove_tags(prompt, ["close-up portrait", "upper body framing", "tight crop", "portrait crop"])
    elif tag == "wide shot":
        prompt = _remove_tags(prompt, ["close-up portrait", "upper body framing", "tight crop"])
    return _replace_or_append(prompt, _camera_conflict_tags(tag), tag)


def _increase_scale_tag(prompt: str, scale: list[str], *, default: str) -> tuple[str, str]:
    found_idx = _find_first_tag(prompt, scale)
    if found_idx is None:
        return _append_tag(prompt, default), default
    idx, tag = found_idx
    next_tag = scale[min(len(scale) - 1, idx + 1)]
    return _replace_tag(prompt, tag, next_tag), f"{tag}->{next_tag}"


def _decrease_scale_tag(prompt: str, scale: list[str], *, default: str) -> tuple[str, str]:
    found_idx = _find_first_tag(prompt, scale)
    if found_idx is None:
        return _append_tag(prompt, default), default
    idx, tag = found_idx
    next_tag = scale[max(0, idx - 1)]
    return _replace_tag(prompt, tag, next_tag), f"{tag}->{next_tag}"


def _find_first_tag(prompt: str, tags: list[str]) -> tuple[int, str] | None:
    lower = prompt.casefold()
    for idx, tag in enumerate(tags):
        if re.search(rf"(?<![a-z0-9_]){re.escape(tag.casefold())}(?![a-z0-9_])", lower):
            return idx, tag
    return None


def _replace_tag(prompt: str, old: str, new: str) -> str:
    return re.sub(rf"(?<![A-Za-z0-9_]){re.escape(old)}(?![A-Za-z0-9_])", new, prompt, count=1, flags=re.I)


def _append_tag(prompt: str, tag: str) -> str:
    return f"{prompt.rstrip(' ,')}, {tag}" if prompt.strip() else tag


def _remove_tags(prompt: str, tags: list[str]) -> str:
    parts = [p.strip() for p in prompt.split(",") if p.strip()]
    remove = {tag.casefold() for tag in tags}
    return ", ".join(part for part in parts if part.casefold() not in remove)


def _prepend_tags(prompt: str, tags: list[str]) -> str:
    existing = [p.strip() for p in prompt.split(",") if p.strip()]
    result: list[str] = []
    seen: set[str] = set()
    for part in [*tags, *existing]:
        key = part.casefold()
        if key in seen:
            continue
        result.append(part)
        seen.add(key)
    return ", ".join(result)


def _replace_or_append(prompt: str, old_tags: list[str], new_tag: str) -> str:
    found = _find_first_tag(prompt, old_tags)
    if found is None:
        return _append_tag(prompt, new_tag)
    return _replace_tag(prompt, found[1], new_tag)


def _body_shape_revision_tag(lower: str) -> str | None:
    if any(t in lower for t in ["kıvrımlı", "kivrimli", "curvy"]):
        return "curvy body"
    if any(t in lower for t in ["fit"]):
        return "fit body"
    if any(t in lower for t in ["kaslı", "kasli", "muscular"]):
        return "muscular body"
    if any(t in lower for t in ["vücut hatları", "vucut hatlari", "body shape", "more defined", "belirgin"]):
        return "defined body shape"
    if any(t in lower for t in ["bacakları daha uzun", "bacaklari daha uzun", "legs longer", "longer legs"]):
        return "long legs"
    return None


def _body_shape_tags() -> list[str]:
    return ["curvy body", "fit body", "muscular body", "defined body shape", "long legs"]


def _pose_revision_tag(lower: str) -> str | None:
    pose_map = [
        (["oturur", "otursun", "oturarak", "sitting", "make her sit"], "sitting pose"),
        (["ayakta", "standing"], "standing pose"),
        (["uzanmış", "uzanmis", "lying down"], "lying down pose"),
        (["yan dön", "yan don", "sideways", "turn her sideways"], "sideways pose"),
        (["arkasını dön", "arkasini don", "from behind", "back view"], "from behind pose"),
        (["kameraya baksın", "kameraya baksin", "face the camera"], "facing camera"),
        (["geriye çevir", "geriye cevir", "look back"], "looking back over shoulder"),
        (["elleri belinde", "hands on hips"], "hands on hips"),
        (["kollarını çapraz", "kollarini capraz", "arms crossed"], "arms crossed"),
        (["duvara yaslan", "lean against the wall"], "leaning against wall"),
        (["diz çö", "diz cok", "kneel"], "kneeling pose"),
        (["yürü", "yuru", "walking"], "walking pose"),
        (["dinamik poz", "dynamic pose"], "dynamic pose"),
    ]
    if "poz" in lower or "pose" in lower:
        if any(t in lower for t in ["değiştir", "degistir", "change"]):
            return "dynamic pose"
    for needles, tag in pose_map:
        if any(needle in lower for needle in needles):
            return tag
    return None


def _pose_tags() -> list[str]:
    return [
        "sitting pose", "standing pose", "lying down pose", "sideways pose", "from behind pose",
        "facing camera", "looking back over shoulder", "hands on hips", "arms crossed",
        "leaning against wall", "kneeling pose", "walking pose", "dynamic pose",
    ]


def _camera_revision_tags(lower: str) -> list[str]:
    tags: list[str] = []
    if any(t in lower for t in ["tam boy", "full body"]):
        tags.append("full body shot")
    if any(t in lower for t in ["geniş açı", "genis aci", "wide shot", "zoom out", "uzaklaştır", "uzaklastir"]):
        tags.append("wide shot")
    if any(t in lower for t in ["alttan açı", "alttan aci", "low angle", "camera lower", "kamera daha aşağı", "kamera daha asagi"]):
        tags.append("low angle")
    if any(t in lower for t in ["üstten açı", "ustten aci", "high angle", "camera higher", "kamera daha yukarı", "kamera daha yukari"]):
        tags.append("high angle")
    if any(t in lower for t in ["yan profil", "side view"]):
        tags.append("side view")
    if any(t in lower for t in ["arkadan görünüm", "arkadan gorunum", "back view", "from behind"]):
        tags.append("back view")
    return tags


def _camera_tags() -> list[str]:
    return ["full body shot", "wide shot", "low angle", "high angle", "side view", "back view", "close-up portrait", "upper body framing", "tight crop"]


def _camera_conflict_tags(tag: str) -> list[str]:
    if tag in {"low angle", "high angle"}:
        return ["low angle", "high angle"]
    if tag in {"side view", "back view"}:
        return ["side view", "back view", "facing camera"]
    if tag in {"full body shot", "wide shot"}:
        return ["full body shot", "wide shot", "close-up portrait", "upper body framing", "tight crop"]
    return _camera_tags()


def _environment_revision_tag(lower: str) -> str | None:
    if any(t in lower for t in ["beyaz arka plan", "white background"]):
        return "plain white background"
    if any(t in lower for t in ["plaj", "beach"]):
        return "beach setting"
    if any(t in lower for t in ["yağmurlu sokak", "yagmurlu sokak", "rainy street"]):
        return "rainy street setting"
    if any(t in lower for t in ["neon şehir", "neon sehir", "neon city"]):
        return "neon city setting"
    if any(t in lower for t in ["yatak odası", "yatak odasi", "bedroom"]):
        return "bedroom setting"
    if any(t in lower for t in ["koridor", "corridor"]):
        return "corridor setting"
    if any(t in lower for t in ["stüdyo", "studyo", "studio"]):
        return "studio setting"
    if any(t in lower for t in ["gece şehir", "gece sehir", "nighttime city"]):
        return "nighttime city setting"
    if "arka plan" in lower or "mekan" in lower or "background" in lower or "setting" in lower:
        if any(t in lower for t in ["değiştir", "degistir", "change"]):
            return "new background"
    return None


def _environment_tags() -> list[str]:
    return [
        "plain white background", "beach setting", "rainy street setting", "neon city setting",
        "bedroom setting", "corridor setting", "studio setting", "nighttime city setting", "new background",
    ]


def _style_mood_revision_tag(lower: str) -> str | None:
    if any(t in lower for t in ["daha gerçekçi", "daha gercekci", "more realistic"]):
        return "realistic rendering"
    if any(t in lower for t in ["daha anime", "more anime"]):
        return "anime style"
    if any(t in lower for t in ["sinematik", "cinematic"]):
        return "cinematic lighting"
    if any(t in lower for t in ["daha karanlık", "daha karanlik", "make it darker", "scene darker"]):
        return "dark mood"
    if any(t in lower for t in ["soft ışık", "soft isik", "softer lighting", "soft lighting"]):
        return "soft lighting"
    if any(t in lower for t in ["dramatik ışık", "dramatik isik", "dramatic lighting"]):
        return "dramatic lighting"
    if any(t in lower for t in ["renkleri daha canlı", "renkleri daha canli", "more vibrant", "vibrant colors"]):
        return "vibrant colors"
    if any(t in lower for t in ["pastel", "pastel tones"]):
        return "pastel color palette"
    if any(t in lower for t in ["neon ışık", "neon isik", "add neon lights"]):
        return "neon lighting"
    if any(t in lower for t in ["güneşli", "gunesli", "sunny"]):
        return "sunny lighting"
    if any(t in lower for t in ["gece", "nighttime"]):
        return "nighttime mood"
    return None


def _style_mood_tags() -> list[str]:
    return [
        "realistic rendering", "anime style", "cinematic lighting", "dark mood", "soft lighting",
        "dramatic lighting", "vibrant colors", "pastel color palette", "neon lighting",
        "sunny lighting", "nighttime mood",
    ]


def _extract_color(lower: str) -> str | None:
    colors = {
        "siyah": "black", "black": "black", "beyaz": "white", "white": "white",
        "kırmızı": "red", "kirmizi": "red", "red": "red", "mavi": "blue", "blue": "blue",
        "sarı": "yellow", "sari": "yellow", "yellow": "yellow", "yeşil": "green", "yesil": "green", "green": "green",
        "pembe": "pink", "pink": "pink", "mor": "purple", "purple": "purple", "turuncu": "orange", "orange": "orange",
        "gri": "gray", "gray": "gray", "grey": "gray", "platin": "platinum", "platinum": "platinum",
        "neon mavi": "neon blue", "neon blue": "neon blue",
    }
    for key in sorted(colors, key=len, reverse=True):
        if key in lower:
            return colors[key]
    return None


def _hair_color_tags() -> list[str]:
    colors = ["black", "white", "red", "blue", "yellow", "green", "pink", "purple", "orange", "gray", "grey", "platinum", "neon blue"]
    return [f"{color} hair" for color in colors]


def _replace_clothing_color(prompt: str, item: str, color: str) -> str:
    color_words = "black|white|red|blue|yellow|green|pink|purple|orange|gray|grey|platinum|neon blue"
    pattern = rf"(?<![A-Za-z0-9_])(?:{color_words})\s+{re.escape(item)}(?![A-Za-z0-9_])"
    replacement = f"{color} {item}"
    if re.search(pattern, prompt, flags=re.I):
        return re.sub(pattern, replacement, prompt, count=1, flags=re.I)
    return _append_tag(prompt, replacement)


def _dedupe_commas(prompt: str) -> str:
    parts: list[str] = []
    seen: set[str] = set()
    for part in [p.strip() for p in prompt.split(",")]:
        if not part:
            continue
        key = part.casefold()
        if key in seen:
            continue
        parts.append(part)
        seen.add(key)
    return ", ".join(parts)
