from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from artist.adapter import StyleLora
from dispatcher.config import KernelConfig
from dispatcher.kernel import DispatcherKernel
from style_selection.selection import apply_style_selection
from style_selection.app import _selector_page
from style_selection.bridge import complete_selection, create_bridge_request, get_request, styles_for_request, verify_request
from style_selection.previews import completed_preview_path, lora_preview_path, mime_type, preview_for_style, style_slug


class StyleSelectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.queue = self.base / "queue"
        self.config = KernelConfig(base_dir=self.base, queue_dir=self.queue, audit_dir=self.base / "logs" / "audit", runtime_dir=self.base / "logs" / "runtime")
        DispatcherKernel(self.config).ensure_dirs()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_apply_style_selection_writes_force_lora_to_pending_job(self) -> None:
        job = {
            "job_id": "TEST-STYLE-SELECTION",
            "status": "pending",
            "intended_action": "production_candidate",
            "payload": {"sanitized_brief": {"summary": "rainy alley"}},
            "style_selection": {"required": True, "status": "pending", "token": "abc"},
        }
        path = self.queue / "pending" / "TEST-STYLE-SELECTION.json"
        path.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")

        with patch(
            "style_selection.selection.list_style_loras",
            return_value=[StyleLora("Style A", Path("/tmp/Style A.safetensors"))],
        ):
            updated = apply_style_selection("abc", "Style A", queue_dir=self.queue)

        self.assertEqual(updated["style_selection"]["status"], "selected")
        self.assertEqual(updated["style_selection"]["selected_style_lora"], "Style A")
        self.assertEqual(updated["generation_options"]["force_style_lora_name"], "Style A")
        persisted = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(persisted["generation_options"]["force_style_lora_name"], "Style A")

    def test_apply_style_selection_rejects_avoided_style(self) -> None:
        job = {
            "job_id": "TEST-STYLE-SELECTION-AVOID",
            "status": "pending",
            "intended_action": "production_candidate",
            "payload": {"sanitized_brief": {"summary": "rainy alley"}},
            "generation_options": {"avoid_style_lora_names": ["Style A"]},
            "style_selection": {"required": True, "status": "pending", "token": "abc"},
        }
        path = self.queue / "pending" / "TEST-STYLE-SELECTION-AVOID.json"
        path.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")

        with patch(
            "style_selection.selection.list_style_loras",
            return_value=[StyleLora("Style A", Path("/tmp/Style A.safetensors"))],
        ):
            with self.assertRaises(ValueError):
                apply_style_selection("abc", "Style A", queue_dir=self.queue)

    def test_preview_for_style_uses_approved_preview_directory(self) -> None:
        preview_dir = self.base / "previews"
        preview_dir.mkdir()
        (preview_dir / f"{style_slug('Style A')}.png").write_bytes(b"png")

        with patch.dict("os.environ", {"VESPER_STYLE_SELECTION_PREVIEW_DIR": str(preview_dir)}, clear=False):
            preview = preview_for_style("Style A", queue_dir=self.queue)

        self.assertEqual(preview.url, "/preview/style-a")
        self.assertEqual(preview.source, "approved")

    def test_lora_preview_path_matches_safetensors_stem_preview_image(self) -> None:
        style_dir = self.base / "loras"
        style_dir.mkdir()
        (style_dir / "Style A.safetensors").write_bytes(b"lora")
        preview_path = style_dir / "Style A.preview.png"
        preview_path.write_bytes(b"\x89PNG\r\n\x1a\n")

        self.assertEqual(lora_preview_path("Style A", style_dir=style_dir), preview_path)
        self.assertEqual(mime_type(preview_path), "image/png")

    def test_bridge_request_uses_hashed_secret_and_completes_job_once(self) -> None:
        job = {
            "job_id": "TEST-BRIDGE-STYLE",
            "status": "pending",
            "intended_action": "production_candidate",
            "payload": {"sanitized_brief": {"summary": "rainy alley"}},
            "source": {"browser_thread": {"label": "Requester"}},
        }
        path = self.queue / "pending" / "TEST-BRIDGE-STYLE.json"
        path.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        db_path = self.base / "vesper_bridge.db"

        with (
            patch.dict("os.environ", {"VESPER_STYLE_SELECTION_DB_PATH": str(db_path), "VESPER_STYLE_SELECTION_SECRET_KEY": "test-secret"}, clear=False),
            patch("style_selection.bridge.list_style_loras", return_value=[StyleLora("Style A", Path("/tmp/Style A.safetensors"))]),
        ):
            bridge = create_bridge_request(job, base_url="https://vesper.studio", db_path=db_path)
            record = get_request(bridge.request_id, db_path=db_path)
            self.assertIsNotNone(record)
            assert record is not None
            self.assertNotIn(bridge.secret, json.dumps(record, ensure_ascii=False))
            self.assertTrue(bridge.url.startswith(f"https://vesper.studio/style/{bridge.request_id}?secret="))

            styles, _record, error = styles_for_request(bridge.request_id, bridge.secret, db_path=db_path, queue_dir=self.queue)
            self.assertIsNone(error)
            self.assertEqual([item["name"] for item in styles], ["Style A"])

            completed, error = complete_selection(bridge.request_id, bridge.secret, "Style A", db_path=db_path, queue_dir=self.queue)
            self.assertIsNone(error)
            assert completed is not None
            self.assertEqual(completed["status"], "completed")
            self.assertEqual(completed["selected_style"], "Style A")
            persisted = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(persisted["generation_options"]["force_style_lora_name"], "Style A")
            self.assertEqual(persisted["style_selection"]["status"], "selected")

            second, error = complete_selection(bridge.request_id, bridge.secret, "Style A", db_path=db_path, queue_dir=self.queue)
            self.assertEqual(error, "completed")
            self.assertEqual(second["selected_style"], "Style A")

    def test_bridge_request_expires_after_ttl(self) -> None:
        job = {"job_id": "TEST-BRIDGE-EXPIRE", "payload": {"sanitized_brief": {"summary": "rainy alley"}}}
        db_path = self.base / "vesper_bridge.db"

        with patch.dict("os.environ", {"VESPER_STYLE_SELECTION_DB_PATH": str(db_path), "VESPER_STYLE_SELECTION_TTL_SECONDS": "60"}, clear=False):
            bridge = create_bridge_request(job, base_url="https://vesper.studio", db_path=db_path)
            with patch("style_selection.bridge._is_expired", return_value=True):
                record, error = verify_request(bridge.request_id, bridge.secret, db_path=db_path)

        self.assertEqual(error, "expired")
        assert record is not None
        self.assertEqual(record["status"], "expired")

    def test_completed_preview_fallback_reads_sidecar_when_enabled_by_caller(self) -> None:
        (self.queue / "completed").mkdir(parents=True, exist_ok=True)
        image = self.queue / "completed" / "sample.png"
        sidecar = self.queue / "completed" / "sample.json"
        image.write_bytes(b"png")
        sidecar.write_text(json.dumps({"style_lora": {"name": "Style A"}}, ensure_ascii=False), encoding="utf-8")

        self.assertEqual(completed_preview_path("Style A", queue_dir=self.queue), image)

    def test_selector_page_defers_preview_images_after_initial_batch(self) -> None:
        styles = [
            {"name": "Style A", "preview_url": "/preview/style-a", "preview_source": "approved"},
            {"name": "Style B", "preview_url": "/preview/style-b", "preview_source": "approved"},
        ]

        with patch.dict("os.environ", {"VESPER_STYLE_SELECTION_INITIAL_PREVIEW_COUNT": "1"}, clear=False):
            html = _selector_page("REQ", "secret", styles).body.decode("utf-8")

        self.assertIn('src="/preview/style-a"', html)
        self.assertIn('data-src="/preview/style-b"', html)
        self.assertIn("IntersectionObserver", html)


if __name__ == "__main__":
    unittest.main()
