from __future__ import annotations

import json
import shutil
from pathlib import Path

from dispatcher.locks import atomic_write_json
from dispatcher.logger import now_iso

from .interface import ExecutorResult, ExternalAction, ExternalActionType


def create_export_package(job: dict, *, export_dir: Path) -> ExecutorResult:
    """Create a manual safe-mode package for one ready job.

    This is not the default product path. It exists for safe_halt, incidents,
    login challenges, or explicit operator manual mode.
    """
    job_id = str(job.get("job_id") or job.get("id") or "unknown-job")
    package_dir = export_dir / job_id
    package_dir.mkdir(parents=True, exist_ok=True)

    generation = job.get("generation", {}) if isinstance(job.get("generation"), dict) else {}
    assets = generation.get("assets", {}) if isinstance(generation.get("assets"), dict) else {}
    winner = assets.get("winner")
    copied_asset: str | None = None
    if winner:
        src = Path(str(winner))
        if src.exists() and src.is_file():
            dst = package_dir / src.name
            shutil.copy2(src, dst)
            copied_asset = str(dst)

    text_content = job.get("text_content", {}) if isinstance(job.get("text_content"), dict) else {}
    caption = str(text_content.get("caption") or "")
    hashtags = text_content.get("hashtags") if isinstance(text_content.get("hashtags"), list) else []
    caption_text = caption.strip()
    if hashtags:
        caption_text = (caption_text + "\n\n" + " ".join(str(tag) for tag in hashtags)).strip()

    (package_dir / "caption.txt").write_text(caption_text + "\n", encoding="utf-8")
    manifest = {
        "job_id": job_id,
        "created_at": now_iso(),
        "mode": "safe_mode_manual_export",
        "asset": copied_asset or winner,
        "caption": caption,
        "hashtags": hashtags,
        "posting": job.get("posting"),
        "approval": job.get("approval"),
    }
    atomic_write_json(package_dir / "manifest.json", manifest)
    return ExecutorResult(True, ExternalActionType.EXPORT_PACKAGE, "export_package", package_dir=package_dir)


class ExportPackageAdapter:
    provider = "export_package"

    def __init__(self, export_dir: Path):
        self.export_dir = export_dir

    def execute(self, action: ExternalAction) -> ExecutorResult:
        return ExecutorResult(
            False,
            action.action_type,
            self.provider,
            error="ExportPackageAdapter requires create_export_package(job, export_dir=...) because it needs full job metadata.",
        )
