#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(__file__).resolve().parent
VESPERCTL = PROJECT_DIR / "vesperctl.py"
BOT_TOKEN_ENV = "VESPER_INBOX_BOT_TOKEN"
ALLOWLIST_ENV = "VESPER_INBOX_TELEGRAM_ALLOWLIST"
DEFAULT_ALLOWLIST = {"1266873025"}
JOB_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
MAX_MESSAGE_CHARS = 3900
NATURAL_APPROVAL_WORDS = {
    "approve",
    "onayla",
    "onaylıyorum",
    "onayliyorum",
    "kabul",
    "reject",
    "red",
    "reddet",
    "reddediyorum",
    "iptal",
}
NATURAL_COMMAND_WORDS = {
    "bak",
    "bekleyen",
    "durum",
    "goster",
    "göster",
    "health",
    "help",
    "inbox",
    "incele",
    "komutlar",
    "liste",
    "list",
    "onaylar",
    "onayları",
    "onaylari",
    "saglik",
    "sağlık",
    "show",
    "status",
    "yardim",
    "yardım",
}


@dataclass(frozen=True)
class TelegramMessage:
    update_id: int
    chat_id: int
    sender_id: str
    text: str


class TelegramAPI:
    def __init__(self, token: str):
        self.base = f"https://api.telegram.org/bot{token}"

    def call(self, method: str, payload: dict[str, Any] | None = None, *, timeout: int = 30) -> dict[str, Any]:
        data = None
        headers = {"User-Agent": "vesper-inbox-bot/0.1"}
        if payload is not None:
            data = urllib.parse.urlencode(payload).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(f"{self.base}/{method}", data=data, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
        parsed = json.loads(raw)
        if not parsed.get("ok"):
            raise RuntimeError(f"telegram_api_error:{parsed}")
        return parsed

    def get_updates(self, *, offset: int | None, timeout: int = 25) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {"timeout": str(timeout), "allowed_updates": json.dumps(["message"])}
        if offset is not None:
            payload["offset"] = str(offset)
        return self.call("getUpdates", payload, timeout=timeout + 5).get("result", [])

    def send_message(self, chat_id: int, text: str) -> None:
        chunks = split_message(text)
        for chunk in chunks:
            self.call("sendMessage", {"chat_id": str(chat_id), "text": chunk}, timeout=15)


def split_message(text: str) -> list[str]:
    if len(text) <= MAX_MESSAGE_CHARS:
        return [text]
    chunks: list[str] = []
    remaining = text
    while len(remaining) > MAX_MESSAGE_CHARS:
        cut = remaining.rfind("\n", 0, MAX_MESSAGE_CHARS)
        if cut < 1000:
            cut = MAX_MESSAGE_CHARS
        chunks.append(remaining[:cut])
        remaining = remaining[cut:].lstrip("\n")
    if remaining:
        chunks.append(remaining)
    return chunks


def load_allowlist() -> set[str]:
    raw = os.environ.get(ALLOWLIST_ENV)
    if not raw:
        return set(DEFAULT_ALLOWLIST)
    return {part.strip() for part in raw.split(",") if part.strip()}


def validate_job_id(job_id: str) -> str:
    if not JOB_ID_RE.fullmatch(job_id):
        raise ValueError("bad_job_id")
    if ".." in job_id or "/" in job_id or "\\" in job_id:
        raise ValueError("bad_job_id")
    return job_id


def run_vesperctl(args: list[str]) -> tuple[int, str]:
    # Security boundary: no shell, no direct queue mutation here. All authority stays inside vesperctl.py.
    proc = subprocess.run(
        [sys.executable, str(VESPERCTL), *args],
        cwd=str(PROJECT_DIR),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=20,
        check=False,
    )
    return proc.returncode, proc.stdout.strip()



def _status_counts_from_json(payload: Any) -> tuple[int, int]:
    if isinstance(payload, dict):
        approvals = payload.get("approvals", [])
        reviews = payload.get("reviews", [])
        return (len(approvals) if isinstance(approvals, list) else 0, len(reviews) if isinstance(reviews, list) else 0)
    if isinstance(payload, list):
        # Backward compatibility for older vesperctl JSON.
        return len(payload), 0
    return 0, 0

def normalize_text(text: str) -> str:
    return " ".join(text.strip().lower().split())


def extract_job_id_from_text(text: str) -> str | None:
    for raw in re.split(r"\s+", text.strip()):
        candidate = raw.strip(".,;:!?()[]{}<>\"'")
        if not candidate or candidate.lower() in NATURAL_COMMAND_WORDS:
            continue
        try:
            return validate_job_id(candidate)
        except ValueError:
            continue
    return None


def handle_natural_language(text: str) -> str | None:
    normalized = normalize_text(text)
    if not normalized:
        return help_text()

    tokens = set(re.findall(r"[\wğüşöçıİĞÜŞÖÇ]+", normalized, flags=re.UNICODE))
    has_approval_word = bool(tokens & NATURAL_APPROVAL_WORDS)
    asks_to_show = any(word in tokens for word in {"göster", "goster", "bak", "incele", "show"})
    asks_for_inbox = any(word in tokens for word in {"inbox", "onaylar", "onayları", "onaylari", "bekleyen", "liste", "list"})
    asks_for_status = any(word in tokens for word in {"status", "durum", "sağlık", "saglik", "health"})
    asks_for_help = any(word in tokens for word in {"help", "yardım", "yardim", "komutlar"})

    if has_approval_word:
        return (
            "Güvenlik için doğal dille onay/red almıyorum.\n"
            "Lütfen açık komut kullan:\n"
            "/approve JOB_ID\n"
            "/reject JOB_ID sebep"
        )
    if asks_for_help:
        return help_text()
    if asks_for_status:
        code, out = run_vesperctl(["approvals", "--json"])
        if code != 0:
            return f"vesperctl failed:\n{out}"
        try:
            payload = json.loads(out)
        except json.JSONDecodeError:
            return f"Vesper OS reachable, but status JSON was unreadable.\n{out}"
        approval_count, review_count = _status_counts_from_json(payload)
        return f"Vesper OS reachable. Pending approvals: {approval_count}. Needs review: {review_count}"
    if asks_to_show:
        job_id = extract_job_id_from_text(text)
        if job_id:
            code, out = run_vesperctl(["show", job_id])
            return out if code == 0 else f"vesperctl failed:\n{out}"
        if asks_for_inbox:
            code, out = run_vesperctl(["approvals"])
            return out if code == 0 else f"vesperctl failed:\n{out}"
        return "Hangi işi göstereyim? Örnek: /show JOB_ID"
    if asks_for_inbox:
        code, out = run_vesperctl(["approvals"])
        return out if code == 0 else f"vesperctl failed:\n{out}"

    return None


def handle_command(text: str) -> str:
    text = text.strip()
    if not text:
        return help_text()

    parts = text.split(maxsplit=2)
    command = parts[0].split("@", 1)[0].lower()

    if command in {"/start", "/help"}:
        return help_text()
    if command in {"/inbox", "/approvals"}:
        code, out = run_vesperctl(["approvals"])
        return out if code == 0 else f"vesperctl failed:\n{out}"
    if command == "/status":
        code, out = run_vesperctl(["approvals", "--json"])
        if code != 0:
            return f"vesperctl failed:\n{out}"
        try:
            payload = json.loads(out)
        except json.JSONDecodeError:
            return f"Vesper OS reachable, but status JSON was unreadable.\n{out}"
        approval_count, review_count = _status_counts_from_json(payload)
        return f"Vesper OS reachable. Pending approvals: {approval_count}. Needs review: {review_count}"
    if command == "/show":
        if len(parts) < 2:
            return "Usage: /show JOB_ID"
        job_id = validate_job_id(parts[1])
        code, out = run_vesperctl(["show", job_id])
        return out if code == 0 else f"vesperctl failed:\n{out}"
    if command == "/approve":
        if len(parts) < 2:
            return "Usage: /approve JOB_ID"
        job_id = validate_job_id(parts[1])
        code, out = run_vesperctl(["approve", job_id, "--reason", "Telegram Vesper Inbox approval"])
        return out if code == 0 else f"vesperctl failed:\n{out}"
    if command == "/reject":
        if len(parts) < 2:
            return "Usage: /reject JOB_ID optional reason"
        job_id = validate_job_id(parts[1])
        reason = parts[2].strip() if len(parts) >= 3 else "Telegram Vesper Inbox rejection"
        code, out = run_vesperctl(["reject", job_id, "--reason", reason])
        return out if code == 0 else f"vesperctl failed:\n{out}"
    if command == "/pause":
        return "Pause mode is reserved but not wired yet. For now, stop the bot process or pause the kernel loop."

    if not command.startswith("/"):
        natural_reply = handle_natural_language(text)
        if natural_reply is not None:
            return natural_reply

    return "Unknown command.\n\n" + help_text()


def help_text() -> str:
    return "\n".join(
        [
            "Vesper Inbox operator bot",
            "",
            "Commands:",
            "/inbox - list jobs waiting for operator approval or manual review",
            "/show JOB_ID - inspect one job",
            "/approve JOB_ID - sign approval and return job to pending",
            "/reject JOB_ID reason - reject job to needs_review",
            "/status - health + pending approval count",
            "/help - show this help",
            "",
            "Natural language (read-only):",
            "inbox göster / bekleyen onaylar / durum / yardım / JOB_ID göster",
            "Approvals and rejections require explicit /approve or /reject commands.",
        ]
    )


def extract_message(update: dict[str, Any]) -> TelegramMessage | None:
    msg = update.get("message")
    if not isinstance(msg, dict):
        return None
    text = msg.get("text")
    chat = msg.get("chat") if isinstance(msg.get("chat"), dict) else {}
    sender = msg.get("from") if isinstance(msg.get("from"), dict) else {}
    if not isinstance(text, str) or not chat.get("id") or not sender.get("id"):
        return None
    return TelegramMessage(
        update_id=int(update.get("update_id")),
        chat_id=int(chat["id"]),
        sender_id=str(sender["id"]),
        text=text,
    )


def run_bot(*, token: str, allowlist: set[str]) -> None:
    api = TelegramAPI(token)
    offset: int | None = None
    print(f"Vesper Inbox bot running. Allowlist: {', '.join(sorted(allowlist))}")
    while True:
        try:
            for update in api.get_updates(offset=offset):
                update_id = int(update.get("update_id"))
                offset = update_id + 1
                message = extract_message(update)
                if message is None:
                    continue
                if message.sender_id not in allowlist:
                    # No response: unauthorized users should not learn the bot exists.
                    continue
                try:
                    reply = handle_command(message.text)
                except Exception as exc:
                    reply = f"Vesper Inbox refused command: {exc}"
                api.send_message(message.chat_id, reply)
        except (urllib.error.URLError, TimeoutError) as exc:
            print(f"telegram_poll_error:{exc}", file=sys.stderr)
            time.sleep(3)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Vesper Inbox Telegram operator bot")
    parser.add_argument("--token", default=os.environ.get(BOT_TOKEN_ENV), help=f"Telegram bot token, or {BOT_TOKEN_ENV}")
    parser.add_argument("--allowlist", default=None, help=f"Comma-separated Telegram user IDs, or {ALLOWLIST_ENV}")
    parser.add_argument("--once", action="store_true", help="Validate configuration and exit")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    token = args.token
    if not token:
        print(f"Missing bot token. Set {BOT_TOKEN_ENV} or pass --token.", file=sys.stderr)
        return 2
    allowlist = {part.strip() for part in args.allowlist.split(",") if part.strip()} if args.allowlist else load_allowlist()
    if not allowlist:
        print("Allowlist is empty; refusing to run.", file=sys.stderr)
        return 2
    if args.once:
        print(f"Configuration OK. Allowlist: {', '.join(sorted(allowlist))}")
        return 0
    run_bot(token=token, allowlist=allowlist)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
