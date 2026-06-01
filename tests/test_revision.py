from __future__ import annotations

import unittest

from manager.revision import apply_prompt_revision, has_revision_cue, looks_prompt_revision_request


class PromptRevisionTests(unittest.TestCase):
    def test_breasts_bigger_steps_small_to_medium(self) -> None:
        rev = apply_prompt_revision("anime girl, small breasts, black hair", "Göğüsleri daha büyük olsun")

        self.assertIsNotNone(rev)
        assert rev is not None
        self.assertIn("medium breasts", rev.patched_positive_prompt)
        self.assertNotIn("small breasts", rev.patched_positive_prompt)

    def test_colloquial_breast_revision_is_recognized(self) -> None:
        self.assertTrue(looks_prompt_revision_request("Memeleri daha büyük olacak şekilde yeniden yapar mısın?"))
        rev = apply_prompt_revision("anime girl, medium breasts, black hair", "Memeleri daha büyük olacak şekilde yeniden yapar mısın?")
        self.assertIsNotNone(rev)
        assert rev is not None
        self.assertIn("breasts:medium breasts->large breasts", rev.applied_changes)

    def test_breasts_bigger_steps_big_to_huge(self) -> None:
        rev = apply_prompt_revision("anime girl, big breasts, black hair", "Göğüsleri daha büyük olsun")

        self.assertIsNotNone(rev)
        assert rev is not None
        self.assertIn("huge breasts", rev.patched_positive_prompt)
        self.assertNotIn("big breasts", rev.patched_positive_prompt)

    def test_hair_color_patch(self) -> None:
        rev = apply_prompt_revision("anime girl, black hair, blue skirt", "Saçı pembe olsun")

        self.assertIsNotNone(rev)
        assert rev is not None
        self.assertIn("pink hair", rev.patched_positive_prompt)
        self.assertNotIn("black hair", rev.patched_positive_prompt)

    def test_detects_short_revision_but_not_thanks(self) -> None:
        self.assertTrue(looks_prompt_revision_request("Göğüsleri daha büyük olsun"))
        self.assertTrue(looks_prompt_revision_request("Göğüsleri daha büyük olacak şekilde yeniden oluştur"))
        self.assertFalse(looks_prompt_revision_request("Teşekkür ederim çok güzel olmuş"))

    def test_long_new_visual_brief_with_colors_is_not_revision(self) -> None:
        text = (
            "Temiz beyaz bir arka plan önünde, omuzunun üzerinden geriye samimi ve hafif flustered "
            "bir gülümsemeyle bakan, kısa kahverengi saçlı ve kırmızı tokalı genç bir kadın. "
            "Üzerindeki profesyonel beyaz gömlek ve siyah kravat kombinasyonunu tamamlayan, "
            "vücuduna sımsıkı oturan daracık siyah mini etek; arka-çeyrek profilden duruşu sayesinde "
            "geniş kalçalarını ve pürüzsüz, dolgun uyluklarını cömertçe vurguluyor. Çizer misin?"
        )

        self.assertFalse(looks_prompt_revision_request(text))

    def test_short_color_command_is_revision(self) -> None:
        self.assertTrue(looks_prompt_revision_request("Saçı pembe olsun"))
        self.assertTrue(looks_prompt_revision_request("Saçı pembe olacak şekilde tekrar yap"))
        self.assertTrue(looks_prompt_revision_request("Eteği siyah yapıp yeniden oluştur"))

    def test_revision_cues_include_english_try_with_style(self) -> None:
        self.assertTrue(has_revision_cue("can you try with different style"))
        self.assertTrue(has_revision_cue("try it again with another style"))
        self.assertTrue(has_revision_cue("please regenerate with bigger breasts"))
        self.assertFalse(has_revision_cue("black mini skirt and brown hair on white background"))

    def test_body_shape_revision_terms_are_recognized(self) -> None:
        self.assertTrue(looks_prompt_revision_request("Make her more curvy"))
        rev = apply_prompt_revision("anime girl, slim waist, black hair", "Make her more curvy")

        self.assertIsNotNone(rev)
        assert rev is not None
        self.assertIn("curvy body", rev.patched_positive_prompt)

    def test_pose_revision_terms_are_recognized(self) -> None:
        self.assertTrue(looks_prompt_revision_request("Oturarak poz versin"))
        rev = apply_prompt_revision("anime girl, standing pose, black hair", "Oturarak poz versin")

        self.assertIsNotNone(rev)
        assert rev is not None
        self.assertIn("sitting pose", rev.patched_positive_prompt)
        self.assertNotIn("standing pose", rev.patched_positive_prompt)

    def test_camera_revision_terms_are_recognized(self) -> None:
        self.assertTrue(looks_prompt_revision_request("Make it low angle"))
        rev = apply_prompt_revision("anime girl, close-up portrait, black hair", "Make it low angle and full body")

        self.assertIsNotNone(rev)
        assert rev is not None
        self.assertIn("low angle", rev.patched_positive_prompt)
        self.assertIn("full body shot", rev.patched_positive_prompt)
        self.assertNotIn("close-up portrait", rev.patched_positive_prompt)

    def test_environment_revision_terms_are_recognized(self) -> None:
        self.assertTrue(looks_prompt_revision_request("Plajda olsun"))
        rev = apply_prompt_revision("anime girl, studio setting, black hair", "Plajda olsun")

        self.assertIsNotNone(rev)
        assert rev is not None
        self.assertIn("beach setting", rev.patched_positive_prompt)
        self.assertNotIn("studio setting", rev.patched_positive_prompt)

    def test_style_and_mood_revision_terms_are_recognized(self) -> None:
        self.assertTrue(looks_prompt_revision_request("Make it more cinematic"))
        rev = apply_prompt_revision("anime girl, soft lighting, black hair", "Make the lighting more cinematic")

        self.assertIsNotNone(rev)
        assert rev is not None
        self.assertIn("cinematic lighting", rev.patched_positive_prompt)
        self.assertNotIn("soft lighting", rev.patched_positive_prompt)


class RevisionRoutingRegressionTests(unittest.TestCase):
    def test_revision_text_can_request_different_style(self) -> None:
        from manager.dm_ingest_loop import _requests_different_style

        self.assertTrue(_requests_different_style("Göğüsleri büyüt, ayrıca farklı bir stil kullan"))
        self.assertTrue(_requests_different_style("Tekrar stil seçmek istiyorum"))
        self.assertTrue(_requests_different_style("Beli daha ince olacak şekilde yeniden yap. Stili tekrar seçmek istiyorum"))
        self.assertTrue(_requests_different_style("I want to pick another style"))
        self.assertTrue(_requests_different_style("I want to select the style again"))
        self.assertTrue(_requests_different_style("select a different style please"))
        self.assertTrue(_requests_different_style("restyle it"))
        self.assertTrue(_requests_different_style("reroll the style"))


if __name__ == "__main__":
    unittest.main()
