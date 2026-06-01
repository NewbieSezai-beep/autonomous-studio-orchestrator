#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${INSTAGRAM_STUDIO_PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
ENV_FILE="${INSTAGRAM_STUDIO_ENV_FILE:-$HOME/.config/instagram-studio/secrets/instagram_studio.env}"
LOG_FILE="$PROJECT_DIR/logs/runtime/style-selection-tunnel.log"
LOCAL_URL="${VESPER_STYLE_SELECTION_LOCAL_URL:-http://127.0.0.1:8000}"

mkdir -p "$PROJECT_DIR/logs/runtime" "$(dirname "$ENV_FILE")"
touch "$ENV_FILE"

set_env_value() {
  local key="$1"
  local value="$2"
  local tmp
  tmp="$(mktemp)"
  if grep -q "^${key}=" "$ENV_FILE"; then
    sed "s|^${key}=.*|${key}=${value}|" "$ENV_FILE" > "$tmp"
  else
    cp "$ENV_FILE" "$tmp"
    printf '\n%s=%s\n' "$key" "$value" >> "$tmp"
  fi
  chmod 600 "$tmp"
  mv "$tmp" "$ENV_FILE"
}

set_env_value "VESPER_STYLE_SELECTION_ENABLED" "1"
set_env_value "VESPER_STYLE_SELECTION_PUBLIC_PATH" "/style"
set_env_value "VESPER_STYLE_SELECTION_TTL_SECONDS" "${VESPER_STYLE_SELECTION_TTL_SECONDS:-3600}"

cloudflared tunnel --url "$LOCAL_URL" 2>&1 | while IFS= read -r line; do
  printf '[%s] %s\n' "$(date --iso-8601=seconds)" "$line" | tee -a "$LOG_FILE"
  if [[ "$line" =~ https://[A-Za-z0-9-]+\.trycloudflare\.com ]]; then
    set_env_value "VESPER_STYLE_SELECTION_PUBLIC_BASE_URL" "${BASH_REMATCH[0]}"
  fi
done
