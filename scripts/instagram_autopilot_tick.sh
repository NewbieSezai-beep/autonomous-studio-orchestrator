#!/usr/bin/env bash
set -u
PROJECT_DIR="${INSTAGRAM_STUDIO_PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
ENV_FILE="${INSTAGRAM_STUDIO_ENV_FILE:-$HOME/.config/instagram-studio/secrets/instagram_studio.env}"
LOCK_FILE="$PROJECT_DIR/logs/runtime/instagram-autopilot.lock"
LOG_FILE="$PROJECT_DIR/logs/runtime/instagram-autopilot.log"
mkdir -p "$PROJECT_DIR/logs/runtime"
cd "$PROJECT_DIR" || exit 1
if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  printf '[%s] skipped: previous autopilot tick still running\n' "$(date --iso-8601=seconds)" | tee -a "$LOG_FILE"
  exit 0
fi
status=0
{
  printf '\n[%s] autopilot tick start\n' "$(date --iso-8601=seconds)"

  printf '[%s] dm ingest headless start\n' "$(date --iso-8601=seconds)"
  if ! .venv/bin/python -m manager.dm_ingest_loop --once --headless --thread-limit 8 --message-limit 20; then
    printf '[%s] dm ingest failed\n' "$(date --iso-8601=seconds)"
    status=1
  fi

  printf '[%s] dispatcher kernel start\n' "$(date --iso-8601=seconds)"
  if ! .venv/bin/python kernel_loop.py --once; then
    printf '[%s] dispatcher kernel failed\n' "$(date --iso-8601=seconds)"
    status=1
  fi

  printf '[%s] artist/caption start (artist will autostart Auto1111 if needed)\n' "$(date --iso-8601=seconds)"
  if ! .venv/bin/python -m artist.worker --once --limit 1; then
    printf '[%s] artist worker failed\n' "$(date --iso-8601=seconds)"
    status=1
  fi
  if ! .venv/bin/python -m caption.agent --once --limit 3; then
    printf '[%s] caption agent failed\n' "$(date --iso-8601=seconds)"
    status=1
  fi

  printf '[%s] dm executor headless start\n' "$(date --iso-8601=seconds)"
  if ! .venv/bin/python -m executor.worker --once --limit 3 --browser-dm --live --headless --dm-only; then
    printf '[%s] dm executor failed\n' "$(date --iso-8601=seconds)"
    status=1
  fi

  printf '[%s] autopilot tick end status=%s\n' "$(date --iso-8601=seconds)" "$status"
} 2>&1 | tee -a "$LOG_FILE"
exit "$status"
