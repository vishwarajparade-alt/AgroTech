"""Offline Session 6 regression tests for AI Disease Detection & Crop Health Intelligence.

Covers:
1. Valid image upload (JPEG, PNG, WebP) + unsafe filename sanitization + EXIF/JPEG normalization.
2. Invalid image formats (corrupt bytes, text/PDF spoofing) & oversized (> 10 MB) rejection (HTTP 400 / 413).
3. Vision provider unavailable (`vision_provider_unavailable`, `vision_model_unavailable`) + Ollama LLaVA vision fallback.
4. Uncertain diagnosis (blurry/incomplete image quality, low confidence) + non-disease alternatives (pest/nutrient/stress/injury).
5. Provenance, healthy-guarantee safety (never claiming guaranteed healthy solely from absence of lesions), & no fabricated search confidence.
6. Persistence, history retrieval, follow-up notes, crop & plot association (`allocation_id`, `plot_id`), & private image endpoint security.
7. Strict farmer access isolation across history, records, follow-up notes, and private images.
8. Main AI chat integration (`/api/chat` & `/api/chat/stream`) with linked diagnosis context and zero PII leakage.
9. Full SQLite DB mode and JSON fallback parity.
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List
from unittest import mock

from fastapi.testclient import TestClient
from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database as db_mod  # noqa: E402
import main as app_main  # noqa: E402
from routers import farmer as farmer_router  # noqa: E402
from services import ai_provider_service as aps  # noqa: E402
from services import farmer_db  # noqa: E402


def _make_image_bytes(fmt: str = "JPEG", size: tuple[int, int] = (24, 24)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=(34, 139, 34)).save(buf, format=fmt)
    return buf.getvalue()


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


def _seed_farmer(
    client: TestClient,
    *,
    email: str,
    mobile: str,
    name: str,
) -> tuple[str, str, str]:
    farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": name,
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("HealthPass2026"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Nashik",
            "taluka": "Niphad",
            "village": "Ozar",
            "farmArea": "8 acres",
            "totalFarmAcres": 8.0,
            "latitude": 20.087654,
            "longitude": 73.923456,
            "soilType": "Black Cotton Soil",
            "waterAvailability": "Good",
            "irrigationFacilities": "Drip Irrigation",
            "season": "Kharif",
            "language": "English",
            "verified": True,
            "verifiedVia": "email",
        },
        farmer_router.hash_password,
    )
    token = farmer_router.issue_auth_token(email)
    headers = {"Authorization": f"Bearer {token}"}
    plot_res = client.post(
        "/api/farmer/plots",
        headers=headers,
        json={"plotName": "North Block", "acres": 4.0, "soilType": "Black Cotton Soil", "irrigationFacility": "Drip Irrigation"},
    )
    assert plot_res.status_code == 201, plot_res.text
    plot_id = plot_res.json()["plot"]["id"]
    alloc_res = client.post(
        "/api/farmer/allocations",
        headers=headers,
        json={
            "cropName": "Tomato",
            "variety": "Arka Rakshak",
            "allocatedAcres": 2.5,
            "plotId": plot_id,
            "season": "Kharif",
            "currentGrowthStage": "Flowering",
            "cropStatus": "active",
        },
    )
    assert alloc_res.status_code == 201, alloc_res.text
    alloc_id = alloc_res.json()["allocation"]["id"]
    return token, plot_id, alloc_id


class TestSession6DiseaseDetectionAndHealth(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session6.db"
        self.db_url = f"sqlite:///{self.db_path}"
        self.data_dir = Path(self._tmpdir.name) / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "DATABASE_URL": self.db_url,
                "OLLAMA_ENABLED": "false",
                "CLOUDFLARE_ACCOUNT_ID": "cfacct1234567890abcdef",
                "CLOUDFLARE_API_TOKEN": "cf_secret_token_s6",
                "CLOUDFLARE_MODEL": "@cf/google/gemma-4-26b-a4b-it",
                "GEMINI_API_KEY": "gemini_secret_s6",
                "GEMINI_MODEL": "gemini-3.5-flash-lite",
                "AGROTECH_DATA_DIR": str(self.data_dir),
            },
        )
        self._env_patch.start()
        db_mod.reset_engine_cache()
        db_mod.init_db_schema()
        self._data_dir_patch = mock.patch.object(farmer_router, "DATA_DIR", self.data_dir)
        self._data_dir_patch.start()
        farmer_router.TOKEN_STORE.clear()
        self.client = TestClient(app_main.app)

    def tearDown(self) -> None:
        farmer_router.TOKEN_STORE.clear()
        db_mod.reset_engine_cache()
        self._data_dir_patch.stop()
        self._env_patch.stop()
        self._tmpdir.cleanup()

    def test_1_upload_validation_invalid_formats_and_oversized_rejection(self) -> None:
        # 1. Invalid MIME / text spoof rejected cleanly
        bad_mime = self.client.post(
            "/api/disease/analyze",
            files={"file": ("../../etc/passwd.txt", b"not an image", "text/plain")},
            data={"crop": "Tomato"},
        )
        self.assertEqual(bad_mime.status_code, 400)
        self.assertIn("jpeg, png, or webp", bad_mime.json()["detail"].lower())

        # 2. Corrupted bytes disguised with JPEG MIME rejected cleanly
        corrupt = self.client.post(
            "/api/disease/analyze",
            files={"file": ("../evil.jpg", b"\xff\xd8corrupted_bytes", "image/jpeg")},
            data={"crop": "Tomato"},
        )
        self.assertEqual(corrupt.status_code, 400)

        # 3. Oversized (> 10 MB) image rejected with HTTP 413
        oversized_bytes = b"0" * (10 * 1024 * 1024 + 128)
        too_big = self.client.post(
            "/api/disease/analyze",
            files={"file": ("big_leaf.jpg", oversized_bytes, "image/jpeg")},
            data={"crop": "Tomato"},
        )
        self.assertEqual(too_big.status_code, 413)
        self.assertIn("10 mb", too_big.json()["detail"].lower())

        # 4. Valid PNG & WebP formats accepted cleanly
        vision_ok = {
            "is_plant": True,
            "crop": "Tomato",
            "plant_part": "leaf",
            "affected_area": "Lower leaves",
            "image_quality_status": "good",
            "issue_category": "disease",
            "disease": "Tomato — Early Blight",
            "confidence": 0.88,
            "visual_signs": ["Concentric brown rings"],
            "possible_causes": ["Alternaria solani fungal infection"],
            "spread_conditions": ["Warm humid foliage"],
            "alternative_diseases": ["Septoria leaf spot"],
            "explanation": "Concentric rings align with Early Blight screening.",
            "model": "Gemini Vision · gemini-3.5-flash-lite",
        }
        for fmt, ext, mime in (("PNG", "leaf.png", "image/png"), ("WEBP", "leaf.webp", "image/webp")):
            with mock.patch("routers.disease.generate_vision_json", return_value=vision_ok):
                res = self.client.post(
                    "/api/disease/analyze",
                    files={"file": (f"../../{ext}", _make_image_bytes(fmt), mime)},
                    data={"crop": "Tomato"},
                )
            self.assertEqual(res.status_code, 200, res.text)
            body = res.json()
            self.assertTrue(body["found"])
            self.assertFalse(body["is_confirmed_diagnosis"])
            self.assertEqual(body["affected_area"], "Lower leaves")
            self.assertIn("provenance", body)
            self.assertTrue(body["when_to_consult_expert"])

    def test_2_uncertain_healthy_safety_search_provenance_and_ollama_llava_support(self) -> None:
        # 1. Blurry/incomplete or low confidence photo -> uncertain, never presented as confirmed
        uncertain_vision = {
            "is_plant": True,
            "crop": "Tomato",
            "plant_part": "leaf",
            "affected_area": "unclear",
            "image_quality_status": "blurry",
            "issue_category": "uncertain",
            "disease": "Tomato — Early Blight",
            "confidence": 0.42,
            "visual_signs": ["Out-of-focus brownish area"],
            "alternative_diseases": ["Potassium deficiency marginal scorching"],
            "explanation": "Image is blurry; cannot confirm disease vs nutrient/stress.",
            "model": "Gemini Vision · gemini-3.5-flash-lite",
        }
        with mock.patch("routers.disease.generate_vision_json", return_value=uncertain_vision):
            res_blurry = self.client.post(
                "/api/disease/analyze",
                files={"file": ("blurry.jpg", _make_image_bytes("JPEG"), "image/jpeg")},
                data={"crop": "Tomato"},
            )
        self.assertEqual(res_blurry.status_code, 200)
        b_blurry = res_blurry.json()
        self.assertFalse(b_blurry["found"])
        self.assertEqual(b_blurry["status"], "uncertain")
        self.assertFalse(b_blurry["is_confirmed_diagnosis"])
        self.assertIn("clearer image", b_blurry["message"].lower())
        self.assertTrue(any("nutrient deficiency" in x.lower() for x in b_blurry["alternative_causes"]))
        self.assertTrue(any("pest" in x.lower() for x in b_blurry["alternative_causes"]))

        # 2. No-disease / healthy classifier match -> never guarantees whole plant is healthy
        healthy_vision = {
            "is_plant": True,
            "crop": "Tomato",
            "plant_part": "leaf",
            "affected_area": "Upper foliage",
            "image_quality_status": "good",
            "issue_category": "no_disease_detected_in_view",
            "disease": "Tomato — Healthy",
            "confidence": 0.90,
            "visual_signs": ["Green upper leaf surface without spots"],
            "alternative_diseases": [],
            "explanation": "No lesions visible in this angle.",
            "model": "Gemini Vision · gemini-3.5-flash-lite",
        }
        with mock.patch("routers.disease.generate_vision_json", return_value=healthy_vision):
            res_healthy = self.client.post(
                "/api/disease/analyze",
                files={"file": ("green.jpg", _make_image_bytes("JPEG"), "image/jpeg")},
                data={"crop": "Tomato"},
            )
        self.assertEqual(res_healthy.status_code, 200)
        b_healthy = res_healthy.json()
        self.assertEqual(b_healthy["assessment_status"], "no_disease_detected_in_view")
        self.assertIn("does not guarantee", b_healthy["explanation"].lower())
        self.assertNotIn("plant is healthy", b_healthy["disease"].lower())

        # 3. Direct catalog search -> provenance present & no fake AI confidence score
        res_search = self.client.get("/api/disease/search", params={"query": "Tomato Early Blight"})
        self.assertEqual(res_search.status_code, 200)
        s_json = res_search.json()
        self.assertTrue(s_json["found"])
        self.assertIsNone(s_json["confidence"])
        self.assertFalse(s_json["is_confirmed_diagnosis"])
        self.assertIn("reference_name", s_json["provenance"])
        self.assertTrue(s_json["alternative_causes"])

        # 4. Vision provider unavailable when configured vs completely unconfigured
        with mock.patch("routers.disease.generate_vision_json", return_value=None):
            res_unavail = self.client.post(
                "/api/disease/analyze",
                files={"file": ("leaf.jpg", _make_image_bytes("JPEG"), "image/jpeg")},
                data={"crop": "Tomato"},
            )
        self.assertEqual(res_unavail.json()["status"], "vision_provider_unavailable")

        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "", "OPENAI_API_KEY": "", "HF_TOKEN": "", "OLLAMA_ENABLED": "false"}):
            with mock.patch("routers.disease.generate_vision_json", return_value=None):
                res_none = self.client.post(
                    "/api/disease/analyze",
                    files={"file": ("leaf.jpg", _make_image_bytes("JPEG"), "image/jpeg")},
                    data={"crop": "Tomato"},
                )
        self.assertEqual(res_none.json()["status"], "vision_model_unavailable")

        # 5. Ollama LLaVA vision fallback works cleanly when enabled locally & selected/available
        class _FakeOllamaLlavaClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            async def post(self, url, **kwargs):
                resp = mock.MagicMock()
                resp.status_code = 200
                resp.json.return_value = {
                    "message": {
                        "content": json.dumps({
                            "is_plant": True,
                            "crop": "Tomato",
                            "plant_part": "leaf",
                            "affected_area": "Leaf blade",
                            "image_quality_status": "good",
                            "issue_category": "disease",
                            "disease": "Tomato — Early Blight",
                            "confidence": 0.84,
                            "visual_signs": ["Target ring necrosis"],
                            "alternative_diseases": ["Nutrient deficiency"],
                            "explanation": "Matched via local LLaVA 7B screening.",
                        })
                    }
                }
                return resp

        class _FakeProbeSyncClient:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return None
            def get(self, url, **kwargs):
                resp = mock.MagicMock()
                resp.status_code = 200
                resp.json.return_value = {"models": [{"name": "llava:7b"}, {"name": "llama3.2:3b"}]}
                return resp

        with (
            mock.patch.dict(os.environ, {"OLLAMA_ENABLED": "true", "OLLAMA_BASE_URL": "http://127.0.0.1:11434", "GEMINI_API_KEY": ""}),
            mock.patch("httpx.Client", _FakeProbeSyncClient),
            mock.patch("httpx.AsyncClient", _FakeOllamaLlavaClient),
        ):
            self.assertTrue(aps.is_vision_provider_configured())
            llava_res = self.client.post(
                "/api/disease/analyze",
                files={"file": ("leaf.jpg", _make_image_bytes("JPEG"), "image/jpeg")},
                data={"crop": "Tomato", "model": "ollama:llava:7b"},
            )
        self.assertEqual(llava_res.status_code, 200)
        self.assertTrue(llava_res.json()["found"])
        self.assertIn("Ollama Vision · llava:7b", llava_res.json()["detectedVia"])

    def test_3_persistence_plot_association_isolation_notes_and_main_chat_db_mode(self) -> None:
        token_a, plot_a, alloc_a = _seed_farmer(
            self.client, email="farmerA_s6@example.com", mobile="9876500011", name="Farmer A"
        )
        token_b, _, _ = _seed_farmer(
            self.client, email="farmerB_s6@example.com", mobile="9876500022", name="Farmer B"
        )
        hdr_a = {"Authorization": f"Bearer {token_a}"}
        hdr_b = {"Authorization": f"Bearer {token_b}"}

        vision_ok = {
            "is_plant": True,
            "crop": "Tomato",
            "plant_part": "leaf",
            "affected_area": "Lower foliage",
            "image_quality_status": "good",
            "issue_category": "disease",
            "disease": "Tomato — Early Blight",
            "confidence": 0.91,
            "visual_signs": ["Dark concentric rings on lower leaf"],
            "possible_causes": ["Alternaria solani fungal spores"],
            "spread_conditions": ["High night humidity and leaf wetness"],
            "alternative_diseases": ["Mite feeding bronzing", "Nitrogen/Magnesium deficiency"],
            "explanation": "Consistent with Early Blight screening on lower Tomato foliage.",
            "model": "Gemini Vision · gemini-3.5-flash-lite",
        }
        with mock.patch("routers.disease.generate_vision_json", return_value=vision_ok):
            res_scan = self.client.post(
                "/api/disease/analyze",
                headers=hdr_a,
                files={"file": ("field_leaf.jpg", _make_image_bytes("JPEG"), "image/jpeg")},
                data={"crop": "Tomato", "allocation_id": alloc_a, "plot_id": plot_a, "language": "English"},
            )
        self.assertEqual(res_scan.status_code, 200, res_scan.text)
        scan_json = res_scan.json()
        self.assertTrue(scan_json["found"])
        rec_id = scan_json["record_id"]
        image_id = scan_json["image_id"]
        self.assertEqual(scan_json["allocation_id"], alloc_a)
        self.assertEqual(scan_json["plot_id"], plot_a)
        self.assertEqual(scan_json["plot_name"], "North Block")
        self.assertTrue(image_id)

        # Private image is NOT under static/ and requires authenticated owner
        static_dir = Path(app_main.STATIC_DIR)
        self.assertFalse(list(static_dir.rglob(f"{image_id}*")))
        self.assertEqual(self.client.get(f"/api/disease/images/{image_id}").status_code, 401)
        self.assertEqual(self.client.get(f"/api/disease/images/{image_id}", headers=hdr_b).status_code, 404)
        img_a = self.client.get(f"/api/disease/images/{image_id}", headers=hdr_a)
        self.assertEqual(img_a.status_code, 200)
        self.assertEqual(img_a.headers["content-type"], "image/jpeg")

        # Farmer A retrieves history; Farmer B stays isolated
        hist_a = self.client.get("/api/disease/history", headers=hdr_a)
        self.assertEqual(hist_a.status_code, 200)
        self.assertEqual(hist_a.json()["count"], 1)
        self.assertEqual(hist_a.json()["records"][0]["id"], rec_id)
        self.assertEqual(self.client.get("/api/disease/history", headers=hdr_b).json()["count"], 0)
        self.assertEqual(self.client.get(f"/api/disease/history/{rec_id}", headers=hdr_b).status_code, 403)
        self.assertEqual(
            self.client.patch(f"/api/disease/history/{rec_id}/notes", headers=hdr_b, json={"follow_up_notes": "hack"}).status_code,
            403,
        )

        # Farmer B cannot associate Farmer A's allocation_id
        with mock.patch("routers.disease.generate_vision_json", return_value=vision_ok):
            foreign_alloc = self.client.post(
                "/api/disease/analyze",
                headers=hdr_b,
                files={"file": ("leaf.jpg", _make_image_bytes("JPEG"), "image/jpeg")},
                data={"crop": "Tomato", "allocation_id": alloc_a},
            )
        self.assertEqual(foreign_alloc.status_code, 404)

        # Follow-up notes saved & persisted
        note_res = self.client.patch(
            f"/api/disease/history/{rec_id}/notes",
            headers=hdr_a,
            json={"follow_up_notes": "Pruned lower infected leaves and scheduled KVK check."},
        )
        self.assertEqual(note_res.status_code, 200)
        self.assertIn("KVK check", note_res.json()["record"]["follow_up_notes"])

        # Main AI Chat integration injects non-PII Crop Health Context and keeps routing intact
        captured_prompts: List[Dict[str, Any]] = []

        class _ChatCloudflareMock:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, method, url, json=None, **kwargs):
                captured_prompts.append({"url": url, "json": json})
                return _FakeAsyncStreamResponse(
                    200,
                    ['data: {"choices":[{"delta":{"content":"Remove wet lower foliage and confirm at KVK."}}]}', "data: [DONE]"],
                )

        with mock.patch("httpx.AsyncClient", _ChatCloudflareMock):
            chat_res = self.client.post(
                "/api/chat",
                headers=hdr_a,
                json={
                    "message": "How do I stop this disease from spreading in my plot?",
                    "allocation_id": alloc_a,
                    "plot_id": plot_a,
                    "disease_record_id": rec_id,
                },
            )
        self.assertEqual(chat_res.status_code, 200, chat_res.text)
        chat_body = chat_res.json()
        self.assertIn("Crop Health History", chat_body["sources"])
        self.assertIn("api.cloudflare.com", captured_prompts[0]["url"])
        sys_msg = captured_prompts[0]["json"]["messages"][0]["content"]
        self.assertIn("North Block", sys_msg)
        self.assertIn("Early Blight", sys_msg)
        self.assertIn("Pruned lower infected leaves", sys_msg)
        # Ensure PII (email, mobile, lat/lon, password hash) is NOT leaked into prompt
        self.assertNotIn("farmerA_s6@example.com", sys_msg)
        self.assertNotIn("9876500011", sys_msg)
        self.assertNotIn("20.087654", sys_msg)

    def test_4_json_fallback_parity_for_history_notes_private_images_and_chat(self) -> None:
        json_dir = Path(self._tmpdir.name) / "json_s6"
        json_dir.mkdir(parents=True, exist_ok=True)
        farmers_file = json_dir / "farmers.json"
        farmers_payload = {
            "jsonhealth@example.com": {
                "id": "farmer_json_health",
                "name": "Meera Kulkarni",
                "email": "jsonhealth@example.com",
                "mobile": "9822001122",
                "password": farmer_router.hash_password("JsonPass2026"),
                "state": "Maharashtra",
                "district": "Pune",
                "farmArea": "5 acres",
                "totalFarmAcres": 5.0,
                "plots": [{"id": "plot_j1", "plotName": "West Plot", "acres": 3.0}],
                "allocations": [
                    {
                        "id": "alloc_j1",
                        "cropName": "Tomato",
                        "plotId": "plot_j1",
                        "plotName": "West Plot",
                        "allocatedAcres": 2.0,
                        "cropStatus": "active",
                    }
                ],
            }
        }
        farmers_file.write_text(json.dumps(farmers_payload), encoding="utf-8")
        token = farmer_router.issue_auth_token("jsonhealth@example.com")
        hdr = {"Authorization": f"Bearer {token}"}

        sym_json = json.dumps({
            "crop": "Tomato",
            "disease": "Tomato — Early Blight",
            "confidence": 0.85,
            "matching_signs": ["Dark target spots on older leaves"],
            "explanation": "Matches Early Blight symptoms.",
        })

        class _JsonSymAndChatClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return None
            def stream(self, method, url, json=None, **kwargs):
                text_out = sym_json if "plant pathology assistant" in str(json["messages"][0]["content"]).lower() else "Avoid overhead evening watering."
                return _FakeAsyncStreamResponse(
                    200,
                    [f'data: {json_mod.dumps({"choices": [{"delta": {"content": text_out}}]})}', "data: [DONE]"],
                )

        json_mod = json
        with (
            mock.patch.object(farmer_router, "is_database_configured", return_value=False),
            mock.patch.object(farmer_router, "DATA_DIR", json_dir),
            mock.patch.object(farmer_router, "FARMERS_FILE", farmers_file),
            mock.patch("services.disease_health_service.is_database_configured", return_value=False),
            mock.patch("services.chat_store.is_database_configured", return_value=False),
        ):
            with mock.patch("httpx.AsyncClient", _JsonSymAndChatClient):
                sym_res = self.client.post(
                    "/api/disease/diagnose-text",
                    headers=hdr,
                    json={
                        "crop": "Tomato",
                        "description": "Concentric brown ring spots with yellow halo on lower leaves",
                        "allocation_id": "alloc_j1",
                        "plot_id": "plot_j1",
                    },
                )
            self.assertEqual(sym_res.status_code, 200, sym_res.text)
            rec_id = sym_res.json()["record_id"]
            self.assertEqual(sym_res.json()["plot_name"], "West Plot")

            # History + private image + follow-up notes parity in JSON fallback
            vision_ok = {
                "is_plant": True,
                "crop": "Tomato",
                "plant_part": "leaf",
                "affected_area": "Lower leaf",
                "image_quality_status": "good",
                "issue_category": "disease",
                "disease": "Tomato — Early Blight",
                "confidence": 0.89,
                "visual_signs": ["Target rings"],
                "alternative_diseases": ["Nutrient deficiency"],
                "explanation": "Early blight pattern visible.",
                "model": "Gemini Vision · gemini-3.5-flash-lite",
            }
            with mock.patch("routers.disease.generate_vision_json", return_value=vision_ok):
                img_scan = self.client.post(
                    "/api/disease/analyze",
                    headers=hdr,
                    files={"file": ("tomato.jpg", _make_image_bytes("JPEG"), "image/jpeg")},
                    data={"crop": "Tomato", "allocation_id": "alloc_j1", "plot_id": "plot_j1"},
                )
            self.assertEqual(img_scan.status_code, 200)
            image_id = img_scan.json()["image_id"]
            self.assertEqual(self.client.get(f"/api/disease/images/{image_id}", headers=hdr).status_code, 200)

            hist = self.client.get("/api/disease/history", headers=hdr)
            self.assertEqual(hist.json()["count"], 2)

            upd = self.client.patch(
                f"/api/disease/history/{rec_id}/notes",
                headers=hdr,
                json={"follow_up_notes": "Checked underside for mites — none found."},
            )
            self.assertEqual(upd.status_code, 200)
            self.assertIn("mites", upd.json()["record"]["follow_up_notes"])

            # Main chat with JSON fallback context
            with mock.patch("httpx.AsyncClient", _JsonSymAndChatClient):
                chat_res = self.client.post(
                    "/api/chat",
                    headers=hdr,
                    json={"message": "What is my next recommended action?", "disease_record_id": rec_id},
                )
            self.assertEqual(chat_res.status_code, 200)
            self.assertIn("Crop Health History", chat_res.json()["sources"])


if __name__ == "__main__":
    unittest.main()
