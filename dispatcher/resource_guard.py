from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from enum import Enum

from .config import KernelConfig


class ResourceStatus(str, Enum):
    OK = "OK"
    THROTTLED = "THROTTLED"
    BLOCKED = "BLOCKED"
    UNKNOWN = "UNKNOWN"


@dataclass
class ResourceReport:
    status: ResourceStatus
    reason: str
    vram_free_mb: int | None = None
    vram_used_mb: int | None = None
    ram_available_mb: int | None = None
    cpu_percent: float | None = None
    heavy_processes: list[str] = field(default_factory=list)


def _query_nvidia_smi() -> tuple[int | None, int | None]:
    if not shutil.which("nvidia-smi"):
        return None, None
    cmd = [
        "nvidia-smi",
        "--query-gpu=memory.free,memory.used",
        "--format=csv,noheader,nounits",
    ]
    try:
        out = subprocess.check_output(cmd, text=True, timeout=3).strip().splitlines()[0]
        free_s, used_s = [part.strip() for part in out.split(",")[:2]]
        return int(free_s), int(used_s)
    except Exception:
        return None, None


def _query_ram_available_mb() -> int | None:
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except Exception:
        return None
    return None


def _read_proc_stat() -> tuple[int, int] | None:
    try:
        first = open("/proc/stat", "r", encoding="utf-8").readline().split()[1:]
        values = [int(v) for v in first]
    except Exception:
        return None
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    total = sum(values)
    return idle, total


def _query_cpu_percent() -> float | None:
    # Lightweight instantaneous-ish sample without psutil dependency.
    a = _read_proc_stat()
    if a is None:
        return None
    try:
        import time

        time.sleep(0.05)
    except Exception:
        return None
    b = _read_proc_stat()
    if b is None:
        return None
    idle_delta = b[0] - a[0]
    total_delta = b[1] - a[1]
    if total_delta <= 0:
        return None
    return round(100.0 * (1.0 - idle_delta / total_delta), 1)


def _detect_heavy_processes(config: KernelConfig) -> list[str]:
    try:
        out = subprocess.check_output(["ps", "-eo", "comm,args"], text=True, timeout=3)
    except Exception:
        return []
    found: list[str] = []
    lowered = out.lower()
    current_pid = os.getpid()
    for line in lowered.splitlines():
        # Avoid matching this Python process' own command line when tests mention patterns.
        if str(current_pid) in line:
            continue
        for pattern in config.heavy_process_patterns:
            if pattern.lower() in line:
                found.append(pattern)
    return sorted(set(found))


def check_resources(config: KernelConfig | None = None) -> ResourceReport:
    config = config or KernelConfig()
    thresholds = config.resource_thresholds
    free, used = _query_nvidia_smi()
    ram_available = _query_ram_available_mb()
    cpu_percent = _query_cpu_percent()
    heavy = _detect_heavy_processes(config)

    if ram_available is not None and ram_available < thresholds.min_ram_free_mb:
        return ResourceReport(
            ResourceStatus.BLOCKED,
            "ram_available_below_min",
            free,
            used,
            ram_available,
            cpu_percent,
            heavy,
        )

    if cpu_percent is not None and cpu_percent > thresholds.max_cpu_percent:
        return ResourceReport(
            ResourceStatus.THROTTLED,
            "cpu_above_throttle",
            free,
            used,
            ram_available,
            cpu_percent,
            heavy,
        )

    if free is None:
        return ResourceReport(
            ResourceStatus.UNKNOWN,
            "nvidia_smi_unavailable",
            heavy_processes=heavy,
            ram_available_mb=ram_available,
            cpu_percent=cpu_percent,
        )

    if free < thresholds.min_vram_free_mb:
        return ResourceReport(ResourceStatus.BLOCKED, "vram_free_below_min", free, used, ram_available, cpu_percent, heavy)

    if heavy:
        return ResourceReport(ResourceStatus.THROTTLED, "heavy_user_process_detected", free, used, ram_available, cpu_percent, heavy)

    if free < thresholds.throttle_vram_free_mb:
        return ResourceReport(ResourceStatus.THROTTLED, "vram_free_below_throttle", free, used, ram_available, cpu_percent, heavy)

    return ResourceReport(ResourceStatus.OK, "resources_ok", free, used, ram_available, cpu_percent, heavy)
