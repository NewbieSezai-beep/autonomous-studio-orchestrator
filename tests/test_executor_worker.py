from __future__ import annotations

import json
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dispatcher.config import KernelConfig
from dispatcher.kernel import DispatcherKernel
from executor.fake_adapter import FakeExecutorAdapter
from executor.worker import process_ready_job, validate_ready_for_external_action


class ExecutorWorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.queue = self.base / "queue"
        self.config = KernelConfig(base_dir=self.base, queue_dir=self.queue, audit_dir=self.base / "logs" / "audit", runtime_dir=self.base / "logs" / "runtime")
        DispatcherKernel(self.config).ensure_dirs()
        self.asset = self.base / "asset.png"
        self.asset.write_bytes(b"fake-png")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_ready(self, name: str, job: dict) -> Path:
        path = self.queue / "ready" / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def read_state(self, state: str, name: str) -> dict:
        return json.loads((self.queue / state / f"{name}.json").read_text(encoding="utf-8"))

    def ready_job(self, job_id: str = "TEST-EXECUTOR-001") -> dict:
        return {
            "job_id": job_id,
            "status": "ready",
            "source_type": "test",
            "requester_id_hash": "requester",
            "content_level": "L1_SUGGESTIVE",
            "intended_action": "post",
            "payload": {"safety": {"can_publish": True, "can_generate": True, "content_level": "L1_SUGGESTIVE"}},
            "generation": {"assets": {"winner": str(self.asset)}},
            "text_content": {"caption": "Neon rain kind of night.", "hashtags": ["#aiart"]},
            "posting": {"surface": "feed", "requires_human_approval": False},
        }

    def test_ready_job_posts_with_fake_adapter_dry_run(self) -> None:
        path = self.write_ready("TEST-EXECUTOR-001", self.ready_job())
        adapter = FakeExecutorAdapter()

        result_path = process_ready_job(path, queue_dir=self.queue, adapter=adapter, dry_run=True)

        self.assertEqual(result_path, self.queue / "posted" / "TEST-EXECUTOR-001.json")
        posted = self.read_state("posted", "TEST-EXECUTOR-001")
        self.assertEqual(posted["status"], "posted")
        self.assertTrue(posted["executor"]["ok"])
        self.assertEqual(posted["executor"]["provider"], "fake")
        self.assertEqual(len(adapter.actions), 1)
        self.assertTrue(adapter.actions[0].dry_run)

    def test_missing_asset_moves_to_needs_review(self) -> None:
        job = self.ready_job("TEST-EXECUTOR-MISSING-ASSET")
        job["generation"]["assets"]["winner"] = str(self.base / "missing.png")
        path = self.write_ready("TEST-EXECUTOR-MISSING-ASSET", job)

        process_ready_job(path, queue_dir=self.queue, adapter=FakeExecutorAdapter())

        moved = self.read_state("needs_review", "TEST-EXECUTOR-MISSING-ASSET")
        self.assertEqual(moved["status"], "needs_review")
        self.assertIn("generation_asset_missing_on_disk", moved["executor"]["validation_errors"])

    def test_incident_moves_to_needs_review_safe_halt(self) -> None:
        path = self.write_ready("TEST-EXECUTOR-INCIDENT", self.ready_job("TEST-EXECUTOR-INCIDENT"))
        adapter = FakeExecutorAdapter(incident="checkpoint_required")

        process_ready_job(path, queue_dir=self.queue, adapter=adapter)

        moved = self.read_state("needs_review", "TEST-EXECUTOR-INCIDENT")
        self.assertEqual(moved["dispatcher"]["last_transition"]["reason"], "executor_incident_safe_halt")
        self.assertEqual(moved["executor"]["incident"], "checkpoint_required")

    def test_export_package_safe_mode_creates_package_and_marks_posted(self) -> None:
        path = self.write_ready("TEST-EXECUTOR-EXPORT", self.ready_job("TEST-EXECUTOR-EXPORT"))

        process_ready_job(path, queue_dir=self.queue, export_on_safe_mode=True)

        posted = self.read_state("posted", "TEST-EXECUTOR-EXPORT")
        package_dir = Path(posted["executor"]["package_dir"])
        self.assertTrue(package_dir.exists())
        self.assertTrue((package_dir / "manifest.json").exists())
        self.assertTrue((package_dir / "caption.txt").exists())

    def test_dm_delivery_target_overrides_browser_thread_label(self) -> None:
        from executor.interface import ExternalActionType
        from executor.worker import build_external_action

        job = self.ready_job("TEST-EXECUTOR-DM-DELIVERY")
        job["source_type"] = "instagram_dm_browser"
        job["source"] = {"browser_thread": {"label": "Old Label"}}
        job["delivery"] = {"kind": "dm_image_reply", "auto_send": True, "target_label": "Operator"}

        action = build_external_action(job, dry_run=True)

        self.assertEqual(action.action_type, ExternalActionType.SEND_DM_IMAGE)
        self.assertEqual(action.recipient_id, "Operator")

    def test_executor_defers_dm_delivery_before_earliest_send_at(self) -> None:
        job = self.ready_job("TEST-EXECUTOR-DM-NOT-DUE")
        job["source_type"] = "instagram_dm_browser"
        job["delivery"] = {
            "kind": "dm_image_reply",
            "auto_send": True,
            "target_label": "Operator",
            "earliest_send_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(timespec="seconds"),
            "status": "pending",
        }
        path = self.write_ready("TEST-EXECUTOR-DM-NOT-DUE", job)
        adapter = FakeExecutorAdapter()

        result = process_ready_job(path, queue_dir=self.queue, adapter=adapter, dry_run=True)

        self.assertIsNone(result)
        self.assertTrue((self.queue / "ready" / "TEST-EXECUTOR-DM-NOT-DUE.json").exists())
        self.assertEqual(len(adapter.actions), 0)

    def test_executor_sends_dm_delivery_after_earliest_send_at(self) -> None:
        job = self.ready_job("TEST-EXECUTOR-DM-DUE")
        job["source_type"] = "instagram_dm_browser"
        job["delivery"] = {
            "kind": "dm_image_reply",
            "auto_send": True,
            "target_label": "Operator",
            "earliest_send_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="seconds"),
            "status": "pending",
        }
        path = self.write_ready("TEST-EXECUTOR-DM-DUE", job)
        adapter = FakeExecutorAdapter()

        result = process_ready_job(path, queue_dir=self.queue, adapter=adapter, dry_run=True)

        self.assertEqual(result, self.queue / "posted" / "TEST-EXECUTOR-DM-DUE.json")
        posted = self.read_state("posted", "TEST-EXECUTOR-DM-DUE")
        self.assertEqual(posted["delivery"]["status"], "sent")
        self.assertEqual(adapter.actions[0].recipient_id, "Operator")

    def test_dm_source_builds_send_dm_image_action_with_thread_label(self) -> None:
        from executor.interface import ExternalActionType
        from executor.worker import build_external_action

        job = self.ready_job("TEST-EXECUTOR-DM-ACTION")
        job["source_type"] = "instagram_dm_browser"
        job["source"] = {"browser_thread": {"label": "Operator"}}

        action = build_external_action(job, dry_run=True)

        self.assertEqual(action.action_type, ExternalActionType.SEND_DM_IMAGE)
        self.assertEqual(action.recipient_id, "Operator")
        self.assertTrue(action.dry_run)


    def test_live_auto_send_notifies_operator_after_success(self) -> None:
        job = self.ready_job("TEST-EXECUTOR-NOTIFY")
        job["source_type"] = "instagram_dm_browser"
        job["source"] = {"browser_thread": {"label": "Requester"}}
        job["delivery"] = {"kind": "dm_image_reply", "auto_send": True, "target_label": "Requester", "status": "pending"}
        path = self.write_ready("TEST-EXECUTOR-NOTIFY", job)

        with patch("executor.worker.notify_autonomous_delivery") as notify:
            notify.return_value.attempted = True
            notify.return_value.ok = True
            notify.return_value.target = "1266873025"
            notify.return_value.error = None
            result = process_ready_job(path, queue_dir=self.queue, adapter=FakeExecutorAdapter(), dry_run=False)

        self.assertEqual(result, self.queue / "posted" / "TEST-EXECUTOR-NOTIFY.json")
        posted = self.read_state("posted", "TEST-EXECUTOR-NOTIFY")
        self.assertEqual(posted["operator_notification"]["kind"], "autonomous_delivery")
        self.assertTrue(posted["operator_notification"]["ok"])
        notify.assert_called_once()


    def test_successful_dm_image_sends_post_followup_when_adapter_supports_text(self) -> None:
        from executor.interface import ExecutorResult, ExternalActionType

        class FollowupAdapter(FakeExecutorAdapter):
            provider = "followup_fake"

            def __init__(self):
                super().__init__()
                self.text_sends = []

            def send_dm_text_to_thread(self, *, thread_label: str, message_text: str, dry_run: bool = True, verify_preview: str | None = None):
                self.text_sends.append((thread_label, message_text, dry_run, verify_preview))
                return ExecutorResult(True, ExternalActionType.SEND_DM_TEXT, self.provider, external_id=f"text:{thread_label}")

        job = self.ready_job("TEST-EXECUTOR-POST-FOLLOWUP")
        job["source_type"] = "instagram_dm_browser"
        job["source"] = {"browser_thread": {"label": "Requester"}}
        job["delivery"] = {"kind": "dm_image_reply", "auto_send": True, "target_label": "Requester", "status": "pending", "text_preview": "kırmızı ceketli kadın çiz"}
        job["payload"]["sanitized_brief"] = {"summary": "kırmızı ceketli kadın çiz"}
        path = self.write_ready("TEST-EXECUTOR-POST-FOLLOWUP", job)
        adapter = FollowupAdapter()

        with patch("executor.worker.notify_autonomous_delivery") as notify:
            notify.return_value.attempted = False
            notify.return_value.ok = False
            notify.return_value.target = None
            notify.return_value.error = "disabled"
            result = process_ready_job(path, queue_dir=self.queue, adapter=adapter, dry_run=False)

        self.assertEqual(result, self.queue / "posted" / "TEST-EXECUTOR-POST-FOLLOWUP.json")
        self.assertEqual(len(adapter.text_sends), 1)
        self.assertEqual(adapter.text_sends[0][0], "Requester")
        self.assertTrue(adapter.text_sends[0][1].strip())
        posted = self.read_state("posted", "TEST-EXECUTOR-POST-FOLLOWUP")
        self.assertTrue(posted["conversation"]["post_image_followup"]["ok"])

    def test_validate_ready_rejects_can_publish_false(self) -> None:
        job = self.ready_job("TEST-EXECUTOR-SAFETY")
        job["payload"]["safety"]["can_publish"] = False

        errors = validate_ready_for_external_action(job)

        self.assertIn("safety_can_publish_false", errors)



    def test_dm_image_requires_preview_to_match_generated_brief_summary(self) -> None:
        from executor.worker import validate_ready_for_external_action

        job = {
            "status": "ready",
            "source_type": "instagram_dm_browser",
            "intended_action": "production_candidate",
            "delivery": {
                "kind": "dm_image_reply",
                "target_label": "Aziz",
                "text_preview": "No, you are the operator",
            },
            "payload": {"safety": {"can_publish": True}, "sanitized_brief": {"summary": "Üzerinde gecelikle kapıyı açmış kadın çiz"}},
            "generation": {"assets": {"winner": __file__}},
            "text_content": {"caption": "caption"},
        }

        self.assertIn("dm_preview_summary_mismatch", validate_ready_for_external_action(job))

    def test_same_prompt_style_revision_allows_preview_to_differ_from_reused_summary(self) -> None:
        from executor.worker import validate_ready_for_external_action

        job = {
            "status": "ready",
            "source_type": "instagram_dm_browser",
            "intended_action": "production_candidate",
            "delivery": {
                "kind": "dm_image_reply",
                "target_label": "Terraria",
                "text_preview": "Aynı görseli farklı bir stil ile tekrar yapabilir misin?",
            },
            "revision": {
                "kind": "same_prompt_different_style",
                "requested_text": "Aynı görseli farklı bir stil ile tekrar yapabilir misin?",
                "source_job_id": "PREVIOUS",
            },
            "payload": {"safety": {"can_publish": True}, "sanitized_brief": {"summary": "Loş bir odada yatağa uzanmış karakter çiz"}},
            "generation": {"assets": {"winner": __file__}},
            "text_content": {"caption": "caption"},
        }

        self.assertNotIn("dm_preview_summary_mismatch", validate_ready_for_external_action(job))


    def test_prompt_parameter_revision_allows_preview_to_differ_from_underlying_summary(self) -> None:
        from executor.worker import validate_ready_for_external_action

        job = {
            "status": "ready",
            "source_type": "instagram_dm_browser",
            "intended_action": "production_candidate",
            "delivery": {
                "kind": "dm_image_reply",
                "target_label": "Terraria",
                "text_preview": "Göğüsleri çok daha büyük olacak şekilde yeniden oluşturabilir misin?",
            },
            "revision": {
                "kind": "prompt_parameter_revision",
                "requested_text": "Göğüsleri çok daha büyük olacak şekilde yeniden oluşturabilir misin?",
                "source_job_id": "PREVIOUS",
            },
            "payload": {"safety": {"can_publish": True}, "sanitized_brief": {"summary": "Loş bir odada yatağa uzanmış karakter çiz"}},
            "generation": {"assets": {"winner": __file__}},
            "text_content": {"caption": "caption"},
        }

        self.assertNotIn("dm_preview_summary_mismatch", validate_ready_for_external_action(job))

if __name__ == "__main__":
    unittest.main()

class ExecutorDMReplyWorkerTests(ExecutorWorkerTests):
    def dm_reply_job(self, job_id: str = "TEST-DM-REPLY-001", *, status: str = "ready") -> dict:
        return {
            "job_id": job_id,
            "status": status,
            "source_type": "instagram_dm_browser",
            "requester_id_hash": "requester",
            "content_level": "L0_SAFE",
            "intended_action": "dm_reply",
            "payload": {"safety": {"can_publish": True, "can_generate": True, "content_level": "L0_SAFE"}},
            "reply": {"reply_text": "Selam, hoş geldin.", "reply_type": "greeting_reply"},
            "source": {"browser_thread": {"label": "Operator"}},
            "delivery": {"kind": "dm_text_reply", "auto_send": True, "target_label": "Operator", "status": "pending"},
        }

    def test_dm_reply_ready_job_sends_text_action_without_asset_or_caption(self) -> None:
        path = self.write_ready("TEST-DM-REPLY-001", self.dm_reply_job())
        adapter = FakeExecutorAdapter()

        result = process_ready_job(path, queue_dir=self.queue, adapter=adapter, dry_run=True)

        self.assertEqual(result, self.queue / "posted" / "TEST-DM-REPLY-001.json")
        self.assertEqual(adapter.actions[0].action_type.value, "send_dm_text")
        self.assertEqual(adapter.actions[0].recipient_id, "Operator")
        self.assertEqual(adapter.actions[0].message_text, "Selam, hoş geldin.")
        posted = self.read_state("posted", "TEST-DM-REPLY-001")
        self.assertEqual(posted["delivery"]["status"], "sent")

    def test_dm_reply_missing_text_moves_to_needs_review(self) -> None:
        job = self.dm_reply_job("TEST-DM-REPLY-MISSING-TEXT")
        job["reply"]["reply_text"] = ""
        path = self.write_ready("TEST-DM-REPLY-MISSING-TEXT", job)

        process_ready_job(path, queue_dir=self.queue, adapter=FakeExecutorAdapter(), dry_run=True)

        moved = self.read_state("needs_review", "TEST-DM-REPLY-MISSING-TEXT")
        self.assertIn("missing_reply_text", moved["executor"]["validation_errors"])

    def test_prepare_pending_dm_reply_moves_to_ready(self) -> None:
        from executor.worker import prepare_pending_dm_reply_job

        job = self.dm_reply_job("TEST-DM-REPLY-PREPARE", status="pending")
        path = self.queue / "pending" / "TEST-DM-REPLY-PREPARE.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")

        result = prepare_pending_dm_reply_job(path, queue_dir=self.queue)

        self.assertEqual(result, self.queue / "ready" / "TEST-DM-REPLY-PREPARE.json")
        ready = self.read_state("ready", "TEST-DM-REPLY-PREPARE")
        self.assertEqual(ready["text_content"]["reply_text"], "Selam, hoş geldin.")

    def test_prepare_pending_dm_reply_can_use_executor_llm(self) -> None:
        from executor.worker import prepare_pending_dm_reply_job

        job = self.dm_reply_job("TEST-DM-REPLY-LLM", status="pending")
        job["reply"]["reply_text"] = "Selam, hoş geldin."
        path = self.queue / "pending" / "TEST-DM-REPLY-LLM.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")

        with patch("executor.worker.compose_executor_reply") as compose:
            compose.return_value = {"reply_text": "Selam, isteğini aldım.", "confidence": 0.9, "tone": "friendly"}
            result = prepare_pending_dm_reply_job(path, queue_dir=self.queue)

        self.assertEqual(result, self.queue / "ready" / "TEST-DM-REPLY-LLM.json")
        ready = self.read_state("ready", "TEST-DM-REPLY-LLM")
        self.assertEqual(ready["reply"]["reply_text"], "Selam, isteğini aldım.")
        self.assertEqual(ready["text_content"]["reply_text"], "Selam, isteğini aldım.")
        self.assertEqual(ready["executor_reply"]["llm"]["confidence"], 0.9)
