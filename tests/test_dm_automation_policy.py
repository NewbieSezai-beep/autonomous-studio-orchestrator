from __future__ import annotations

import tempfile
import unittest
import unittest.mock
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from manager.dm_buffer import DMMessage, build_dm_buffer, build_job_from_dm_buffer
from manager.quota import DailyImageQuota


class DMAutomationPolicyTests(unittest.TestCase):
    def test_buffer_merges_recent_requester_messages(self) -> None:
        now = datetime(2026, 5, 10, 14, 0, tzinfo=ZoneInfo("Europe/Istanbul"))
        messages = [
            DMMessage('Hello', "user-1", "m1", now - timedelta(minutes=4)),
            DMMessage('red leather jacket', "user-1", "m2", now - timedelta(minutes=3)),
            DMMessage('short white hair', "user-1", "m3", now - timedelta(minutes=2)),
            DMMessage('Can you draw on Tokyo street?', "user-1", "m4", now - timedelta(minutes=1)),
        ]

        buffered = build_dm_buffer(messages, requester_id="user-1", now=now)

        self.assertIsNotNone(buffered)
        assert buffered is not None
        self.assertEqual(buffered.message_ids, ["m1", "m2", "m3", "m4"])
        self.assertIn('red leather jacket', buffered.text)
        self.assertIn('on Tokyo street', buffered.text)

    def test_buffer_ignores_old_own_and_other_user_messages(self) -> None:
        now = datetime(2026, 5, 10, 14, 0, tzinfo=ZoneInfo("Europe/Istanbul"))
        messages = [
            DMMessage("old context", "user-1", "old", now - timedelta(hours=2)),
            DMMessage("our reply", "studio", "self", now - timedelta(minutes=3), from_self=True),
            DMMessage("other noise", "user-2", "noise", now - timedelta(minutes=2)),
            DMMessage('draw character on rainy Tokyo street', "user-1", "new", now - timedelta(minutes=1)),
        ]

        buffered = build_dm_buffer(messages, requester_id="user-1", now=now)

        self.assertIsNotNone(buffered)
        assert buffered is not None
        self.assertEqual(buffered.message_ids, ["new"])
        self.assertNotIn("old context", buffered.text)
        self.assertNotIn("our reply", buffered.text)

    def test_daily_quota_allows_three_then_blocks_fourth(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            quota = DailyImageQuota(Path(tmp) / "quota.json", limit=3)
            now = datetime(2026, 5, 10, 14, 0, tzinfo=ZoneInfo("Europe/Istanbul"))

            self.assertTrue(quota.decision("user-1", now=now).allowed)
            quota.record_accepted("user-1", job_id="job-1", now=now)
            quota.record_accepted("user-1", job_id="job-2", now=now)
            after_three = quota.record_accepted("user-1", job_id="job-3", now=now)
            blocked = quota.decision("user-1", now=now)

            self.assertFalse(after_three.allowed)
            self.assertFalse(blocked.allowed)
            self.assertEqual(blocked.used, 3)
            self.assertEqual(blocked.reason, "daily_image_quota_exceeded")


    def test_quota_unlimited_account_override_allows_after_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            quota = DailyImageQuota(Path(tmp) / "quota.json", limit=3)
            with unittest.mock.patch.dict("os.environ", {"VESPER_DAILY_IMAGE_QUOTA_UNLIMITED_ACCOUNTS": "Terraria"}, clear=False):
                quota.record_accepted("Terraria", job_id="job-1")
                quota.record_accepted("Terraria", job_id="job-2")
                quota.record_accepted("Terraria", job_id="job-3")
                quota.record_accepted("Terraria", job_id="job-4")
                decision = quota.decision("Terraria")

            self.assertTrue(decision.allowed)
            self.assertEqual(decision.used, 4)
            self.assertEqual(decision.limit, 0)
            self.assertEqual(decision.reason, "unlimited_account_override")

    def test_quota_resets_next_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            quota = DailyImageQuota(Path(tmp) / "quota.json", limit=1)
            day1 = datetime(2026, 5, 10, 23, 0, tzinfo=ZoneInfo("Europe/Istanbul"))
            day2 = day1 + timedelta(days=1)

            quota.record_accepted("user-1", job_id="job-1", now=day1)

            self.assertFalse(quota.decision("user-1", now=day1).allowed)
            self.assertTrue(quota.decision("user-1", now=day2).allowed)

    def test_buffered_job_is_rate_limited_after_three_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            quota = DailyImageQuota(Path(tmp) / "quota.json", limit=3)
            quota.record_accepted("user-1", job_id="job-1")
            quota.record_accepted("user-1", job_id="job-2")
            quota.record_accepted("user-1", job_id="job-3")
            now = datetime.now(ZoneInfo("Europe/Istanbul"))
            buffered = build_dm_buffer(
                [DMMessage('Draw short white hair character in red leather jacket on rainy Tokyo street at night', "user-1", "m1", now)],
                requester_id="user-1",
                now=now,
            )
            assert buffered is not None

            job = build_job_from_dm_buffer(buffered, quota=quota)

            self.assertEqual(job["intended_action"], "triage")
            self.assertTrue(job["requires_human_approval"])
            self.assertEqual(job["approval_reason"], "daily_image_quota_exceeded")

    def test_buffered_job_can_record_quota_for_accepted_generation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            quota = DailyImageQuota(Path(tmp) / "quota.json", limit=3)
            now = datetime.now(ZoneInfo("Europe/Istanbul"))
            buffered = build_dm_buffer(
                [DMMessage('Draw short white hair character in red leather jacket on rainy Tokyo street at night', "user-1", "m1", now)],
                requester_id="user-1",
                now=now,
            )
            assert buffered is not None

            job = build_job_from_dm_buffer(buffered, quota=quota, record_quota=True)

            self.assertEqual(job["intended_action"], "production_candidate")
            self.assertEqual(job["quota"]["used"], 1)
            self.assertEqual(job["quota"]["remaining"], 2)


if __name__ == "__main__":
    unittest.main()
