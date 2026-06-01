from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from dispatcher.approval import sign_job_approval
from dispatcher.config import KernelConfig
from dispatcher.fingerprint import compute_fingerprint
from dispatcher.kernel import DispatcherKernel
from dispatcher.logger import scrub_for_log
from dispatcher.resource_guard import ResourceReport, ResourceStatus


class KernelStabilizationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.queue = self.base / "queue"
        self.audit = self.base / "logs" / "audit"
        self.runtime = self.base / "logs" / "runtime"
        self.config = KernelConfig(
            base_dir=self.base,
            queue_dir=self.queue,
            audit_dir=self.audit,
            runtime_dir=self.runtime,
            tick_limit=20,
        )
        self.kernel = DispatcherKernel(self.config)
        self.kernel.ensure_dirs()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_job(self, state: str, name: str, job: dict) -> Path:
        path = self.queue / state / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def read_job(self, state: str, name: str) -> dict:
        path = self.queue / state / f"{name}.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def base_job(self, job_id: str, *, status: str = "pending", intended_action: str = "idea_bank") -> dict:
        return {
            "job_id": job_id,
            "status": status,
            "source_type": "test",
            "requester_id_hash": "stabilization-test",
            "content_level": "L1_SUGGESTIVE",
            "intended_action": intended_action,
            "payload": {
                "sanitized_brief": {
                    "character": "Vesper",
                    "core_identity": "adult fictional woman, teal hair, red eyes",
                    "dynamic_context": "kernel stabilization test",
                },
                "safety": {
                    "content_level": "L1_SUGGESTIVE",
                    "can_generate": True,
                    "can_publish": True,
                },
            },
        }

    def sign_for_kernel(self, job: dict, **kwargs) -> None:
        job.setdefault("dispatcher", {})["fingerprint"] = {"algo": "sha256", "value": compute_fingerprint(job)}
        sign_job_approval(job, scope="one_job", reason="unit test approval", **kwargs)

    def test_expired_approval_returns_to_needs_approval(self) -> None:
        job = self.base_job("TEST-EXPIRED-APPROVAL-001")
        job["requires_human_approval"] = True
        expired = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(timespec="seconds")
        self.sign_for_kernel(job, expires_at=expired)
        self.write_job("pending", "TEST-EXPIRED-APPROVAL-001", job)

        self.kernel.tick()

        moved = self.read_job("needs_approval", "TEST-EXPIRED-APPROVAL-001")
        self.assertEqual(moved["status"], "needs_approval")
        self.assertEqual(moved["dispatcher"]["last_transition"]["reason"], "approval_required_or_invalid")

    def test_invalid_signature_returns_to_needs_approval(self) -> None:
        job = self.base_job("TEST-INVALID-SIGNATURE-001")
        job["requires_human_approval"] = True
        self.sign_for_kernel(job)
        job["approval"]["signature"] = "hmac-sha256:not-valid"
        self.write_job("pending", "TEST-INVALID-SIGNATURE-001", job)

        self.kernel.tick()

        moved = self.read_job("needs_approval", "TEST-INVALID-SIGNATURE-001")
        self.assertEqual(moved["status"], "needs_approval")
        self.assertEqual(moved["dispatcher"]["last_transition"]["reason"], "approval_required_or_invalid")

    @patch("dispatcher.kernel.check_resources")
    def test_resource_guard_transient_block_stays_pending_for_retry(self, check_resources) -> None:
        check_resources.return_value = ResourceReport(
            ResourceStatus.BLOCKED,
            "vram_free_below_min",
            vram_free_mb=512,
            vram_used_mb=7676,
            ram_available_mb=20000,
            cpu_percent=12.5,
            heavy_processes=[],
        )
        job = self.base_job("TEST-RESOURCE-BLOCKED-001", intended_action="production_candidate")
        self.write_job("pending", "TEST-RESOURCE-BLOCKED-001", job)

        self.kernel.tick()

        pending = self.read_job("pending", "TEST-RESOURCE-BLOCKED-001")
        self.assertEqual(pending["status"], "pending")
        self.assertEqual(pending["dispatcher"]["resource_guard"]["status"], "BLOCKED")
        self.assertEqual(pending["dispatcher"]["resource_guard"]["reason"], "vram_free_below_min")
        self.assertFalse((self.queue / "needs_review" / "TEST-RESOURCE-BLOCKED-001.json").exists())

    def test_retry_not_due_waits_in_retry_queue(self) -> None:
        job = self.base_job("TEST-RETRY-WAIT-001", status="retry", intended_action="production_candidate")
        job["retry"] = {"attempts": 1, "max_attempts": 3, "next_retry_at": (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat(timespec="seconds")}
        self.write_job("retry", "TEST-RETRY-WAIT-001", job)

        self.kernel.tick()

        waiting = self.read_job("retry", "TEST-RETRY-WAIT-001")
        self.assertEqual(waiting["status"], "retry")

    def test_retry_due_moves_back_to_pending(self) -> None:
        job = self.base_job("TEST-RETRY-DUE-001", status="retry", intended_action="production_candidate")
        job["retry"] = {"attempts": 1, "max_attempts": 3, "next_retry_at": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(timespec="seconds")}
        self.write_job("retry", "TEST-RETRY-DUE-001", job)

        self.kernel.tick()

        moved = self.read_job("pending", "TEST-RETRY-DUE-001")
        self.assertEqual(moved["status"], "pending")
        self.assertEqual(moved["dispatcher"]["last_transition"]["reason"], "retry_delay_elapsed")

    @patch("dispatcher.kernel.check_resources")
    def test_resource_guard_unknown_moves_to_needs_review(self, check_resources) -> None:
        check_resources.return_value = ResourceReport(ResourceStatus.UNKNOWN, "nvidia_smi_unavailable")
        job = self.base_job("TEST-RESOURCE-UNKNOWN-001", intended_action="production_candidate")
        self.write_job("pending", "TEST-RESOURCE-UNKNOWN-001", job)

        self.kernel.tick()

        moved = self.read_job("needs_review", "TEST-RESOURCE-UNKNOWN-001")
        self.assertEqual(moved["status"], "needs_review")
        self.assertEqual(moved["dispatcher"]["last_transition"]["reason"], "resource_guard_unknown")

    def test_corrupted_json_goes_to_quarantine_without_crashing_tick(self) -> None:
        path = self.queue / "incoming" / "TEST-CORRUPTED-JSON-001.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"job_id": "TEST-CORRUPTED-JSON-001", bad json', encoding="utf-8")

        handled = self.kernel.tick()

        self.assertEqual(handled, 1)
        self.assertFalse(path.exists())
        self.assertTrue((self.queue / "quarantine" / "TEST-CORRUPTED-JSON-001.json").exists())

    @patch("dispatcher.kernel.assert_transition", side_effect=ValueError("forced transition failure"))
    def test_state_transition_failure_is_quarantined_and_audited(self, _assert_transition) -> None:
        job = self.base_job("TEST-TRANSITION-FAIL-001", status="incoming")
        self.write_job("incoming", "TEST-TRANSITION-FAIL-001", job)

        self.kernel.tick()

        moved = self.read_job("quarantine", "TEST-TRANSITION-FAIL-001")
        self.assertEqual(moved["status"], "quarantine")
        self.assertEqual(moved["dispatcher"]["last_transition"]["reason"], "state_transition_failed")
        audit_text = "\n".join(p.read_text(encoding="utf-8") for p in self.audit.glob("*.jsonl"))
        self.assertIn("state_transition_failed", audit_text)

    def test_incoming_ask_for_more_detail_moves_to_pending_not_quarantine(self) -> None:
        job = self.base_job("TEST-ASK-MORE-001", status="incoming", intended_action="ask_for_more_detail")
        self.write_job("incoming", "TEST-ASK-MORE-001", job)

        self.kernel.tick()

        moved = self.read_job("pending", "TEST-ASK-MORE-001")
        self.assertEqual(moved["status"], "pending")


    def test_quarantine_intended_action_is_valid_and_moves_to_needs_review(self) -> None:
        job = self.base_job("TEST-QUARANTINE-ACTION-001", status="incoming", intended_action="quarantine")
        job["requires_human_approval"] = True
        job["approval_reason"] = "security_attack"
        job["triage"] = {"intent": "ATTACK_OR_INJECTION", "assigned_action": "quarantine"}
        self.write_job("incoming", "TEST-QUARANTINE-ACTION-001", job)

        self.kernel.tick()

        moved = self.read_job("needs_review", "TEST-QUARANTINE-ACTION-001")
        self.assertEqual(moved["status"], "needs_review")
        self.assertEqual(moved["dispatcher"]["last_transition"]["reason"], "quarantine_intended_action")

    def test_logger_scrubs_secrets_recursively(self) -> None:
        scrubbed = scrub_for_log(
            {
                "token": "123456:super-secret-token",
                "nested": {"Authorization": "Bearer abcdefghijklmnopqrstuvwxyz"},
                "message": "api_key=abcdef1234567890 should not leak",
            }
        )

        self.assertEqual(scrubbed["token"], "[REDACTED]")
        self.assertEqual(scrubbed["nested"]["Authorization"], "[REDACTED]")
        self.assertIn("[REDACTED]", scrubbed["message"])




class ValidationProjectionTests(unittest.TestCase):
    def test_internal_negative_prompt_uncensored_does_not_quarantine_revision(self) -> None:
        from dispatcher.validators import validate_job

        job = {
            "job_id": "TEST-NEGATIVE-PROMPT-SAFE",
            "status": "incoming",
            "intended_action": "production_candidate",
            "payload": {"safety": {"can_generate": True, "can_publish": True, "content_level": "L0_SAFE"}, "sanitized_brief": {"dynamic_context": "safe visual brief"}},
            "dm_buffer": {"text": "Göğüsleri daha büyük olsun"},
            "generation_options": {"reuse_negative_prompt": "low quality, uncensored, genitals"},
        }

        result = validate_job(job)

        self.assertFalse(result.quarantine)
        self.assertNotIn("security_suspect", result.errors)


if __name__ == "__main__":
    unittest.main()
