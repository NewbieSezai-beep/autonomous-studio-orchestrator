from __future__ import annotations

import argparse
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from dispatcher.logger import scrub_for_log

from .interface import ExecutorResult, ExternalAction, ExternalActionType

SECRET_DIR = Path(os.environ.get("INSTAGRAM_STUDIO_SECRET_DIR", "~/.config/instagram-studio/secrets")).expanduser()
DEFAULT_BROWSER_PROFILE_DIR = SECRET_DIR / "instagram_studio_browser_profile"
BROWSER_PROFILE_ENV = "VESPER_INSTAGRAM_BROWSER_PROFILE_DIR"
INSTAGRAM_URL = "https://www.instagram.com/"
INSTAGRAM_INBOX_URL = "https://www.instagram.com/direct/inbox/"


class BrowserFallbackError(RuntimeError):
    pass


class BrowserDependencyUnavailable(BrowserFallbackError):
    pass


class BrowserLoginRequired(BrowserFallbackError):
    pass


@dataclass(frozen=True)
class BrowserProfileResult:
    ok: bool
    url: str
    username_hint: str | None = None
    login_required: bool = False
    raw_text: str | None = None


@dataclass(frozen=True)
class BrowserInboxThread:
    label: str
    text_preview: str | None = None
    timestamp: str | None = None
    unread: bool = False
    thread_id: str | None = None
    dom_index: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BrowserThreadMessage:
    sender_hint: str | None
    text: str
    timestamp: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


def dependency_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
    except Exception:
        return False
    return True


def default_profile_dir() -> Path:
    return Path(os.environ.get(BROWSER_PROFILE_ENV, str(DEFAULT_BROWSER_PROFILE_DIR))).expanduser()


def ensure_profile_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except PermissionError:
        pass


def _import_playwright() -> Any:
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        raise BrowserDependencyUnavailable("playwright is not installed in the project venv") from exc
    return sync_playwright


def _looks_login_required(text: str, url: str) -> bool:
    lower = text.lower()
    return "/accounts/login" in url or any(
        marker in lower
        for marker in [
            "log in",
            "sign up",
            "giriş yap",
            "kaydol",
            "forgot password",
            "facebook ile giriş",
        ]
    )


def _extract_username_hint(text: str) -> str | None:
    # Conservative extraction from profile/sidebar text. Avoid returning emails/long junk.
    for candidate in re.findall(r"@[A-Za-z0-9_.]{2,30}|\b[A-Za-z0-9_.]{3,30}\b", text):
        clean = candidate.lstrip("@")
        if clean.lower() in {"instagram", "threads", "profile", "login", "home", "search", "explore", "reels", "messages"}:
            continue
        if "." in clean or "_" in clean or clean.islower():
            return clean
    return None


def _parse_thread_button_text(text: str, *, ordinal: int) -> BrowserInboxThread | None:
    lines = [line.strip() for line in text.splitlines() if line.strip() and line.strip() != "·"]
    if not lines:
        return None
    label = lines[0][:120]
    if len(lines) == 1:
        return None
    if label.lower() in {"what's new...", "your note", "notes"}:
        return None
    preview: str | None = None
    timestamp: str | None = None
    unread = False
    for line in lines[1:]:
        lower = line.lower()
        if lower == "unread":
            unread = True
            continue
        if "new message" in lower or "new messages" in lower:
            unread = True
            preview = line[:1200]
            continue
        if re.fullmatch(r"(?:now|\d+[smhdw]|\d+mo|\d+y)", lower):
            timestamp = line
            continue
        if preview is None:
            preview = line[:1200]
    if label.lower() in {"send message", "requests", "messages"}:
        return None
    return BrowserInboxThread(
        label=label,
        text_preview=preview,
        timestamp=timestamp,
        unread=unread,
        thread_id=f"browser-thread-{ordinal}",
        dom_index=ordinal,
        raw={"lines": scrub_for_log(lines[:8])},
    )


def _parse_message_lines(text: str, *, limit: int = 20, scope: str = "unknown") -> list[BrowserThreadMessage]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    skip = {
        "instagram", "messages", "search", "home", "explore", "reels", "notifications", "profile",
        "view profile", "send message", "message", "message...", "active now", "seen", "new message", "·",
        "arkadaş oldunuz. merhaba de!", "arkadas oldunuz. merhaba de!",
    }
    messages: list[BrowserThreadMessage] = []
    for line in lines:
        lower = line.lower()
        if lower in skip:
            continue
        if lower in {"message", "message...", "requests", "what's new...", "your note"}:
            continue
        if lower.endswith(" · instagram"):
            continue
        if re.fullmatch(r"(?:now|\d+[smhdw]|\d+mo|\d+y)", lower):
            continue
        if re.fullmatch(r"\d{1,2}:\d{2}\s*(?:am|pm)", lower) or re.fullmatch(r"(?:sun|mon|tue|wed|thu|fri|sat).*", lower):
            continue
        if len(line) > 1000:
            continue
        # Ignore common nav/footer noise. Keep short Turkish/English DM text.
        if lower.startswith(("about", "blog", "jobs", "help", "api", "privacy", "terms", "meta verified")):
            continue
        if any(marker in lower for marker in [" sent an attachment", " sent a photo", "you sent an attachment", "missed a call", "sesli arama", "aramayı kaçırdın", "aramayi kacirdin"]):
            continue
        messages.append(BrowserThreadMessage(sender_hint=None, text=line[:1000], raw={"line": scrub_for_log(line[:1000]), "scope": scope}))
    # Instagram renders oldest-to-newest inside the opened thread. Ingest cares
    # about fresh DMs, so collect all candidate lines first and return the tail;
    # otherwise a long thread can fill the limit with stale history and miss the
    # unread messages at the bottom.
    return messages[-limit:]


class BrowserFallbackAdapter:
    """Browser-session fallback adapter.

    This is a read-only bridge first. It uses a dedicated persistent browser
    profile stored outside the repo. It is not a stealth/bypass layer and write
    actions remain disabled until Operator explicitly approves a controlled action.
    """

    provider = "browser_fallback"

    def __init__(
        self,
        *,
        profile_dir: Path | None = None,
        playwright_factory: Callable[[], Any] | None = None,
        headless: bool = False,
        slow_mo_ms: int = 0,
    ):
        self.profile_dir = profile_dir or default_profile_dir()
        self.playwright_factory = playwright_factory or _import_playwright()
        self.headless = headless
        self.slow_mo_ms = slow_mo_ms

    def _launch_context(self) -> Any:
        ensure_profile_dir(self.profile_dir)
        pw_cm = self.playwright_factory()
        pw = pw_cm.start() if hasattr(pw_cm, "start") else pw_cm
        browser_type = getattr(pw, "chromium", None)
        if browser_type is None:
            raise BrowserDependencyUnavailable("playwright chromium launcher unavailable")
        context = browser_type.launch_persistent_context(
            str(self.profile_dir),
            headless=self.headless,
            slow_mo=self.slow_mo_ms,
            viewport={"width": 1280, "height": 900},
        )
        # Keep the context manager reference so caller can stop it after closing context.
        setattr(context, "_vesper_pw_cm", pw_cm)
        return context

    @staticmethod
    def _close_context(context: Any) -> None:
        pw_cm = getattr(context, "_vesper_pw_cm", None)
        try:
            context.close()
        finally:
            if pw_cm is not None and hasattr(pw_cm, "stop"):
                pw_cm.stop()
            elif pw_cm is not None and hasattr(pw_cm, "__exit__"):
                pw_cm.__exit__(None, None, None)

    def open_login_window(self, *, hold_seconds: int = 900) -> dict[str, Any]:
        """Open Instagram in a persistent profile for manual login and keep it alive.

        Operator performs any login/challenge manually in the visible browser
        window. The browser stays open while this process sleeps.
        """
        context = self._launch_context()
        page = context.pages[0] if getattr(context, "pages", []) else context.new_page()
        page.goto(INSTAGRAM_URL, wait_until="domcontentloaded", timeout=60_000)
        print(
            json.dumps({"ok": True, "profile_dir": str(self.profile_dir), "url": page.url, "holding_seconds": hold_seconds}, ensure_ascii=False, sort_keys=True),
            flush=True,
        )
        try:
            deadline = time.time() + max(0, hold_seconds)
            while time.time() < deadline:
                if not getattr(context, "pages", []):
                    break
                time.sleep(2)
            return {"ok": True, "profile_dir": str(self.profile_dir), "url": page.url, "held": True}
        finally:
            self._close_context(context)

    def read_profile(self) -> BrowserProfileResult:
        context = self._launch_context()
        try:
            page = context.pages[0] if getattr(context, "pages", []) else context.new_page()
            page.goto(INSTAGRAM_URL, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(2500)
            text = page.locator("body").inner_text(timeout=10_000)
            login_required = _looks_login_required(text, page.url)
            return BrowserProfileResult(
                ok=not login_required,
                url=page.url,
                username_hint=_extract_username_hint(text) if not login_required else None,
                login_required=login_required,
                raw_text=str(scrub_for_log(text[:1200])),
            )
        finally:
            self._close_context(context)

    def list_dm_threads(self, *, limit: int = 5) -> list[BrowserInboxThread]:
        context = self._launch_context()
        try:
            page = context.pages[0] if getattr(context, "pages", []) else context.new_page()
            page.goto(INSTAGRAM_INBOX_URL, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(4000)
            body_text = page.locator("body").inner_text(timeout=10_000)
            if _looks_login_required(body_text, page.url):
                raise BrowserLoginRequired("Instagram browser profile is not logged in")

            button_texts = page.evaluate(
                """() => [...document.querySelectorAll('[role=button]')]
                    .map((button) => (button.innerText || button.getAttribute('aria-label') || '').trim())
                    .filter(Boolean)"""
            )
            threads: list[BrowserInboxThread] = []
            for idx, text in enumerate(button_texts):
                if len(threads) >= limit:
                    break
                parsed = _parse_thread_button_text(str(text), ordinal=idx)
                if parsed is not None:
                    threads.append(parsed)
            return threads
        finally:
            self._close_context(context)


    def mark_thread_read(
        self,
        *,
        thread_index: int = 0,
        thread_label: str | None = None,
        verify_preview: str | None = None,
        attempts: int = 3,
    ) -> dict[str, Any]:
        """Open a DM thread and verify Instagram no longer marks it unread.

        Instagram sometimes keeps sidebar unread state stale for a moment. This
        helper intentionally re-opens the inbox and re-parses the target row a
        few times so ingest can avoid carrying one already-processed DM into a
        later “N new messages” batch.
        """
        context = self._launch_context()
        try:
            page = context.pages[0] if getattr(context, "pages", []) else context.new_page()
            last_thread: BrowserInboxThread | None = None
            max_attempts = max(1, attempts)
            # One extra pass is verification-only after the final click.
            for attempt in range(max_attempts + 1):
                page.goto(INSTAGRAM_INBOX_URL, wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(3000 if attempt == 0 else 1500)
                body_text = page.locator("body").inner_text(timeout=10_000)
                if _looks_login_required(body_text, page.url):
                    raise BrowserLoginRequired("Instagram browser profile is not logged in")
                button_texts = page.evaluate(
                    """() => [...document.querySelectorAll('[role=button]')]
                        .map((button, index) => ({index, text: (button.innerText || button.getAttribute('aria-label') || '').trim()}))
                        .filter((item) => item.text)"""
                )
                parsed: list[BrowserInboxThread] = []
                for item in button_texts:
                    thread = _parse_thread_button_text(str(item.get("text", "")), ordinal=int(item.get("index", 0)))
                    if thread is not None:
                        parsed.append(thread)
                selected = None
                if thread_label:
                    selected = next((thread for thread in parsed if thread.label == thread_label), None)
                    if selected is None:
                        return {"ok": False, "error": "thread_label_not_found", "attempts": attempt + 1}
                else:
                    selected = next((thread for thread in parsed if thread.dom_index == thread_index), None)
                if selected is None:
                    return {"ok": False, "error": "thread_not_found", "attempts": attempt + 1}
                last_thread = selected
                if not selected.unread:
                    return {"ok": True, "unread": False, "attempts": attempt + 1, "thread_id": selected.thread_id}
                if verify_preview and selected.text_preview and verify_preview[:120] not in selected.text_preview and selected.text_preview[:120] not in verify_preview:
                    return {"ok": False, "error": "target_preview_verification_failed", "attempts": attempt + 1, "thread_id": selected.thread_id}
                if attempt >= max_attempts:
                    break
                page.locator("[role=button]").nth(int(selected.dom_index or thread_index)).click(timeout=10_000)
                page.wait_for_timeout(2500)
            return {
                "ok": bool(last_thread and not last_thread.unread),
                "unread": bool(last_thread.unread) if last_thread else None,
                "attempts": max_attempts,
                "thread_id": last_thread.thread_id if last_thread else None,
            }
        finally:
            self._close_context(context)


    def read_thread_messages(self, *, thread_index: int = 0, limit: int = 20, thread_label: str | None = None) -> list[BrowserThreadMessage]:
        context = self._launch_context()
        try:
            page = context.pages[0] if getattr(context, "pages", []) else context.new_page()
            page.goto(INSTAGRAM_INBOX_URL, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(4000)
            body_text = page.locator("body").inner_text(timeout=10_000)
            if _looks_login_required(body_text, page.url):
                raise BrowserLoginRequired("Instagram browser profile is not logged in")

            button_texts = page.evaluate(
                """() => [...document.querySelectorAll('[role=button]')]
                    .map((button, index) => ({index, text: (button.innerText || button.getAttribute('aria-label') || '').trim()}))
                    .filter((item) => item.text)"""
            )
            parsed: list[BrowserInboxThread] = []
            for item in button_texts:
                thread = _parse_thread_button_text(str(item.get("text", "")), ordinal=int(item.get("index", 0)))
                if thread is not None:
                    parsed.append(thread)
            selected = None
            if thread_label:
                selected = next((thread for thread in parsed if thread.label == thread_label), None)
                if selected is None:
                    raise BrowserFallbackError("thread_label_not_found")
            else:
                selected = next((thread for thread in parsed if thread.dom_index == thread_index), None)
                if selected is None:
                    if thread_index < 0 or thread_index >= len(parsed):
                        raise BrowserFallbackError(f"thread_index_out_of_range:{thread_index}")
                    selected = parsed[thread_index]
            dom_index = selected.dom_index
            page.locator("[role=button]").nth(int(dom_index or 0)).click(timeout=10_000)
            page.wait_for_timeout(3000)
            scope = "main"
            try:
                text = page.locator("main").inner_text(timeout=10_000)
            except Exception:
                scope = "body_fallback"
                text = page.locator("body").inner_text(timeout=10_000)
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            label_positions = [i for i, line in enumerate(lines) if line == selected.label]
            if label_positions:
                text = "\n".join(lines[label_positions[-1] + 1 :])
            return _parse_message_lines(text, limit=limit, scope=scope)
        finally:
            self._close_context(context)


    def send_dm_image_to_thread(
        self,
        *,
        thread_label: str,
        image_path: Path,
        dry_run: bool = True,
        verify_preview: str | None = None,
    ) -> ExecutorResult:
        """Send one image to an already-known DM thread.

        Target thread verification is label-based and fail-closed. In dry-run it
        only validates inputs and returns without opening Instagram.
        """
        if not thread_label:
            return ExecutorResult(False, ExternalActionType.SEND_DM_IMAGE, self.provider, error="missing_thread_label")
        if not image_path.exists():
            return ExecutorResult(False, ExternalActionType.SEND_DM_IMAGE, self.provider, error="image_missing")
        if dry_run:
            return ExecutorResult(True, ExternalActionType.SEND_DM_IMAGE, self.provider, external_id=f"dryrun:dm-image:{thread_label}")

        context = self._launch_context()
        try:
            page = context.pages[0] if getattr(context, "pages", []) else context.new_page()
            page.goto(INSTAGRAM_INBOX_URL, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(4000)
            body_text = page.locator("body").inner_text(timeout=10_000)
            if _looks_login_required(body_text, page.url):
                return ExecutorResult(False, ExternalActionType.SEND_DM_IMAGE, self.provider, incident="login_required", error="login_required")
            target = page.locator("[role=button]").filter(has_text=thread_label).first
            if target.count() <= 0:
                return ExecutorResult(False, ExternalActionType.SEND_DM_IMAGE, self.provider, error="target_thread_not_found")
            target.click(timeout=10_000)
            page.wait_for_timeout(3000)
            opened_text = page.locator("body").inner_text(timeout=10_000)
            if thread_label not in opened_text:
                return ExecutorResult(False, ExternalActionType.SEND_DM_IMAGE, self.provider, error="target_thread_verification_failed")
            if verify_preview and verify_preview[:80] not in opened_text:
                return ExecutorResult(False, ExternalActionType.SEND_DM_IMAGE, self.provider, error="target_preview_verification_failed")
            page.locator("input[type=file]").first.set_input_files(str(image_path), timeout=10_000)
            page.wait_for_timeout(5000)
            clicked = False
            for selector in ["text=Send", "[role=button]:has-text('Send')", "button:has-text('Send')"]:
                try:
                    loc = page.locator(selector).last
                    if loc.count() > 0:
                        loc.click(timeout=10_000)
                        clicked = True
                        break
                except Exception:
                    continue
            if not clicked:
                return ExecutorResult(False, ExternalActionType.SEND_DM_IMAGE, self.provider, error="send_button_not_found")
            page.wait_for_timeout(8000)
            return ExecutorResult(True, ExternalActionType.SEND_DM_IMAGE, self.provider, external_id=f"browser-dm-image:{thread_label}")
        except Exception as exc:
            lowered = str(exc).lower()
            incident = "challenge_or_warning" if any(x in lowered for x in ["challenge", "checkpoint", "suspicious"]) else None
            return ExecutorResult(False, ExternalActionType.SEND_DM_IMAGE, self.provider, error=str(exc), incident=incident)
        finally:
            self._close_context(context)


    def send_dm_text_to_thread(
        self,
        *,
        thread_label: str,
        message_text: str,
        dry_run: bool = True,
        verify_preview: str | None = None,
    ) -> ExecutorResult:
        """Send one text reply to an already-known DM thread.

        Target thread verification is label-based and fail-closed. In dry-run it
        validates the target and message only; no browser write happens.
        """
        if not thread_label:
            return ExecutorResult(False, ExternalActionType.SEND_DM_TEXT, self.provider, error="missing_thread_label")
        if not message_text or not message_text.strip():
            return ExecutorResult(False, ExternalActionType.SEND_DM_TEXT, self.provider, error="missing_message_text")
        if dry_run:
            return ExecutorResult(True, ExternalActionType.SEND_DM_TEXT, self.provider, external_id=f"dryrun:dm-text:{thread_label}")

        context = self._launch_context()
        try:
            page = context.pages[0] if getattr(context, "pages", []) else context.new_page()
            page.goto(INSTAGRAM_INBOX_URL, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(4000)
            body_text = page.locator("body").inner_text(timeout=10_000)
            if _looks_login_required(body_text, page.url):
                return ExecutorResult(False, ExternalActionType.SEND_DM_TEXT, self.provider, incident="login_required", error="login_required")
            target = page.locator("[role=button]").filter(has_text=thread_label).first
            if target.count() <= 0:
                return ExecutorResult(False, ExternalActionType.SEND_DM_TEXT, self.provider, error="target_thread_not_found")
            target.click(timeout=10_000)
            page.wait_for_timeout(3000)
            opened_text = page.locator("body").inner_text(timeout=10_000)
            if thread_label not in opened_text:
                return ExecutorResult(False, ExternalActionType.SEND_DM_TEXT, self.provider, error="target_thread_verification_failed")
            if verify_preview and verify_preview[:80] not in opened_text:
                return ExecutorResult(False, ExternalActionType.SEND_DM_TEXT, self.provider, error="target_preview_verification_failed")

            textbox = page.locator("[role=textbox]").last
            if textbox.count() <= 0:
                return ExecutorResult(False, ExternalActionType.SEND_DM_TEXT, self.provider, error="message_box_not_found")
            textbox.fill(message_text.strip(), timeout=10_000)
            clicked = False
            for selector in ["text=Send", "[role=button]:has-text('Send')", "button:has-text('Send')", "div[role=button]:has-text('Send')"]:
                try:
                    loc = page.locator(selector).last
                    if loc.count() > 0:
                        loc.click(timeout=10_000)
                        clicked = True
                        break
                except Exception:
                    continue
            if not clicked:
                try:
                    textbox.press("Enter", timeout=10_000)
                    clicked = True
                except Exception:
                    pass
            if not clicked:
                return ExecutorResult(False, ExternalActionType.SEND_DM_TEXT, self.provider, error="send_button_not_found")
            page.wait_for_timeout(5000)
            return ExecutorResult(True, ExternalActionType.SEND_DM_TEXT, self.provider, external_id=f"browser-dm-text:{thread_label}")
        except Exception as exc:
            lowered = str(exc).lower()
            incident = "challenge_or_warning" if any(x in lowered for x in ["challenge", "checkpoint", "suspicious"]) else None
            return ExecutorResult(False, ExternalActionType.SEND_DM_TEXT, self.provider, error=str(exc), incident=incident)
        finally:
            self._close_context(context)

    def execute(self, action: ExternalAction) -> ExecutorResult:
        if action is None:
            raise NotImplementedError("browser write actions require an explicit ExternalAction")
        if action.action_type == ExternalActionType.SEND_DM_TEXT:
            thread_label = action.recipient_id or ""
            return self.send_dm_text_to_thread(thread_label=thread_label, message_text=action.message_text or "", dry_run=action.dry_run)
        if action.action_type == ExternalActionType.SEND_DM_IMAGE:
            if action.asset_path is None:
                return ExecutorResult(False, action.action_type, self.provider, error="missing_asset_path")
            thread_label = action.recipient_id or ""
            return self.send_dm_image_to_thread(thread_label=thread_label, image_path=action.asset_path, dry_run=action.dry_run)
        raise NotImplementedError("browser write actions other than DM text/image send are disabled")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Instagram browser fallback read-only utility")
    parser.add_argument("--check-dependency", action="store_true")
    parser.add_argument("--open-login", action="store_true", help="open persistent browser profile for manual Instagram login")
    parser.add_argument("--profile", action="store_true", help="read-only profile/login-state check")
    parser.add_argument("--inbox", action="store_true", help="read-only DM inbox thread text sample")
    parser.add_argument("--thread", type=int, default=None, help="read-only open parsed inbox thread by index and print message line sample")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--profile-dir", default=str(default_profile_dir()))
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--hold-seconds", type=int, default=900, help="keep manual login browser open for this many seconds")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.check_dependency:
        print(json.dumps({"playwright_available": dependency_available()}, sort_keys=True))
        return 0
    adapter = BrowserFallbackAdapter(profile_dir=Path(args.profile_dir), headless=args.headless)
    try:
        if args.open_login:
            result = adapter.open_login_window(hold_seconds=args.hold_seconds)
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
            return 0
        if args.profile:
            print(json.dumps(adapter.read_profile().__dict__, ensure_ascii=False, sort_keys=True))
            return 0
        if args.inbox:
            threads = [thread.__dict__ for thread in adapter.list_dm_threads(limit=args.limit)]
            print(json.dumps({"ok": True, "threads": threads}, ensure_ascii=False, sort_keys=True, default=str))
            return 0
        if args.thread is not None:
            messages = [message.__dict__ for message in adapter.read_thread_messages(thread_index=args.thread, limit=args.limit)]
            print(json.dumps({"ok": True, "thread_index": args.thread, "messages": messages}, ensure_ascii=False, sort_keys=True, default=str))
            return 0
    except Exception as exc:
        category = "browser_adapter_error"
        if isinstance(exc, BrowserLoginRequired):
            category = "login_required"
        elif isinstance(exc, BrowserDependencyUnavailable):
            category = "dependency_unavailable"
        print(json.dumps({"ok": False, "category": category, "error_type": type(exc).__name__, "error": str(exc)}, ensure_ascii=False, sort_keys=True))
        return 1
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
