from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
QUEUE_DIR = BASE_DIR / "queue"
LOG_DIR = BASE_DIR / "logs"
AUDIT_DIR = LOG_DIR / "audit"
RUNTIME_DIR = LOG_DIR / "runtime"

QUEUE_STATES = [
    "incoming",
    "pending",
    "retry",
    "processing",
    "generated",
    "safety_check",
    "captioning",
    "ready",
    "scheduled",
    "posting",
    "posted",
    "needs_approval",
    "needs_review",
    "quarantine",
    "failed",
    "cancelled",
    "archived",
]

HEAVY_PROCESS_PATTERNS = [
    "TheBazaar.exe",
    "Sekiro",
    "sekiro.exe",
    "EldenRing",
    "eldenring.exe",
    "renpy",
    "godot",
    "unity",
]

@dataclass(frozen=True)
class ResourceThresholds:
    # Operator's current box: RTX 4060 Laptop GPU, 8GB VRAM, ~24GB RAM.
    # Block only when generation would be genuinely risky; throttle earlier so
    # games/desktop work win over background automation.
    min_vram_free_mb: int = 2500
    throttle_vram_free_mb: int = 4500
    max_cpu_percent: float = 85.0
    min_ram_free_mb: int = 3072

@dataclass(frozen=True)
class KernelConfig:
    base_dir: Path = BASE_DIR
    queue_dir: Path = QUEUE_DIR
    audit_dir: Path = AUDIT_DIR
    runtime_dir: Path = RUNTIME_DIR
    queue_states: list[str] = field(default_factory=lambda: list(QUEUE_STATES))
    resource_thresholds: ResourceThresholds = field(default_factory=ResourceThresholds)
    heavy_process_patterns: list[str] = field(default_factory=lambda: list(HEAVY_PROCESS_PATTERNS))
    tick_limit: int = 10
