from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Protocol


class ExternalActionType(str, Enum):
    SEND_DM_TEXT = "send_dm_text"
    SEND_DM_IMAGE = "send_dm_image"
    PUBLISH_FEED = "publish_feed"
    PUBLISH_STORY = "publish_story"
    PUBLISH_REEL = "publish_reel"
    EXPORT_PACKAGE = "export_package"


@dataclass(frozen=True)
class ExternalAction:
    action_type: ExternalActionType
    job_id: str
    caption: str | None = None
    message_text: str | None = None
    hashtags: list[str] = field(default_factory=list)
    asset_path: Path | None = None
    recipient_id: str | None = None
    surface: str | None = None
    dry_run: bool = True


@dataclass(frozen=True)
class ExecutorResult:
    ok: bool
    action_type: ExternalActionType
    provider: str
    external_id: str | None = None
    package_dir: Path | None = None
    error: str | None = None
    incident: str | None = None


class ExecutorAdapter(Protocol):
    provider: str

    def execute(self, action: ExternalAction) -> ExecutorResult:
        """Execute or dry-run one external action.

        Implementations must fail closed on platform warnings/challenges and must
        never bypass approval/policy gates themselves. The worker constructs only
        actions that already passed Kernel/approval checks.
        """
        ...
