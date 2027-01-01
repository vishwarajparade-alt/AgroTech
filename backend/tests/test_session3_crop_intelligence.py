"""Offline Session 3 regression tests for Farm-Specific Crop Recommendation,
Crop Intelligence provenance, Side-by-Side Crop Comparison, Multi-Plot Crop Plan
Allocation, Farmer Confirmation, and SQLite / JSON Fallback Parity.

Runs strictly against temporary isolated SQLite DB & temp JSON files — never touches
production Aiven MySQL, Render, Vercel, or paid APIs.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database as db_mod  # noqa: E402
import main as app_main  # noqa: E402
from routers import farmer as farmer_router  # noqa: E402
from services import farmer_db  # noqa: E402


def _seed_farmer_with_plots_and_crop(
    *,
    email: str = "s3farmer@example.com",
    mobile: str = "9876511122",
    total_acres: float = 10.0,
) -> tuple[str, dict]:
    created = farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": "Kavita Pawar",
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("CropPass2026"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Nashik",
            "taluka": "Niphad",
            "village": "Pimpalgaon",
            "farmArea": f"{total_acres} acres",
            "totalFarmAcres": total_acres,
            "latitude": 20.165,
            "longitude": 73.987,
            "locationPermissionStatus": "granted",
            "locationSource": "gps",
            "soilType": "Black Cotton Soil",
            "waterAvailability": "Moderate",
            "irrigationFacilities": "Drip Irrigation",
            "waterSource": "Borewell + Canal",
            "currentCrop": "Soybean",
            "season": "Kharif",
            "language": "English",
            "verified": True,
            "verifiedVia": "email",
        },
        farmer_router.hash_password,
    )
    token = farmer_router.issue_auth_token(email)
    return token, created


class TestSession3CropIntelligenceAndPlanner(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session3.db"
        self.db_url = f"sqlite:///{self.db_path}"
        self.data_dir = Path(self._tmpdir.name) / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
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
        self._data_dir_patch = mock.patch.object(farmer_router, "DATA_DIR", self.data_dir)
        self._data_dir_patch.start()
        farmer_router.TOKEN_STORE.clear()
        self.client = TestClient(app_main.app)

    def tearDown(self) -> None:
        farmer_router.TOKEN_STORE.clear()
        self._data_dir_patch.stop()
        db_mod.reset_engine_cache()
        self._env_patch.stop()
        self._tmpdir.cleanup()

    def test_1_recommendations_soil_season_irrigation_rotation_and_missing_prompts(self):
        # Missing critical inputs -> returns explicit missing_information questions instead of guessing
        incomplete = self.client.post("/api/crop/recommend", json={"district": "Nashik"})
        self.assertEqual(incomplete.status_code, 200, incomplete.text)
        inc_body = incomplete.json()
        self.assertEqual(inc_body["recommended_crops"], [])
        missing_fields = {m["field"] for m in inc_body["missing_information"]}
        self.assertTrue({"season", "soil_type", "water_availability", "irrigation_facilities", "farm_area"}.issubset(missing_fields))

        # Kharif Black Cotton Soil in Nashik with Drip Irrigation & previous Cereal crop -> recommends Kharif crops, explains reasons
        kharif_res = self.client.post(
            "/api/crop/recommend",
            json={
                "location": "Pimpalgaon, Nashik, Maharashtra, India",
                "state_country": "Maharashtra, India",
                "district": "Nashik",
                "season": "Kharif",
                "soil_type": "Black Cotton Soil",
                "water_availability": "Moderate",
                "irrigation_facilities": "Drip Irrigation",
                "farm_area": "6 acres",
                "previous_crop": "Wheat",
            },
        )
        self.assertEqual(kharif_res.status_code, 200, kharif_res.text)
        k_body = kharif_res.json()
        self.assertGreaterEqual(len(k_body["recommended_crops"]), 3)
        self.assertTrue(k_body["local_crop_context"]["available"])
        first = k_body["recommended_crops"][0]
        self.assertIn("intelligence", first)
        self.assertIn("why_recommended", first)
        self.assertTrue(len(first["why_recommended"]) >= 2)
        self.assertNotIn("Insufficient crop-calendar data", json.dumps(first["intelligence"]))
        # Market price is not fabricated when live mandi price isn't queried
        self.assertEqual(first["intelligence"]["expected_market_price"]["provenance"], "unavailable")
        self.assertIsNone(first["intelligence"]["expected_market_price"]["modal_price"])

        # Rabi low water / rain-fed excludes high water crops cleanly and suggests Rabi crops (e.g. Chickpea / Sorghum)
        rabi_res = self.client.post(
            "/api/crop/recommend",
            json={
                "state_country": "Maharashtra, India",
                "district": "Pune",
                "season": "Rabi",
                "soil_type": "Black Cotton Soil",
                "water_availability": "Low",
                "irrigation_facilities": "Rain-fed Only",
                "farm_area": "4 acres",
                "previous_crop": "Soybean",
            },
        )
        self.assertEqual(rabi_res.status_code, 200, rabi_res.text)
        r_names = [c["crop_name"] for c in rabi_res.json()["recommended_crops"]]
        self.assertTrue(any("Chickpea" in n or "Sorghum" in n or "Mustard" in n or "Lentil" in n for n in r_names), r_names)
        # Rice (high water Kharif) must not appear in Rabi rain-fed results
        self.assertFalse(any("Rice" in n for n in r_names))

        # Rotation check: planting Soybean right after Soybean triggers caution
        mono_res = self.client.post(
            "/api/crop/recommend",
            json={
                "state_country": "Maharashtra, India",
                "district": "Nashik",
                "season": "Kharif",
                "soil_type": "Black Cotton Soil",
                "water_availability": "Moderate",
                "crop_interest": "Soybean",
                "previous_crop": "Soybean",
                "farm_area": "5 acres",
            },
        )
        self.assertEqual(mono_res.status_code, 200)
        soya = next(c for c in mono_res.json()["recommended_crops"] if c["crop_name"] == "Soybean")
        self.assertEqual(soya["rotation_fit"], "caution")

    def test_2_crop_intelligence_and_comparison_no_fabricated_profits(self):
        # Known crop intelligence
        intel_res = self.client.get("/api/crop/intelligence/soybean?state=Maharashtra")
        self.assertEqual(intel_res.status_code, 200, intel_res.text)
        intel = intel_res.json()
        self.assertEqual(intel["crop_name"], "Soybean")
        self.assertEqual(intel["expected_growing_duration"]["provenance"], "verified_reference")
        self.assertEqual(intel["estimated_investment"]["provenance"], "verified_historical_reference")
        self.assertEqual(intel["expected_market_price"]["provenance"], "unavailable")

        # Unknown crop returns 404 instead of guessing
        unknown = self.client.get("/api/crop/intelligence/NonExistentMiracleCrop")
        self.assertEqual(unknown.status_code, 404)

        # Comparison WITHOUT verified market prices must keep revenue & profit unavailable
        comp_no_price = self.client.post(
            "/api/crop/compare",
            json={
                "crop_names": ["Soybean", "Onion", "UnknownTestCrop"],
                "farm_acres": 3.0,
                "state": "Maharashtra",
                "season": "Kharif",
                "water_availability": "Moderate",
                "irrigation_facilities": "Drip Irrigation",
            },
        )
        self.assertEqual(comp_no_price.status_code, 200, comp_no_price.text)
        cmp_data = comp_no_price.json()
        self.assertEqual(len(cmp_data["crops"]), 3)
        for row in cmp_data["crops"]:
            self.assertEqual(row["expected_revenue_estimate"]["status"], "unavailable")
            self.assertEqual(row["potential_profit_estimate"]["status"], "unavailable")
        unknown_row = next(r for r in cmp_data["crops"] if r["crop_name"] == "UnknownTestCrop")
        self.assertFalse(unknown_row["in_catalog"])
        self.assertEqual(unknown_row["investment_estimate"]["status"], "unavailable")

        # Comparison WITH verified AGMARKNET price calculates bounded indicative revenue/profit
        comp_with_price = self.client.post(
            "/api/crop/compare",
            json={
                "crop_names": ["Soybean", "Chickpea"],
                "farm_acres": 2.0,
                "state": "Maharashtra",
                "market_prices_by_crop": {"Soybean": 4800},
            },
        )
        self.assertEqual(comp_with_price.status_code, 200, comp_with_price.text)
        soya_row = next(r for r in comp_with_price.json()["crops"] if r["crop_name"] == "Soybean")
        gram_row = next(r for r in comp_with_price.json()["crops"] if "Chickpea" in r["crop_name"])
        self.assertEqual(soya_row["expected_revenue_estimate"]["status"], "available")
        self.assertEqual(soya_row["potential_profit_estimate"]["status"], "available")
        self.assertEqual(gram_row["potential_profit_estimate"]["status"], "unavailable")

    def test_3_authenticated_farm_context_confirmation_plot_limits_and_db_persistence(self):
        token, _ = _seed_farmer_with_plots_and_crop(total_acres=10.0)
        headers = {"Authorization": f"Bearer {token}"}

        # Create 2 plots & 1 existing active crop occupying 3.0 acres (7.00 acres remaining)
        p1 = self.client.post("/api/farmer/plots", headers=headers, json={"plotName": "North Block", "acres": 5.0}).json()["plot"]
        p2 = self.client.post("/api/farmer/plots", headers=headers, json={"plotName": "South Block", "acres": 5.0}).json()["plot"]
        existing_alloc = self.client.post(
            "/api/farmer/allocations",
            headers=headers,
            json={"plotId": p1["id"], "cropName": "Pomegranate", "allocatedAcres": 3.0, "cropStatus": "active"},
        )
        self.assertEqual(existing_alloc.status_code, 201)

        # Authenticated /api/crop/recommend auto-hydrates remaining 7.00 acres, plots & irrigation
        rec = self.client.post("/api/crop/recommend", headers=headers, json={"season": "Kharif"})
        self.assertEqual(rec.status_code, 200, rec.text)
        rec_body = rec.json()
        self.assertTrue(rec_body["farm_context"]["authenticated"])
        self.assertEqual(rec_body["farm_context"]["total_acres"], 10.0)
        self.assertEqual(rec_body["farm_context"]["occupied_acres"], 3.0)
        self.assertEqual(rec_body["farm_context"]["remaining_acres"], 7.0)
        self.assertEqual(rec_body["farm_context"]["plot_count"], 2)

        # Unconfirmed plan save MUST fail with 409 CONFIRMATION_REQUIRED
        unconf = self.client.post(
            "/api/farmer/crop-recommendations",
            headers=headers,
            json={
                "confirmed": False,
                "budget": 100000,
                "final_plan": [{"crop_name": "Soybean", "acres": 2.0, "plot_id": p1["id"]}],
            },
        )
        self.assertEqual(unconf.status_code, 409)
        self.assertEqual(unconf.json()["detail"]["code"], "CONFIRMATION_REQUIRED")

        # Invalid acreage (0, -1, 0.004) rejected with 422
        for bad_ac in (0, -2.0, 0.004):
            bad_res = self.client.post(
                "/api/farmer/crop-recommendations",
                headers=headers,
                json={"confirmed": True, "final_plan": [{"crop_name": "Soybean", "acres": bad_ac}]},
            )
            self.assertEqual(bad_res.status_code, 422)

        # Exceeding Plot 1 remaining capacity (3.0 already active on 5.0 plot, asking 2.5 -> > 2.0) -> 422
        over_plot = self.client.post(
            "/api/farmer/crop-recommendations",
            headers=headers,
            json={
                "confirmed": True,
                "apply_to_allocations": True,
                "final_plan": [{"crop_name": "Soybean", "acres": 2.5, "plot_id": p1["id"]}],
            },
        )
        self.assertEqual(over_plot.status_code, 422)

        # Exceeding farm total remaining (8.0 > 7.0 remaining) -> 422
        over_farm = self.client.post(
            "/api/farmer/crop-recommendations",
            headers=headers,
            json={
                "confirmed": True,
                "apply_to_allocations": True,
                "final_plan": [
                    {"crop_name": "Soybean", "acres": 2.0, "plot_id": p1["id"]},
                    {"crop_name": "Onion", "acres": 6.0},
                ],
            },
        )
        self.assertEqual(over_farm.status_code, 422)

        # Valid confirmed plan across Plot 1 (2.0 ac left) + Plot 2 (3.5 ac) = 5.5 ac fits cleanly & preserves Pomegranate!
        ok_save = self.client.post(
            "/api/farmer/crop-recommendations",
            headers=headers,
            json={
                "confirmed": True,
                "apply_to_allocations": True,
                "overwrite_existing_allocations": False,
                "budget": 180000,
                "farm_details": {"season": "Kharif", "district": "Nashik"},
                "farmer_selected_crops": ["Soybean", "Onion"],
                "final_plan": [
                    {"crop_name": "Soybean", "acres": 2.0, "plot_id": p1["id"], "suitability_explanation": "Black Cotton fit"},
                    {"crop_name": "Onion", "acres": 3.5, "plot_id": p2["id"], "suitability_explanation": "Drip fit"},
                ],
            },
        )
        self.assertEqual(ok_save.status_code, 201, ok_save.text)
        saved = ok_save.json()
        self.assertTrue(saved["confirmed"])
        self.assertEqual(saved["summary"]["occupiedAcres"], 8.5)
        self.assertEqual(saved["summary"]["remainingAcres"], 1.5)
        self.assertEqual(len(saved["summary"]["allocations"]), 3)

        # Verify plan persistence across engine cache reset + re-login
        farmer_router.TOKEN_STORE.clear()
        db_mod.reset_engine_cache()
        relog = self.client.post("/api/auth/login", json={"email": "s3farmer@example.com", "password": "CropPass2026"})
        self.assertEqual(relog.status_code, 200)
        fresh_headers = {"Authorization": f"Bearer {relog.json()['token']}"}

        hist_res = self.client.get("/api/farmer/crop-recommendations", headers=fresh_headers)
        self.assertEqual(hist_res.status_code, 200)
        hist = hist_res.json()
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["id"], saved["id"])
        self.assertEqual(len(hist[0]["final_plan"]), 2)
        self.assertEqual(hist[0]["final_plan"][0]["plot_name"], "North Block")

        single_res = self.client.get(f"/api/farmer/crop-recommendations/{saved['id']}", headers=fresh_headers)
        self.assertEqual(single_res.status_code, 200)
        self.assertEqual(single_res.json()["financial_summary"]["allocated_acres"], 5.5)

    def test_4_json_fallback_parity_for_recommendations_comparison_and_confirmed_plan(self):
        json_dir = Path(self._tmpdir.name) / "json_s3"
        json_dir.mkdir(parents=True, exist_ok=True)
        farmers_file = json_dir / "farmers.json"
        email = "jsons3@example.com"
        farmers_file.write_text(
            json.dumps(
                {
                    email: {
                        "id": "farmer_json_s3",
                        "name": "Json S3 Farmer",
                        "email": email,
                        "mobile": "9876544433",
                        "phone": "9876544433",
                        "password": farmer_router.hash_password("JsonPass2026"),
                        "country": "India",
                        "state": "Maharashtra",
                        "district": "Pune",
                        "village": "Baramati",
                        "farmArea": "6 acres",
                        "totalFarmAcres": 6.0,
                        "soilType": "Black Cotton Soil",
                        "waterAvailability": "Moderate",
                        "irrigationFacilities": "Drip Irrigation",
                        "season": "Kharif",
                        "plots": [{"id": "plot_j1", "plotName": "Canal Block", "acres": 4.0}],
                        "allocations": [
                            {"id": "alloc_j1", "plotId": "plot_j1", "plotName": "Canal Block", "cropName": "Cotton", "allocatedAcres": 1.5, "cropStatus": "active"}
                        ],
                    }
                }
            ),
            encoding="utf-8",
        )
        tok = farmer_router.issue_auth_token(email)
        headers = {"Authorization": f"Bearer {tok}"}

        with (
            mock.patch.object(farmer_router, "is_database_configured", return_value=False),
            mock.patch.object(farmer_router, "DATA_DIR", json_dir),
            mock.patch.object(farmer_router, "FARMERS_FILE", farmers_file),
        ):
            rec = self.client.post("/api/crop/recommend", headers=headers, json={})
            self.assertEqual(rec.status_code, 200, rec.text)
            self.assertEqual(rec.json()["farm_context"]["remaining_acres"], 4.5)

            # Unconfirmed blocked in JSON mode
            unconf = self.client.post(
                "/api/farmer/crop-recommendations",
                headers=headers,
                json={"confirmed": False, "final_plan": [{"crop_name": "Soybean", "acres": 2.0, "plot_id": "plot_j1"}]},
            )
            self.assertEqual(unconf.status_code, 409)

            # Plot capacity overflow (> 2.5 left on plot_j1) blocked in JSON mode
            over_plot = self.client.post(
                "/api/farmer/crop-recommendations",
                headers=headers,
                json={
                    "confirmed": True,
                    "apply_to_allocations": True,
                    "final_plan": [{"crop_name": "Soybean", "acres": 3.0, "plot_id": "plot_j1"}],
                },
            )
            self.assertEqual(over_plot.status_code, 422)

            # Confirmed plan fits cleanly & persists in farmers.json
            ok = self.client.post(
                "/api/farmer/crop-recommendations",
                headers=headers,
                json={
                    "confirmed": True,
                    "apply_to_allocations": True,
                    "budget": 60000,
                    "final_plan": [{"crop_name": "Soybean", "acres": 2.5, "plot_id": "plot_j1"}],
                },
            )
            self.assertEqual(ok.status_code, 201, ok.text)
            self.assertEqual(ok.json()["summary"]["occupiedAcres"], 4.0)
            self.assertEqual(ok.json()["summary"]["remainingAcres"], 2.0)

            hist = self.client.get("/api/farmer/crop-recommendations", headers=headers).json()
            self.assertEqual(len(hist), 1)
            self.assertEqual(hist[0]["final_plan"][0]["plot_name"], "Canal Block")


if __name__ == "__main__":
    unittest.main(verbosity=2)
