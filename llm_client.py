from __future__ import annotations

import json
import os
import time
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

SHARED_PROVIDER_ENV = "VESPER_LLM_PROVIDER"
SHARED_API_KEY_ENV = "VESPER_LLM_API_KEY"
SHARED_ENDPOINT_ENV = "VESPER_LLM_ENDPOINT"
SHARED_TIMEOUT_ENV = "VESPER_LLM_TIMEOUT_SECONDS"
SHARED_MAX_ATTEMPTS_ENV = "VESPER_LLM_MAX_ATTEMPTS"
SHARED_RETRY_SLEEP_ENV = "VESPER_LLM_RETRY_SLEEP_SECONDS"
SHARED_PROJECT_ENV = "VESPER_VERTEX_PROJECT"
SHARED_LOCATION_ENV = "VESPER_VERTEX_LOCATION"
DEFAULT_VERTEX_LOCATION = "global"


def env_bool(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def extract_json_object(text: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            parsed = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None


def _timeout(role: str) -> float:
    role_key = f"VESPER_{role.upper()}_LLM_TIMEOUT_SECONDS"
    try:
        return float(os.environ.get(role_key) or os.environ.get(SHARED_TIMEOUT_ENV) or "20")
    except ValueError:
        return 20.0


def _max_attempts(role: str) -> int | None:
    """Return max LLM attempts; None means keep retrying until success.

    Studio policy: when an LLM role is enabled/configured, bad local fallback is
    worse than no output. By default we therefore keep retrying provider calls
    until a structured JSON result is received. Set VESPER_<ROLE>_LLM_MAX_ATTEMPTS
    or VESPER_LLM_MAX_ATTEMPTS to a positive integer only for bounded tests/manual
    debugging.
    """
    role_key = f"VESPER_{role.upper()}_LLM_MAX_ATTEMPTS"
    raw = (os.environ.get(role_key) or os.environ.get(SHARED_MAX_ATTEMPTS_ENV) or "0").strip()
    try:
        value = int(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def _retry_sleep(role: str) -> float:
    role_key = f"VESPER_{role.upper()}_LLM_RETRY_SLEEP_SECONDS"
    try:
        value = float(os.environ.get(role_key) or os.environ.get(SHARED_RETRY_SLEEP_ENV) or "2")
    except ValueError:
        return 2.0
    return max(0.0, value)


def _provider(role: str) -> str:
    role_key = f"VESPER_{role.upper()}_LLM_PROVIDER"
    return (os.environ.get(role_key) or os.environ.get(SHARED_PROVIDER_ENV) or "openai_compatible").strip().lower()


def _api_key(role: str) -> str | None:
    role_key = f"VESPER_{role.upper()}_LLM_API_KEY"
    return os.environ.get(role_key) or os.environ.get(SHARED_API_KEY_ENV) or os.environ.get("OPENAI_API_KEY")


def _model(role: str, default_model: str) -> str:
    role_key = f"VESPER_{role.upper()}_LLM_MODEL"
    return os.environ.get(role_key) or os.environ.get("VESPER_LLM_MODEL") or default_model


def _endpoint(role: str, provider: str) -> str | None:
    role_key = f"VESPER_{role.upper()}_LLM_ENDPOINT"
    return os.environ.get(role_key) or os.environ.get(SHARED_ENDPOINT_ENV) or (
        "https://api.openai.com/v1/chat/completions" if provider in {"openai", "openai_compatible", "openai-compatible"} else None
    )


def _vertex_project(role: str) -> str | None:
    role_key = f"VESPER_{role.upper()}_VERTEX_PROJECT"
    return os.environ.get(role_key) or os.environ.get(SHARED_PROJECT_ENV)


def _vertex_location(role: str) -> str:
    role_key = f"VESPER_{role.upper()}_VERTEX_LOCATION"
    return os.environ.get(role_key) or os.environ.get(SHARED_LOCATION_ENV) or DEFAULT_VERTEX_LOCATION


def _access_token() -> str | None:
    env_token = os.environ.get("VESPER_VERTEX_ACCESS_TOKEN") or os.environ.get("GOOGLE_OAUTH_ACCESS_TOKEN")
    if env_token:
        return env_token
    try:
        result = subprocess.run(
            ["gcloud", "auth", "print-access-token"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    token = result.stdout.strip()
    return token or None


def call_structured_llm(
    *,
    role: str,
    system_prompt: str,
    user_payload: dict[str, Any],
    default_model: str,
) -> dict[str, Any] | None:
    """Call a role-scoped shared LLM and return a JSON object.

    Supported providers:
    - gemini: native Google Generative Language REST API
    - vertex/vertex_ai: Google Cloud Vertex AI with OAuth/ADC/gcloud auth
    - openai/openai_compatible: /v1/chat/completions compatible endpoint

    Role-specific env wins, then shared env:
    VESPER_<ROLE>_LLM_* -> VESPER_LLM_* -> OPENAI_API_KEY fallback.
    """
    provider = _provider(role)
    model = _model(role, default_model)
    timeout = _timeout(role)
    max_attempts = _max_attempts(role)
    retry_sleep = _retry_sleep(role)
    if provider in {"vertex", "vertex_ai", "google_vertex"}:
        if not _vertex_project(role) or not _access_token():
            return None

        def call() -> dict[str, Any] | None:
            return _call_vertex(role=role, model=model, system_prompt=system_prompt, user_payload=user_payload, timeout=timeout)

        return _retry_until_structured_result(call, max_attempts=max_attempts, retry_sleep=retry_sleep)
    api_key = _api_key(role)
    if not api_key:
        return None
    if provider in {"gemini", "google", "google_gemini"}:
        def call() -> dict[str, Any] | None:
            return _call_gemini(role=role, api_key=api_key, model=model, system_prompt=system_prompt, user_payload=user_payload, timeout=timeout)

        return _retry_until_structured_result(call, max_attempts=max_attempts, retry_sleep=retry_sleep)
    endpoint = _endpoint(role, provider)
    if not endpoint:
        return None

    def call() -> dict[str, Any] | None:
        return _call_openai_compatible(role=role, api_key=api_key, model=model, endpoint=endpoint, system_prompt=system_prompt, user_payload=user_payload, timeout=timeout)

    return _retry_until_structured_result(call, max_attempts=max_attempts, retry_sleep=retry_sleep)


def _retry_until_structured_result(call, *, max_attempts: int | None, retry_sleep: float) -> dict[str, Any] | None:
    attempt = 0
    while True:
        attempt += 1
        result = call()
        if result:
            result.setdefault("llm_attempts", attempt)
            return result
        if max_attempts is not None and attempt >= max_attempts:
            return None
        if retry_sleep > 0:
            time.sleep(retry_sleep)


def _call_openai_compatible(
    *,
    role: str,
    api_key: str,
    model: str,
    endpoint: str | None,
    system_prompt: str,
    user_payload: dict[str, Any],
    timeout: float,
) -> dict[str, Any] | None:
    if not endpoint:
        return None
    body = {
        "model": model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None
    content = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
    parsed = extract_json_object(str(content))
    if not parsed:
        return None
    parsed["provider"] = "openai_compatible"
    parsed["model"] = model
    parsed["role"] = role
    return parsed


def _call_vertex(
    *,
    role: str,
    model: str,
    system_prompt: str,
    user_payload: dict[str, Any],
    timeout: float,
) -> dict[str, Any] | None:
    project = _vertex_project(role)
    token = _access_token()
    if not project or not token:
        return None
    location = _vertex_location(role)
    encoded_model = urllib.parse.quote(model, safe="")
    host = "aiplatform.googleapis.com" if location == "global" else f"{location}-aiplatform.googleapis.com"
    endpoint = (
        f"https://{host}/v1/"
        f"projects/{urllib.parse.quote(project)}/locations/{urllib.parse.quote(location)}/"
        f"publishers/google/models/{encoded_model}:generateContent"
    )
    prompt = system_prompt + "\n\nReturn only JSON for this input:\n" + json.dumps(user_payload, ensure_ascii=False)
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None
    candidates = data.get("candidates") if isinstance(data.get("candidates"), list) else []
    content = candidates[0].get("content", {}) if candidates else {}
    parts = content.get("parts") if isinstance(content.get("parts"), list) else []
    text = "\n".join(str(part.get("text") or "") for part in parts if isinstance(part, dict))
    parsed = extract_json_object(text)
    if not parsed:
        return None
    parsed["provider"] = "vertex"
    parsed["model"] = model
    parsed["role"] = role
    parsed["vertex_project"] = project
    parsed["vertex_location"] = location
    return parsed


def _call_gemini(
    *,
    role: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_payload: dict[str, Any],
    timeout: float,
) -> dict[str, Any] | None:
    encoded_model = urllib.parse.quote(model, safe="")
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{encoded_model}:generateContent?key={urllib.parse.quote(api_key)}"
    prompt = system_prompt + "\n\nReturn only JSON for this input:\n" + json.dumps(user_payload, ensure_ascii=False)
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None
    candidates = data.get("candidates") if isinstance(data.get("candidates"), list) else []
    content = candidates[0].get("content", {}) if candidates else {}
    parts = content.get("parts") if isinstance(content.get("parts"), list) else []
    text = "\n".join(str(part.get("text") or "") for part in parts if isinstance(part, dict))
    parsed = extract_json_object(text)
    if not parsed:
        return None
    parsed["provider"] = "gemini"
    parsed["model"] = model
    parsed["role"] = role
    return parsed
