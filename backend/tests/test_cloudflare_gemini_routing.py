"""Offline unit & API tests for ₹0 Cloudflare Workers AI + Gemini 3.x routing.

Covers:
1. Default production routing (OLLAMA_ENABLED=false): Cloudflare (@cf/google/gemma-4-26b-a4b-it) primary text chat.
2. Gemini 3.x model plan (gemini-3.5-flash-lite & gemini-3.8-flash; no reliance on deprecated gemini-2.5-flash).
3. Vision isolation: image attachments in chat & generate_vision_json() route to Gemini Vision, never Cloudflare.
4. Pre-token fallback: Cloudflare 429 quota / 5xx before first token falls back to Gemini cleanly.
5. Mid-stream protection: errors after first token never splice providers mid-answer.
6. Explicit model strictness: explicit Cloudflare selection never silently falls back to Gemini; invalid/deprecated IDs fail.
7. Secret & PII safety: tokens/account IDs are validated, never logged, and never exposed in /api/health, /api/chat/status, or errors.
"""

from __future__ import annotations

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


class _FakeSyncJsonResponse:
    def __init__(self, status_code: int, payload: Dict[str, Any]):
        self.status_code = status_code
        self._payload = payload

    def json(self) -> Dict[str, Any]:
        return self._payload


def _cloud_env(overrides: Dict[str, str] | None = None):
    base = {
        "OLLAMA_ENABLED": "false",
        "CLOUDFLARE_ACCOUNT_ID": "cfacct1234567890abcdef",
        "CLOUDFLARE_API_TOKEN": "cf_secret_token_do_not_leak",
        "CLOUDFLARE_MODEL": "@cf/google/gemma-4-26b-a4b-it",
        "GEMINI_API_KEY": "gemini_secret_key_do_not_leak",
        "GEMINI_MODEL": "gemini-3.5-flash-lite",
        "OPENAI_API_KEY": "",
        "HF_TOKEN": "",
    }
    if overrides:
        base.update(overrides)
    return mock.patch.dict(os.environ, base, clear=True)


class TestCloudflareGeminiRouting(unittest.IsolatedAsyncioTestCase):
    def test_status_prefers_cloudflare_and_uses_gemini3_catalog(self):
        with _cloud_env():
            status = aps.get_ai_engine_status()

        self.assertTrue(status["configured"])
        self.assertEqual(status["active_primary_provider"], "cloudflare")
        self.assertEqual(status["active_default_model"], "cloudflare:@cf/google/gemma-4-26b-a4b-it")
        self.assertTrue(status["providers"]["cloudflare"]["configured"])
        self.assertTrue(status["providers"]["gemini"]["configured"])
        self.assertEqual(status["providers"]["gemini"]["default_model"], "gemini-3.5-flash-lite")

        model_ids = {m["id"] for m in status["models"]}
        self.assertIn("cloudflare:@cf/google/gemma-4-26b-a4b-it", model_ids)
        self.assertNotIn("cloudflare:@cf/meta/llama-3.2-3b-instruct", model_ids)
        self.assertIn("gemini:gemini-3.5-flash-lite", model_ids)
        self.assertIn("gemini:gemini-3.8-flash", model_ids)
        self.assertNotIn("gemini:gemini-2.5-flash", model_ids)
        self.assertNotIn("gemini:gemini-2.0-flash", model_ids)

        serialized = json.dumps(status)
        self.assertNotIn("cfacct1234567890abcdef", serialized)
        self.assertNotIn("cf_secret_token_do_not_leak", serialized)
        self.assertNotIn("gemini_secret_key_do_not_leak", serialized)

    def test_config_allows_gemini_38_flash_without_rewriting(self):
        with _cloud_env({"GEMINI_MODEL": "gemini-3.8-flash"}):
            keys = aps._get_runtime_keys()
        self.assertEqual(keys["gemini_model"], "gemini-3.8-flash")
        self.assertEqual(app_config.GEMINI_MODEL, "gemini-3.5-flash-lite")

    def test_health_endpoint_reports_cloudflare_without_outbound_calls_or_secrets(self):
        client = TestClient(app_main.app)
        with (
            _cloud_env(),
            mock.patch("httpx.Client", side_effect=AssertionError("Health endpoint must not make outbound HTTP requests")),
        ):
            res = client.get("/api/health")

        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["cloudflare_configured"])
        self.assertNotIn("cfacct1234567890abcdef", res.text)
        self.assertNotIn("cf_secret_token_do_not_leak", res.text)

        # Invalid Account ID syntax must be rejected
        with _cloud_env({"CLOUDFLARE_ACCOUNT_ID": "bad/id?x=1"}):
            res_bad = client.get("/api/health")
        self.assertFalse(res_bad.json()["cloudflare_configured"])

    async def test_text_chat_streams_from_cloudflare_primary(self):
        captured: List[Dict[str, Any]] = []

        class FakeCloudflareClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, headers=None, json=None, **kwargs):
                captured.append({"method": method, "url": url, "headers": headers or {}, "json": json})
                lines = [
                    'data: {"choices":[{"delta":{"content":"Sow rabi onion "}}]}',
                    'data: {"choices":[{"delta":{"content":"with drip irrigation."}}]}',
                    "data: [DONE]",
                ]
                return _FakeAsyncStreamResponse(200, lines)

        with _cloud_env(), mock.patch("httpx.AsyncClient", FakeCloudflareClient):
            events = []
            async for evt in aps.stream_ai_completion(
                system_prompt="Agronomy expert",
                user_prompt="Onion sowing advice",
                history=[],
                requested_model=None,
            ):
                events.append(evt)

        self.assertEqual("".join(e["delta"] for e in events), "Sow rabi onion with drip irrigation.")
        self.assertTrue(all(e["provider"] == "cloudflare" for e in events))
        self.assertEqual(events[0]["model_id"], "cloudflare:@cf/google/gemma-4-26b-a4b-it")
        self.assertEqual(
            captured[0]["url"],
            "https://api.cloudflare.com/client/v4/accounts/cfacct1234567890abcdef/ai/v1/chat/completions",
        )
        self.assertEqual(captured[0]["headers"]["Authorization"], "Bearer cf_secret_token_do_not_leak")
        self.assertTrue(captured[0]["json"]["stream"])
        self.assertEqual(captured[0]["json"].get("chat_template_kwargs"), {"enable_thinking": False})

    async def test_pre_token_cloudflare_429_falls_back_to_gemini(self):
        called_urls: List[str] = []

        class FakeFallbackClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, **kwargs):
                called_urls.append(url)
                if "api.cloudflare.com" in url:
                    return _FakeAsyncStreamResponse(
                        429,
                        [],
                        body_text='{"errors":[{"message":"Free daily neurons exceeded"}]}',
                    )
                if "gemini-3.5-flash-lite:streamGenerateContent" in url:
                    return _FakeAsyncStreamResponse(
                        200,
                        ['data: {"candidates":[{"content":{"parts":[{"text":"Gemini fallback advice."}]}}]}'],
                    )
                raise AssertionError(f"Unexpected URL called: {url}")

        with _cloud_env(), mock.patch("httpx.AsyncClient", FakeFallbackClient):
            events = []
            async for evt in aps.stream_ai_completion(
                system_prompt="Agronomy expert",
                user_prompt="Marathi crop advice",
                history=[],
                requested_model=None,
            ):
                events.append(evt)

        self.assertEqual("".join(e["delta"] for e in events), "Gemini fallback advice.")
        self.assertEqual(events[0]["provider"], "gemini")
        self.assertEqual(events[0]["model"], "gemini-3.5-flash-lite")
        self.assertEqual(len(called_urls), 2)

    async def test_mid_stream_cloudflare_error_never_switches_to_gemini(self):
        class FakeMidStreamDropResponse:
            status_code = 200

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def aiter_lines(self):
                yield 'data: {"choices":[{"delta":{"content":"Partial answer "}}]}'
                raise httpx.ReadError("Socket closed mid-stream")

        class FakeMidStreamClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, *args, **kwargs):
                return FakeMidStreamDropResponse()

        with (
            _cloud_env(),
            mock.patch("httpx.AsyncClient", FakeMidStreamClient),
            mock.patch.object(aps, "_stream_gemini") as gemini_spy,
        ):
            received: List[str] = []
            with self.assertRaises(aps.AIProviderError) as ctx:
                async for evt in aps.stream_ai_completion(
                    system_prompt="Agronomy expert",
                    user_prompt="Wheat fertilizer schedule",
                    history=[],
                    requested_model=None,
                ):
                    received.append(evt["delta"])

        self.assertEqual(received, ["Partial answer "])
        self.assertEqual(ctx.exception.code, "NETWORK_ERROR")
        self.assertFalse(gemini_spy.called)

    async def test_explicit_cloudflare_429_and_deprecated_gemini_fail_strictly(self):
        class FakeQuotaClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, *args, **kwargs):
                return _FakeAsyncStreamResponse(429, [], body_text='{"error":"Neuron quota reached"}')

        with (
            _cloud_env(),
            mock.patch("httpx.AsyncClient", FakeQuotaClient),
            mock.patch.object(aps, "_stream_gemini") as gemini_spy,
        ):
            with self.assertRaises(aps.AIProviderError) as ctx:
                async for _ in aps.stream_ai_completion(
                    system_prompt="Sys",
                    user_prompt="Question",
                    history=[],
                    requested_model="cloudflare:@cf/google/gemma-4-26b-a4b-it",
                ):
                    pass
        self.assertEqual(ctx.exception.code, "RATE_LIMITED")
        self.assertEqual(ctx.exception.status_code, 429)
        self.assertFalse(gemini_spy.called)

        with _cloud_env():
            with self.assertRaises(aps.AIProviderError) as dep_ctx:
                async for _ in aps.stream_ai_completion(
                    system_prompt="Sys",
                    user_prompt="Question",
                    history=[],
                    requested_model="gemini:gemini-2.5-flash",
                ):
                    pass
        self.assertEqual(dep_ctx.exception.code, "MODEL_UNAVAILABLE")
        self.assertEqual(dep_ctx.exception.status_code, 503)

    async def test_auth_error_never_leaks_credentials_in_errors_or_logs(self):
        class FakeAuthFailClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, *args, **kwargs):
                return _FakeAsyncStreamResponse(
                    401,
                    [],
                    body_text='{"error":"Invalid credentials cf_secret_token_do_not_leak cfacct1234567890abcdef"}',
                )

        log_records: List[str] = []

        class _Capture(logging.Handler):
            def emit(self, record):
                log_records.append(self.format(record))

        cap = _Capture()
        aps.logger.addHandler(cap)
        try:
            with _cloud_env(), mock.patch("httpx.AsyncClient", FakeAuthFailClient):
                with self.assertRaises(aps.AIProviderError) as ctx:
                    async for _ in aps.stream_ai_completion(
                        system_prompt="Sys",
                        user_prompt="Question",
                        history=[],
                        requested_model="cloudflare:@cf/google/gemma-4-26b-a4b-it",
                    ):
                        pass
        finally:
            aps.logger.removeHandler(cap)

        self.assertEqual(ctx.exception.code, "AUTH_ERROR")
        combined = ctx.exception.message + "\n" + "\n".join(log_records)
        self.assertNotIn("cf_secret_token_do_not_leak", combined)
        self.assertNotIn("cfacct1234567890abcdef", combined)

    async def test_vision_routes_to_gemini_never_cloudflare_and_handles_unavailable(self):
        called_urls: List[str] = []

        called_payloads: List[Dict[str, Any]] = []

        class FakeVisionClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, json=None, **kwargs):
                called_urls.append(url)
                called_payloads.append({"url": url, "json": json})
                if "gemini-3.5-flash-lite:streamGenerateContent" in url:
                    return _FakeAsyncStreamResponse(
                        200,
                        ['data: {"candidates":[{"content":{"parts":[{"text":"Leaf shows blight spots."}]}}]}'],
                    )
                raise AssertionError(f"Vision should not call {url}")

            async def post(self, url, json=None, **kwargs):
                called_urls.append(url)
                called_payloads.append({"url": url, "json": json})
                if "gemini-3.5-flash-lite:generateContent" in url:
                    return _FakeSyncJsonResponse(429, {"error": {"message": "Quota exceeded"}})
                if "gemini-3.8-flash:generateContent" in url:
                    import json as _json
                    return _FakeSyncJsonResponse(
                        200,
                        {
                            "candidates": [
                                {
                                    "content": {
                                        "parts": [
                                            {
                                                "text": _json.dumps(
                                                    {
                                                        "is_plant": True,
                                                        "crop": "Tomato",
                                                        "plant_part": "leaf",
                                                        "image_quality_status": "good",
                                                        "disease": "Tomato — Early Blight",
                                                        "confidence": 0.88,
                                                        "visual_signs": ["Target-like brown spots"],
                                                        "alternative_diseases": [],
                                                        "explanation": "Early blight observed.",
                                                    }
                                                )
                                            }
                                        ]
                                    }
                                }
                            ]
                        },
                    )
                raise AssertionError(f"Unexpected post URL: {url}")

        with _cloud_env(), mock.patch("httpx.AsyncClient", FakeVisionClient):
            events = []
            async for evt in aps.stream_ai_completion(
                system_prompt="Agronomy expert",
                user_prompt="What is wrong with this leaf?",
                history=[],
                requested_model=None,
                image_attachments=[{"mime_type": "image/jpeg", "base64": "aGVsbG8="}],
            ):
                events.append(evt)
            vision_res = await aps.generate_vision_json("Analyze leaf", b"fakejpg", mime_type="image/jpeg")

        self.assertEqual(events[0]["provider"], "gemini")
        self.assertFalse(any("api.cloudflare.com" in u for u in called_urls))
        self.assertIsNotNone(vision_res)
        self.assertEqual(vision_res["model"], "Gemini Vision · gemini-3.8-flash")

        # Verify Flash-Lite omits unsupported temperature while preserving inline_data & JSON vision output
        stream_req = next(p for p in called_payloads if "streamGenerateContent" in p["url"])
        self.assertNotIn("temperature", stream_req["json"]["generationConfig"])
        self.assertEqual(stream_req["json"]["contents"][0]["parts"][1]["inline_data"]["data"], "aGVsbG8=")

        lite_vis_req = next(p for p in called_payloads if "gemini-3.5-flash-lite:generateContent" in p["url"])
        self.assertNotIn("temperature", lite_vis_req["json"]["generationConfig"])
        self.assertEqual(lite_vis_req["json"]["generationConfig"]["responseMimeType"], "application/json")
        self.assertIn("inline_data", lite_vis_req["json"]["contents"][0]["parts"][1])

        flash38_vis_req = next(p for p in called_payloads if "gemini-3.8-flash:generateContent" in p["url"])
        self.assertEqual(flash38_vis_req["json"]["generationConfig"]["temperature"], 0.1)
        self.assertEqual(flash38_vis_req["json"]["generationConfig"]["responseMimeType"], "application/json")

        # Unconfigured vision reports clear unavailable error
        with _cloud_env({"GEMINI_API_KEY": ""}):
            with self.assertRaises(aps.AIProviderError) as vis_err:
                async for _ in aps.stream_ai_completion(
                    system_prompt="Sys",
                    user_prompt="Check photo",
                    history=[],
                    requested_model=None,
                    image_attachments=[{"mime_type": "image/jpeg", "base64": "aGVsbG8="}],
                ):
                    pass
        self.assertEqual(vis_err.exception.code, "NO_VISION_PROVIDER")
        self.assertIn("temporarily unavailable", vis_err.exception.message.lower())

        # Explicit Cloudflare selection with image attachment is blocked safely
        with _cloud_env():
            with self.assertRaises(aps.AIProviderError) as cf_vis_err:
                async for _ in aps.stream_ai_completion(
                    system_prompt="Sys",
                    user_prompt="Check photo",
                    history=[],
                    requested_model="cloudflare:@cf/google/gemma-4-26b-a4b-it",
                    image_attachments=[{"mime_type": "image/jpeg", "base64": "aGVsbG8="}],
                ):
                    pass
        self.assertEqual(cf_vis_err.exception.code, "MODEL_UNAVAILABLE")

    async def test_missing_provider_credentials_fail_cleanly(self):
        for overrides in [
            {"CLOUDFLARE_ACCOUNT_ID": "", "CLOUDFLARE_API_TOKEN": "", "GEMINI_API_KEY": ""},
            {"CLOUDFLARE_ACCOUNT_ID": "", "CLOUDFLARE_API_TOKEN": "cf_only_token", "GEMINI_API_KEY": ""},
            {"CLOUDFLARE_ACCOUNT_ID": "cfacct1234567890abcdef", "CLOUDFLARE_API_TOKEN": "", "GEMINI_API_KEY": ""},
        ]:
            with _cloud_env(overrides):
                status = aps.get_ai_engine_status()
                self.assertFalse(status["configured"])
                with self.assertRaises(aps.AIProviderError) as ctx:
                    async for _ in aps.stream_ai_completion(
                        system_prompt="Sys",
                        user_prompt="Wheat dose",
                        history=[],
                        requested_model=None,
                    ):
                        pass
                self.assertEqual(ctx.exception.code, "NO_AI_PROVIDER")
                self.assertEqual(ctx.exception.status_code, 503)

    async def test_cloudflare_3036_quota_and_3040_capacity_classification_and_fallback(self):
        body_3036 = json.dumps({
            "success": False,
            "errors": [{"code": 3036, "message": "Daily 10,000 neuron quota exhausted cf_secret_token_do_not_leak"}],
        })
        body_3040 = json.dumps({
            "success": False,
            "errors": [{"code": 3040, "message": "Capacity temporarily exceeded cfacct1234567890abcdef"}],
        })

        def _make_err_client(status_code: int, body_text: str):
            class _ErrClient:
                def __init__(self, *args, **kwargs):
                    pass
                async def __aenter__(self):
                    return self
                async def __aexit__(self, *args):
                    return None
                def stream(self, method, url, **kwargs):
                    if "api.cloudflare.com" in url:
                        return _FakeAsyncStreamResponse(status_code, [], body_text=body_text)
                    return _FakeAsyncStreamResponse(
                        200,
                        ['data: {"candidates":[{"content":{"parts":[{"text":"Gemini safe fallback"}]}}]}'],
                    )
            return _ErrClient

        # 1. Explicit 3036 -> RATE_LIMITED (429), no Gemini fallback, no secrets
        with _cloud_env(), mock.patch("httpx.AsyncClient", _make_err_client(429, body_3036)), mock.patch.object(aps, "_stream_gemini") as gem_spy:
            with self.assertRaises(aps.AIProviderError) as e3036:
                async for _ in aps.stream_ai_completion("Sys", "Q", [], requested_model="cloudflare:@cf/google/gemma-4-26b-a4b-it"):
                    pass
        self.assertEqual(e3036.exception.code, "RATE_LIMITED")
        self.assertEqual(e3036.exception.status_code, 429)
        self.assertIn("3036", e3036.exception.message)
        self.assertNotIn("cf_secret_token_do_not_leak", e3036.exception.message)
        self.assertFalse(gem_spy.called)

        # 2. Explicit 3040 -> CAPACITY_EXCEEDED (503), no Gemini fallback, no account ID leak
        with _cloud_env(), mock.patch("httpx.AsyncClient", _make_err_client(429, body_3040)), mock.patch.object(aps, "_stream_gemini") as gem_spy:
            with self.assertRaises(aps.AIProviderError) as e3040:
                async for _ in aps.stream_ai_completion("Sys", "Q", [], requested_model="cloudflare:@cf/google/gemma-4-26b-a4b-it"):
                    pass
        self.assertEqual(e3040.exception.code, "CAPACITY_EXCEEDED")
        self.assertEqual(e3040.exception.status_code, 503)
        self.assertIn("3040", e3040.exception.message)
        self.assertNotIn("cfacct1234567890abcdef", e3040.exception.message)
        self.assertFalse(gem_spy.called)

        # 3. Default auto mode (requested_model=None) falls back cleanly pre-token for both 3036 and 3040
        for code_body in (body_3036, body_3040):
            with _cloud_env(), mock.patch("httpx.AsyncClient", _make_err_client(429, code_body)):
                events = [e async for e in aps.stream_ai_completion("Sys", "Q", [], requested_model=None)]
            self.assertEqual(events[0]["provider"], "gemini")
            self.assertEqual(events[0]["delta"], "Gemini safe fallback")

    async def test_cloudflare_pre_token_and_mid_stream_timeouts(self):
        class _PreTokenTimeoutClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, method, url, **kwargs):
                if "api.cloudflare.com" in url:
                    raise httpx.ConnectTimeout("Cloudflare connect timed out")
                return _FakeAsyncStreamResponse(
                    200,
                    ['data: {"candidates":[{"content":{"parts":[{"text":"Gemini after timeout"}]}}]}'],
                )

        # Pre-token timeout in auto mode falls back cleanly to Gemini
        with _cloud_env(), mock.patch("httpx.AsyncClient", _PreTokenTimeoutClient):
            events = [e async for e in aps.stream_ai_completion("Sys", "Q", [], requested_model=None)]
        self.assertEqual(events[0]["provider"], "gemini")
        self.assertEqual(events[0]["delta"], "Gemini after timeout")

        # Pre-token timeout in explicit mode fails cleanly without Gemini
        with _cloud_env(), mock.patch("httpx.AsyncClient", _PreTokenTimeoutClient), mock.patch.object(aps, "_stream_gemini") as gem_spy:
            with self.assertRaises(aps.AIProviderError) as ctx_exp:
                async for _ in aps.stream_ai_completion("Sys", "Q", [], requested_model="cloudflare:@cf/google/gemma-4-26b-a4b-it"):
                    pass
        self.assertEqual(ctx_exp.exception.code, "TIMEOUT")
        self.assertEqual(ctx_exp.exception.status_code, 504)
        self.assertFalse(gem_spy.called)

        # Mid-stream ReadTimeout after first token NEVER switches to Gemini
        class _MidTimeoutResponse:
            status_code = 200
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            async def aiter_lines(self):
                yield 'data: {"choices":[{"delta":{"content":"First token "}}]}'
                raise httpx.ReadTimeout("Read timed out mid-stream")

        class _MidTimeoutClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, *args, **kwargs):
                return _MidTimeoutResponse()

        with _cloud_env(), mock.patch("httpx.AsyncClient", _MidTimeoutClient), mock.patch.object(aps, "_stream_gemini") as gem_spy:
            chunks = []
            with self.assertRaises(aps.AIProviderError) as mid_ctx:
                async for evt in aps.stream_ai_completion("Sys", "Q", [], requested_model=None):
                    chunks.append(evt["delta"])
        self.assertEqual(chunks, ["First token "])
        self.assertEqual(mid_ctx.exception.code, "TIMEOUT")
        self.assertEqual(mid_ctx.exception.status_code, 504)
        self.assertFalse(gem_spy.called)

    async def test_gemini_timeout_failure_and_double_provider_failure_no_secret_leak(self):
        class _GeminiTimeoutClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, method, url, **kwargs):
                raise httpx.ReadTimeout("Gemini read timeout gemini_secret_key_do_not_leak")

        with _cloud_env({"CLOUDFLARE_API_TOKEN": ""}), mock.patch("httpx.AsyncClient", _GeminiTimeoutClient):
            with self.assertRaises(aps.AIProviderError) as g_to:
                async for _ in aps.stream_ai_completion("Sys", "Q", [], requested_model="gemini:gemini-3.5-flash-lite"):
                    pass
        self.assertEqual(g_to.exception.code, "TIMEOUT")
        self.assertEqual(g_to.exception.status_code, 504)
        self.assertNotIn("gemini_secret_key_do_not_leak", g_to.exception.message)

        # Cloudflare 3036 followed by Gemini 500 failure raises controlled error with zero credential exposure
        class _BothFailClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, method, url, **kwargs):
                if "api.cloudflare.com" in url:
                    return _FakeAsyncStreamResponse(
                        429,
                        [],
                        body_text='{"errors":[{"code":3036,"message":"Quota exceeded cf_secret_token_do_not_leak cfacct1234567890abcdef"}]}',
                    )
                return _FakeAsyncStreamResponse(
                    500,
                    [],
                    body_text='{"error":{"message":"Upstream failure gemini_secret_key_do_not_leak"}}',
                )

        log_records: List[str] = []
        class _Capture(logging.Handler):
            def emit(self, record):
                log_records.append(self.format(record))

        cap = _Capture()
        aps.logger.addHandler(cap)
        try:
            with _cloud_env(), mock.patch("httpx.AsyncClient", _BothFailClient):
                with self.assertRaises(aps.AIProviderError) as both_err:
                    async for _ in aps.stream_ai_completion("Sys", "Q", [], requested_model=None):
                        pass
        finally:
            aps.logger.removeHandler(cap)

        self.assertEqual(both_err.exception.code, "PROVIDER_ERROR")
        combined = both_err.exception.message + "\n" + "\n".join(log_records)
        self.assertNotIn("cf_secret_token_do_not_leak", combined)
        self.assertNotIn("cfacct1234567890abcdef", combined)
        self.assertNotIn("gemini_secret_key_do_not_leak", combined)

    def test_disease_analyze_reports_temporary_unavailable_when_configured_gemini_fails(self):
        client = TestClient(app_main.app)
        img_buf = io.BytesIO()
        Image.new("RGB", (16, 16), color=(34, 139, 34)).save(img_buf, format="JPEG")
        img_bytes = img_buf.getvalue()

        # 1. Configured Gemini fails temporarily -> vision_provider_unavailable
        with _cloud_env({"CLOUDFLARE_API_TOKEN": ""}), mock.patch("routers.disease.generate_vision_json", return_value=None):
            res_cfg = client.post(
                "/api/disease/analyze",
                files={"file": ("leaf.jpg", img_bytes, "image/jpeg")},
                data={"crop": "Tomato", "language": "English"},
            )
        self.assertEqual(res_cfg.status_code, 200)
        body_cfg = res_cfg.json()
        self.assertFalse(body_cfg["found"])
        self.assertEqual(body_cfg["status"], "vision_provider_unavailable")
        self.assertIn("temporarily unavailable", body_cfg["message"].lower())
        self.assertNotIn("gemini_secret_key_do_not_leak", res_cfg.text)

        # 2. Zero vision keys configured -> vision_model_unavailable
        with _cloud_env({"CLOUDFLARE_API_TOKEN": "", "GEMINI_API_KEY": ""}), mock.patch("routers.disease.generate_vision_json", return_value=None):
            res_none = client.post(
                "/api/disease/analyze",
                files={"file": ("leaf.jpg", img_bytes, "image/jpeg")},
                data={"crop": "Tomato", "language": "English"},
            )
        self.assertEqual(res_none.status_code, 200)
        self.assertEqual(res_none.json()["status"], "vision_model_unavailable")

    async def test_cloudflare_410_5028_and_retired_llama32_rejection(self):
        # 1. Explicit request for retired Llama 3.2 3B fails strictly pre-network
        with _cloud_env():
            with self.assertRaises(aps.AIProviderError) as ret_err:
                async for _ in aps.stream_ai_completion(
                    "Sys", "Q", [], requested_model="cloudflare:@cf/meta/llama-3.2-3b-instruct"
                ):
                    pass
        self.assertEqual(ret_err.exception.code, "MODEL_UNAVAILABLE")
        self.assertEqual(ret_err.exception.status_code, 503)

        body_5028 = json.dumps({
            "success": False,
            "errors": [{"code": 5028, "message": "Model retired cfacct1234567890abcdef cf_secret_token_do_not_leak"}],
        })

        class _GoneClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, method, url, **kwargs):
                if "api.cloudflare.com" in url:
                    return _FakeAsyncStreamResponse(410, [], body_text=body_5028)
                return _FakeAsyncStreamResponse(
                    200,
                    ['data: {"candidates":[{"content":{"parts":[{"text":"Gemini fallback after 410"}]}}]}'],
                )

        # 2. Explicit Cloudflare 410 / 5028 raises MODEL_DEPRECATED (502) without switching to Gemini
        with _cloud_env(), mock.patch("httpx.AsyncClient", _GoneClient), mock.patch.object(aps, "_stream_gemini") as gem_spy:
            with self.assertRaises(aps.AIProviderError) as dep_err:
                async for _ in aps.stream_ai_completion(
                    "Sys", "Q", [], requested_model="cloudflare:@cf/google/gemma-4-26b-a4b-it"
                ):
                    pass
        self.assertEqual(dep_err.exception.code, "MODEL_DEPRECATED")
        self.assertEqual(dep_err.exception.status_code, 502)
        self.assertIn("410/5028", dep_err.exception.message)
        self.assertNotIn("cfacct1234567890abcdef", dep_err.exception.message)
        self.assertNotIn("cf_secret_token_do_not_leak", dep_err.exception.message)
        self.assertFalse(gem_spy.called)

        # 3. Default auto chat (requested_model=None) falls back cleanly pre-token to Gemini
        with _cloud_env(), mock.patch("httpx.AsyncClient", _GoneClient):
            events = [e async for e in aps.stream_ai_completion("Sys", "Q", [], requested_model=None)]
        self.assertEqual(events[0]["provider"], "gemini")
        self.assertEqual(events[0]["delta"], "Gemini fallback after 410")


if __name__ == "__main__":
    unittest.main()
