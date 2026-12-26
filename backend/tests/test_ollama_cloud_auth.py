"""Unit & API regression tests for Secure Cloud & Local Ollama backend support.

Covers:
1. Local Ollama (http://127.0.0.1:11434) without OLLAMA_API_KEY (no Authorization header sent).
2. Remote HTTPS Ollama with Bearer OLLAMA_API_KEY on both _probe_ollama() and _stream_ollama().
3. Missing/incorrect credentials (HTTP 401/403) without secret leakage.
4. Ollama offline handling (OLLAMA_OFFLINE 503).
5. Unavailable/uninstalled model handling (MODEL_UNAVAILABLE / MODEL_NOT_FOUND 503) & model role routing.
6. Streaming completion & FastAPI /api/health, /api/chat/status, /api/chat/stream integration.
7. Strict non-fallback guarantee: explicit Ollama selection never silently falls back to Gemini.
8. OLLAMA_BASE_URL validation (rejects public HTTP / embedded creds; allows localhost & HTTPS).
"""

from __future__ import annotations

import json
import logging
import os
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List
from unittest import mock

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
import httpx  # noqa: E402

import main as app_main  # noqa: E402
from services import ai_provider_service as aps  # noqa: E402


class _FakeSyncResponse:
    def __init__(self, status_code: int, payload: Dict[str, Any]):
        self.status_code = status_code
        self._payload = payload

    def json(self) -> Dict[str, Any]:
        return self._payload


class _FakeAsyncStreamResponse:
    def __init__(self, status_code: int, lines: List[str], body_text: str = ""):
        self.status_code = status_code
        self._lines = lines
        self._body_text = body_text

    async def __aenter__(self) -> "_FakeAsyncStreamResponse":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None

    async def aread(self) -> bytes:
        return self._body_text.encode("utf-8")

    async def aiter_lines(self):
        for line in self._lines:
            yield line


def _env_patch(overrides: Dict[str, str]):
    base = {
        "OLLAMA_ENABLED": "true",
        "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
        "OLLAMA_API_KEY": "",
        "OLLAMA_MODEL": "llama3.2:3b",
        "OLLAMA_REASONING_MODEL": "llama3.1:8b",
        "OLLAMA_VISION_MODEL": "llava:7b",
        "OLLAMA_CUSTOM_MODEL": "agrotech-farmer",
        "GEMINI_API_KEY": "",
        "OPENAI_API_KEY": "",
        "HF_TOKEN": "",
    }
    base.update(overrides)
    return mock.patch.dict(os.environ, base, clear=True)


class TestOllamaUrlAndHeaders(unittest.TestCase):
    def test_url_validation_allows_local_http_and_remote_https(self):
        for url, expect_ok, expect_local in [
            ("http://127.0.0.1:11434", True, True),
            ("http://localhost:11434", True, True),
            ("http://[::1]:11434", True, True),
            ("https://ollama.agrotech-cloud.example", True, False),
            ("https://gpu.example.com:8443", True, False),
        ]:
            ok, err, is_local = aps._validate_ollama_base_url(url)
            self.assertTrue(ok, f"Expected valid for {url}, got err={err}")
            self.assertEqual(is_local, expect_local)

    def test_url_validation_rejects_public_http_and_unsafe_urls(self):
        for bad_url in [
            "",
            "127.0.0.1:11434",
            "ftp://gpu.example.com",
            "http://203.0.113.10:11434",
            "http://public-ollama.example.com:11434",
            "https://user:secret@gpu.example.com",
            "https://gpu.example.com?token=abc",
            "https://gpu.example.com#frag",
        ]:
            ok, err, _ = aps._validate_ollama_base_url(bad_url)
            self.assertFalse(ok, f"Expected rejection for {bad_url!r}")
            self.assertTrue(err)

    def test_build_headers_omits_auth_when_key_empty(self):
        self.assertEqual(aps._build_ollama_headers("", content_type_json=False), {})
        self.assertEqual(aps._build_ollama_headers("   ", content_type_json=True), {"Content-Type": "application/json"})
        self.assertEqual(
            aps._build_ollama_headers("secret-abc", content_type_json=True),
            {"Content-Type": "application/json", "Authorization": "Bearer secret-abc"},
        )


class TestOllamaCloudAndLocalFlow(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._sync_patch = mock.patch.object(aps, "sync_backend_env", return_value=Path("/dev/null"))
        self._sync_patch.start()

    def tearDown(self) -> None:
        self._sync_patch.stop()

    def test_local_ollama_probe_sends_no_authorization_header(self):
        seen_headers: List[Dict[str, str]] = []

        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return None
            def get(self, url, headers=None, **kwargs):
                seen_headers.append(dict(headers or {}))
                return _FakeSyncResponse(200, {"models": [{"name": "llama3.2:3b"}, {"name": "llama3.1:8b"}, {"name": "llava:7b"}]})

        with _env_patch({"OLLAMA_BASE_URL": "http://127.0.0.1:11434", "OLLAMA_API_KEY": ""}):
            with mock.patch("httpx.Client", FakeClient):
                probe = aps._probe_ollama()

        self.assertTrue(probe["reachable"])
        self.assertEqual(probe["installed_models"], ["llama3.2:3b", "llama3.1:8b", "llava:7b"])
        self.assertEqual(len(seen_headers), 1)
        self.assertNotIn("Authorization", seen_headers[0])

    async def test_remote_ollama_probe_and_stream_send_bearer_header(self):
        secret = "test_bearer_token_do_not_leak_999"
        probe_headers: List[Dict[str, str]] = []
        stream_headers: List[Dict[str, str]] = []

        class FakeSyncClient:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return None
            def get(self, url, headers=None, **kwargs):
                probe_headers.append(dict(headers or {}))
                return _FakeSyncResponse(
                    200,
                    {"models": [{"name": "llama3.2:3b"}, {"name": "llama3.1:8b"}, {"name": "llava:7b"}, {"name": "agrotech-farmer"}]},
                )

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, method, url, headers=None, json=None, **kwargs):
                stream_headers.append(dict(headers or {}))
                lines = [
                    '{"message":{"content":"Use "},"done":false}',
                    '{"message":{"content":"drip irrigation."},"done":false}',
                    '{"done":true}',
                ]
                return _FakeAsyncStreamResponse(200, lines)

        with _env_patch({
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": secret,
        }):
            with mock.patch("httpx.Client", FakeSyncClient), mock.patch("httpx.AsyncClient", FakeAsyncClient):
                status = aps.get_ai_engine_status()
                chunks = []
                async for evt in aps.stream_ai_completion(
                    system_prompt="Help farmer",
                    user_prompt="How to water onion?",
                    history=[],
                    requested_model="ollama:llama3.2:3b",
                ):
                    chunks.append(evt)

        self.assertEqual(status["active_primary_provider"], "ollama")
        self.assertEqual(status["active_default_model"], "ollama:agrotech-farmer")
        self.assertNotIn(secret, json.dumps(status))
        self.assertEqual(probe_headers[0].get("Authorization"), f"Bearer {secret}")
        self.assertEqual(stream_headers[0].get("Authorization"), f"Bearer {secret}")
        self.assertEqual("".join(c["delta"] for c in chunks), "Use drip irrigation.")
        self.assertEqual(chunks[0]["model_id"], "ollama:llama3.2:3b")

    async def test_missing_or_incorrect_credentials_fail_safely_without_gemini_fallback(self):
        secret = "wrong_remote_ollama_secret_xyz"
        log_records: List[str] = []

        class CaptureHandler(logging.Handler):
            def emit(self, record):
                log_records.append(self.format(record))

        cap = CaptureHandler()
        aps.logger.addHandler(cap)
        try:
            class FakeUnauthorizedClient:
                def __init__(self, *args, **kwargs):
                    pass
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    return None
                def get(self, url, headers=None, **kwargs):
                    return _FakeSyncResponse(401, {"error": "Unauthorized"})

            with _env_patch({
                "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
                "OLLAMA_API_KEY": secret,
                "GEMINI_API_KEY": "fake_gemini_key_must_not_be_called",
            }):
                with mock.patch("httpx.Client", FakeUnauthorizedClient), mock.patch.object(aps, "_stream_gemini") as gemini_mock:
                    with self.assertRaises(aps.AIProviderError) as ctx:
                        async for _ in aps.stream_ai_completion(
                            system_prompt="Sys",
                            user_prompt="Hi",
                            history=[],
                            requested_model="ollama:llama3.2:3b",
                        ):
                            pass

            self.assertEqual(ctx.exception.code, "AUTH_ERROR")
            self.assertEqual(ctx.exception.status_code, 502)
            self.assertNotIn(secret, ctx.exception.message)
            self.assertFalse(gemini_mock.called)
            self.assertFalse(any(secret in line for line in log_records))
        finally:
            aps.logger.removeHandler(cap)

    async def test_stream_401_does_not_leak_token_or_fallback_to_gemini(self):
        secret = "stream_secret_token_check_403"

        class FakeProbeOkClient:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return None
            def get(self, url, headers=None, **kwargs):
                return _FakeSyncResponse(200, {"models": [{"name": "llama3.2:3b"}]})

        class FakeStream403Client:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, *args, **kwargs):
                return _FakeAsyncStreamResponse(403, [], body_text='{"error":"Forbidden"}')

        with _env_patch({
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": secret,
            "GEMINI_API_KEY": "fake_gemini_key_must_not_be_called",
        }):
            with mock.patch("httpx.Client", FakeProbeOkClient), mock.patch("httpx.AsyncClient", FakeStream403Client), mock.patch.object(aps, "_stream_gemini") as gemini_mock:
                with self.assertRaises(aps.AIProviderError) as ctx:
                    async for _ in aps.stream_ai_completion("Sys", "Hi", [], requested_model="ollama:llama3.2:3b"):
                        pass

        self.assertEqual(ctx.exception.code, "AUTH_ERROR")
        self.assertNotIn(secret, ctx.exception.message)
        self.assertFalse(gemini_mock.called)

    async def test_ollama_offline_never_falls_back_to_gemini_for_explicit_selection(self):
        class FakeOfflineClient:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return None
            def get(self, *args, **kwargs):
                raise httpx.ConnectError("connection refused")

        with _env_patch({
            "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
            "GEMINI_API_KEY": "fake_gemini_key_must_not_be_called",
        }):
            with mock.patch("httpx.Client", FakeOfflineClient), mock.patch.object(aps, "_stream_gemini") as gemini_mock:
                with self.assertRaises(aps.AIProviderError) as ctx:
                    async for _ in aps.stream_ai_completion("Sys", "Hi", [], requested_model="ollama:llama3.1:8b"):
                        pass

        self.assertEqual(ctx.exception.code, "OLLAMA_OFFLINE")
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertFalse(gemini_mock.called)

    async def test_model_unavailable_preserves_role_routing_and_blocks_gemini(self):
        class FakePartialTagsClient:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return None
            def get(self, *args, **kwargs):
                return _FakeSyncResponse(200, {"models": [{"name": "llama3.2:3b"}, {"name": "llama3.1:8b"}, {"name": "llava:7b"}]})

        with _env_patch({"GEMINI_API_KEY": "fake_gemini_key_must_not_be_called"}):
            with mock.patch("httpx.Client", FakePartialTagsClient), mock.patch.object(aps, "_stream_gemini") as gemini_mock:
                # Future custom model not yet loaded -> MODEL_UNAVAILABLE 503 (never falls back)
                with self.assertRaises(aps.AIProviderError) as ctx:
                    async for _ in aps.stream_ai_completion("Sys", "Hi", [], requested_model="ollama:agrotech-farmer"):
                        pass
                self.assertEqual(ctx.exception.code, "MODEL_UNAVAILABLE")
                self.assertEqual(ctx.exception.status_code, 503)
                self.assertFalse(gemini_mock.called)

                # Installed roles resolve cleanly
                self.assertEqual(aps._resolve_provider_chain("ollama:llama3.2:3b"), [("ollama", "llama3.2:3b")])
                self.assertEqual(aps._resolve_provider_chain("ollama:llama3.1:8b"), [("ollama", "llama3.1:8b")])
                self.assertEqual(
                    aps._resolve_provider_chain("ollama:llava:7b", needs_vision=True),
                    [("ollama", "llava:7b")],
                )

    def test_fastapi_status_health_and_stream_endpoints_never_leak_api_key(self):
        secret = "top_secret_ollama_proxy_key_123"

        class FakeSyncClient:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return None
            def get(self, *args, **kwargs):
                return _FakeSyncResponse(200, {"models": [{"name": "llama3.2:3b"}, {"name": "llama3.1:8b"}, {"name": "llava:7b"}]})

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, *args, **kwargs):
                return _FakeAsyncStreamResponse(
                    200,
                    ['{"message":{"content":"Namaste farmer!"},"done":false}', '{"done":true}'],
                )

        with _env_patch({
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": secret,
        }):
            with mock.patch("httpx.Client", FakeSyncClient), mock.patch("httpx.AsyncClient", FakeAsyncClient):
                client = TestClient(app_main.app)
                health = client.get("/api/health")
                self.assertEqual(health.status_code, 200)
                self.assertNotIn(secret, health.text)
                self.assertTrue(health.json()["ollama"]["reachable"])

                status = client.get("/api/chat/status")
                self.assertEqual(status.status_code, 200)
                self.assertNotIn(secret, status.text)
                self.assertEqual(status.json()["active_primary_provider"], "ollama")

                stream_res = client.post(
                    "/api/chat/stream",
                    json={"message": "Soil pH advice", "language": "English", "model": "ollama:llama3.2:3b"},
                )
                self.assertEqual(stream_res.status_code, 200)
                self.assertIn("Namaste farmer!", stream_res.text)
                self.assertNotIn(secret, stream_res.text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
