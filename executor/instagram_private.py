from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from dispatcher.logger import scrub_for_log

from .interface import ExecutorResult, ExternalAction

SECRET_DIR = Path(os.environ.get("INSTAGRAM_STUDIO_SECRET_DIR", "~/.config/instagram-studio/secrets")).expanduser()
DEFAULT_ENV_FILE = SECRET_DIR / "instagram_studio_private_adapter.env"
DEFAULT_SESSION_FILE = SECRET_DIR / "instagram_studio_private_adapter_session.json"
USERNAME_ENV = "VESPER_INSTAGRAM_USERNAME"
PASSWORD_ENV = "VESPER_INSTAGRAM_PASSWORD"
SESSION_FILE_ENV = "VESPER_INSTAGRAM_SESSION_FILE"
CHALLENGE_CODE_ENV = "VESPER_INSTAGRAM_CHALLENGE_CODE"
CHALLENGE_CODE_FILE_ENV = "VESPER_INSTAGRAM_CHALLENGE_CODE_FILE"
DEFAULT_CHALLENGE_CODE_FILE = SECRET_DIR / "instagram_studio_private_adapter_challenge_code.txt"


class InstagramPrivateAdapterError(RuntimeError):
    pass


class DependencyUnavailable(InstagramPrivateAdapterError):
    pass


class CredentialsMissing(InstagramPrivateAdapterError):
    pass


class ChallengeRequired(InstagramPrivateAdapterError):
    pass


@dataclass(frozen=True)
class InstagramCredentials:
    username: str
    password: str | None = None
    session_file: Path = DEFAULT_SESSION_FILE


@dataclass(frozen=True)
class InstagramProfile:
    username: str
    user_id: str | None = None
    full_name: str | None = None
    is_private: bool | None = None
    media_count: int | None = None
    follower_count: int | None = None
    following_count: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class InstagramDMThread:
    thread_id: str
    users: list[str]
    last_text: str | None = None
    timestamp: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


def dependency_available() -> bool:
    try:
        import instagrapi  # noqa: F401
    except Exception:
        return False
    return True


def _load_env_file(path: Path = DEFAULT_ENV_FILE) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def load_credentials(*, env_file: Path = DEFAULT_ENV_FILE) -> InstagramCredentials:
    _load_env_file(env_file)
    username = os.environ.get(USERNAME_ENV, "").strip()
    password = os.environ.get(PASSWORD_ENV, "") or None
    session_file = Path(os.environ.get(SESSION_FILE_ENV, str(DEFAULT_SESSION_FILE))).expanduser()
    if not username:
        raise CredentialsMissing(f"missing {USERNAME_ENV}; credentials not bound yet")
    return InstagramCredentials(username=username, password=password, session_file=session_file)


def ensure_secret_paths() -> None:
    SECRET_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(SECRET_DIR, 0o700)
    except PermissionError:
        pass


def _new_client() -> Any:
    try:
        from instagrapi import Client
    except Exception as exc:
        raise DependencyUnavailable("instagrapi is not installed; install it only when Operator approves account binding") from exc
    return Client()


def _object_to_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "dict"):
        try:
            return value.dict()
        except Exception:
            pass
    if hasattr(value, "model_dump"):
        try:
            return value.model_dump()
        except Exception:
            pass
    data: dict[str, Any] = {}
    for key in dir(value):
        if key.startswith("_"):
            continue
        try:
            item = getattr(value, key)
        except Exception:
            continue
        if callable(item):
            continue
        if isinstance(item, (str, int, float, bool, type(None), list, dict)):
            data[key] = item
    return data


def _safe_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text[:500]


class InstagramPrivateAdapter:
    """Primary autonomous Instagram adapter shell.

    This module is credential-safe by default: no username/password/session is
    stored in the repo, no login happens at import time, and write actions are
    still intentionally disabled until the read-only binding phase passes.
    """

    provider = "instagram_private"

    def __init__(
        self,
        *,
        credentials: InstagramCredentials | None = None,
        client_factory: Callable[[], Any] = _new_client,
        client: Any | None = None,
        challenge_code_file: Path | None = None,
        challenge_wait_seconds: int = 180,
    ):
        self.credentials = credentials
        self.client_factory = client_factory
        self.client = client
        self.challenge_code_file = challenge_code_file or Path(
            os.environ.get(CHALLENGE_CODE_FILE_ENV, str(DEFAULT_CHALLENGE_CODE_FILE))
        ).expanduser()
        self.challenge_wait_seconds = challenge_wait_seconds
        self._bound = client is not None

    @classmethod
    def from_env(cls, *, env_file: Path = DEFAULT_ENV_FILE, client_factory: Callable[[], Any] = _new_client) -> "InstagramPrivateAdapter":
        return cls(credentials=load_credentials(env_file=env_file), client_factory=client_factory)

    def _challenge_code_handler(self, username: str, choice: Any = None) -> str | None:
        """Return a one-time challenge code from env/file without echoing secrets.

        The file is deleted after a code is read so stale codes are not reused.
        """
        env_code = os.environ.get(CHALLENGE_CODE_ENV, "").strip()
        if env_code:
            return env_code
        deadline = time.time() + max(0, self.challenge_wait_seconds)
        while True:
            if self.challenge_code_file.exists():
                code = self.challenge_code_file.read_text(encoding="utf-8").strip()
                try:
                    self.challenge_code_file.unlink()
                except FileNotFoundError:
                    pass
                if code:
                    return code
            if time.time() >= deadline:
                return None
            time.sleep(2)

    def bind_readonly(self) -> None:
        """Bind a client session for read-only checks.

        Preference order:
        1. Existing session file.
        2. Username/password login, then save session.

        Real credentials will be supplied later by Operator. Until then this raises
        a clear missing/dependency error and does not contact Instagram.
        """
        if self._bound:
            return
        if self.credentials is None:
            self.credentials = load_credentials()
        ensure_secret_paths()
        client = self.client_factory()
        if hasattr(client, "challenge_code_handler"):
            client.challenge_code_handler = self._challenge_code_handler
        session_file = self.credentials.session_file

        try:
            if session_file.exists():
                client.load_settings(str(session_file))
                # instagrapi still needs username in some flows after settings load.
                if hasattr(client, "login"):
                    client.login(self.credentials.username, self.credentials.password or "")
            elif self.credentials.password:
                client.login(self.credentials.username, self.credentials.password)
                session_file.parent.mkdir(parents=True, exist_ok=True)
                if hasattr(client, "dump_settings"):
                    client.dump_settings(str(session_file))
                    try:
                        os.chmod(session_file, 0o600)
                    except PermissionError:
                        pass
            else:
                raise CredentialsMissing("session file missing and password not provided")
        except Exception as exc:
            msg = str(exc).lower()
            if "challenge" in msg or "checkpoint" in msg or "suspicious" in msg:
                raise ChallengeRequired(str(exc)) from exc
            raise

        self.client = client
        self._bound = True

    def require_bound(self) -> Any:
        if not self._bound or self.client is None:
            self.bind_readonly()
        return self.client

    def get_profile(self) -> InstagramProfile:
        client = self.require_bound()
        try:
            raw = client.account_info()
        except AttributeError:
            raw = client.user_info_by_username(self.credentials.username if self.credentials else "")
        data = _object_to_dict(raw)
        return InstagramProfile(
            username=str(data.get("username") or (self.credentials.username if self.credentials else "")),
            user_id=str(data.get("pk") or data.get("id") or "") or None,
            full_name=_safe_text(data.get("full_name")),
            is_private=data.get("is_private") if isinstance(data.get("is_private"), bool) else None,
            media_count=data.get("media_count") if isinstance(data.get("media_count"), int) else None,
            follower_count=data.get("follower_count") if isinstance(data.get("follower_count"), int) else None,
            following_count=data.get("following_count") if isinstance(data.get("following_count"), int) else None,
            raw=scrub_for_log(data),
        )

    def list_dm_threads(self, *, limit: int = 5) -> list[InstagramDMThread]:
        client = self.require_bound()
        raw_threads = client.direct_threads(amount=limit)
        threads: list[InstagramDMThread] = []
        for raw in raw_threads[:limit]:
            data = _object_to_dict(raw)
            users_raw = data.get("users") or []
            users: list[str] = []
            for user in users_raw:
                user_data = _object_to_dict(user)
                username = user_data.get("username") or user_data.get("pk") or user_data.get("id")
                if username is not None:
                    users.append(str(username))
            messages = data.get("messages") or []
            last_text = None
            timestamp = None
            if messages:
                msg_data = _object_to_dict(messages[0])
                last_text = _safe_text(msg_data.get("text"))
                timestamp = _safe_text(msg_data.get("timestamp") or msg_data.get("created_at"))
            threads.append(
                InstagramDMThread(
                    thread_id=str(data.get("id") or data.get("thread_id") or ""),
                    users=users,
                    last_text=last_text,
                    timestamp=timestamp,
                    raw=scrub_for_log(data),
                )
            )
        return threads

    def healthcheck_readonly(self) -> dict[str, Any]:
        profile = self.get_profile()
        threads = self.list_dm_threads(limit=1)
        return {
            "ok": True,
            "provider": self.provider,
            "username": profile.username,
            "user_id": profile.user_id,
            "dm_threads_visible": len(threads),
        }

    def execute(self, action: ExternalAction) -> ExecutorResult:
        raise NotImplementedError("write actions are disabled until read-only account binding is verified")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Instagram private adapter read-only binding utility")
    parser.add_argument("--check-dependency", action="store_true", help="check whether instagrapi is importable")
    parser.add_argument("--check-config", action="store_true", help="check env/session path config without logging in")
    parser.add_argument("--profile", action="store_true", help="read-only profile check; requires credentials/session")
    parser.add_argument("--inbox", action="store_true", help="read-only DM thread list; requires credentials/session")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--env-file", default=str(DEFAULT_ENV_FILE))
    parser.add_argument("--challenge-code-file", default=str(DEFAULT_CHALLENGE_CODE_FILE), help="secret file polled for one-time email/SMS challenge code")
    parser.add_argument("--challenge-wait-seconds", type=int, default=180)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.check_dependency:
        print(json.dumps({"instagrapi_available": dependency_available()}, sort_keys=True))
        return 0
    if args.check_config:
        try:
            creds = load_credentials(env_file=Path(args.env_file))
        except CredentialsMissing as exc:
            print(json.dumps({"ok": False, "error": str(exc), "env_file": str(args.env_file)}, ensure_ascii=False, sort_keys=True))
            return 2
        print(json.dumps({"ok": True, "username": creds.username, "session_file": str(creds.session_file)}, ensure_ascii=False, sort_keys=True))
        return 0
    if args.profile or args.inbox:
        try:
            adapter = InstagramPrivateAdapter.from_env(env_file=Path(args.env_file))
            adapter.challenge_code_file = Path(args.challenge_code_file).expanduser()
            adapter.challenge_wait_seconds = args.challenge_wait_seconds
            if args.profile:
                print(json.dumps(adapter.get_profile().__dict__, ensure_ascii=False, sort_keys=True, default=str))
            if args.inbox:
                threads = [thread.__dict__ for thread in adapter.list_dm_threads(limit=args.limit)]
                print(json.dumps(threads, ensure_ascii=False, sort_keys=True, default=str))
            return 0
        except Exception as exc:
            error_name = type(exc).__name__
            error_text = str(exc)
            lowered = error_text.lower()
            category = "adapter_error"
            if error_name in {"BadPassword", "TwoFactorRequired", "LoginRequired"} or "password" in lowered:
                category = "auth_failed"
            elif "challenge" in lowered or "checkpoint" in lowered or "suspicious" in lowered:
                category = "challenge_required"
            elif "instagrapi is not installed" in lowered:
                category = "dependency_unavailable"
            print(json.dumps({"ok": False, "category": category, "error_type": error_name, "error": error_text}, ensure_ascii=False, sort_keys=True))
            return 1
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
