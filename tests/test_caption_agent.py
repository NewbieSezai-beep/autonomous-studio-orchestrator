from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from caption.agent import process_generated_job
from dispatcher.config import KernelConfig
from dispatcher.kernel import DispatcherKernel


class CaptionAgentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.queue = self.base / "queue"
        cfg = KernelConfig(base_dir=self.base, queue_dir=self.queue, audit_dir=self.base / "logs" / "audit", runtime_dir=self.base / "logs" / "runtime")
        DispatcherKernel(cfg).ensure_dirs()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_generated_job_moves_to_ready_with_caption(self) -> None:
        job = {
            "job_id": "TEST-CAPTION-001",
            "status": "generated",
            "payload": {"sanitized_brief": {"summary": "Vesper in a rainy neon alley"}},
            "generation": {"assets": {"winner": "fake.png"}},
        }
        path = self.queue / "generated" / "TEST-CAPTION-001.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(job), encoding="utf-8")
        out = process_generated_job(path, queue_dir=self.queue)
        self.assertIsNotNone(out)
        self.assertEqual(out.parent.name, "ready")
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "ready")
        self.assertIn("caption", data["text_content"])
        self.assertIn("#aiart", data["text_content"]["hashtags"])
        self.assertIn("caption_hash", data["text_content"])

    def test_English_luxury_car_brief_gets_specific_caption(self) -> None:
        job = {
            "job_id": "TEST-CAPTION-TR-LUXURY-001",
            "status": "generated",
            "payload": {"sanitized_brief": {"summary": 'Can you draw a long black-haired character in a short dress sitting in a luxury car?'}},
            "generation": {"assets": {"winner": "fake.png"}},
        }
        path = self.queue / "generated" / "TEST-CAPTION-TR-LUXURY-001.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(job), encoding="utf-8")

        out = process_generated_job(path, queue_dir=self.queue)

        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["text_content"]["caption"], "Luxury ride, sharp attitude.")
        self.assertIn("#luxurycar", data["text_content"]["hashtags"])


if __name__ == "__main__":
    unittest.main()
