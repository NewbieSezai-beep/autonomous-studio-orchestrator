from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from artist.adapter import GenerationResult
from automation.pipeline import run_pipeline_once
from dispatcher.config import KernelConfig
from dispatcher.kernel import DispatcherKernel
from manager.adapter import build_job_from_message, write_incoming_job


class PipelineRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.queue = self.base / "queue"
        DispatcherKernel(KernelConfig(base_dir=self.base, queue_dir=self.queue, audit_dir=self.base / "logs" / "audit", runtime_dir=self.base / "logs" / "runtime")).ensure_dirs()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def fake_generator(self, prompt: str) -> GenerationResult:
        image = self.base / "queue" / "completed" / "fake.png"
        sidecar = self.base / "queue" / "completed" / "fake.json"
        image.parent.mkdir(parents=True, exist_ok=True)
        image.write_bytes(b"fake-image")
        sidecar.write_text(json.dumps({"prompt": prompt}), encoding="utf-8")
        return GenerationResult(image, sidecar, "fake_checkpoint", 123, 64, 64)

    def test_pipeline_runs_incoming_to_posted_with_fake_executor(self) -> None:
        job = build_job_from_message(
            'Draw the character with short white hair in a red leather jacket on a rainy Tokyo street at night',
            source_type="instagram_dm_browser",
            requester_id="Operator",
            message_id="buffer:m1",
        )
        job["source"] = {"browser_thread": {"label": "Operator", "thread_id": "browser-thread-2"}}
        write_incoming_job(job, self.queue)

        result = run_pipeline_once(queue_dir=self.queue, limit=3, generator=self.fake_generator, dry_run=True)

        self.assertGreaterEqual(result.kernel_handled, 1)
        self.assertEqual(result.artist_handled, 1)
        self.assertEqual(result.caption_handled, 1)
        self.assertEqual(result.executor_handled, 1)
        posted = list((self.queue / "posted").glob("*.json"))
        self.assertEqual(len(posted), 1)
        data = json.loads(posted[0].read_text(encoding="utf-8"))
        self.assertEqual(data["executor"]["action_type"], "send_dm_image")
        self.assertTrue(data["executor"]["dry_run"])


if __name__ == "__main__":
    unittest.main()

class PipelineDMReplyRunnerTests(PipelineRunnerTests):
    def test_pipeline_runs_safe_dm_reply_to_posted_text_dry_run(self) -> None:
        job = build_job_from_message(
            'Hello',
            source_type="instagram_dm_browser",
            requester_id="Operator",
            message_id="buffer:m1",
        )
        job.update({
            "intended_action": "dm_reply",
            "reply": {"reply_text": 'Hello, welcome.', "reply_type": "greeting_reply"},
            "source": {"browser_thread": {"label": "Operator", "thread_id": "browser-thread-2"}},
            "delivery": {"kind": "dm_text_reply", "auto_send": True, "target_label": "Operator", "status": "pending"},
        })
        write_incoming_job(job, self.queue)

        result = run_pipeline_once(queue_dir=self.queue, limit=3, generator=self.fake_generator, dry_run=True)

        self.assertGreaterEqual(result.kernel_handled, 1)
        self.assertEqual(result.artist_handled, 0)
        self.assertEqual(result.caption_handled, 0)
        self.assertEqual(result.executor_handled, 2)
        posted = list((self.queue / "posted").glob("*.json"))
        self.assertEqual(len(posted), 1)
        data = json.loads(posted[0].read_text(encoding="utf-8"))
        self.assertEqual(data["executor"]["action_type"], "send_dm_text")
        self.assertEqual(data["delivery"]["status"], "sent")
