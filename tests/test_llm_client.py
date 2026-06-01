from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

from llm_client import call_structured_llm


class FakeResponse:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


class LLMClientTests(unittest.TestCase):
    def test_gemini_provider_uses_shared_key_and_returns_json(self) -> None:
        payload = {
            "candidates": [
                {"content": {"parts": [{"text": json.dumps({"reply_text": "Selam", "confidence": 0.8})}]}}
            ]
        }
        env = {
            "VESPER_LLM_PROVIDER": "gemini",
            "VESPER_LLM_API_KEY": "test-key",
            "VESPER_MANAGER_LLM_MODEL": "gemini-test-model",
        }
        with patch.dict(os.environ, env, clear=False), patch("urllib.request.urlopen") as urlopen:
            urlopen.return_value = FakeResponse(payload)
            result = call_structured_llm(role="manager", system_prompt="Return JSON", user_payload={"dm_text": "selam"}, default_model="fallback")

        self.assertIsNotNone(result)
        self.assertEqual(result["reply_text"], "Selam")
        self.assertEqual(result["provider"], "gemini")
        self.assertEqual(result["model"], "gemini-test-model")
        request = urlopen.call_args.args[0]
        self.assertIn("gemini-test-model:generateContent", request.full_url)
        self.assertNotIn("test-key", request.data.decode("utf-8"))

    def test_missing_key_returns_none(self) -> None:
        with patch.dict(os.environ, {"VESPER_LLM_PROVIDER": "gemini"}, clear=True):
            result = call_structured_llm(role="manager", system_prompt="Return JSON", user_payload={}, default_model="fallback")
        self.assertIsNone(result)

    def test_vertex_provider_uses_project_and_bearer_token(self) -> None:
        payload = {
            "candidates": [
                {"content": {"parts": [{"text": json.dumps({"ok": True, "confidence": 0.7})}]}}
            ]
        }
        env = {
            "VESPER_LLM_PROVIDER": "vertex",
            "VESPER_VERTEX_PROJECT": "test-project",
            "VESPER_VERTEX_LOCATION": "us-central1",
            "VESPER_ARTIST_LLM_MODEL": "gemini-2.5-flash",
            "VESPER_VERTEX_ACCESS_TOKEN": "test-token",
        }
        with patch.dict(os.environ, env, clear=True), patch("urllib.request.urlopen") as urlopen:
            urlopen.return_value = FakeResponse(payload)
            result = call_structured_llm(role="artist", system_prompt="Return JSON", user_payload={"visual_request": "x"}, default_model="fallback")

        self.assertIsNotNone(result)
        self.assertTrue(result["ok"])
        self.assertEqual(result["provider"], "vertex")
        self.assertEqual(result["model"], "gemini-2.5-flash")
        self.assertEqual(result["vertex_project"], "test-project")
        request = urlopen.call_args.args[0]
        self.assertIn("us-central1-aiplatform.googleapis.com", request.full_url)
        self.assertIn("projects/test-project/locations/us-central1/publishers/google/models/gemini-2.5-flash:generateContent", request.full_url)
        self.assertEqual(request.headers["Authorization"], "Bearer test-token")
        self.assertNotIn("test-token", request.data.decode("utf-8"))

    def test_retries_until_structured_json_result(self) -> None:
        bad_payload = {"candidates": [{"content": {"parts": [{"text": "not json"}]}}]}
        good_payload = {
            "candidates": [
                {"content": {"parts": [{"text": json.dumps({"reply_text": "Oldu", "confidence": 0.9})}]}}
            ]
        }
        env = {
            "VESPER_LLM_PROVIDER": "gemini",
            "VESPER_LLM_API_KEY": "test-key",
            "VESPER_LLM_MAX_ATTEMPTS": "3",
            "VESPER_LLM_RETRY_SLEEP_SECONDS": "0",
        }
        with patch.dict(os.environ, env, clear=True), patch("urllib.request.urlopen") as urlopen:
            urlopen.side_effect = [FakeResponse(bad_payload), FakeResponse(good_payload)]
            result = call_structured_llm(role="manager", system_prompt="Return JSON", user_payload={}, default_model="fallback")

        self.assertIsNotNone(result)
        self.assertEqual(result["reply_text"], "Oldu")
        self.assertEqual(result["llm_attempts"], 2)
        self.assertEqual(urlopen.call_count, 2)

    def test_retries_stop_at_configured_max_attempts(self) -> None:
        bad_payload = {"candidates": [{"content": {"parts": [{"text": "not json"}]}}]}
        env = {
            "VESPER_LLM_PROVIDER": "gemini",
            "VESPER_LLM_API_KEY": "test-key",
            "VESPER_LLM_MAX_ATTEMPTS": "2",
            "VESPER_LLM_RETRY_SLEEP_SECONDS": "0",
        }
        with patch.dict(os.environ, env, clear=True), patch("urllib.request.urlopen") as urlopen:
            urlopen.return_value = FakeResponse(bad_payload)
            result = call_structured_llm(role="manager", system_prompt="Return JSON", user_payload={}, default_model="fallback")

        self.assertIsNone(result)
        self.assertEqual(urlopen.call_count, 2)


if __name__ == "__main__":
    unittest.main()
