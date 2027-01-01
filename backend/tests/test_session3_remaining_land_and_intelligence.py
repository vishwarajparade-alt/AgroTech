"""Session 3 comprehensive tests: Remaining Cultivable Land Recommendation, Decimal land
accounting, non-cultivable land exclusion, zero remaining land, duration filtering,
recommendation-to-allocation revalidation, Daily Use vs My Farm context isolation,
missing soil/water handling, and Crop Intelligence structure.

All tests run offline against isolated temporary SQLite databases & temporary data directories —
never touching production Aiven MySQL or external paid APIs.
"""

from __future__ import annotations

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


def _seed_s3_farmer(
    email: str,
    mobile: str,
    *,
    total_acres: float = 10.0,
    cultivable_acres: float | None = 8.0,
    non_cultivable_acres: float | None = 2.0,
    soil_type: str | None = "Black Cotton Soil",
    water_availability: str | None = "Moderate",
    irrigation: str | None = "Drip Irrigation",
    season: str | None = "Kharif",
    allocations: list | None = None,
) -> tuple[str, dict]:
    payload = {
        "id": f"farmer_{email.split('@')[0]}",
        "name": f"Farmer {email.split('@')[0].title()}",
        "email": email,
        "mobile": mobile,
        "phone": mobile,
        "password": farmer_router.hash_password("Session3Pass!"),
        "country": "India",
        "state": "Maharashtra",
        "district": "Nashik",
        "taluka": "Niphad",
        "village": "Ozar",
        "farmArea": f"{total_acres} acres",
        "totalFarmAcres": total_acres,
        "cultivableAcres": cultivable_acres,
        "nonCultivableAcres": non_cultivable_acres,
        "soilType": soil_type,
        "waterAvailability": water_availability,
        "irrigationFacilities": irrigation,
        "season": season,
        "language": "English",
        "verified": True,
        "verifiedVia": "email",
        "allocations": allocations or [],
    }
    created = farmer_db.db_create_farmer(payload, farmer_router.hash_password)
    token = farmer_router.issue_auth_token(email)
    return token, created


class TestSession3RemainingLandAndIntelligence(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_s3_rem.db"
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

    def test_1_all_cultivable_available_vs_partial_and_multiple_crops_and_plots(self) -> None:
        # 1. All cultivable land available (10 total, 8.5 cultivable, 1.5 non-cultivable, 0 allocated -> 8.5 remaining)
        tok, _ = _seed_s3_farmer(
            "allcult@example.com",
            "9876521001",
            total_acres=10.0,
            cultivable_acres=8.5,
            non_cultivable_acres=1.5,
        )
        hdr = {"Authorization": f"Bearer {tok}"}

        rec_full = self.client.post("/api/crop/recommend", headers=hdr, json={"mode": "my_farm"})
        self.assertEqual(rec_full.status_code, 200, rec_full.text)
        body = rec_full.json()
        self.assertEqual(body["farm_context"]["total_acres"], 10.0)
        self.assertEqual(body["farm_context"]["cultivable_acres"], 8.5)
        self.assertEqual(body["farm_context"]["non_cultivable_acres"], 1.5)
        self.assertEqual(body["farm_context"]["remaining_acres"], 8.5)
        recs = body["recommended_crops"]
        self.assertTrue(len(recs) >= 2)
        total_suggested = round(sum(float(c.get("suitable_acres") or 0) for c in recs), 2)
        self.assertLessEqual(total_suggested, 8.5)
        self.assertTrue(all(c.get("crop_duration") and c.get("sowing_suitability") for c in recs))

        # 2. Multiple plots & multiple crop allocations using Decimal two-decimal precision: 1.25 + 2.33 = 3.58 -> remaining = 4.92
        p1 = self.client.post("/api/farmer/plots", headers=hdr, json={"plotName": "East Plot", "acres": 4.0}).json()["plot"]
        p2 = self.client.post("/api/farmer/plots", headers=hdr, json={"plotName": "West Plot", "acres": 4.5}).json()["plot"]
        self.assertEqual(
            self.client.post(
                "/api/farmer/allocations",
                headers=hdr,
                json={"plotId": p1["id"], "cropName": "Cotton", "allocatedAcres": 1.25, "cropStatus": "active"},
            ).status_code,
            201,
        )
        self.assertEqual(
            self.client.post(
                "/api/farmer/allocations",
                headers=hdr,
                json={"plotId": p2["id"], "cropName": "Maize", "allocatedAcres": 2.33, "cropStatus": "planned"},
            ).status_code,
            201,
        )

        rec_partial = self.client.post(
            "/api/crop/recommend",
            headers=hdr,
            json={"mode": "my_farm", "crop_duration": "short"},
        )
        self.assertEqual(rec_partial.status_code, 200, rec_partial.text)
        pbody = rec_partial.json()
        self.assertEqual(pbody["farm_context"]["occupied_acres"], 3.58)
        self.assertEqual(pbody["farm_context"]["remaining_acres"], 4.92)
        self.assertEqual(pbody["farm_context"]["plot_count"], 2)
        sum_split = round(sum(float(c.get("suitable_acres") or 0) for c in pbody["recommended_crops"]), 2)
        self.assertLessEqual(sum_split, 4.92)

    def test_2_non_cultivable_excluded_zero_remaining_and_exceeding_rejected(self) -> None:
        # 10 total = 6.0 cultivable + 4.0 non-cultivable; 4.0 allocated -> ONLY 2.00 cultivable remaining (NOT 6.00!)
        tok, _ = _seed_s3_farmer(
            "noncult@example.com",
            "9876521002",
            total_acres=10.0,
            cultivable_acres=6.0,
            non_cultivable_acres=4.0,
            allocations=[{"id": "al_1", "cropName": "Soybean", "allocatedAcres": 4.0, "cropStatus": "active"}],
        )
        hdr = {"Authorization": f"Bearer {tok}"}

        # Requesting 3.0 acres (<= 6.0 total_rem? No, > 2.0 cultivable_rem!) must reject with 422
        over_req = self.client.post(
            "/api/crop/recommend",
            headers=hdr,
            json={"mode": "my_farm", "requested_acres": 3.0},
        )
        self.assertEqual(over_req.status_code, 422)

        # Confirming a plan for 3.0 acres (which fits 10 total but exceeds 6 cultivable) MUST also be rejected (422)
        over_plan = self.client.post(
            "/api/farmer/crop-recommendations",
            headers=hdr,
            json={
                "confirmed": True,
                "apply_to_allocations": True,
                "final_plan": [{"crop_name": "Onion", "acres": 3.0}],
            },
        )
        self.assertEqual(over_plan.status_code, 422)
        self.assertIn("cultivable", over_plan.json()["detail"].lower())

        # Allocate remaining 2.0 -> 0.00 remaining cultivable land (even though 4.0 non-cultivable acres exist)
        self.assertEqual(
            self.client.post(
                "/api/farmer/allocations",
                headers=hdr,
                json={"cropName": "Groundnut", "allocatedAcres": 2.0, "cropStatus": "active"},
            ).status_code,
            201,
        )
        rec_zero = self.client.post("/api/crop/recommend", headers=hdr, json={"mode": "my_farm"})
        self.assertEqual(rec_zero.status_code, 200)
        zbody = rec_zero.json()
        self.assertEqual(zbody["farm_context"]["remaining_acres"], 0.0)
        self.assertEqual(zbody["recommended_crops"], [])
        self.assertEqual(zbody["best_crop"]["crop_name"], "")
        self.assertTrue(any("0.00 acres" in w for w in zbody["warnings"]))

    def test_3_allocation_revalidation_when_land_changes_after_recommendation(self) -> None:
        tok, _ = _seed_s3_farmer(
            "revalidate@example.com",
            "9876521003",
            total_acres=6.0,
            cultivable_acres=6.0,
            non_cultivable_acres=0.0,
            allocations=[{"id": "al_r1", "cropName": "Wheat", "allocatedAcres": 2.0, "cropStatus": "active"}],
        )
        hdr = {"Authorization": f"Bearer {tok}"}

        # Step A: Recommendation generated when 4.00 acres remain
        rec = self.client.post("/api/crop/recommend", headers=hdr, json={"mode": "my_farm"})
        self.assertEqual(rec.status_code, 200)
        self.assertEqual(rec.json()["farm_context"]["remaining_acres"], 4.0)

        # Step B: Land availability changes concurrently -> 3.00 acres allocated directly
        self.assertEqual(
            self.client.post(
                "/api/farmer/allocations",
                headers=hdr,
                json={"cropName": "Chickpea", "allocatedAcres": 3.0, "cropStatus": "active"},
            ).status_code,
            201,
        )

        # Step C: Trying to confirm earlier 2.50-acre recommendation fails backend revalidation (only 1.00 left)
        stale_plan = self.client.post(
            "/api/farmer/crop-recommendations",
            headers=hdr,
            json={
                "confirmed": True,
                "apply_to_allocations": True,
                "final_plan": [{"crop_name": "Soybean", "acres": 2.5}],
            },
        )
        self.assertEqual(stale_plan.status_code, 422)

        # Step D: Adjusted 1.00-acre confirmation succeeds cleanly
        ok_plan = self.client.post(
            "/api/farmer/crop-recommendations",
            headers=hdr,
            json={
                "confirmed": True,
                "apply_to_allocations": True,
                "final_plan": [{"crop_name": "Soybean", "acres": 1.0}],
            },
        )
        self.assertEqual(ok_plan.status_code, 201, ok_plan.text)
        self.assertEqual(ok_plan.json()["summary"]["remainingAcres"], 0.0)

    def test_4_daily_use_vs_my_farm_isolation_missing_inputs_and_intelligence(self) -> None:
        tok_a, _ = _seed_s3_farmer(
            "farmera@example.com",
            "9876521004",
            total_acres=12.0,
            cultivable_acres=9.0,
            non_cultivable_acres=3.0,
            allocations=[{"id": "al_a", "cropName": "Sugarcane", "allocatedAcres": 5.0, "cropStatus": "active"}],
        )
        tok_b, _ = _seed_s3_farmer(
            "farmerb@example.com",
            "9876521005",
            total_acres=5.0,
            cultivable_acres=5.0,
            non_cultivable_acres=0.0,
            soil_type=None,
            water_availability=None,
            irrigation=None,
            season=None,
        )
        hdr_a = {"Authorization": f"Bearer {tok_a}"}
        hdr_b = {"Authorization": f"Bearer {tok_b}"}

        # 9. Daily Use even with Farmer A's Bearer token MUST NOT expose Farmer A's private farm context
        daily_rec = self.client.post(
            "/api/crop/recommend",
            headers=hdr_a,
            json={
                "mode": "daily_use",
                "season": "Kharif",
                "soil_type": "Black Cotton Soil",
                "water_availability": "Moderate",
            },
        )
        self.assertEqual(daily_rec.status_code, 200, daily_rec.text)
        dbody = daily_rec.json()
        self.assertEqual(dbody["farm_context"]["mode"], "daily_use")
        self.assertFalse(dbody["farm_context"]["authenticated"])
        self.assertIsNone(dbody["farm_context"]["farmer_name"])
        self.assertEqual(dbody["farm_context"]["existing_crops"], [])
        self.assertTrue(len(dbody["recommended_crops"]) >= 1)

        # 10. My Farm uses strictly the authenticated farmer's data & blocks cross-farmer plot access
        plot_a = self.client.post("/api/farmer/plots", headers=hdr_a, json={"plotName": "A-Only Plot", "acres": 4.0}).json()["plot"]
        cross = self.client.post(
            "/api/farmer/crop-recommendations",
            headers=hdr_b,
            json={
                "confirmed": True,
                "apply_to_allocations": True,
                "final_plan": [{"crop_name": "Soybean", "acres": 2.0, "plot_id": plot_a["id"]}],
            },
        )
        self.assertEqual(cross.status_code, 404)

        # 11. Farmer B has missing soil, water, season -> returns explicit missing_information & [] recommendations (no fabrication)
        missing_rec = self.client.post("/api/crop/recommend", headers=hdr_b, json={"mode": "my_farm"})
        self.assertEqual(missing_rec.status_code, 200)
        mbody = missing_rec.json()
        self.assertEqual(mbody["recommended_crops"], [])
        missing_keys = {m["field"] for m in mbody["missing_information"]}
        self.assertTrue({"season", "soil_type", "water_availability"}.issubset(missing_keys))

        # Crop Intelligence structure includes duration days_range, growth_stages, weather_considerations & provenance
        intel = self.client.get("/api/crop/intelligence/Soybean?state=Maharashtra").json()
        self.assertIsNotNone(intel["expected_growing_duration"]["days_range"])
        self.assertTrue(len(intel["growth_stages"]["items"]) >= 2)
        self.assertEqual(intel["growth_stages"]["provenance"], "verified_reference")
        self.assertIn("weather_considerations", intel)


if __name__ == "__main__":
    unittest.main()
