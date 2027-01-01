"""Offline Session 7 regression tests for Crop-Specific Harvest Planner & Harvest Management.

Covers:
1. Independent per-allocation harvest planners across multiple crops and plots.
2. Harvest window estimates (explicit non-guaranteed disclaimer) & botanical maturity indicators.
3. Verified catalog yield calculations, units/conversions, & plot-wise expected production.
4. Missing yield references never fabricate numbers + farmer-entered yield estimate override.
5. Multiple harvest rounds, damaged & wasted quantities, invalid quantities (422), & duplicate prevention (409).
6. Explicit confirmation requirement (409 CONFIRMATION_REQUIRED) before saving/updating planners & records.
7. Strict farmer data isolation, persistence across backend restart/re-login, & SQLite/JSON fallback parity.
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


def _seed_harvest_farmer(
    client: TestClient,
    *,
    email: str,
    mobile: str,
    name: str,
) -> tuple[str, dict]:
    farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": name,
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("HarvestPass2026"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Nashik",
            "taluka": "Niphad",
            "village": "Ozar",
            "farmArea": "12 acres",
            "totalFarmAcres": 12.0,
            "soilType": "Black Cotton Soil",
            "waterAvailability": "Good",
            "irrigationFacilities": "Drip Irrigation",
            "season": "Rabi",
            "language": "English",
            "verified": True,
            "verifiedVia": "email",
        },
        farmer_router.hash_password,
    )
    token = farmer_router.issue_auth_token(email)
    hdr = {"Authorization": f"Bearer {token}"}

    p1 = client.post("/api/farmer/plots", headers=hdr, json={"plotName": "North Block", "acres": 6.0}).json()["plot"]["id"]
    p2 = client.post("/api/farmer/plots", headers=hdr, json={"plotName": "South Orchard", "acres": 6.0}).json()["plot"]["id"]

    a_wheat = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": "Wheat",
            "variety": "HD-2967",
            "allocatedAcres": 4.0,
            "plotId": p1,
            "season": "Rabi",
            "plantingDate": "2026-11-01",
            "currentGrowthStage": "Dough Stage",
            "cropStatus": "active",
        },
    ).json()["allocation"]["id"]

    a_tomato = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": "Tomato",
            "variety": "Arka Rakshak",
            "allocatedAcres": 2.0,
            "plotId": p2,
            "season": "Rabi",
            "plantingDate": "2026-10-01",
            "currentGrowthStage": "Fruiting",
            "cropStatus": "active",
        },
    ).json()["allocation"]["id"]

    a_custom = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": "Rare Heirloom Millet",
            "allocatedAcres": 1.5,
            "plotId": p2,
            "season": "Rabi",
            "cropStatus": "active",
        },
    ).json()["allocation"]["id"]

    return token, {"p1": p1, "p2": p2, "wheat": a_wheat, "tomato": a_tomato, "custom": a_custom}


class TestSession7HarvestPlannerAndManagement(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session7.db"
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
        db_mod.reset_engine_cache()
        self._data_dir_patch.stop()
        self._env_patch.stop()
        self._tmpdir.cleanup()

    def test_1_independent_planners_windows_verified_and_missing_yields_farmer_estimates(self) -> None:
        token_a, ids_a = _seed_harvest_farmer(
            self.client, email="s7farmerA@example.com", mobile="9876577001", name="Harish Shinde"
        )
        hdr_a = {"Authorization": f"Bearer {token_a}"}

        res = self.client.get("/api/harvest/planners?reference_date=2027-02-20", headers=hdr_a)
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        planners = {p["allocation_id"]: p for p in body["planners"]}
        self.assertEqual(len(planners), 3)

        # Wheat (North Block, 4 acres, HD-2967, 18-24 quintals/acre -> 72-96 q, mid 84 q)
        p_wheat = planners[ids_a["wheat"]]
        self.assertEqual(p_wheat["plot_name"], "North Block")
        self.assertFalse(p_wheat["multi_round_supported"])
        self.assertEqual(p_wheat["harvest_window"]["status"], "estimated")
        self.assertIn("never guaranteed", p_wheat["harvest_window"]["disclaimer"].lower())
        self.assertIn("golden yellow", p_wheat["harvest_preparation"]["maturity_indicators"]["value"].lower())
        self.assertEqual(p_wheat["expected_production"]["provenance"], "verified_catalog_reference")
        self.assertEqual(p_wheat["expected_production"]["total_expected_quintals"]["mid"], 84.0)
        self.assertEqual(p_wheat["post_harvest_management"]["verified_storage_specifications"]["provenance"], "verified_catalog_reference")
        self.assertEqual(p_wheat["post_harvest_management"]["management_recommendations"]["provenance"], "agronomic_recommendation")
        self.assertIsNotNone(p_wheat["expected_production"]["regional_context"])

        # Tomato (South Orchard, 2 acres, multi-round picking)
        p_tomato = planners[ids_a["tomato"]]
        self.assertEqual(p_tomato["plot_name"], "South Orchard")
        self.assertTrue(p_tomato["multi_round_supported"])
        self.assertEqual(p_tomato["expected_production"]["provenance"], "verified_catalog_reference")
        self.assertGreater(p_tomato["expected_production"]["total_expected_quintals"]["mid"], 0)

        # Unknown custom crop -> missing yield reference must NEVER fabricate production figures
        p_custom = planners[ids_a["custom"]]
        self.assertEqual(p_custom["expected_production"]["status"], "unavailable")
        self.assertEqual(p_custom["expected_production"]["provenance"], "unavailable")
        self.assertIsNone(p_custom["expected_production"]["total_expected_quintals"])
        self.assertIn("Rare Heirloom Millet", body["production_summary"]["unavailable_yield_crops"])

        # Confirmation gate on planner update -> 409 CONFIRMATION_REQUIRED
        unconf = self.client.put(
            f"/api/harvest/planners/{ids_a['custom']}",
            headers=hdr_a,
            json={"sowing_date": "2026-11-10", "farmer_yield_per_acre": 12.0, "farmer_yield_unit": "quintals_per_acre", "confirmed": False},
        )
        self.assertEqual(unconf.status_code, 409)
        self.assertEqual(unconf.json()["detail"]["code"], "CONFIRMATION_REQUIRED")

        # Confirmed farmer-entered yield estimate -> 12 q/acre * 1.5 acres = 18.0 q cleanly labeled farmer_estimate
        conf = self.client.put(
            f"/api/harvest/planners/{ids_a['custom']}",
            headers=hdr_a,
            json={
                "sowing_date": "2026-11-10",
                "farmer_yield_per_acre": 12.0,
                "farmer_yield_unit": "quintals_per_acre",
                "checklist_updates": {"maturity_check": True},
                "notes": "Seeded after light rain.",
                "confirmed": True,
            },
        )
        self.assertEqual(conf.status_code, 200, conf.text)
        updated_custom = next(p for p in conf.json()["planners"] if p["allocation_id"] == ids_a["custom"])
        self.assertEqual(updated_custom["expected_production"]["provenance"], "farmer_estimate")
        self.assertEqual(updated_custom["expected_production"]["total_expected_quintals"]["mid"], 18.0)
        self.assertEqual(updated_custom["harvest_preparation"]["checklist_completed_count"], 1)

    def test_2_actual_records_multi_round_validation_duplicates_isolation_and_restart(self) -> None:
        token_a, ids_a = _seed_harvest_farmer(
            self.client, email="s7recA@example.com", mobile="9876577011", name="Harish A"
        )
        token_b, _ = _seed_harvest_farmer(
            self.client, email="s7recB@example.com", mobile="9876577022", name="Kavita B"
        )
        hdr_a = {"Authorization": f"Bearer {token_a}"}
        hdr_b = {"Authorization": f"Bearer {token_b}"}

        # 1. Invalid quantity / negative wastage / invalid date rejected (422)
        self.assertEqual(
            self.client.post(
                "/api/harvest/records",
                headers=hdr_a,
                json={"allocation_id": ids_a["tomato"], "harvest_date": "2027-01-10", "actual_quantity": 0, "confirmed": True},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/api/harvest/records",
                headers=hdr_a,
                json={"allocation_id": ids_a["tomato"], "harvest_date": "2027-01-10", "actual_quantity": 10, "damaged_quantity": -1, "confirmed": True},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/api/harvest/records",
                headers=hdr_a,
                json={"allocation_id": ids_a["tomato"], "harvest_date": "bad-date", "actual_quantity": 10, "confirmed": True},
            ).status_code,
            422,
        )

        # 2. Unconfirmed actual harvest creation -> 409 CONFIRMATION_REQUIRED
        unconf_rec = self.client.post(
            "/api/harvest/records",
            headers=hdr_a,
            json={
                "allocation_id": ids_a["tomato"],
                "plot_id": ids_a["p2"],
                "harvest_date": "2027-01-10",
                "actual_quantity": 18.0,
                "quantity_unit": "quintals",
                "round_number": 1,
                "confirmed": False,
            },
        )
        self.assertEqual(unconf_rec.status_code, 409)
        self.assertEqual(unconf_rec.json()["detail"]["code"], "CONFIRMATION_REQUIRED")

        # 3. Record Round 1 & Round 2 for Tomato across dates/units
        r1 = self.client.post(
            "/api/harvest/records",
            headers=hdr_a,
            json={
                "allocation_id": ids_a["tomato"],
                "plot_id": ids_a["p2"],
                "harvest_date": "2027-01-10",
                "actual_quantity": 18.5,
                "quantity_unit": "quintals",
                "quality_grade": "Grade A",
                "damaged_quantity": 1.0,
                "wastage_quantity": 0.5,
                "round_number": 1,
                "notes": "First picking",
                "confirmed": True,
            },
        )
        self.assertEqual(r1.status_code, 201, r1.text)
        rec1_id = r1.json()["record"]["id"]

        r2 = self.client.post(
            "/api/harvest/records",
            headers=hdr_a,
            json={
                "allocation_id": ids_a["tomato"],
                "plot_id": ids_a["p2"],
                "harvest_date": "2027-01-18",
                "actual_quantity": 2.5,
                "quantity_unit": "tonnes",  # 25.0 quintals
                "quality_grade": "Grade A",
                "damaged_quantity": 0.1,  # 1.0 quintals
                "wastage_quantity": 0.05,  # 0.5 quintals
                "round_number": 2,
                "notes": "Second picking",
                "confirmed": True,
            },
        )
        self.assertEqual(r2.status_code, 201, r2.text)

        # Duplicate (allocation_id, harvest_date, round_number) blocked with 409 DUPLICATE_HARVEST_RECORD
        dup = self.client.post(
            "/api/harvest/records",
            headers=hdr_a,
            json={
                "allocation_id": ids_a["tomato"],
                "harvest_date": "2027-01-10",
                "actual_quantity": 18.5,
                "round_number": 1,
                "confirmed": True,
            },
        )
        self.assertEqual(dup.status_code, 409)
        self.assertEqual(dup.json()["detail"]["code"], "DUPLICATE_HARVEST_RECORD")

        # Update Round 1 cleanly (requires confirmed=True)
        upd_rec = self.client.put(
            f"/api/harvest/records/{rec1_id}",
            headers=hdr_a,
            json={"actual_quantity": 20.0, "notes": "First picking recounted", "confirmed": True},
        )
        self.assertEqual(upd_rec.status_code, 200)
        self.assertEqual(upd_rec.json()["production_summary"]["total_actual_quintals"], 45.0)
        self.assertEqual(upd_rec.json()["production_summary"]["total_damaged_quintals"], 2.0)
        self.assertEqual(upd_rec.json()["production_summary"]["total_wasted_quintals"], 1.0)

        # 4. Farmer data isolation -> Farmer B sees 0 records, cannot edit or access Farmer A's allocation
        self.assertEqual(self.client.get("/api/harvest/records", headers=hdr_b).json()["count"], 0)
        self.assertEqual(
            self.client.put(f"/api/harvest/records/{rec1_id}", headers=hdr_b, json={"actual_quantity": 99, "confirmed": True}).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/harvest/records",
                headers=hdr_b,
                json={"allocation_id": ids_a["tomato"], "harvest_date": "2027-01-10", "actual_quantity": 5, "confirmed": True},
            ).status_code,
            404,
        )

        # 5. Persistence across backend restart & re-login
        farmer_router.TOKEN_STORE.clear()
        db_mod.reset_engine_cache()
        relog = self.client.post("/api/auth/login", json={"email": "s7recA@example.com", "password": "HarvestPass2026"})
        self.assertEqual(relog.status_code, 200)
        fresh_hdr = {"Authorization": f"Bearer {relog.json()['token']}"}

        reloaded = self.client.get("/api/harvest/planners", headers=fresh_hdr).json()
        self.assertEqual(reloaded["counts"]["total_records"], 2)
        self.assertEqual(reloaded["production_summary"]["total_actual_quintals"], 45.0)

    def test_3_json_fallback_parity_for_planners_estimates_and_actual_records(self) -> None:
        json_dir = Path(self._tmpdir.name) / "json_s7"
        json_dir.mkdir(parents=True, exist_ok=True)
        farmers_file = json_dir / "farmers.json"
        email = "jsons7@example.com"
        farmers_file.write_text(
            json.dumps(
                {
                    email: {
                        "id": "farmer_json_s7",
                        "name": "JSON Harvest Farmer",
                        "email": email,
                        "mobile": "9876548877",
                        "password": farmer_router.hash_password("HarvestJson2026"),
                        "country": "India",
                        "state": "Maharashtra",
                        "district": "Pune",
                        "farmArea": "5 acres",
                        "totalFarmAcres": 5.0,
                        "plots": [{"id": "plot_s7_j1", "plotName": "East Block", "acres": 5.0}],
                        "allocations": [
                            {
                                "id": "alloc_s7_j1",
                                "plotId": "plot_s7_j1",
                                "plotName": "East Block",
                                "cropName": "Soybean",
                                "allocatedAcres": 3.0,
                                "plantingDate": "2026-06-25",
                                "cropStatus": "active",
                            }
                        ],
                    }
                }
            ),
            encoding="utf-8",
        )
        tok = farmer_router.issue_auth_token(email)
        hdr = {"Authorization": f"Bearer {tok}"}

        with (
            mock.patch.object(farmer_router, "is_database_configured", return_value=False),
            mock.patch.object(farmer_router, "DATA_DIR", json_dir),
            mock.patch.object(farmer_router, "FARMERS_FILE", farmers_file),
            mock.patch("routers.harvest.is_database_configured", return_value=False),
            mock.patch("services.disease_health_service.is_database_configured", return_value=False),
        ):
            p_res = self.client.get("/api/harvest/planners?reference_date=2026-10-05", headers=hdr)
            self.assertEqual(p_res.status_code, 200, p_res.text)
            self.assertEqual(p_res.json()["planners"][0]["crop_name"], "Soybean")

            upd_res = self.client.put(
                "/api/harvest/planners/alloc_s7_j1",
                headers=hdr,
                json={"farmer_yield_per_acre": 9.5, "farmer_yield_unit": "quintals_per_acre", "confirmed": True},
            )
            self.assertEqual(upd_res.status_code, 200)
            self.assertEqual(upd_res.json()["planners"][0]["expected_production"]["total_expected_quintals"]["mid"], 28.5)

            rec_res = self.client.post(
                "/api/harvest/records",
                headers=hdr,
                json={
                    "allocation_id": "alloc_s7_j1",
                    "plot_id": "plot_s7_j1",
                    "harvest_date": "2026-10-12",
                    "actual_quantity": 26.0,
                    "quantity_unit": "quintals",
                    "damaged_quantity": 1.0,
                    "wastage_quantity": 0.5,
                    "round_number": 1,
                    "confirmed": True,
                },
            )
            self.assertEqual(rec_res.status_code, 201, rec_res.text)
            self.assertEqual(rec_res.json()["production_summary"]["total_actual_quintals"], 26.0)

            reloaded = self.client.get("/api/harvest/planners", headers=hdr).json()
            self.assertEqual(reloaded["counts"]["total_records"], 1)
            self.assertEqual(reloaded["planners"][0]["expected_production"]["provenance"], "farmer_estimate")


if __name__ == "__main__":
    unittest.main()
