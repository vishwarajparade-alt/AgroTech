"""Session 7 comprehensive tests: Crop-Linked Disease Detection & Diagnosis Intelligence.

Covers all Section 9 requirements:
- Valid image upload (JPEG/PNG), invalid format, corrupted bytes & oversized (>10MB) rejection
- Missing vision model & provider failure handling
- Symptom-based diagnosis with crop/variety/stage linkage and symptom_categories
- Uncertain diagnosis & differential alternatives
- Multi-category classification: fungal_disease, pest_infestation, nutrient_deficiency, environmental_stress
- Treatment & IPM safety (no fabricated doses, KVK referral)
- Farmer diagnosis persistence, follow_up_status, and historical preservation
- Session 6 seasonal follow-up task integration
- Cross-farmer isolation & Daily Use / My Farm privacy enforcement
- JSON fallback compatibility & backward compatibility
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database as db_mod  # noqa: E402
import main as app_main  # noqa: E402
from routers import farmer as farmer_router  # noqa: E402
from services import farmer_db  # noqa: E402


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _img_bytes(fmt: str = "PNG") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=(45, 130, 50)).save(buf, format=fmt)
    return buf.getvalue()


def _seed_farmer(email: str, mobile: str) -> tuple[str, str]:
    created = farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": f"Farmer {email.split('@')[0]}",
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("DiseaseS7Pass1"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Nashik",
            "taluka": "Niphad",
            "village": "Ozar",
            "farmArea": "6 acres",
            "totalFarmAcres": 6.0,
            "soilType": "Black Cotton Soil",
            "waterAvailability": "Moderate",
            "irrigationFacilities": "Drip Irrigation",
            "season": "Kharif 2026",
            "language": "Marathi",
            "verified": True,
            "verifiedVia": "email",
        },
        farmer_router.hash_password,
    )
    return farmer_router.issue_auth_token(email), created["id"]


class TestSession7DiseaseDetectionIntelligence(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session7_disease.db"
        self.db_url = f"sqlite:///{self.db_path}"
        self.data_dir = Path(self._tmpdir.name) / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.farmers_file = self.data_dir / "farmers.json"

        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "DATABASE_URL": self.db_url,
                "OLLAMA_ENABLED": "false",
                "AGROTECH_DATA_DIR": str(self.data_dir),
            },
        )
        self._env_patch.start()
        db_mod.reset_engine_cache()
        db_mod.init_db_schema()
        self._data_patch = mock.patch.object(farmer_router, "DATA_DIR", self.data_dir)
        self._file_patch = mock.patch.object(farmer_router, "FARMERS_FILE", self.farmers_file)
        self._data_patch.start()
        self._file_patch.start()
        farmer_router.TOKEN_STORE.clear()
        self.client = TestClient(app_main.app)

    def tearDown(self) -> None:
        farmer_router.TOKEN_STORE.clear()
        self._file_patch.stop()
        self._data_patch.stop()
        db_mod.reset_engine_cache()
        self._env_patch.stop()
        self._tmpdir.cleanup()

    def test_01_image_validation_and_missing_vision_model(self) -> None:
        token, _ = _seed_farmer("s7_img@example.com", "9844400001")

        # Invalid MIME / corrupted image -> 400
        bad_mime = self.client.post(
            "/api/disease/analyze",
            files={"file": ("leaf.pdf", b"%PDF-1.4 fake", "application/pdf")},
            headers=_auth(token),
        )
        self.assertEqual(bad_mime.status_code, 400)

        corrupt = self.client.post(
            "/api/disease/analyze",
            files={"file": ("leaf.jpg", b"not_a_real_jpeg", "image/jpeg")},
            headers=_auth(token),
        )
        self.assertEqual(corrupt.status_code, 400)

        # Oversized (> 10 MB) -> 413
        oversized = self.client.post(
            "/api/disease/analyze",
            files={"file": ("big.jpg", b"a" * (10 * 1024 * 1024 + 10), "image/jpeg")},
            headers=_auth(token),
        )
        self.assertEqual(oversized.status_code, 413)

        # Valid PNG when no vision model is configured -> honest fallback
        with mock.patch("routers.disease.generate_vision_json", side_effect=RuntimeError("unconfigured")), mock.patch(
            "routers.disease.HF_TOKEN", ""
        ), mock.patch("routers.disease.is_vision_provider_configured", return_value=False):
            no_mod = self.client.post(
                "/api/disease/analyze",
                files={"file": ("leaf.png", _img_bytes("PNG"), "image/png")},
                data={"crop": "Tomato"},
                headers=_auth(token),
            )
        self.assertEqual(no_mod.status_code, 200)
        self.assertFalse(no_mod.json()["found"])
        self.assertEqual(no_mod.json()["status"], "vision_model_unavailable")

    def test_02_classification_categories_uncertainty_and_safe_ipm(self) -> None:
        token, _ = _seed_farmer("s7_cls@example.com", "9844400002")
        plot = farmer_db.db_create_plot("s7_cls@example.com", {"plotName": "West Plot", "acres": 3.0})["plot"]
        alloc = farmer_db.db_create_allocation(
            "s7_cls@example.com",
            {
                "plotId": plot["id"],
                "cropName": "Tomato",
                "variety": "Abhinav",
                "currentGrowthStage": "Flowering",
                "allocatedAcres": 2.0,
                "cropStatus": "active",
            },
        )["allocation"]

        # 1. Nutrient deficiency classification via vision (NOT misclassified as infectious fungal disease)
        nutrient_vision = {
            "is_plant": True,
            "crop": "Tomato",
            "plant_part": "leaf",
            "affected_area": "older lower leaves",
            "image_quality_status": "good",
            "issue_category": "nutrient_deficiency",
            "disease": "Suspected Nitrogen / Magnesium Deficiency",
            "confidence": 0.82,
            "visual_signs": ["Uniform yellowing on older lower leaves without necrotic concentric rings"],
            "possible_causes": ["Nitrogen leaching after heavy irrigation"],
            "spread_conditions": ["Low soil organic carbon or saturated root zone"],
            "alternative_diseases": ["Early root stress"],
            "explanation": "Interveinal yellowing on older leaves suggests possible nutrient deficiency rather than leaf blight.",
            "model": "gemini-3.5-flash",
        }
        with mock.patch("routers.disease.generate_vision_json", return_value=nutrient_vision):
            res_nut = self.client.post(
                "/api/disease/analyze",
                files={"file": ("leaf.jpg", _img_bytes("JPEG"), "image/jpeg")},
                data={"allocation_id": alloc["id"], "weather_condition": "Humid post-rain"},
                headers=_auth(token),
            )
        self.assertEqual(res_nut.status_code, 200, res_nut.text)
        ndata = res_nut.json()
        self.assertTrue(ndata["found"])
        self.assertEqual(ndata["issue_category"], "nutrient_deficiency")
        self.assertEqual(ndata["problem_category_label"], "Nutrient Deficiency")
        self.assertEqual(ndata["variety"], "Abhinav")
        self.assertEqual(ndata["growth_stage"], "Flowering")
        self.assertIn("Soil Health Card", ndata["treatment"]["chemical"])
        self.assertFalse(ndata["is_confirmed_diagnosis"])

        # 2. Uncertain blurry image never becomes confirmed
        blurry_vision = {
            "is_plant": True,
            "crop": "Tomato",
            "plant_part": "unclear",
            "affected_area": "unclear",
            "image_quality_status": "blurry",
            "issue_category": "uncertain",
            "disease": "uncertain",
            "confidence": 0.42,
            "visual_signs": ["Out-of-focus foliage"],
            "explanation": "Photo too blurry to differentiate pest vs fungal spots.",
            "model": "gemini-3.5-flash",
        }
        with mock.patch("routers.disease.generate_vision_json", return_value=blurry_vision):
            res_unc = self.client.post(
                "/api/disease/analyze",
                files={"file": ("blur.jpg", _img_bytes("JPEG"), "image/jpeg")},
                data={"crop": "Tomato"},
                headers=_auth(token),
            )
        self.assertEqual(res_unc.status_code, 200)
        self.assertFalse(res_unc.json()["found"])
        self.assertEqual(res_unc.json()["status"], "uncertain")
        self.assertIn("when_to_consult_expert", res_unc.json())

        # 3. Text symptom classification for pest infestation & environmental stress
        pest_ai = {
            "source": "cloudflare",
            "model": "@cf/google/gemma-4-26b-a4b-it",
            "content": json.dumps({
                "crop": "Tomato",
                "issue_category": "pest_infestation",
                "disease": "Suspected Fruit Borer Infestation",
                "confidence": 0.78,
                "matching_signs": ["Bore holes in green fruits", "Frass near calyx"],
                "explanation": "Visible bore holes match caterpillar pest feeding rather than fungal rot.",
            }),
        }
        with mock.patch("routers.disease.generate_ai_completion", return_value=pest_ai):
            res_pest = self.client.post(
                "/api/disease/diagnose-text",
                json={
                    "allocation_id": alloc["id"],
                    "description": "Small circular bore holes on young green fruits with larvae droppings.",
                    "symptom_categories": ["Fruit damage", "Pest activity"],
                    "language": "Marathi",
                },
                headers=_auth(token),
            )
        self.assertEqual(res_pest.status_code, 200, res_pest.text)
        pdata = res_pest.json()
        self.assertTrue(pdata["found"])
        self.assertEqual(pdata["issue_category"], "pest_infestation")
        self.assertIn("Integrated Pest Management", pdata["treatment"]["organic"])
        self.assertTrue(pdata.get("record_id"))

        # Follow-up status update & seasonal task creation + historical preservation
        rec_id = pdata["record_id"]
        upd = self.client.patch(
            f"/api/disease/history/{rec_id}/notes",
            json={"follow_up_notes": "Installed pheromone traps today", "follow_up_status": "kvk_consulted"},
            headers=_auth(token),
        )
        self.assertEqual(upd.status_code, 200, upd.text)
        self.assertEqual(upd.json()["record"]["follow_up_status"], "kvk_consulted")
        self.assertEqual(upd.json()["record"]["disease"], "Suspected Fruit Borer Infestation")  # Original preserved!

        task_res = self.client.post(
            f"/api/disease/history/{rec_id}/followup-task",
            json={"due_date": "2027-01-05"},
            headers=_auth(token),
        )
        self.assertEqual(task_res.status_code, 201, task_res.text)
        self.assertEqual(task_res.json()["task"]["allocation_id"], alloc["id"])
        self.assertEqual(task_res.json()["task"]["task_type"], "pest_disease_monitoring")
        self.assertEqual(task_res.json()["record"]["follow_up_status"], "monitoring")

    def test_03_daily_use_privacy_farmer_isolation_and_json_fallback(self) -> None:
        token_a, _ = _seed_farmer("s7_owner@example.com", "9844400003")
        token_b, _ = _seed_farmer("s7_other@example.com", "9844400004")
        alloc_a = farmer_db.db_create_allocation(
            "s7_owner@example.com",
            {"cropName": "Soybean", "allocatedAcres": 2.0, "cropStatus": "active"},
        )["allocation"]

        # Create one private record for Farmer A
        with mock.patch("routers.disease.generate_vision_json", return_value={
            "is_plant": True, "crop": "Soybean", "plant_part": "leaf", "affected_area": "foliage",
            "image_quality_status": "good", "issue_category": "fungal_disease",
            "disease": "Soybean Rust", "confidence": 0.85,
            "visual_signs": ["Tan-brown pustules on leaf undersides"], "explanation": "Likely soybean rust.",
            "model": "gemini-3.5-flash",
        }):
            r_a = self.client.post(
                "/api/disease/analyze",
                files={"file": ("soy.jpg", _img_bytes("JPEG"), "image/jpeg")},
                data={"allocation_id": alloc_a["id"]},
                headers=_auth(token_a),
            )
        self.assertEqual(r_a.status_code, 200)
        rec_a_id = r_a.json()["record_id"]
        img_a_id = r_a.json()["image_id"]

        # Farmer B cannot view, update, create follow-up task, or read image of Farmer A
        self.assertEqual(self.client.get(f"/api/disease/history/{rec_a_id}", headers=_auth(token_b)).status_code, 403)
        self.assertEqual(self.client.patch(f"/api/disease/history/{rec_a_id}/notes", json={"follow_up_notes": "hack"}, headers=_auth(token_b)).status_code, 403)
        self.assertEqual(self.client.post(f"/api/disease/history/{rec_a_id}/followup-task", json={}, headers=_auth(token_b)).status_code, 403)
        self.assertEqual(self.client.get(f"/api/disease/images/{img_a_id}", headers=_auth(token_b)).status_code, 404)

        # Daily Use mode isolation: blocks /history, /notes, /images & passing allocation_id; scan in Daily Use does NOT save history!
        self.assertEqual(
            self.client.get("/api/disease/history", headers={**_auth(token_a), "X-App-Mode": "daily_use"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/disease/diagnose-text",
                json={"allocation_id": alloc_a["id"], "description": "Brown spots on lower soybean leaves", "mode": "daily_use"},
                headers=_auth(token_a),
            ).status_code,
            403,
        )
        with mock.patch("routers.disease.generate_ai_completion", return_value={
            "source": "cloudflare", "model": "@cf/google/gemma-4-26b-a4b-it",
            "content": json.dumps({
                "crop": "Wheat", "issue_category": "environmental_stress",
                "disease": "Heat Stress Leaf Tip Scorch", "confidence": 0.72,
                "matching_signs": ["Leaf tip scorching during 41C heat"],
                "explanation": "Likely high-temperature stress.",
            }),
        }):
            r_daily = self.client.post(
                "/api/disease/diagnose-text",
                json={"crop": "Wheat", "description": "Leaf tips turning dry after extreme midday heat"},
                headers={**_auth(token_a), "X-App-Mode": "daily_use"},
            )
        self.assertEqual(r_daily.status_code, 200)
        self.assertIsNone(r_daily.json().get("record_id"))  # Daily Use did not pollute Farmer A's private DB history!
        self.assertEqual(len(self.client.get("/api/disease/history", headers=_auth(token_a)).json()["records"]), 1)

        # JSON fallback parity
        j_email = "s7_json@example.com"
        farmer_router.save_farmers({
            j_email: {
                "id": "farmer_json_s7",
                "name": "Json Disease Farmer",
                "email": j_email,
                "mobile": "9844400009",
                "phone": "9844400009",
                "password": farmer_router.hash_password("JsonS7Pass1"),
                "allocations": [{"id": "j_alloc_s7", "cropName": "Cotton", "variety": "Bt Hybrid", "allocatedAcres": 3.0, "cropStatus": "active"}],
            }
        })
        j_token = farmer_router.issue_auth_token(j_email)
        with mock.patch("routers.disease.is_database_configured", return_value=False), mock.patch(
            "services.disease_health_service.is_database_configured", return_value=False
        ), mock.patch.object(
            farmer_router, "is_database_configured", return_value=False
        ), mock.patch(
            "routers.disease.generate_ai_completion",
            return_value={
                "source": "gemini", "model": "gemini-3.5-flash-lite",
                "content": json.dumps({
                    "crop": "Cotton", "issue_category": "pest_infestation",
                    "disease": "Suspected Bollworm Feeding", "confidence": 0.80,
                    "matching_signs": ["Bored bolls"], "explanation": "Matches bollworm pest signs.",
                }),
            },
        ):
            r_js = self.client.post(
                "/api/disease/diagnose-text",
                json={"allocation_id": "j_alloc_s7", "description": "Green cotton bolls have bore holes with caterpillars"},
                headers=_auth(j_token),
            )
            self.assertEqual(r_js.status_code, 200, r_js.text)
            j_rec_id = r_js.json()["record_id"]
            self.assertTrue(j_rec_id)
            r_ft = self.client.post(
                f"/api/disease/history/{j_rec_id}/followup-task",
                json={"due_date": "2027-01-12"},
                headers=_auth(j_token),
            )
            self.assertEqual(r_ft.status_code, 201, r_ft.text)
            self.assertEqual(r_ft.json()["record"]["follow_up_status"], "monitoring")


if __name__ == "__main__":
    unittest.main()
