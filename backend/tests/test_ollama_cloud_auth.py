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

import asyncio
import io
import json
import logging
import os
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List
from unittest import mock

from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
import httpx  # noqa: E402

import config as app_config  # noqa: E402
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
        self._env_path_patch = mock.patch.object(app_config, "ENV_PATH", Path("/nonexistent/.env"))
        self._sync_patch.start()
        self._env_path_patch.start()

    def tearDown(self) -> None:
        self._env_path_patch.stop()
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
                # Phase 2A: remote status must not wake/probe remote GPU worker
                self.assertEqual(probe_headers, [])
                # Explicit _probe_ollama() still sends Bearer header when called directly
                probe = aps._probe_ollama()
                chunks = []
                async for evt in aps.stream_ai_completion(
                    system_prompt="Help farmer",
                    user_prompt="How to water onion?",
                    history=[],
                    requested_model="ollama:llama3.2:3b",
                ):
                    chunks.append(evt)

        self.assertEqual(status["active_primary_provider"], "ollama")
        self.assertEqual(status["active_default_model"], "ollama:llama3.2:3b")
        self.assertEqual(status["providers"]["ollama"]["mode"], "remote_serverless")
        self.assertFalse(status["providers"]["ollama"]["reachable"])
        self.assertFalse(status["providers"]["ollama"]["probed"])
        self.assertTrue(status["providers"]["ollama"]["ready_on_demand"])
        self.assertNotIn(secret, json.dumps(status))
        self.assertTrue(probe["reachable"])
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
            class FakeUnauthorizedSyncClient:
                def __init__(self, *args, **kwargs):
                    pass
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    return None
                def get(self, url, headers=None, **kwargs):
                    return _FakeSyncResponse(401, {"error": "Unauthorized"})

            class FakeUnauthorizedAsyncClient:
                def __init__(self, *args, **kwargs):
                    pass
                async def __aenter__(self):
                    return self
                async def __aexit__(self, *args):
                    return None
                def stream(self, *args, **kwargs):
                    return _FakeAsyncStreamResponse(401, [], body_text='{"error":"Unauthorized"}')

            with _env_patch({
                "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
                "OLLAMA_API_KEY": secret,
                "GEMINI_API_KEY": "fake_gemini_key_must_not_be_called",
            }):
                with (
                    mock.patch("httpx.Client", FakeUnauthorizedSyncClient),
                    mock.patch("httpx.AsyncClient", FakeUnauthorizedAsyncClient),
                    mock.patch.object(aps, "_stream_gemini") as gemini_mock,
                ):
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
        sync_calls = 0
        async_calls = 0

        class FakeSyncClient:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return None
            def get(self, *args, **kwargs):
                nonlocal sync_calls
                sync_calls += 1
                return _FakeSyncResponse(200, {"models": [{"name": "llama3.2:3b"}, {"name": "llama3.1:8b"}, {"name": "llava:7b"}]})

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, *args, **kwargs):
                nonlocal async_calls
                async_calls += 1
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
                ollama_health = health.json()["ollama"]
                self.assertFalse(ollama_health["reachable"])
                self.assertFalse(ollama_health["probed"])
                self.assertEqual(ollama_health["status"], "ready_on_demand")
                self.assertEqual(ollama_health["mode"], "remote_serverless")
                self.assertEqual(sync_calls, 0)
                self.assertEqual(async_calls, 0)

                status = client.get("/api/chat/status")
                self.assertEqual(status.status_code, 200)
                self.assertNotIn(secret, status.text)
                status_data = status.json()
                self.assertEqual(status_data["active_primary_provider"], "ollama")
                self.assertEqual(status_data["providers"]["ollama"]["mode"], "remote_serverless")
                self.assertFalse(status_data["providers"]["ollama"]["reachable"])
                self.assertFalse(status_data["providers"]["ollama"]["probed"])
                self.assertTrue(status_data["providers"]["ollama"]["ready_on_demand"])
                ollama_catalog = [m for m in status_data["models"] if m["provider"] == "ollama"]
                self.assertTrue(all(m["available"] is False for m in ollama_catalog))
                selectable_ids = {m["id"] for m in status_data["selectable_models"]}
                self.assertEqual(
                    selectable_ids,
                    {"ollama:llama3.2:3b", "ollama:llama3.1:8b", "ollama:llava:7b"},
                )
                self.assertEqual(sync_calls, 0)
                self.assertEqual(async_calls, 0)

                stream_res = client.post(
                    "/api/chat/stream",
                    json={"message": "Soil pH advice", "language": "English", "model": "ollama:llama3.2:3b"},
                )
                self.assertEqual(stream_res.status_code, 200)
                self.assertIn("Namaste farmer!", stream_res.text)
                self.assertNotIn(secret, stream_res.text)
                self.assertEqual(async_calls, 1)

    async def test_remote_allowlist_blocks_unconfigured_custom_model_without_network(self):
        async_calls = 0

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, *args, **kwargs):
                nonlocal async_calls
                async_calls += 1
                return _FakeAsyncStreamResponse(200, ['{"message":{"content":"Hi"},"done":true}'])

        with _env_patch({
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": "valid_secret",
            "GEMINI_API_KEY": "fake_gemini_key_must_not_be_called",
        }):
            with mock.patch("httpx.AsyncClient", FakeAsyncClient), mock.patch.object(aps, "_stream_gemini") as gemini_mock:
                with self.assertRaises(aps.AIProviderError) as ctx:
                    async for _ in aps.stream_ai_completion("Sys", "Hi", [], requested_model="ollama:agrotech-farmer"):
                        pass

        self.assertEqual(ctx.exception.code, "MODEL_UNAVAILABLE")
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(async_calls, 0)
        self.assertFalse(gemini_mock.called)

        # Adding OLLAMA_ALLOWED_MODELS enables custom model cleanly on-demand
        with _env_patch({
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": "valid_secret",
            "OLLAMA_ALLOWED_MODELS": "llama3.2:3b,agrotech-farmer",
        }):
            status = aps.get_ai_engine_status()
            selectable_ids = {m["id"] for m in status["selectable_models"]}
            self.assertIn("ollama:agrotech-farmer", selectable_ids)
            self.assertEqual(aps._resolve_provider_chain("ollama:agrotech-farmer"), [("ollama", "agrotech-farmer")])

    async def test_remote_cold_start_retry_before_stream_succeeds_without_duplicates(self):
        attempts = 0

        class FakeColdStartClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, *args, **kwargs):
                nonlocal attempts
                attempts += 1
                if attempts == 1:
                    return _FakeAsyncStreamResponse(503, [], body_text='{"error":"worker warming up"}')
                return _FakeAsyncStreamResponse(
                    200,
                    ['{"message":{"content":"Ready "},"done":false}', '{"message":{"content":"after wake"},"done":true}'],
                )

        with _env_patch({
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": "valid_secret",
        }):
            with mock.patch("httpx.AsyncClient", FakeColdStartClient), mock.patch("asyncio.sleep", return_value=None):
                chunks = [
                    evt["delta"]
                    async for evt in aps.stream_ai_completion("Sys", "Hi", [], requested_model="ollama:llama3.2:3b")
                ]

        self.assertEqual(attempts, 2)
        self.assertEqual("".join(chunks), "Ready after wake")

    async def test_remote_busy_worker_retries_once_then_fails_cleanly(self):
        attempts = 0

        class FakeBusyClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, *args, **kwargs):
                nonlocal attempts
                attempts += 1
                return _FakeAsyncStreamResponse(503, [], body_text='{"error":"busy"}')

        with _env_patch({
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": "valid_secret",
            "GEMINI_API_KEY": "fake_gemini_key_must_not_be_called",
        }):
            with (
                mock.patch("httpx.AsyncClient", FakeBusyClient),
                mock.patch("asyncio.sleep", return_value=None),
                mock.patch.object(aps, "_stream_gemini") as gemini_mock,
            ):
                with self.assertRaises(aps.AIProviderError) as ctx:
                    async for _ in aps.stream_ai_completion("Sys", "Hi", [], requested_model="ollama:llama3.2:3b"):
                        pass

        self.assertEqual(attempts, 2)
        self.assertEqual(ctx.exception.code, "WORKER_UNAVAILABLE")
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertFalse(gemini_mock.called)

    async def test_remote_mid_stream_timeout_does_not_retry_after_partial_output(self):
        attempts = 0

        class _PartialCrashResponse:
            status_code = 200
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            async def aiter_lines(self):
                yield '{"message":{"content":"Partial "},"done":false}'
                raise httpx.ReadTimeout("stream stalled mid-response")

        class FakeMidStreamClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, *args, **kwargs):
                nonlocal attempts
                attempts += 1
                return _PartialCrashResponse()

        received: List[str] = []
        with _env_patch({
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": "valid_secret",
        }):
            with mock.patch("httpx.AsyncClient", FakeMidStreamClient), mock.patch("asyncio.sleep", return_value=None):
                with self.assertRaises(aps.AIProviderError) as ctx:
                    async for evt in aps.stream_ai_completion("Sys", "Hi", [], requested_model="ollama:llama3.2:3b"):
                        received.append(evt["delta"])

        self.assertEqual(attempts, 1)
        self.assertEqual(received, ["Partial "])
        self.assertEqual(ctx.exception.code, "TIMEOUT")
        self.assertEqual(ctx.exception.status_code, 504)

    def test_local_mac_status_probes_loopback_while_health_stays_non_blocking(self):
        sync_urls: List[str] = []

        class FakeLocalClient:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return None
            def get(self, url, headers=None, **kwargs):
                sync_urls.append(url)
                return _FakeSyncResponse(200, {"models": [{"name": "llama3.2:3b"}]})

        with _env_patch({"OLLAMA_BASE_URL": "http://127.0.0.1:11434", "OLLAMA_API_KEY": ""}):
            with mock.patch("httpx.Client", FakeLocalClient):
                client = TestClient(app_main.app)
                health = client.get("/api/health")
                self.assertEqual(health.status_code, 200)
                self.assertEqual(sync_urls, [])

                status = client.get("/api/chat/status")
                self.assertEqual(status.status_code, 200)
                self.assertEqual(len(sync_urls), 1)
                self.assertTrue(status.json()["providers"]["ollama"]["reachable"])

    async def test_remote_single_model_only_does_not_advertise_or_allow_fallback_roles(self):
        secret = "single_model_remote_secret_123"
        sync_calls = 0
        async_calls = 0

        class FakeSyncClient:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return None
            def get(self, *args, **kwargs):
                nonlocal sync_calls
                sync_calls += 1
                return _FakeSyncResponse(200, {"models": []})

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, *args, **kwargs):
                nonlocal async_calls
                async_calls += 1
                return _FakeAsyncStreamResponse(200, ['{"message":{"content":"Hi"},"done":true}'])

        # Reasoning, vision, and OLLAMA_ALLOWED_MODELS are completely absent
        single_model_env = {
            "OLLAMA_ENABLED": "true",
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": secret,
            "OLLAMA_MODEL": "llama3.2:3b",
            "GEMINI_API_KEY": "fake_gemini_key_must_not_be_called",
        }
        with mock.patch.dict(os.environ, single_model_env, clear=True):
            with (
                mock.patch("httpx.Client", FakeSyncClient),
                mock.patch("httpx.AsyncClient", FakeAsyncClient),
                mock.patch.object(aps, "_stream_gemini") as gemini_mock,
            ):
                client = TestClient(app_main.app)
                health = client.get("/api/health")
                self.assertEqual(health.status_code, 200)
                self.assertNotIn(secret, health.text)
                ol_health = health.json()["ollama"]
                self.assertEqual(ol_health["status"], "ready_on_demand")
                self.assertEqual(ol_health["configured_models"], ["llama3.2:3b"])
                self.assertFalse(ol_health["roles"]["detailed_reasoning"]["configured"])
                self.assertIsNone(ol_health["roles"]["detailed_reasoning"]["model"])
                self.assertFalse(ol_health["roles"]["crop_image_vision"]["configured"])
                self.assertIsNone(ol_health["roles"]["crop_image_vision"]["model"])
                self.assertFalse(ol_health["roles"]["custom_finetuned"]["configured"])

                status_res = client.get("/api/chat/status")
                self.assertEqual(status_res.status_code, 200)
                self.assertNotIn(secret, status_res.text)
                status = status_res.json()
                self.assertEqual(status["providers"]["ollama"]["configured_models"], ["llama3.2:3b"])
                self.assertIsNone(status["providers"]["ollama"]["reasoning_model"])
                self.assertIsNone(status["providers"]["ollama"]["vision_model"])
                self.assertEqual(status["providers"]["ollama"]["roles"]["detailed_reasoning"]["status"], "not_configured")
                self.assertEqual(status["providers"]["ollama"]["roles"]["crop_image_vision"]["status"], "not_configured")
                self.assertEqual(status["providers"]["ollama"]["roles"]["default_farming"]["status"], "on_demand")

                ollama_models = [m for m in status["models"] if m["provider"] == "ollama"]
                ollama_ids = {m["id"] for m in ollama_models}
                self.assertNotIn("ollama:llama3.1:8b", ollama_ids)
                self.assertNotIn("ollama:llava:7b", ollama_ids)
                self.assertEqual(
                    {m["id"] for m in status["selectable_models"] if m["provider"] == "ollama"},
                    {"ollama:llama3.2:3b"},
                )
                # agrotech-farmer may exist only as disabled "Not configured", never available/on_demand
                for m in ollama_models:
                    self.assertFalse(m["available"])
                    if m["id"] == "ollama:llama3.2:3b":
                        self.assertTrue(m["configured"])
                        self.assertTrue(m["on_demand"])
                    else:
                        self.assertFalse(m["configured"])
                        self.assertFalse(m["on_demand"])

                # Zero outbound requests during health & status checks
                self.assertEqual(sync_calls, 0)
                self.assertEqual(async_calls, 0)

                # Unlisted models must be rejected BEFORE any network call or Gemini fallback
                for unlisted in ("ollama:llama3.1:8b", "ollama:llava:7b", "ollama:agrotech-farmer", "llama3.1:8b"):
                    with self.assertRaises(aps.AIProviderError) as ctx:
                        async for _ in aps.stream_ai_completion("Sys", "Hi", [], requested_model=unlisted):
                            pass
                    self.assertEqual(ctx.exception.code, "MODEL_UNAVAILABLE")
                    self.assertEqual(ctx.exception.status_code, 503)

                self.assertEqual(sync_calls, 0)
                self.assertEqual(async_calls, 0)
                self.assertFalse(gemini_mock.called)

                # Allowed model works on inference
                chunks = [
                    evt["delta"]
                    async for evt in aps.stream_ai_completion("Sys", "Hi", [], requested_model="ollama:llama3.2:3b")
                ]
                self.assertEqual("".join(chunks), "Hi")
                self.assertEqual(async_calls, 1)

    async def test_blank_remote_role_vars_and_custom_slot_do_not_activate_fallbacks(self):
        sync_calls = 0
        async_calls = 0

        class FakeSyncClient:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return None
            def get(self, *args, **kwargs):
                nonlocal sync_calls
                sync_calls += 1
                return _FakeSyncResponse(200, {"models": []})

        # Blank role strings must not trigger fallback model names remotely
        blank_env = {
            "OLLAMA_ENABLED": "true",
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": "secret_123",
            "OLLAMA_MODEL": "",
            "OLLAMA_REASONING_MODEL": "   ",
            "OLLAMA_VISION_MODEL": "",
            "OLLAMA_CUSTOM_MODEL": "agrotech-farmer",
            "OLLAMA_ALLOWED_MODELS": "",
        }
        with mock.patch.dict(os.environ, blank_env, clear=True), mock.patch("httpx.Client", FakeSyncClient):
            health = aps.get_ollama_health()
            status = aps.get_ai_engine_status()

        self.assertEqual(sync_calls, 0)
        self.assertEqual(health["status"], "not_configured")
        self.assertFalse(health["configured"])
        self.assertEqual(health["configured_models"], [])
        self.assertEqual(status["providers"]["ollama"]["status"], "not_configured")
        self.assertFalse(status["providers"]["ollama"]["configured"])
        self.assertFalse(status["providers"]["ollama"]["ready_on_demand"])
        self.assertEqual([m for m in status["selectable_models"] if m["provider"] == "ollama"], [])

        # Setting OLLAMA_MODEL=agrotech-farmer alone still keeps agrotech-farmer excluded unless in OLLAMA_ALLOWED_MODELS
        custom_only_env = {
            "OLLAMA_ENABLED": "true",
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": "secret_123",
            "OLLAMA_MODEL": "agrotech-farmer",
        }
        with mock.patch.dict(os.environ, custom_only_env, clear=True):
            status_custom = aps.get_ai_engine_status()
            self.assertEqual(status_custom["providers"]["ollama"]["configured_models"], [])
            self.assertEqual([m for m in status_custom["selectable_models"] if m["provider"] == "ollama"], [])
            with self.assertRaises(aps.AIProviderError) as ctx:
                async for _ in aps.stream_ai_completion("Sys", "Hi", [], requested_model="ollama:agrotech-farmer"):
                    pass
            self.assertEqual(ctx.exception.code, "MODEL_UNAVAILABLE")

        # Explicitly permitting via OLLAMA_ALLOWED_MODELS activates only the permitted list
        allowed_env = {
            "OLLAMA_ENABLED": "true",
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": "secret_123",
            "OLLAMA_MODEL": "llama3.2:3b",
            "OLLAMA_ALLOWED_MODELS": "llama3.1:8b, agrotech-farmer",
        }
        with mock.patch.dict(os.environ, allowed_env, clear=True), mock.patch("httpx.Client", FakeSyncClient):
            status_allowed = aps.get_ai_engine_status()
            self.assertEqual(sync_calls, 0)
            self.assertEqual(
                status_allowed["providers"]["ollama"]["configured_models"],
                ["llama3.2:3b", "llama3.1:8b", "agrotech-farmer"],
            )
            selectable_ids = {m["id"] for m in status_allowed["selectable_models"] if m["provider"] == "ollama"}
            self.assertEqual(selectable_ids, {"ollama:llama3.2:3b", "ollama:llama3.1:8b", "ollama:agrotech-farmer"})
            self.assertNotIn("ollama:llava:7b", selectable_ids)
            self.assertEqual(async_calls, 0)

    def test_local_mac_ollama_preserves_role_defaults_when_env_vars_omitted(self):
        class FakeLocalClient:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return None
            def get(self, url, headers=None, **kwargs):
                return _FakeSyncResponse(
                    200,
                    {"models": [{"name": "llama3.2:3b"}, {"name": "llama3.1:8b"}, {"name": "llava:7b"}]},
                )

        local_minimal_env = {
            "OLLAMA_ENABLED": "true",
            "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
        }
        with mock.patch.dict(os.environ, local_minimal_env, clear=True), mock.patch("httpx.Client", FakeLocalClient):
            status = aps.get_ai_engine_status()

        self.assertEqual(status["providers"]["ollama"]["mode"], "local")
        self.assertTrue(status["providers"]["ollama"]["reachable"])
        avail_ids = {m["id"] for m in status["available_models"] if m["provider"] == "ollama"}
        self.assertEqual(avail_ids, {"ollama:llama3.2:3b", "ollama:llama3.1:8b", "ollama:llava:7b"})

    async def test_remote_timeout_budget_skips_second_attempt_when_insufficient_time_remains(self):
        attempts = 0
        recorded_timeouts: List[httpx.Timeout] = []

        class FakeSlowConnectClient:
            def __init__(self, *args, timeout=None, **kwargs):
                recorded_timeouts.append(timeout)
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, *args, **kwargs):
                nonlocal attempts
                attempts += 1
                raise httpx.ConnectTimeout("slow wake")

        # Simulate attempt 1 consuming 75s of the 90s budget (leaving < 20s -> skip retry)
        tick_calls = 0

        def fake_monotonic():
            nonlocal tick_calls
            tick_calls += 1
            # Calls 1..3 cover stream_ai_completion start, _stream_ollama start, and Attempt 1 remaining calc;
            # Call 4 runs post-failure when 75.0s have elapsed.
            return 0.0 if tick_calls <= 3 else 75.0

        with _env_patch({
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": "valid_secret",
            "OLLAMA_MODEL": "llama3.2:3b",
        }):
            with (
                mock.patch("httpx.AsyncClient", FakeSlowConnectClient),
                mock.patch.object(aps.time, "monotonic", side_effect=fake_monotonic),
            ):
                with self.assertRaises(aps.AIProviderError) as ctx:
                    async for _ in aps.stream_ai_completion("Sys", "Hi", [], requested_model="ollama:llama3.2:3b"):
                        pass

        self.assertEqual(attempts, 1)
        self.assertEqual(ctx.exception.code, "TIMEOUT")
        self.assertEqual(ctx.exception.status_code, 504)
        self.assertEqual(recorded_timeouts[0].connect, aps.REMOTE_OLLAMA_CONNECT_TIMEOUT)
        self.assertEqual(recorded_timeouts[0].read, aps.REMOTE_OLLAMA_READ_TIMEOUT)

    async def test_remote_retry_shrinks_attempt2_timeout_to_remaining_budget(self):
        attempts = 0
        recorded_timeouts: List[httpx.Timeout] = []

        class FakeBoundedRetryClient:
            def __init__(self, *args, timeout=None, **kwargs):
                recorded_timeouts.append(timeout)
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, *args, **kwargs):
                nonlocal attempts
                attempts += 1
                if attempts == 1:
                    return _FakeAsyncStreamResponse(503, [], body_text='{"error":"starting"}')
                return _FakeAsyncStreamResponse(200, ['{"message":{"content":"Awake"},"done":true}'])

        # Simulated clock: 0.0 during attempt 1 start, 20.0 after HTTP 503, 21.5 after 1.5s retry sleep.
        tick_calls = 0

        def fake_monotonic():
            nonlocal tick_calls
            tick_calls += 1
            if tick_calls <= 3:
                return 0.0
            if tick_calls == 4:
                return 20.0
            return 21.5

        with _env_patch({
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": "valid_secret",
            "OLLAMA_MODEL": "llama3.2:3b",
        }):
            with (
                mock.patch("httpx.AsyncClient", FakeBoundedRetryClient),
                mock.patch("asyncio.sleep", return_value=None),
                mock.patch.object(aps.time, "monotonic", side_effect=fake_monotonic),
            ):
                chunks = [
                    evt["delta"]
                    async for evt in aps.stream_ai_completion("Sys", "Hi", [], requested_model="ollama:llama3.2:3b")
                ]

        self.assertEqual(attempts, 2)
        self.assertEqual("".join(chunks), "Awake")
        self.assertLessEqual(recorded_timeouts[1].read, 68.5)
        self.assertEqual(recorded_timeouts[1].connect, 15.0)

    def test_disease_text_routing_guards_serverless_ollama_and_preserves_image_vision(self):
        async_calls = 0

        class FakeWorkerDownAsyncClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, *args, **kwargs):
                nonlocal async_calls
                async_calls += 1
                return _FakeAsyncStreamResponse(503, [], body_text='{"error":"busy"}')

        client = TestClient(app_main.app)

        # 1. OLLAMA_ENABLED=false -> resolve_disease_text_model returns None (existing cloud path untouched)
        with mock.patch.dict(os.environ, {"OLLAMA_ENABLED": "false", "GEMINI_API_KEY": "fake_gemini"}, clear=True):
            self.assertIsNone(aps.resolve_disease_text_model())

        # 2. Vision-only remote allowlist does NOT route text diagnosis to Ollama
        with mock.patch.dict(os.environ, {
            "OLLAMA_ENABLED": "true",
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_VISION_MODEL": "llava:7b",
            "GEMINI_API_KEY": "fake_gemini",
        }, clear=True):
            self.assertIsNone(aps.resolve_disease_text_model())

        # 3. Remote serverless text model configured -> routes explicitly to Ollama without Gemini fallback
        remote_text_env = {
            "OLLAMA_ENABLED": "true",
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": "disease_secret_xyz",
            "OLLAMA_MODEL": "llama3.2:3b",
            "GEMINI_API_KEY": "fake_gemini_must_not_be_called",
        }
        with mock.patch.dict(os.environ, remote_text_env, clear=True):
            self.assertEqual(aps.resolve_disease_text_model(), "ollama:llama3.2:3b")

            with (
                mock.patch("httpx.AsyncClient", FakeWorkerDownAsyncClient),
                mock.patch("asyncio.sleep", return_value=None),
                mock.patch.object(aps, "_stream_gemini") as gemini_mock,
            ):
                # Short / punctuation-only inputs never invoke Ollama
                short_res = client.post("/api/disease/diagnose-text", json={"crop": "Tomato", "description": "spots"})
                self.assertEqual(short_res.status_code, 200)
                self.assertEqual(short_res.json()["status"], "unidentified")

                punct_res = client.post("/api/disease/diagnose-text", json={"crop": "Tomato", "description": "??????????"})
                self.assertEqual(punct_res.status_code, 200)
                self.assertEqual(punct_res.json()["status"], "unidentified")
                self.assertEqual(async_calls, 0)

                # Valid symptom query hits remote Ollama and surfaces provider_unavailable (NO silent Gemini fallback)
                fail_res = client.post(
                    "/api/disease/diagnose-text",
                    json={"crop": "Tomato", "description": "Yellow halo with dark concentric rings on lower leaves"},
                )
                self.assertEqual(fail_res.status_code, 200)
                fail_data = fail_res.json()
                self.assertEqual(fail_data["status"], "provider_unavailable")
                self.assertNotIn("disease_secret_xyz", fail_res.text)
                self.assertFalse(gemini_mock.called)
                self.assertGreater(async_calls, 0)

                # Unlisted explicit model fails pre-network without hitting Ollama or Gemini
                prev_calls = async_calls
                unlisted_res = client.post(
                    "/api/disease/diagnose-text",
                    json={
                        "crop": "Tomato",
                        "description": "Yellow halo with dark concentric rings on lower leaves",
                        "model": "ollama:llama3.1:8b",
                    },
                )
                self.assertEqual(unlisted_res.status_code, 200)
                self.assertEqual(unlisted_res.json()["status"], "model_unavailable")
                self.assertEqual(async_calls, prev_calls)
                self.assertFalse(gemini_mock.called)

                # Image disease diagnosis remains independent of Ollama (uses generate_vision_json only)
                img_buf = io.BytesIO()
                Image.new("RGB", (16, 16), color=(34, 139, 34)).save(img_buf, format="JPEG")
                img_buf.seek(0)
                vision_payload = {
                    "is_plant": True,
                    "crop": "Tomato",
                    "plant_part": "leaf",
                    "image_quality_status": "good",
                    "disease": "Tomato — Early Blight",
                    "confidence": 0.9,
                    "visual_signs": ["Concentric brown spots"],
                    "alternative_diseases": [],
                    "explanation": "Early blight rings observed.",
                    "model": "Gemini Vision · gemini-2.5-flash",
                }
                with mock.patch("routers.disease.generate_vision_json", return_value=vision_payload) as vis_mock:
                    img_res = client.post(
                        "/api/disease/analyze",
                        files={"file": ("leaf.jpg", img_buf.getvalue(), "image/jpeg")},
                        data={"crop": "Tomato", "language": "English"},
                    )
                self.assertEqual(img_res.status_code, 200)
                self.assertTrue(img_res.json()["found"])
                self.assertEqual(img_res.json()["detectedVia"], "Gemini Vision · gemini-2.5-flash")
                self.assertTrue(vis_mock.called)
                self.assertEqual(async_calls, prev_calls)

    async def test_non_streaming_total_generation_deadline_stops_trickle_chunks_without_fallback(self):
        attempts = 0
        secret = "nonstream_secret_abc"

        class _SlowTrickleResponse:
            status_code = 200
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            async def aiter_lines(self):
                # Emits continuous small chunks quickly enough to dodge per-read timeout,
                # so only the cumulative total deadline can stop it.
                for i in range(100):
                    await asyncio.sleep(0.03)
                    yield json.dumps({"message": {"content": f"tok{i} "}, "done": False})
                yield '{"done":true}'

        class FakeSlowStreamClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, *args, **kwargs):
                nonlocal attempts
                attempts += 1
                return _SlowTrickleResponse()

        with _env_patch({
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": secret,
            "OLLAMA_MODEL": "llama3.2:3b",
            "GEMINI_API_KEY": "fake_gemini_must_not_run",
        }):
            with mock.patch("httpx.AsyncClient", FakeSlowStreamClient), mock.patch.object(aps, "_stream_gemini") as gemini_mock:
                # 1. Non-streaming generate_ai_completion enforces finite total_timeout (default 90s remotely)
                with self.assertRaises(aps.AIProviderError) as ctx:
                    await aps.generate_ai_completion(
                        system_prompt="Sys",
                        user_prompt="Long question",
                        history=[],
                        requested_model="ollama:llama3.2:3b",
                        total_timeout=0.10,
                    )
                self.assertEqual(ctx.exception.code, "TIMEOUT")
                self.assertEqual(ctx.exception.status_code, 504)
                self.assertNotIn(secret, ctx.exception.message)
                self.assertEqual(attempts, 1)
                self.assertFalse(gemini_mock.called)

                # 2. Verify default REMOTE_OLLAMA_NON_STREAM_BUDGET (90s) is passed into stream_ai_completion
                seen_budgets: List[Any] = []
                async def _spy_stream(*args, total_budget_seconds=None, **kwargs):
                    seen_budgets.append(total_budget_seconds)
                    yield {"delta": "Done", "provider": "ollama", "model": "llama3.2:3b", "model_id": "ollama:llama3.2:3b"}

                with mock.patch.object(aps, "stream_ai_completion", side_effect=_spy_stream):
                    out = await aps.generate_ai_completion("Sys", "Short", [], requested_model="ollama:llama3.2:3b")
                self.assertEqual(out["content"], "Done")
                self.assertEqual(seen_budgets, [aps.REMOTE_OLLAMA_NON_STREAM_BUDGET])

    async def test_sse_stream_endpoint_preserves_unbounded_streaming_past_non_stream_deadline(self):
        class _LongOkStreamResponse:
            status_code = 200
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            async def aiter_lines(self):
                for word in ("Use ", "drip ", "irrigation."):
                    await asyncio.sleep(0.04)
                    yield json.dumps({"message": {"content": word}, "done": False})
                yield '{"done":true}'

        class FakeLongStreamClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, *args, **kwargs):
                return _LongOkStreamResponse()

        # Even if REMOTE_OLLAMA_NON_STREAM_BUDGET were tiny (e.g. 0.05s), /api/chat/stream
        # leaves total_budget_seconds=None so normal chunk streaming is never aborted mid-answer.
        with _env_patch({
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": "stream_key_ok",
            "OLLAMA_MODEL": "llama3.2:3b",
        }):
            with (
                mock.patch("httpx.AsyncClient", FakeLongStreamClient),
                mock.patch.object(aps, "REMOTE_OLLAMA_NON_STREAM_BUDGET", 0.05),
            ):
                client = TestClient(app_main.app)
                res = client.post(
                    "/api/chat/stream",
                    json={"message": "Irrigating onions", "language": "English", "model": "ollama:llama3.2:3b"},
                )
        self.assertEqual(res.status_code, 200)
        self.assertIn("Use ", res.text)
        self.assertIn("irrigation.", res.text)

    def test_disease_diagnose_text_uses_reduced_max_tokens_and_returns_valid_diagnosis(self):
        captured_payloads: List[Dict[str, Any]] = []

        class FakeSuccessOllamaClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, method, url, json=None, **kwargs):
                captured_payloads.append(json or {})
                diag_json = {
                    "crop": "Tomato",
                    "disease": "Early Blight (Alternaria solani)",
                    "confidence": 0.86,
                    "matching_signs": ["Concentric target rings", "Yellow halo around spots"],
                    "explanation": "Matches Early Blight symptoms on lower tomato leaves.",
                }
                return _FakeAsyncStreamResponse(
                    200,
                    [
                        f'{{"message":{{"content":{json_mod.dumps(json_mod.dumps(diag_json))}}},"done":true}}'
                    ],
                )

        import json as json_mod  # local alias inside closure

        with _env_patch({
            "OLLAMA_BASE_URL": "https://gpu.agrotech-example.com",
            "OLLAMA_API_KEY": "valid_secret",
            "OLLAMA_MODEL": "llama3.2:3b",
        }):
            with mock.patch("httpx.AsyncClient", FakeSuccessOllamaClient):
                client = TestClient(app_main.app)
                res = client.post(
                    "/api/disease/diagnose-text",
                    json={"crop": "Tomato", "description": "Concentric brown rings with yellow halo on lower leaves"},
                )

        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["found"])
        self.assertEqual(body["status"], "identified")
        self.assertEqual(body["crop"], "Tomato")
        self.assertIn("Early Blight", body["disease"])
        self.assertEqual(len(captured_payloads), 1)
        self.assertEqual(captured_payloads[0]["options"]["num_predict"], 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
