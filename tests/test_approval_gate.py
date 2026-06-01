from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from dispatcher.approval import verify_approval
from dispatcher.approval_gate import approve_job, list_pending_approvals, reject_job, render_job_for_review
from dispatcher.config import KernelConfig
from dispatcher.fingerprint import compute_fingerprint


class ApprovalGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.queue = self.base / "queue"
        self.config = KernelConfig(
            base_dir=self.base,
            queue_dir=self.queue,
            audit_dir=self.base / "logs" / "audit",
            runtime_dir=self.base / "logs" / "runtime",
        )
        for state in self.config.queue_states:
            (self.queue / state).mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_needs_approval(self, job_id: str) -> dict:
        job = {
            "job_id": job_id,
            "status": "needs_approval",
            "source_type": "test",
            "requester_id_hash": "operator-test",
            "content_level": "L1_SUGGESTIVE",
            "intended_action": "production_candidate",
            "requires_human_approval": True,
            "payload": {
                "sanitized_brief": {
                    "character": "Vesper",
                    "dynamic_context": "approval gate test",
                }
            },
        }
        job["dispatcher"] = {
            "fingerprint": {"algo": "sha256", "value": compute_fingerprint(job)},
            "next_action": "run_manager_or_process",
            "last_transition": {"reason": "approval_required_or_invalid"},
        }
        (self.queue / "needs_approval" / f"{job_id}.json").write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
        return job

    def read_job(self, state: str, job_id: str) -> dict:
        return json.loads((self.queue / state / f"{job_id}.json").read_text(encoding="utf-8"))

    def test_list_and_render_pending_approval(self) -> None:
        self.write_needs_approval("APPROVAL-GATE-001")

        items = list_pending_approvals(self.config)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].job_id, "APPROVAL-GATE-001")
        self.assertIn("Vesper", items[0].title)
        rendered = render_job_for_review(self.read_job("needs_approval", "APPROVAL-GATE-001"))
        self.assertIn("signature_ok: False", rendered)

    def test_approve_signs_and_moves_to_pending(self) -> None:
        self.write_needs_approval("APPROVAL-GATE-002")

        dst = approve_job("APPROVAL-GATE-002", reason="unit test approval", config=self.config)

        self.assertEqual(dst.parent.name, "pending")
        self.assertFalse((self.queue / "needs_approval" / "APPROVAL-GATE-002.json").exists())
        approved = self.read_job("pending", "APPROVAL-GATE-002")
        self.assertEqual(approved["approval"]["status"], "approved_by_operator")
        self.assertTrue(verify_approval(approved).ok)

    def test_reject_moves_to_needs_review(self) -> None:
        self.write_needs_approval("APPROVAL-GATE-003")

        dst = reject_job("APPROVAL-GATE-003", reason="not good enough", config=self.config)

        self.assertEqual(dst.parent.name, "needs_review")
        rejected = self.read_job("needs_review", "APPROVAL-GATE-003")
        self.assertEqual(rejected["approval"]["status"], "rejected_by_operator")
        self.assertEqual(rejected["dispatcher"]["last_transition"]["reason"], "rejected_by_operator")


if __name__ == "__main__":
    unittest.main()
