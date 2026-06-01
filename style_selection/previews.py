from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from artist.adapter import DEFAULT_STYLE_LORA_DIR
from dispatcher.config import BASE_DIR, QUEUE_DIR

STYLE_PREVIEW_DIR_ENV = "VESPER_STYLE_SELECTION_PREVIEW_DIR"
ALLOW_COMPLETED_PREVIEWS_ENV = "VESPER_STYLE_SELECTION_ALLOW_COMPLETED_PREVIEWS"
STYLE_PREVIEW_EXTENSIONS = (".webp", ".jpg", ".jpeg", ".png")
LORA_PREVIEW_EXTENSIONS = (".preview.webp", ".preview.png", ".preview.jpg", ".preview.jpeg", ".preview", ".webp", ".jpg", ".jpeg", ".png")


@dataclass(frozen=True)
class StylePreview:
    style_name: str
    url: str | None
    source: str


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().casefold() in {"1", "true", "yes", "on"}


def preview_dir() -> Path:
    return Path(os.environ.get(STYLE_PREVIEW_DIR_ENV, str(BASE_DIR / "style_selection" / "previews")))


def style_slug(style_name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", str(style_name or "").strip()).strip("-").lower()
    return slug or "style"


def approved_preview_path(style_name: str, *, directory: Path | None = None) -> Path | None:
    directory = directory or preview_dir()
    slug = style_slug(style_name)
    candidates = [directory / f"{slug}{ext}" for ext in STYLE_PREVIEW_EXTENSIONS]
    candidates.extend(directory / f"{style_name}{ext}" for ext in STYLE_PREVIEW_EXTENSIONS)
    for path in candidates:
        if path.is_file():
            return path
    return None


def lora_preview_path(style_name: str, *, style_dir: Path | None = None) -> Path | None:
    directory = style_dir or DEFAULT_STYLE_LORA_DIR
    if not directory.exists():
        return None
    stem = str(style_name or "").strip()
    if not stem:
        return None
    for suffix in LORA_PREVIEW_EXTENSIONS:
        path = directory / f"{stem}{suffix}"
        if path.is_file():
            return path
    return None


def completed_preview_path(style_name: str, *, queue_dir: Path = QUEUE_DIR) -> Path | None:
    wanted = str(style_name or "").casefold()
    if not wanted:
        return None
    completed = queue_dir / "completed"
    if not completed.exists():
        return None
    sidecars = sorted(completed.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for sidecar in sidecars:
        try:
            data: Any = json.loads(sidecar.read_text(encoding="utf-8"))
        except Exception:
            continue
        style = data.get("style_lora") if isinstance(data, dict) and isinstance(data.get("style_lora"), dict) else {}
        if str(style.get("name") or "").casefold() != wanted:
            continue
        for ext in (".webp", ".jpg", ".jpeg", ".png"):
            image = sidecar.with_suffix(ext)
            if image.is_file():
                return image
    return None


def preview_path(style_name: str, *, queue_dir: Path = QUEUE_DIR) -> tuple[Path | None, str]:
    approved = approved_preview_path(style_name)
    if approved is not None:
        return approved, "approved"
    lora_preview = lora_preview_path(style_name)
    if lora_preview is not None:
        return lora_preview, "lora"
    if _env_bool(ALLOW_COMPLETED_PREVIEWS_ENV):
        completed = completed_preview_path(style_name, queue_dir=queue_dir)
        if completed is not None:
            return completed, "completed"
    return None, "missing"


def preview_for_style(style_name: str, *, queue_dir: Path = QUEUE_DIR) -> StylePreview:
    path, source = preview_path(style_name, queue_dir=queue_dir)
    if path is None:
        return StylePreview(style_name=style_name, url=None, source=source)
    return StylePreview(style_name=style_name, url=f"/preview/{style_slug(style_name)}", source=source)


def mime_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".webp":
        return "image/webp"
    if suffix in {".jpg", ".jpeg"}:
        return "image/jpeg"
    try:
        header = path.read_bytes()[:16]
    except Exception:
        header = b""
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return "image/webp"
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return "image/png"
