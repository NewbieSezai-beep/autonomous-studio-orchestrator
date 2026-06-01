#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PROJECT_DIR = Path(os.environ.get("INSTAGRAM_STUDIO_PROJECT_DIR", Path(__file__).resolve().parents[1]))
SERVICE = os.environ.get("AUTO1111_SYSTEMD_SERVICE", "auto1111-api.service")
API_BASE = os.environ.get("AUTO1111_API_BASE", "http://127.0.0.1:7861")
ACTIVITY_FILE = Path(os.environ.get("AUTO1111_ACTIVITY_FILE", str(PROJECT_DIR / "logs" / "runtime" / "auto1111-last-request")))
IDLE_SECONDS = int(os.environ.get("AUTO1111_IDLE_SHUTDOWN_SECONDS", "2700"))


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def service_active() -> bool:
    return run("systemctl", "--user", "is-active", "--quiet", SERVICE).returncode == 0


def main() -> int:
    if not service_active():
        print(f"auto1111_idle: {SERVICE} inactive; nothing to do")
        return 0

    now = time.time()
    last_activity = None
    if ACTIVITY_FILE.exists():
        last_activity = ACTIVITY_FILE.stat().st_mtime

    if last_activity is None:
        show = run("systemctl", "--user", "show", SERVICE, "-p", "MainPID", "--value")
        try:
            pid = int(show.stdout.strip() or "0")
        except ValueError:
            pid = 0
        if pid > 0:
            ps = run("ps", "-o", "etimes=", "-p", str(pid))
            try:
                last_activity = now - int(ps.stdout.strip())
            except ValueError:
                last_activity = now
        else:
            last_activity = now

    idle_for = max(0, now - last_activity)
    if idle_for < IDLE_SECONDS:
        print(f"auto1111_idle: idle_for={int(idle_for)}s < {IDLE_SECONDS}s; keeping service active")
        return 0

    busy = False
    try:
        with urllib.request.urlopen(API_BASE + "/sdapi/v1/progress", timeout=5) as response:
            progress = json.loads(response.read().decode("utf-8"))
        state = progress.get("state") if isinstance(progress.get("state"), dict) else {}
        job = str(state.get("job") or "")
        numeric_progress = float(progress.get("progress") or 0.0)
        busy = bool(job) or numeric_progress > 0.0
    except Exception as exc:
        print(f"auto1111_idle: progress check failed after {int(idle_for)}s idle: {exc}; stopping stale service")

    if busy:
        print(f"auto1111_idle: generation busy after {int(idle_for)}s idle marker; keeping service active")
        return 0

    print(f"auto1111_idle: stopping {SERVICE}; idle_for={int(idle_for)}s >= {IDLE_SECONDS}s")
    stop = run("systemctl", "--user", "stop", SERVICE)
    if stop.returncode != 0:
        sys.stderr.write(stop.stderr)
    return stop.returncode


if __name__ == "__main__":
    raise SystemExit(main())
