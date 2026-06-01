from __future__ import annotations

import unittest
from unittest.mock import patch

import vesper_inbox_bot


class VesperInboxBotTests(unittest.TestCase):
    def test_validate_job_id_allows_expected_ids(self) -> None:
        self.assertEqual(vesper_inbox_bot.validate_job_id("ART-20260509-004026"), "ART-20260509-004026")
        self.assertEqual(vesper_inbox_bot.validate_job_id("TEST:APPROVAL_001"), "TEST:APPROVAL_001")

    def test_validate_job_id_rejects_path_tricks(self) -> None:
        for bad in ("../secret", "foo/bar", "foo\\bar", "..", "", "x" * 200):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    vesper_inbox_bot.validate_job_id(bad)

    @patch("vesper_inbox_bot.run_vesperctl")
    def test_inbox_delegates_to_vesperctl(self, run_vesperctl) -> None:
        run_vesperctl.return_value = (0, "No jobs waiting for operator approval.")

        reply = vesper_inbox_bot.handle_command("/inbox")

        self.assertIn("No jobs", reply)
        run_vesperctl.assert_called_once_with(["approvals"])

    @patch("vesper_inbox_bot.run_vesperctl")
    def test_approve_delegates_to_vesperctl_with_arg_list(self, run_vesperctl) -> None:
        run_vesperctl.return_value = (0, "Approved")

        reply = vesper_inbox_bot.handle_command("/approve JOB-001")

        self.assertEqual(reply, "Approved")
        run_vesperctl.assert_called_once_with(["approve", "JOB-001", "--reason", "Telegram Vesper Inbox approval"])

    @patch("vesper_inbox_bot.run_vesperctl")
    def test_reject_preserves_reason_as_single_arg(self, run_vesperctl) -> None:
        run_vesperctl.return_value = (0, "Rejected")

        reply = vesper_inbox_bot.handle_command('/reject JOB-001 revise caption; rm -rf nope')

        self.assertEqual(reply, "Rejected")
        run_vesperctl.assert_called_once_with(["reject", "JOB-001", "--reason", 'revise caption; rm -rf nope'])

    def test_unauthorized_message_can_be_silently_ignored_by_caller(self) -> None:
        update = {
            "update_id": 10,
            "message": {"text": "/inbox", "chat": {"id": 123}, "from": {"id": 999}},
        }
        msg = vesper_inbox_bot.extract_message(update)
        self.assertIsNotNone(msg)
        self.assertEqual(msg.sender_id, "999")

    @patch("vesper_inbox_bot.run_vesperctl")
    def test_natural_inbox_is_read_only(self, run_vesperctl) -> None:
        run_vesperctl.return_value = (0, "1 job waiting")

        reply = vesper_inbox_bot.handle_command('show pending approvals')

        self.assertEqual(reply, "1 job waiting")
        run_vesperctl.assert_called_once_with(["approvals"])

    @patch("vesper_inbox_bot.run_vesperctl")
    def test_natural_show_extracts_job_id(self, run_vesperctl) -> None:
        run_vesperctl.return_value = (0, "Job details")

        reply = vesper_inbox_bot.handle_command('show TEST-APPROVAL-UNSIGNED-001')

        self.assertEqual(reply, "Job details")
        run_vesperctl.assert_called_once_with(["show", "TEST-APPROVAL-UNSIGNED-001"])

    @patch("vesper_inbox_bot.run_vesperctl")
    def test_natural_show_ignores_command_word_as_job_id(self, run_vesperctl) -> None:
        run_vesperctl.return_value = (0, "Job details")

        reply = vesper_inbox_bot.handle_command("show TEST-APPROVAL-UNSIGNED-001")

        self.assertEqual(reply, "Job details")
        run_vesperctl.assert_called_once_with(["show", "TEST-APPROVAL-UNSIGNED-001"])

    @patch("vesper_inbox_bot.run_vesperctl")
    def test_natural_status(self, run_vesperctl) -> None:
        run_vesperctl.return_value = (0, "[{\"id\": \"JOB-001\"}]")

        reply = vesper_inbox_bot.handle_command('status please')

        self.assertEqual(reply, "Vesper OS reachable. Pending approvals: 1. Needs review: 0")
        run_vesperctl.assert_called_once_with(["approvals", "--json"])

    @patch("vesper_inbox_bot.run_vesperctl")
    def test_natural_language_does_not_approve_or_reject(self, run_vesperctl) -> None:
        reply = vesper_inbox_bot.handle_command("JOB-001 approve")

        self.assertIn('do not accept approval/rejection in natural language', reply)
        run_vesperctl.assert_not_called()


if __name__ == "__main__":
    unittest.main()
