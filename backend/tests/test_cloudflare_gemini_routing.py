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

    async def test_gemini_vision_valid_thinking_fenced_malformed_and_empty_responses(self):
        img_buf = io.BytesIO()
        Image.new("RGB", (24, 24), color=(34, 139, 34)).save(img_buf, format="JPEG")
        img_bytes = img_buf.getvalue()
        valid_payload = {
            "is_plant": True,
            "crop": "Tomato",
            "plant_part": "leaf",
            "image_quality_status": "good",
            "disease": "Tomato — Early Blight",
            "confidence": 0.91,
            "visual_signs": ["Dark concentric spots with yellow halo"],
            "alternative_diseases": ["Tomato — Septoria Leaf Spot"],
            "explanation": "Concentric rings match Early Blight.",
        }

        # 1. Valid JSON directly on gemini-3.5-flash-lite + full /api/disease/analyze check
        class _ValidClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            async def post(self, url, **kwargs):
                self.url = url
                if "gemini-3.5-flash-lite:generateContent" in url:
                    return _FakeSyncJsonResponse(
                        200,
                        {"candidates": [{"content": {"parts": [{"text": json.dumps(valid_payload)}]}}]},
                    )
                raise AssertionError(f"Unexpected URL: {url}")

        with _cloud_env({"CLOUDFLARE_API_TOKEN": ""}), mock.patch("httpx.AsyncClient", _ValidClient):
            res = await aps.generate_vision_json("Analyze leaf", img_bytes)
            client = TestClient(app_main.app)
            api_res = client.post(
                "/api/disease/analyze",
                files={"file": ("leaf.jpg", img_bytes, "image/jpeg")},
                data={"crop": "Tomato", "language": "English"},
            )
        self.assertIsNotNone(res)
        self.assertEqual(res["model"], "Gemini Vision · gemini-3.5-flash-lite")
        self.assertEqual(api_res.status_code, 200)
        api_json = api_res.json()
        self.assertTrue(api_json["found"])
        self.assertIn("Early Blight", api_json["disease"])
        self.assertEqual(api_json["explanation"], "Concentric rings match Early Blight.")
        self.assertTrue(api_json["observations"])
        self.assertTrue(api_json["treatment"])
        self.assertTrue(api_json["videos"])

        # 2. Thinking parts (thought=True) ignored + Markdown ```json ... ``` fence extracted cleanly
        class _ThoughtAndFencedClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            async def post(self, url, **kwargs):
                return _FakeSyncJsonResponse(
                    200,
                    {
                        "candidates": [
                            {
                                "finishReason": "STOP",
                                "content": {
                                    "parts": [
                                        {
                                            "thought": True,
                                            "text": '{"not_real_output": true, broken thinking braces {{{',
                                        },
                                        {
                                            "text": "Here is the analysis:\n```json\n"
                                            + json.dumps(valid_payload)
                                            + "\n```\nConfirm in daylight.",
                                        },
                                    ]
                                },
                            }
                        ]
                    },
                )

        with _cloud_env({"GEMINI_MODEL": "gemini-3.8-flash"}), mock.patch("httpx.AsyncClient", _ThoughtAndFencedClient):
            thought_res = await aps.generate_vision_json("Analyze leaf", img_bytes)
        self.assertIsNotNone(thought_res)
        self.assertEqual(thought_res["model"], "Gemini Vision · gemini-3.8-flash")
        self.assertEqual(thought_res["disease"], "Tomato — Early Blight")

        # 3. Malformed JSON / missing required fields on first model falls back cleanly; all invalid returns None
        class _MalformedFallbackClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            async def post(self, url, **kwargs):
                if "gemini-3.5-flash-lite:generateContent" in url:
                    # Missing required `is_plant` and malformed JSON should not return not_plant false positive
                    return _FakeSyncJsonResponse(
                        200,
                        {"candidates": [{"content": {"parts": [{"text": '{"wrong_schema": true}'}]}}]},
                    )
                if "gemini-3.8-flash:generateContent" in url:
                    return _FakeSyncJsonResponse(
                        200,
                        {"candidates": [{"content": {"parts": [{"text": "{broken_json"}]}}]},
                    )
                raise AssertionError(f"Unexpected URL: {url}")

        # Case 3a: first model invalid schema -> second model also malformed -> returns None safely
        with _cloud_env(), mock.patch("httpx.AsyncClient", _MalformedFallbackClient):
            bad_res = await aps.generate_vision_json("Analyze leaf", img_bytes)
        self.assertIsNone(bad_res)

        # Case 3b: empty / thinking-only / blocked response on first model -> valid fallback on second model
        class _EmptyThenValidClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            async def post(self, url, **kwargs):
                if "gemini-3.5-flash-lite:generateContent" in url:
                    return _FakeSyncJsonResponse(
                        200,
                        {
                            "promptFeedback": {"blockReason": "SAFETY"},
                            "candidates": [{"content": {"parts": [{"thought": True, "text": "Only internal thought"}]}}],
                        },
                    )
                return _FakeSyncJsonResponse(
                    200,
                    {"candidates": [{"content": {"parts": [{"text": json.dumps(valid_payload)}]}}]},
                )

        with _cloud_env(), mock.patch("httpx.AsyncClient", _EmptyThenValidClient):
            empty_fallback_res = await aps.generate_vision_json("Analyze leaf", img_bytes)
        self.assertIsNotNone(empty_fallback_res)
        self.assertEqual(empty_fallback_res["model"], "Gemini Vision · gemini-3.8-flash")

        # Case 3c: completely empty candidates list -> returns None safely without crashing
        class _TotallyEmptyClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            async def post(self, url, **kwargs):
                return _FakeSyncJsonResponse(200, {"candidates": []})

        with _cloud_env(), mock.patch("httpx.AsyncClient", _TotallyEmptyClient):
            self.assertIsNone(await aps.generate_vision_json("Analyze leaf", img_bytes))

    async def test_gemini_vision_http_errors_and_non_secret_logging(self):
        img_bytes = b"fakejpg"
        called_models: List[str] = []

        class _HttpErrorClient:
            def __init__(self, scenario: str):
                self.scenario = scenario
            def __call__(self, *args, **kwargs):
                return self
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            async def post(self, url, **kwargs):
                called_models.append(url)
                if self.scenario == "auth_401":
                    return _FakeSyncJsonResponse(
                        401,
                        {"error": {"message": "API key invalid: gemini_secret_key_do_not_leak", "status": "UNAUTHENTICATED"}},
                    )
                if "gemini-3.5-flash-lite" in url:
                    return _FakeSyncJsonResponse(404, {"error": {"message": "Model not found"}})
                if self.scenario == "404_then_500":
                    return _FakeSyncJsonResponse(500, {"error": {"message": "Internal error gemini_secret_key_do_not_leak"}})
                return _FakeSyncJsonResponse(429, {"error": {"message": "Resource exhausted"}})

        log_records: List[str] = []

        class _LogHandler(logging.Handler):
            def emit(self, record):
                log_records.append(self.format(record))

        handler = _LogHandler()
        aps.logger.addHandler(handler)
        try:
            # 1. 404 on flash-lite -> falls back to 3.8-flash -> 500 -> returns None, logs status & model cleanly
            called_models.clear()
            with _cloud_env(), mock.patch("httpx.AsyncClient", _HttpErrorClient("404_then_500")):
                res_500 = await aps.generate_vision_json("Analyze leaf", img_bytes)
            self.assertIsNone(res_500)
            self.assertEqual(len(called_models), 2)

            # 2. 429 on flash-lite & 3.8-flash -> returns None safely
            called_models.clear()
            with _cloud_env(), mock.patch("httpx.AsyncClient", _HttpErrorClient("429")):
                self.assertIsNone(await aps.generate_vision_json("Analyze leaf", img_bytes))

            # 3. 401 breaks immediately on first candidate without exposing Gemini key in logs
            called_models.clear()
            with _cloud_env(), mock.patch("httpx.AsyncClient", _HttpErrorClient("auth_401")):
                self.assertIsNone(await aps.generate_vision_json("Analyze leaf", img_bytes))
            self.assertEqual(len(called_models), 1)
        finally:
            aps.logger.removeHandler(handler)

        joined_logs = "\n".join(log_records)
        self.assertIn("status=404", joined_logs)
        self.assertIn("status=500", joined_logs)
        self.assertIn("status=401", joined_logs)
        self.assertNotIn("gemini_secret_key_do_not_leak", joined_logs)

    def test_diagnose_text_cloudflare_failure_falls_back_to_gemini_and_handles_both_failing(self):
        client = TestClient(app_main.app)
        symptom_payload = {
            "crop": "Tomato",
            "description": "Concentric brown spots with yellow halo on older tomato leaves",
            "language": "English",
        }
        valid_symptom_json = json.dumps(
            {
                "crop": "Tomato",
                "disease": "Tomato — Early Blight",
                "confidence": 0.86,
                "matching_signs": ["Concentric brown rings on lower leaves"],
                "explanation": "Symptoms match Tomato Early Blight.",
            }
        )

        # 1. Cloudflare returns invalid/non-JSON text -> automatically retries Gemini -> succeeds
        class _CfBadJsonGeminiGoodClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, method, url, **kwargs):
                if "api.cloudflare.com" in url:
                    return _FakeAsyncStreamResponse(
                        200,
                        ['data: {"choices":[{"delta":{"content":"Sorry, I cannot return structured JSON right now."}}]}', "data: [DONE]"],
                    )
                if "gemini-3.5-flash-lite:streamGenerateContent" in url:
                    return _FakeAsyncStreamResponse(
                        200,
                        [f'data: {json.dumps({"candidates": [{"content": {"parts": [{"text": valid_symptom_json}]}}]})}', ],
                    )
                raise AssertionError(f"Unexpected stream URL: {url}")

        with _cloud_env(), mock.patch("httpx.AsyncClient", _CfBadJsonGeminiGoodClient):
            res_cf_bad = client.post("/api/disease/diagnose-text", json=symptom_payload)
        self.assertEqual(res_cf_bad.status_code, 200)
        body_cf_bad = res_cf_bad.json()
        self.assertTrue(body_cf_bad["found"])
        self.assertEqual(body_cf_bad["status"], "identified")
        self.assertIn("Early Blight", body_cf_bad["disease"])
        self.assertIn("Gemini", body_cf_bad["detectedVia"])

        # 2. Cloudflare HTTP error -> pre-token fallback to Gemini -> succeeds
        class _CfHttpErrGeminiGoodClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, method, url, **kwargs):
                if "api.cloudflare.com" in url:
                    return _FakeAsyncStreamResponse(503, [], body_text='{"errors":[{"message":"Cloudflare overloaded"}]}')
                if "gemini-3.5-flash-lite:streamGenerateContent" in url:
                    return _FakeAsyncStreamResponse(
                        200,
                        [f'data: {json.dumps({"candidates": [{"content": {"parts": [{"text": valid_symptom_json}]}}]})}', ],
                    )
                raise AssertionError(f"Unexpected stream URL: {url}")

        with _cloud_env(), mock.patch("httpx.AsyncClient", _CfHttpErrGeminiGoodClient):
            res_cf_err = client.post("/api/disease/diagnose-text", json=symptom_payload)
        self.assertEqual(res_cf_err.status_code, 200)
        self.assertTrue(res_cf_err.json()["found"])
        self.assertIn("Gemini", res_cf_err.json()["detectedVia"])

        # 3. Both Cloudflare and Gemini fail -> returns clear provider_unavailable (not false "not configured")
        class _BothSymptomFailClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, method, url, **kwargs):
                if "api.cloudflare.com" in url:
                    return _FakeAsyncStreamResponse(429, [], body_text='{"errors":[{"code":3036,"message":"Quota exceeded"}]}')
                return _FakeAsyncStreamResponse(500, [], body_text='{"error":{"message":"Gemini internal failure gemini_secret_key_do_not_leak"}}')

        with _cloud_env(), mock.patch("httpx.AsyncClient", _BothSymptomFailClient):
            res_both = client.post("/api/disease/diagnose-text", json=symptom_payload)
        self.assertEqual(res_both.status_code, 200)
        body_both = res_both.json()
        self.assertFalse(body_both["found"])
        self.assertEqual(body_both["status"], "provider_unavailable")
        self.assertNotIn("not configured", body_both["message"].lower())
        self.assertNotIn("gemini_secret_key_do_not_leak", res_both.text)

    async def test_hf_fallback_clearly_explained_and_general_chat_stays_cloudflare(self):
        client = TestClient(app_main.app)
        img_buf = io.BytesIO()
        Image.new("RGB", (24, 24), color=(34, 139, 34)).save(img_buf, format="JPEG")
        img_bytes = img_buf.getvalue()

        # 1. When Gemini returns None and HF_TOKEN is configured, HF fallback still succeeds with clear non-Gemini explanation & videos
        class _HfClassifierClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            async def post(self, url, **kwargs):
                if "router.huggingface.co" in url:
                    return _FakeSyncJsonResponse(200, [{"label": "Tomato___Early_blight", "score": 0.92}])
                raise AssertionError(f"Unexpected HF fallback URL: {url}")

        with (
            _cloud_env({"CLOUDFLARE_API_TOKEN": "", "GEMINI_API_KEY": "", "HF_TOKEN": "hf_secret_test"}),
            mock.patch("routers.disease.HF_TOKEN", "hf_secret_test"),
            mock.patch("routers.disease.generate_vision_json", return_value=None),
            mock.patch("httpx.AsyncClient", _HfClassifierClient),
        ):
            hf_res = client.post(
                "/api/disease/analyze",
                files={"file": ("leaf.jpg", img_bytes, "image/jpeg")},
                data={"crop": "Tomato", "language": "English"},
            )
        self.assertEqual(hf_res.status_code, 200)
        hf_body = hf_res.json()
        self.assertTrue(hf_body["found"])
        self.assertEqual(hf_body["status"], "identified")
        self.assertIn("hugging face", hf_body["detectedVia"].lower())
        self.assertIn("backup", hf_body["explanation"].lower())
        self.assertTrue(hf_body["videos"])
        self.assertNotIn("hf_secret_test", hf_res.text)

        # 2. General /api/chat still uses Cloudflare Gemma 4 26B as primary provider
        chat_requests: List[Dict[str, Any]] = []

        class _GeneralChatCloudflareClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, method, url, json=None, **kwargs):
                chat_requests.append({"url": url, "json": json})
                if "api.cloudflare.com" in url:
                    return _FakeAsyncStreamResponse(
                        200,
                        ['data: {"choices":[{"delta":{"content":"Sow Kharif soybean after 75mm monsoon rain."}}]}', "data: [DONE]"],
                    )
                raise AssertionError(f"General chat should stay on Cloudflare primary, got {url}")

        with _cloud_env(), mock.patch("httpx.AsyncClient", _GeneralChatCloudflareClient):
            events = [e async for e in aps.stream_ai_completion("Agri Sys", "Best sowing time for soybean?", [], requested_model=None)]
        self.assertEqual(events[0]["provider"], "cloudflare")
        self.assertEqual(events[0]["model"], "@cf/google/gemma-4-26b-a4b-it")
        self.assertTrue(chat_requests)
        self.assertIn("api.cloudflare.com", chat_requests[0]["url"])
        self.assertEqual((chat_requests[0]["json"] or {}).get("model"), "@cf/google/gemma-4-26b-a4b-it")

    async def test_gemini_timeouts_retries_thought_filtering_and_503_fallback(self):
        # 1. Verify separate connect/read timeouts, thinkingLevel LOW on 3.8-flash, thought-part filtering,
        #    and bounded 1-time retry on transient 503 / ConnectTimeout before any token.
        attempts = {"count": 0}
        seen_client_configs: List[Dict[str, Any]] = []
        seen_payloads: List[Dict[str, Any]] = []

        class _TransientRetryClient:
            def __init__(self, *args, **kwargs):
                seen_client_configs.append(kwargs)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, json=None, **kwargs):
                attempts["count"] += 1
                seen_payloads.append({"url": url, "json": json})
                if attempts["count"] == 1:
                    raise httpx.ConnectTimeout("Transient TCP connect timeout")
                if attempts["count"] == 2:
                    return _FakeAsyncStreamResponse(
                        503,
                        [],
                        body_text='{"error":{"message":"High demand spike gemini_secret_key_do_not_leak"}}',
                    )
                return _FakeAsyncStreamResponse(
                    200,
                    [
                        'data: {"candidates":[{"content":{"parts":[{"thought":true,"text":"INTERNAL THOUGHT DO NOT SHOW"}]}}]}',
                        'data: {"candidates":[{"content":{"parts":[{"text":"Use balanced NPK "}]}}]}',
                        'data: {"candidates":[{"content":{"parts":[{"text":"based on soil test."}]}}]}',
                    ],
                )

        # ConnectTimeout (attempt 1) retries once inside _stream_gemini; then explicit 3.8-flash hits 503 on retryable budget.
        # Test separate ConnectTimeout -> success in 2 attempts first:
        attempts["count"] = 0

        class _ConnectThenOkClient(_TransientRetryClient):
            def stream(self, method, url, json=None, **kwargs):
                attempts["count"] += 1
                seen_payloads.append({"url": url, "json": json})
                if attempts["count"] == 1:
                    raise httpx.ConnectTimeout("Transient connect stall")
                return _FakeAsyncStreamResponse(
                    200,
                    [
                        'data: {"candidates":[{"content":{"parts":[{"thought":true,"text":"INTERNAL THOUGHT"}]}}]}',
                        'data: {"candidates":[{"content":{"parts":[{"text":"Sow certified "}]}}]}',
                        'data: {"candidates":[{"content":{"parts":[{"text":"Soybean seed."}]}}]}',
                    ],
                )

        with _cloud_env({"CLOUDFLARE_API_TOKEN": ""}), mock.patch("httpx.AsyncClient", _ConnectThenOkClient):
            events = [
                e
                async for e in aps.stream_ai_completion(
                    "Agronomy Sys",
                    "Sowing advice?",
                    [],
                    requested_model="gemini:gemini-3.8-flash",
                )
            ]

        self.assertEqual("".join(e["delta"] for e in events), "Sow certified Soybean seed.")
        self.assertNotIn("INTERNAL THOUGHT", "".join(e["delta"] for e in events))
        self.assertEqual(attempts["count"], 2)
        t_cfg = seen_client_configs[0].get("timeout")
        self.assertIsInstance(t_cfg, httpx.Timeout)
        self.assertEqual(t_cfg.connect, aps.GEMINI_CONNECT_TIMEOUT)
        self.assertEqual(t_cfg.read, aps.GEMINI_READ_TIMEOUT)
        self.assertEqual(t_cfg.write, aps.GEMINI_WRITE_TIMEOUT)
        self.assertEqual(t_cfg.pool, aps.GEMINI_POOL_TIMEOUT)
        self.assertEqual(
            (seen_payloads[0]["json"] or {}).get("generationConfig", {}).get("thinkingConfig"),
            {"thinkingLevel": "LOW"},
        )

        # 2. HTTP 503 retries once and then emits clean CAPACITY_EXCEEDED without leaking secret;
        #    in auto mode (requested_model=None), falls back to next model/provider.
        calls_503: List[str] = []

        class _Auto503FallbackClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, json=None, **kwargs):
                calls_503.append(url)
                if "api.cloudflare.com" in url or "gemini-3.5-flash-lite" in url:
                    return _FakeAsyncStreamResponse(
                        503,
                        [],
                        body_text='{"error":{"message":"High demand spike"}}',
                    )
                if "gemini-3.8-flash" in url:
                    return _FakeAsyncStreamResponse(
                        200,
                        ['data: {"candidates":[{"content":{"parts":[{"text":"Fallback from 3.8-flash."}]}}]}'],
                    )
                raise AssertionError(f"Unexpected URL: {url}")

        with _cloud_env(), mock.patch("httpx.AsyncClient", _Auto503FallbackClient):
            auto_events = [
                e async for e in aps.stream_ai_completion("Sys", "Soybean spacing?", [], requested_model=None)
            ]
        self.assertEqual(auto_events[0]["model"], "gemini-3.8-flash")
        self.assertTrue(auto_events[0]["used_fallback"])
        # Cloudflare (1) + gemini-3.5-flash-lite (1, no 503 retry) + gemini-3.8-flash (1) = 3
        self.assertEqual(len(calls_503), 3)

        # 3. ReadTimeout BEFORE any token must NOT retry (avoids duplicating slow generation)
        read_to_attempts = {"count": 0}

        class _ReadTimeoutNoRetryClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, json=None, **kwargs):
                read_to_attempts["count"] += 1
                raise httpx.ReadTimeout("Slow server generation")

        with _cloud_env({"CLOUDFLARE_API_TOKEN": ""}), mock.patch("httpx.AsyncClient", _ReadTimeoutNoRetryClient):
            with self.assertRaises(aps.AIProviderError) as rto_err:
                async for _ in aps.stream_ai_completion(
                    "Sys", "Detailed plan", [], requested_model="gemini:gemini-3.5-flash-lite"
                ):
                    pass
        self.assertEqual(read_to_attempts["count"], 1)
        self.assertEqual(rto_err.exception.code, "TIMEOUT")
        self.assertEqual(rto_err.exception.status_code, 504)
        self.assertEqual(rto_err.exception.provider, "gemini")

    def test_chat_api_short_detailed_hindi_english_followup_rag_and_fallback(self):
        import tempfile
        import database as db_mod
        from routers import chat as chat_router

        captured_calls: List[Dict[str, Any]] = []

        class _ChatFlowClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, **kwargs):
                payload = kwargs.get("json") or {}
                captured_calls.append({"url": url, "json": payload})
                contents = payload.get("contents") or []
                last_text = ""
                if contents:
                    parts = contents[-1].get("parts") or []
                    last_text = str(parts[0].get("text") or "") if parts else ""
                if "api.cloudflare.com" in url:
                    # Simulate Cloudflare busy to test Gemini fallback with full RAG + conversation context
                    return _FakeAsyncStreamResponse(503, [], body_text='{"errors":[{"code":3040,"message":"Capacity exceeded"}]}')
                if "सोयाबीन" in last_text:
                    reply = "सोयाबीन की बुवाई 75-100 मिमी मानसूनी वर्षा के बाद करें और 45x5 सेमी दूरी रखें।"
                elif len(contents) > 1:
                    reply = "Follow-up based on your earlier soybean context: apply pre-emergence pendimethalin within 48 hours."
                elif "schedule" in last_text.lower():
                    reply = "Detailed Soybean Schedule: Day 1 Sowing -> Day 20 Hoeing -> Day 45 Flowering -> Day 100 Harvest."
                else:
                    reply = "Recommended Soybean seed rate is 25-30 kg per acre."
                return _FakeAsyncStreamResponse(
                    200,
                    [f'data: {json.dumps({"candidates": [{"content": {"parts": [{"text": reply}]}}]}, ensure_ascii=False)}'],
                )

        client = TestClient(app_main.app)
        hdrs = {"X-Chat-Client-Id": "test-client-gemini-chat-flow"}

        with tempfile.TemporaryDirectory() as tmpdir:
            db_url = f"sqlite:///{Path(tmpdir) / 'chat_test.db'}"
            with (
                _cloud_env({"DATABASE_URL": db_url}),
                mock.patch.object(chat_router, "DATA_DIR", Path(tmpdir)),
                mock.patch.object(chat_router, "search_relevant_images", new=mock.AsyncMock(return_value=[])),
                mock.patch("httpx.AsyncClient", _ChatFlowClient),
            ):
                db_mod.reset_engine_cache()
                db_mod.init_db_schema()
                try:
                    # 1. Short farming question (English) -> establishes conversation_id & RAG sources
                    r1 = client.post(
                        "/api/chat",
                        headers=hdrs,
                        json={"message": "What is the seed rate for Soybean?"},
                    )
                    self.assertEqual(r1.status_code, 200, r1.text)
                    b1 = r1.json()
                    self.assertIn("25-30 kg per acre", b1["content"])
                    self.assertEqual(b1["source"], "gemini")
                    self.assertTrue(b1["used_fallback"])
                    self.assertTrue(b1["sources"])
                    conv_id = b1["conversation_id"]
                    self.assertTrue(conv_id)

                    # 2. Follow-up question with prior conversation history & conversation_id
                    r2 = client.post(
                        "/api/chat",
                        headers=hdrs,
                        json={
                            "message": "What herbicide should I use right after sowing?",
                            "conversation_id": conv_id,
                            "history": [
                                {"role": "user", "content": "What is the seed rate for Soybean?"},
                                {"role": "assistant", "content": b1["content"]},
                            ],
                        },
                    )
                    self.assertEqual(r2.status_code, 200, r2.text)
                    b2 = r2.json()
                    self.assertEqual(b2["conversation_id"], conv_id)
                    self.assertIn("pendimethalin", b2["content"].lower())
                    # Verify conversation history was actually forwarded to Gemini
                    gemini_follow_payload = next(
                        c["json"] for c in reversed(captured_calls) if "generativelanguage.googleapis.com" in c["url"]
                    )
                    self.assertGreaterEqual(len(gemini_follow_payload["contents"]), 3)

                    # 3. Detailed crop-management question via SSE stream endpoint
                    r3 = client.post(
                        "/api/chat/stream",
                        headers=hdrs,
                        json={"message": "Give a detailed crop management schedule for Soybean from sowing to harvest."},
                    )
                    self.assertEqual(r3.status_code, 200)
                    self.assertIn("Detailed Soybean Schedule", r3.text)
                    self.assertIn('"done": true', r3.text)

                    # 4. Hindi farming question (explicit Gemini model)
                    r4 = client.post(
                        "/api/chat",
                        headers=hdrs,
                        json={
                            "message": "सोयाबीन की बुवाई कब करें?",
                            "model": "gemini:gemini-3.5-flash-lite",
                            "language": "Hindi",
                        },
                    )
                    self.assertEqual(r4.status_code, 200, r4.text)
                    b4 = r4.json()
                    self.assertEqual(b4["language"], "Hindi")
                    self.assertIn("सोयाबीन", b4["content"])
                finally:
                    db_mod.reset_engine_cache()

    def test_gemini_503_immediate_cloudflare_fallback_with_rag_history_and_hindi(self):
        import tempfile
        import database as db_mod
        from routers import chat as chat_router

        cf_payloads: List[Dict[str, Any]] = []
        gemini_calls = {"count": 0}

        class _Gemini503CloudflareOkClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, **kwargs):
                payload = kwargs.get("json") or {}
                if "generativelanguage.googleapis.com" in url:
                    gemini_calls["count"] += 1
                    return _FakeAsyncStreamResponse(
                        503,
                        [],
                        body_text='{"error":{"message":"This model is currently experiencing high demand."}}',
                    )
                if "api.cloudflare.com" in url:
                    cf_payloads.append(payload)
                    msgs = payload.get("messages") or []
                    sys_txt = str(msgs[0].get("content") or "") if msgs else ""
                    last_user = str(msgs[-1].get("content") or "") if msgs else ""
                    if "सोयाबीन" in last_user or "Hindi" in sys_txt:
                        reply = "सोयाबीन के लिए संतुलित उर्वरक और समय पर निराई-गुड़ाई करें।"
                    elif len(msgs) > 2:
                        reply = "Follow-up confirmed on Cloudflare fallback using prior conversation context."
                    else:
                        reply = "Cloudflare Gemma 4 fallback succeeded with RAG context."
                    return _FakeAsyncStreamResponse(
                        200,
                        [
                            f'data: {json.dumps({"choices": [{"delta": {"content": reply}}]}, ensure_ascii=False)}',
                            "data: [DONE]",
                        ],
                    )
                raise AssertionError(f"Unexpected URL: {url}")

        client = TestClient(app_main.app)
        hdrs = {"X-Chat-Client-Id": "test-client-gemini503-cf-fallback"}

        with tempfile.TemporaryDirectory() as tmpdir:
            db_url = f"sqlite:///{Path(tmpdir) / 'gemini503_fb.db'}"
            with (
                _cloud_env({"DATABASE_URL": db_url}),
                mock.patch.object(chat_router, "DATA_DIR", Path(tmpdir)),
                mock.patch.object(chat_router, "search_relevant_images", new=mock.AsyncMock(return_value=[])),
                mock.patch("httpx.AsyncClient", _Gemini503CloudflareOkClient),
            ):
                db_mod.reset_engine_cache()
                db_mod.init_db_schema()
                try:
                    # 1. Explicit Gemini 3.8 Flash returns 503 -> zero retries -> immediate Cloudflare fallback (English + RAG)
                    r1 = client.post(
                        "/api/chat",
                        headers=hdrs,
                        json={"message": "What is ideal sowing spacing for Soybean?", "model": "gemini:gemini-3.8-flash"},
                    )
                    self.assertEqual(r1.status_code, 200, r1.text)
                    b1 = r1.json()
                    self.assertEqual(gemini_calls["count"], 1)
                    self.assertEqual(b1["source"], "cloudflare")
                    self.assertEqual(b1["model"], "@cf/google/gemma-4-26b-a4b-it")
                    self.assertTrue(b1["used_fallback"])
                    self.assertEqual(b1["primary_provider"], "gemini")
                    self.assertTrue(b1["sources"])
                    self.assertIn("VERIFIED AGROTECH CONTEXT", cf_payloads[-1]["messages"][0]["content"])

                    # 2. Follow-up streaming query preserves conversation history & falls back cleanly
                    r2 = client.post(
                        "/api/chat/stream",
                        headers=hdrs,
                        json={
                            "message": "What about basal fertilizer alongside that?",
                            "model": "gemini:gemini-3.8-flash",
                            "conversation_id": b1["conversation_id"],
                            "history": [
                                {"role": "user", "content": "What is ideal sowing spacing for Soybean?"},
                                {"role": "assistant", "content": b1["content"]},
                            ],
                        },
                    )
                    self.assertEqual(r2.status_code, 200)
                    self.assertIn("Follow-up confirmed on Cloudflare fallback", r2.text)
                    self.assertGreaterEqual(len(cf_payloads[-1]["messages"]), 4)
                    self.assertEqual(gemini_calls["count"], 2)

                    # 3. Hindi query with Gemini 503 preserves Hindi language instruction on Cloudflare fallback
                    r3 = client.post(
                        "/api/chat",
                        headers=hdrs,
                        json={
                            "message": "सोयाबीन की फसल में खाद कब डालें?",
                            "model": "gemini:gemini-3.8-flash",
                            "language": "Hindi",
                        },
                    )
                    self.assertEqual(r3.status_code, 200, r3.text)
                    b3 = r3.json()
                    self.assertEqual(b3["language"], "Hindi")
                    self.assertEqual(b3["source"], "cloudflare")
                    self.assertTrue(b3["used_fallback"])
                    self.assertIn("सोयाबीन", b3["content"])
                    self.assertIn("Hindi", cf_payloads[-1]["messages"][0]["content"])
                    self.assertEqual(gemini_calls["count"], 3)
                finally:
                    db_mod.reset_engine_cache()


if __name__ == "__main__":
    unittest.main()
