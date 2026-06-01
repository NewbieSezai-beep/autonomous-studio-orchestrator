from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from executor.instagram_private import (
    CredentialsMissing,
    InstagramPrivateAdapter,
    InstagramCredentials,
    dependency_available,
    load_credentials,
)


class FakeClient:
    def __init__(self):
        self.loaded = None
        self.logged_in = None
        self.dumped = None
        self.challenge_code_handler = None

    def load_settings(self, path: str) -> None:
        self.loaded = path

    def dump_settings(self, path: str) -> None:
        self.dumped = path
        Path(path).write_text('{"session": "fake"}', encoding="utf-8")

    def login(self, username: str, password: str) -> None:
        self.logged_in = (username, password)

    def account_info(self):
        return {
            "username": "vesper_test",
            "pk": 123,
            "full_name": "Vesper Test",
            "is_private": False,
            "media_count": 1,
            "follower_count": 2,
            "following_count": 3,
        }

    def direct_threads(self, amount: int = 5):
        return [
            {
                "id": "thread-1",
                "users": [{"username": "user_a"}],
                "messages": [{"text": "hello", "timestamp": "now"}],
                "token": "should-be-redacted",
            }
        ][:amount]


class InstagramPrivateAdapterTests(unittest.TestCase):
    def test_dependency_check_is_boolean(self) -> None:
        self.assertIsInstance(dependency_available(), bool)

    def test_load_credentials_missing_username_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "missing.env"
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(CredentialsMissing):
                    load_credentials(env_file=env_file)

    def test_load_credentials_from_env_file_without_printing_password(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "session.json"
            env_file = Path(tmp) / "ig.env"
            env_file.write_text(
                f"VESPER_INSTAGRAM_USERNAME=vesper_test\nVESPER_INSTAGRAM_PASSWORD=dummy-password\nVESPER_INSTAGRAM_SESSION_FILE={session}\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                creds = load_credentials(env_file=env_file)
        self.assertEqual(creds.username, "vesper_test")
        self.assertEqual(creds.password, "dummy-password")
        self.assertEqual(creds.session_file, session)

    def test_bind_readonly_uses_existing_session_and_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "session.json"
            session.write_text("{}", encoding="utf-8")
            fake = FakeClient()
            adapter = InstagramPrivateAdapter(
                credentials=InstagramCredentials("vesper_test", "pw", session),
                client_factory=lambda: fake,
            )
            profile = adapter.get_profile()
        self.assertEqual(profile.username, "vesper_test")
        self.assertEqual(profile.user_id, "123")
        self.assertEqual(fake.loaded, str(session))
        self.assertEqual(fake.logged_in, ("vesper_test", "pw"))

    def test_list_dm_threads_scrubs_raw_secret_fields(self) -> None:
        adapter = InstagramPrivateAdapter(client=FakeClient())
        threads = adapter.list_dm_threads(limit=1)
        self.assertEqual(threads[0].thread_id, "thread-1")
        self.assertEqual(threads[0].users, ["user_a"])
        self.assertEqual(threads[0].last_text, "hello")
        self.assertEqual(threads[0].raw["token"], "[REDACTED]")

    def test_challenge_code_handler_reads_and_deletes_code_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code_file = Path(tmp) / "code.txt"
            code_file.write_text("123456\n", encoding="utf-8")
            adapter = InstagramPrivateAdapter(client=FakeClient(), challenge_code_file=code_file, challenge_wait_seconds=0)

            code = adapter._challenge_code_handler("vesper_test", "email")

        self.assertEqual(code, "123456")
        self.assertFalse(code_file.exists())

    def test_bind_readonly_installs_challenge_code_handler(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "session.json"
            session.write_text("{}", encoding="utf-8")
            fake = FakeClient()
            adapter = InstagramPrivateAdapter(
                credentials=InstagramCredentials("vesper_test", "pw", session),
                client_factory=lambda: fake,
            )
            adapter.bind_readonly()

        self.assertTrue(callable(fake.challenge_code_handler))


    def test_execute_write_actions_disabled(self) -> None:
        adapter = InstagramPrivateAdapter(client=FakeClient())
        with self.assertRaises(NotImplementedError):
            adapter.execute(None)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
