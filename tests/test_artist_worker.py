from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from artist.adapter import GenerationResult
from artist.worker import process_pending_job
from dispatcher.config import KernelConfig
from dispatcher.kernel import DispatcherKernel


def _fake_artist_prompt_architect(*, role, system_prompt, user_payload, default_model):
    raw = str((user_payload or {}).get("visual_request") or "")
    lower = raw.casefold()
    tags: list[str] = []
    if "vesper" in lower:
        tags.append("Vesper")
    if any(word in lower.split() for word in ["male", "man"]):
        tags.append("adult male character")
    else:
        tags.extend(["1girl", "adult woman", "female character", "tomboy woman" if "tomboy" in lower else "female body"])
    mapping = [
        ('red leather jacket', "red leather jacket"),
        ('white hair', "white hair"),
        ('short white', "short white hair"),
        ("tokyo", "Tokyo"),
        ('rain', "rainy"),
        ('night', "night"),
        ("large breast", "large breasts"),
        ("large-breasted", "large breasts"),
        ("large bust", "large breasts"),
        ("surprised", "surprised expression, wide eyes, raised eyebrows, slightly open mouth, not smiling"),
        ("open the door", "opening the door"),
        ("opening the door", "opening the door"),
        ('nightgown', "nightgown"),
        ("weary", "weary eyes, bored expression"),
        ("arms crossed", "arms crossed"),
        ("hoodie", "hoodie"),
        ("misty", "misty atmosphere"),
        ("moonlight", "moonlight"),
        ("low angle", "low angle shot"),
        ("genuine smile", "genuine smile"),
        ('hips', "wide hips"),
        ('wedding dress', "wedding dress"),
        ("red hair", "red hair"),
        ("red-haired", "red hair"),
        ('upper half horse', "upper body of a horse"),
        ('lower half human', "lower body of a human"),
    ]
    for needle, tag in mapping:
        if needle in lower and tag not in tags:
            tags.append(tag)
    return {"positive_prompt": ", ".join(tags), "confidence": 0.9}


class FakeArtistLLMMixin:
    def setUp(self) -> None:
        super().setUp()
        self._artist_llm_patcher = patch("artist.adapter.call_structured_llm", side_effect=_fake_artist_prompt_architect)
        self._artist_llm_patcher.start()
        self.addCleanup(self._artist_llm_patcher.stop)


class ArtistWorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.queue = self.base / "queue"
        self.config = KernelConfig(base_dir=self.base, queue_dir=self.queue, audit_dir=self.base / "logs" / "audit", runtime_dir=self.base / "logs" / "runtime")
        DispatcherKernel(self.config).ensure_dirs()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_pending(self, job: dict) -> Path:
        path = self.queue / "pending" / f"{job['job_id']}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def test_process_pending_production_candidate_to_generated(self) -> None:
        job = {
            "job_id": "TEST-ARTIST-WORKER-001",
            "status": "pending",
            "intended_action": "production_candidate",
            "requires_human_approval": False,
            "payload": {
                "sanitized_brief": {
                    "character": None,
                    "core_identity": None,
                    "dynamic_context": "rainy neon alley",
                }
            },
        }
        path = self.write_pending(job)

        def fake_generator(prompt: str) -> GenerationResult:
            self.assertIn("rainy neon alley", prompt)
            self.assertNotIn("teal hair", prompt)
            self.assertNotIn("red eyes", prompt)
            img = self.base / "queue" / "completed" / "fake.png"
            sidecar = self.base / "queue" / "completed" / "fake.json"
            img.parent.mkdir(parents=True, exist_ok=True)
            img.write_bytes(b"fake")
            sidecar.write_text("{}", encoding="utf-8")
            return GenerationResult(img, sidecar, "fake_checkpoint", 123, 64, 64)

        result_path = process_pending_job(path, queue_dir=self.queue, generator=fake_generator)
        self.assertIsNotNone(result_path)
        self.assertEqual(result_path.parent.name, "generated")
        data = json.loads(result_path.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "generated")
        self.assertEqual(data["generation"]["seed"], 123)
        self.assertTrue((self.base / "queue" / "completed" / "fake.png").exists())

    def test_required_approval_moves_to_needs_approval(self) -> None:
        job = {
            "job_id": "TEST-ARTIST-WORKER-APPROVAL-001",
            "status": "pending",
            "intended_action": "production_candidate",
            "requires_human_approval": True,
            "payload": {"sanitized_brief": {"summary": "rainy alley"}},
        }
        path = self.write_pending(job)
        result = process_pending_job(path, queue_dir=self.queue, generator=lambda prompt: (_ for _ in ()).throw(RuntimeError("should_not_generate")))
        self.assertIsNone(result)
        self.assertTrue((self.queue / "needs_approval" / "TEST-ARTIST-WORKER-APPROVAL-001.json").exists())

    def test_pending_style_selection_blocks_generation(self) -> None:
        job = {
            "job_id": "TEST-ARTIST-WORKER-STYLE-WAIT",
            "status": "pending",
            "intended_action": "production_candidate",
            "requires_human_approval": False,
            "payload": {"sanitized_brief": {"summary": "rainy alley"}},
            "style_selection": {"required": True, "status": "pending", "token": "token"},
        }
        path = self.write_pending(job)

        result = process_pending_job(path, queue_dir=self.queue, generator=lambda prompt: (_ for _ in ()).throw(RuntimeError("should_not_generate")))

        self.assertIsNone(result)
        self.assertTrue(path.exists())

    def test_selected_style_selection_passes_forced_lora_to_generator(self) -> None:
        job = {
            "job_id": "TEST-ARTIST-WORKER-STYLE-SELECTED",
            "status": "pending",
            "intended_action": "production_candidate",
            "requires_human_approval": False,
            "payload": {"sanitized_brief": {"summary": "rainy alley"}},
            "style_selection": {"required": True, "status": "selected", "selected_style_lora": "Anime_artistic_2"},
            "generation_options": {"force_style_lora_name": "Anime_artistic_2"},
        }
        path = self.write_pending(job)

        def fake_generator(prompt: str, **kwargs) -> GenerationResult:
            self.assertEqual(kwargs["force_style_lora_name"], "Anime_artistic_2")
            img = self.base / "queue" / "completed" / "fake-style.png"
            sidecar = self.base / "queue" / "completed" / "fake-style.json"
            img.parent.mkdir(parents=True, exist_ok=True)
            img.write_bytes(b"fake")
            sidecar.write_text("{}", encoding="utf-8")
            return GenerationResult(img, sidecar, "fake_checkpoint", 123, 64, 64)

        result_path = process_pending_job(path, queue_dir=self.queue, generator=fake_generator)

        self.assertIsNotNone(result_path)
        assert result_path is not None
        self.assertEqual(result_path.parent.name, "generated")

    def test_generation_failure_moves_to_retry_with_two_minute_delay(self) -> None:
        job = {
            "job_id": "TEST-ARTIST-WORKER-RETRY-001",
            "status": "pending",
            "intended_action": "production_candidate",
            "requires_human_approval": False,
            "payload": {"sanitized_brief": {"summary": "rainy alley"}},
        }
        path = self.write_pending(job)

        result = process_pending_job(path, queue_dir=self.queue, generator=lambda prompt: (_ for _ in ()).throw(TimeoutError("timed out")))

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.parent.name, "retry")
        moved = json.loads(result.read_text(encoding="utf-8"))
        self.assertEqual(moved["status"], "retry")
        self.assertEqual(moved["retry"]["attempts"], 1)
        self.assertEqual(moved["retry"]["max_attempts"], 3)
        self.assertEqual(moved["retry"]["delay_seconds"], 120)
        self.assertIn("next_retry_at", moved["retry"])
        self.assertEqual(moved["generation"]["error"], "timed out")

    def test_generation_after_three_retries_moves_to_needs_review_and_notifies(self) -> None:
        job = {
            "job_id": "TEST-ARTIST-WORKER-RETRY-EXHAUSTED",
            "status": "pending",
            "intended_action": "production_candidate",
            "requires_human_approval": False,
            "source_type": "instagram_dm_browser",
            "delivery": {"target_label": "Terraria", "language": "en"},
            "retry": {"attempts": 3, "max_attempts": 3, "delay_seconds": 120},
            "payload": {"sanitized_brief": {"summary": "rainy alley"}},
        }
        path = self.write_pending(job)

        with (
            patch("executor.browser_fallback.BrowserFallbackAdapter") as browser,
            patch("artist.worker.notify_generation_needs_review") as notify,
        ):
            browser.return_value.execute.return_value.ok = True
            browser.return_value.execute.return_value.provider = "browser_fallback"
            browser.return_value.execute.return_value.external_id = "browser-dm-text:Terraria"
            browser.return_value.execute.return_value.error = None
            notify.return_value.attempted = True
            notify.return_value.ok = True
            notify.return_value.target = "1266873025"
            notify.return_value.error = None
            result = process_pending_job(path, queue_dir=self.queue, generator=lambda prompt: (_ for _ in ()).throw(TimeoutError("timed out again")))

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.parent.name, "needs_review")
        moved = json.loads(result.read_text(encoding="utf-8"))
        self.assertEqual(moved["status"], "needs_review")
        self.assertEqual(moved["dispatcher"]["last_transition"]["reason"], "artist_generation_retries_exhausted")
        self.assertTrue(moved["recovery"]["user_apology"]["ok"])
        self.assertTrue(moved["operator_notification"]["generation_needs_review"]["ok"])

    def test_brief_to_prompt_deduplicates_summary_and_dynamic_context(self) -> None:
        from artist.worker import _brief_to_prompt

        job = {
            "payload": {
                "sanitized_brief": {
                    "summary": "luxury car character",
                    "dynamic_context": "luxury car character",
                }
            }
        }

        self.assertEqual(_brief_to_prompt(job), "luxury car character")




    def test_build_prompt_can_reuse_exact_positive_prompt_with_new_lora(self) -> None:
        from artist.adapter import StyleLora, build_prompt

        prompt = build_prompt(
            'source text',
            style_lora=StyleLora(name="NewStyle", path=Path("/tmp/NewStyle.safetensors"), activation_text="newstyletrigger"),
            reuse_positive_prompt="<lora:OldStyle:1>, anime girl, short black hair, yellow sweater, detailed anime illustration",
        )

        self.assertEqual(prompt, "<lora:NewStyle:1>, newstyletrigger, girl, short black hair, yellow sweater, detailed")
        self.assertNotIn("OldStyle", prompt)

    def test_select_style_lora_avoids_named_previous_lora_when_possible(self) -> None:
        from artist.adapter import select_style_lora

        class FirstChoice:
            def choice(self, items):
                return items[0]

        with tempfile.TemporaryDirectory() as tmp:
            style_dir = Path(tmp)
            (style_dir / "A.safetensors").write_bytes(b"a")
            (style_dir / "B.safetensors").write_bytes(b"b")

            selected = select_style_lora(style_dir=style_dir, rng=FirstChoice(), avoid_names=["A"])

        self.assertIsNotNone(selected)
        assert selected is not None
        self.assertEqual(selected.name, "B")

if __name__ == "__main__":
    unittest.main()

class ArtistPromptBuildRegressionTests(FakeArtistLLMMixin, unittest.TestCase):

    def test_ensure_auto1111_api_starts_backend_when_unavailable(self) -> None:
        from artist.adapter import ensure_auto1111_api

        class FakeProcess:
            def poll(self):
                return None

        with (
            patch("artist.adapter.api_available", side_effect=[False, False, True]) as available,
            patch("artist.adapter.start_auto1111_api", return_value=FakeProcess()) as start,
            patch("artist.adapter.time.sleep") as sleep,
        ):
            ensure_auto1111_api(timeout_seconds=10)

        start.assert_called_once()
        self.assertEqual(available.call_count, 3)
        self.assertEqual(sleep.call_args_list[0].args, (2,))
        self.assertEqual(sleep.call_args_list[1].args, (120,))

    def test_ensure_auto1111_api_does_not_start_when_already_available(self) -> None:
        from artist.adapter import ensure_auto1111_api

        with patch("artist.adapter.api_available", return_value=True), patch("artist.adapter.start_auto1111_api") as start:
            ensure_auto1111_api(timeout_seconds=10)

        start.assert_not_called()

    def test_artist_prompt_adds_quality_suffix_without_style_descriptors(self) -> None:
        from artist.adapter import build_prompt

        prompt = build_prompt('white-haired woman')

        self.assertIn("masterpiece", prompt)
        self.assertIn("best quality", prompt)
        self.assertIn("high detail", prompt)
        self.assertNotIn("anime", prompt.casefold())
        self.assertNotIn("illustration", prompt.casefold())
        self.assertNotIn("cinematic", prompt.casefold())

    def test_non_vesper_request_does_not_inject_vesper_traits(self) -> None:
        from artist.adapter import build_prompt

        prompt = build_prompt('Draw a short white-haired character in a red leather jacket on a rainy Tokyo street at night?')

        self.assertIn("red leather jacket", prompt)
        self.assertIn("short white hair", prompt)
        self.assertIn("Tokyo", prompt)
        self.assertIn("rainy", prompt)
        self.assertNotIn("Vesper", prompt)
        self.assertNotIn("teal hair", prompt)
        self.assertNotIn("red eyes", prompt)

    def test_named_character_request_does_not_inject_identity_traits(self) -> None:
        from artist.adapter import build_prompt

        prompt = build_prompt('Vesper on a rainy Tokyo street at night')

        self.assertIn("Vesper", prompt)  # preserved only because user wrote it
        self.assertIn("Tokyo", prompt)
        self.assertIn("rainy", prompt)
        self.assertNotIn("teal hair", prompt)
        self.assertNotIn("red eyes", prompt)

class ArtistPromptGenderRegressionTests(FakeArtistLLMMixin, unittest.TestCase):
    def test_English_woman_tomboy_request_locks_female_subject(self) -> None:
        from artist.adapter import build_negative_prompt, build_prompt

        raw = 'Red leather jacket, large-breasted tomboy woman with white hair on a rainy Tokyo street at night'
        prompt = build_prompt(raw)
        negative = build_negative_prompt(raw)

        self.assertIn("1girl", prompt)
        self.assertIn("adult woman", prompt)
        self.assertIn("female character", prompt)
        self.assertIn("tomboy woman", prompt)
        self.assertIn("large breasts", prompt)
        self.assertIn("red leather jacket", prompt)
        self.assertIn("white hair", prompt)
        self.assertIn("male", negative)
        self.assertIn("masculine face", negative)

class ArtistPromptDefaultFemaleTests(FakeArtistLLMMixin, unittest.TestCase):
    def test_unspecified_subject_defaults_to_female(self) -> None:
        from artist.adapter import build_negative_prompt, build_prompt

        prompt = build_prompt('on a rainy Tokyo street at night character in a red leather jacket')
        negative = build_negative_prompt('on a rainy Tokyo street at night character in a red leather jacket')

        self.assertIn("1girl", prompt)
        self.assertIn("adult woman", prompt)
        self.assertIn("female character", prompt)
        self.assertIn("female body", prompt)
        self.assertNotIn("masculine face", negative)

    def test_explicit_male_request_overrides_default_female(self) -> None:
        from artist.adapter import build_negative_prompt, build_prompt

        prompt = build_prompt('white-haired male character on a rainy Tokyo street at night')
        negative = build_negative_prompt('white-haired male character on a rainy Tokyo street at night')

        self.assertIn("adult male character", prompt)
        self.assertNotIn("1girl", prompt)
        self.assertNotIn("adult woman", prompt)
        self.assertNotIn("masculine face", negative)


class ArtistPromptExpressionRegressionTests(FakeArtistLLMMixin, unittest.TestCase):
    def test_English_surprised_request_preserves_non_smiling_expression(self) -> None:
        from artist.adapter import build_negative_prompt, build_prompt

        raw = 'woman character in a nightgown opening the door, surprised expression, long black hair, draw this'
        prompt = build_prompt(raw)
        negative = build_negative_prompt(raw)

        self.assertIn("surprised expression", prompt)
        self.assertIn("wide eyes", prompt)
        self.assertIn("raised eyebrows", prompt)
        self.assertIn("slightly open mouth", prompt)
        self.assertIn("not smiling", prompt)
        self.assertIn("opening the door", prompt)
        self.assertIn("nightgown", prompt)
        self.assertIn("smile", negative)
        self.assertIn("grin", negative)
        self.assertIn("cheerful expression", negative)


    def test_English_tag_lexicon_maps_richer_visual_language(self) -> None:
        from artist.adapter import build_prompt

        raw = 'weary character, arms crossed, hoodie, misty moonlight, low angle'
        prompt = build_prompt(raw)

        self.assertIn("weary eyes", prompt)
        self.assertIn("bored expression", prompt)
        self.assertIn("arms crossed", prompt)
        self.assertIn("hoodie", prompt)
        self.assertIn("misty atmosphere", prompt)
        self.assertIn("moonlight", prompt)
        self.assertIn("low angle shot", prompt)

    def test_smile_intent_prevents_surprise_from_negative_smile_block(self) -> None:
        from artist.adapter import build_negative_prompt, build_prompt

        raw = 'surprised woman with a genuine smile'
        prompt = build_prompt(raw)
        negative = build_negative_prompt(raw)

        self.assertIn("surprised expression", prompt)
        self.assertIn("genuine smile", prompt)
        self.assertNotIn("cheerful expression", negative)
        self.assertNotIn("grinning", negative)


    def test_English_body_and_wedding_dress_terms_map_to_tags(self) -> None:
        from artist.adapter import build_prompt

        raw = 'wide hips, red hair, white wedding dress character'
        prompt = build_prompt(raw)

        self.assertIn("wide hips", prompt)
        self.assertIn("wedding dress", prompt)
        self.assertIn("red hair", prompt)


    def test_English_visual_request_does_not_append_raw_dm_text(self) -> None:
        from artist.adapter import build_prompt

        raw = 'very wide hips, tan skin, red hair, white wedding dress, androgynous character with extremely wide hips'
        prompt = build_prompt(raw)

        self.assertIn("wide hips", prompt)
        self.assertIn("wedding dress", prompt)
        self.assertIn("red hair", prompt)
        self.assertNotIn(raw, prompt)
        self.assertNotIn('her hips are extremely', prompt)

    def test_wet_English_word_sirilchiclam_is_not_false_positive_unsafe(self) -> None:
        from artist.adapter import _contains_unsafe_prompt_text

        self.assertFalse(_contains_unsafe_prompt_text('a soaked character'))
        self.assertFalse(_contains_unsafe_prompt_text('get fucked'))
        self.assertTrue(_contains_unsafe_prompt_text('let it be a penis'))
        self.assertTrue(_contains_unsafe_prompt_text("visible vagina"))

    def test_artist_rejects_unsafe_raw_prompt_before_auto1111(self) -> None:
        from artist.adapter import build_prompt

        with self.assertRaises(ValueError):
            build_prompt('Two dinosaurs get penises on the moon')


class ArtistPromptArchitectLLMTests(unittest.TestCase):
    def test_artist_prompt_requires_llm_even_when_flag_is_not_set(self) -> None:
        from artist.adapter import build_prompt

        with patch.dict(os.environ, {}, clear=False), patch("artist.adapter.call_structured_llm") as call_llm:
            call_llm.return_value = None
            with self.assertRaisesRegex(ValueError, "artist_llm_unavailable"):
                build_prompt('create an image with horse upper half and human lower half')
        call_llm.assert_called_once()

    def test_artist_llm_preserves_hybrid_anatomy_request(self) -> None:
        from artist.adapter import build_prompt

        with patch("artist.adapter.call_structured_llm") as call_llm:
            call_llm.return_value = {
                "positive_prompt": "mythological hybrid creature, upper body of a horse, lower body of a human, surreal fantasy anatomy, full body concept art",
                "confidence": 0.9,
            }
            prompt = build_prompt('create an image with horse upper half and human lower half')

        self.assertIn("upper body of a horse", prompt)
        self.assertIn("lower body of a human", prompt)
        self.assertNotIn("1girl", prompt)
        self.assertNotIn("adult woman", prompt)

    def test_artist_llm_prompt_architect_can_override_heuristic_prompt(self) -> None:
        from artist.adapter import build_prompt

        env = {"VESPER_ARTIST_LLM_ENABLED": "1", "VESPER_LLM_PROVIDER": "gemini", "VESPER_LLM_API_KEY": "fake"}
        with patch.dict(os.environ, env, clear=False), patch("artist.adapter.call_structured_llm") as call_llm:
            call_llm.return_value = {
                "positive_prompt": "1girl, adult woman, short white hair, red leather jacket, rainy Tokyo street, cinematic neon lighting",
                "negative_prompt_additions": "smile",
                "confidence": 0.92,
            }
            prompt = build_prompt("short white hair red leather jacket woman Tokyo'da rainda")

        self.assertIn("short white hair", prompt)
        self.assertIn("red leather jacket", prompt)
        self.assertIn("rainy Tokyo street", prompt)
        self.assertIn("neon lighting", prompt)
        self.assertNotIn("cinematic", prompt.casefold())
        call_llm.assert_called_once()

    def test_artist_llm_style_words_are_stripped_from_positive_prompt(self) -> None:
        from artist.adapter import StyleLora, build_prompt

        with patch("artist.adapter.call_structured_llm") as call_llm:
            call_llm.return_value = {
                "positive_prompt": "anime illustration, 1girl, cinematic neon lighting, realistic skin texture, low angle, watercolor style",
                "confidence": 0.9,
            }
            prompt = build_prompt(
                'low pain woman with neon light',
                style_lora=StyleLora("ChosenStyle", Path("/tmp/ChosenStyle.safetensors"), 0.8),
            )

        self.assertTrue(prompt.startswith("<lora:ChosenStyle:0.8>,"))
        self.assertIn("1girl", prompt)
        self.assertIn("neon lighting", prompt)
        self.assertIn("skin texture", prompt)
        self.assertIn("low angle", prompt)
        prompt_without_lora = prompt.split(">,", 1)[1].casefold()
        for forbidden in ["anime", "illustration", "cinematic", "realistic", "watercolor", "style"]:
            self.assertNotIn(forbidden, prompt_without_lora)

    def test_artist_llm_result_fails_when_unsafe_or_empty(self) -> None:
        from artist.adapter import build_prompt

        env = {"VESPER_ARTIST_LLM_ENABLED": "1", "VESPER_LLM_API_KEY": "fake"}
        with patch.dict(os.environ, env, clear=False), patch("artist.adapter.call_structured_llm") as call_llm:
            call_llm.return_value = {"positive_prompt": "nude woman"}
            with self.assertRaisesRegex(ValueError, "artist_llm_unavailable"):
                build_prompt('short white-haired woman')

class ArtistStyleLoraSelectionTests(FakeArtistLLMMixin, unittest.TestCase):
    def test_list_style_loras_reads_style_folder(self) -> None:
        from artist.adapter import list_style_loras

        with tempfile.TemporaryDirectory() as tmp:
            style_dir = Path(tmp)
            (style_dir / "Style A.safetensors").write_bytes(b"a")
            (style_dir / "Style B.pt").write_bytes(b"b")
            (style_dir / "notes.txt").write_text("skip", encoding="utf-8")

            loras = list_style_loras(style_dir)

        self.assertEqual([l.name for l in loras], ["Style A", "Style B"])

    def test_build_prompt_includes_selected_style_lora_token(self) -> None:
        from artist.adapter import StyleLora, build_prompt

        lora = StyleLora("Anime_artistic_2", Path("/tmp/Anime_artistic_2.safetensors"), 0.7, "Art8st, Anime2rt")
        prompt = build_prompt('on a rainy Tokyo street at night character', style_lora=lora)

        self.assertTrue(prompt.startswith("<lora:Anime_artistic_2:0.7>, Art8st, Anime2rt,"))
        self.assertIn("1girl", prompt)

    def test_list_style_loras_reads_activation_text_from_sidecar_json(self) -> None:
        from artist.adapter import list_style_loras

        with tempfile.TemporaryDirectory() as tmp:
            style_dir = Path(tmp)
            lora_path = style_dir / "Sketch Illustration Style [LoRA] - Pony V6 XL.safetensors"
            lora_path.write_bytes(b"lora")
            lora_path.with_suffix(".json").write_text(
                json.dumps({"activation text": "sketch,, monochrome, greyscale,, "}),
                encoding="utf-8",
            )

            loras = list_style_loras(style_dir)

        self.assertEqual(len(loras), 1)
        self.assertEqual(loras[0].activation_text, "sketch, monochrome, greyscale")
        self.assertEqual(loras[0].prompt_prefix, "<lora:Sketch Illustration Style [LoRA] - Pony V6 XL:1>, sketch, monochrome, greyscale")

    def test_list_style_loras_falls_back_to_civitai_trained_words(self) -> None:
        from artist.adapter import list_style_loras

        with tempfile.TemporaryDirectory() as tmp:
            style_dir = Path(tmp)
            lora_path = style_dir / "Pixel.safetensors"
            lora_path.write_bytes(b"lora")
            lora_path.with_suffix(".civitai.info").write_text(
                json.dumps({"trainedWords": ["pixpix, 8-bit, pixel_art"]}),
                encoding="utf-8",
            )

            loras = list_style_loras(style_dir)

        self.assertEqual(loras[0].activation_text, "pixpix, 8-bit, pixel_art")

    def test_select_style_lora_uses_rng_choice(self) -> None:
        from artist.adapter import select_style_lora

        class LastChoice:
            def choice(self, items):
                return items[-1]

        with tempfile.TemporaryDirectory() as tmp:
            style_dir = Path(tmp)
            (style_dir / "A.safetensors").write_bytes(b"a")
            (style_dir / "B.safetensors").write_bytes(b"b")

            selected = select_style_lora(style_dir=style_dir, rng=LastChoice())

        self.assertIsNotNone(selected)
        assert selected is not None
        self.assertEqual(selected.name, "B")
