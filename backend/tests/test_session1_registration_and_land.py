"""Session 1 integration & regression tests: Extended registration fields,
cultivable/non-cultivable land breakdown, initial multi-crop allocations,
Decimal acreage validation, profile/allocation CRUD, cross-farmer isolation,
JSON fallback parity, and legacy 0001 DB compatibility.

All tests run offline against isolated temporary SQLite databases & temporary
AGROTECH_DATA_DIR directories — never touching production Aiven MySQL.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database as db_mod  # noqa: E402
import main as app_main  # noqa: E402
from routers import farmer as farmer_router  # noqa: E402
from services import otp_service  # noqa: E402


def _mock_otp_and_register(client: TestClient, reg_payload: dict) -> dict:
    email = reg_payload["email"].strip().lower()
    with mock.patch.object(
        farmer_router,
        "create_and_send_otp",
        return_value={
            "status": "otp_sent",
            "message": "Verification OTP sent.",
            "masked_target": email,
            "cooldown_seconds": 60,
        },
    ):
        req_res = client.post("/api/auth/register/request-otp", json=reg_payload)
    if req_res.status_code != 200:
        return {"_error_status": req_res.status_code, "_error": req_res.json()}

    with mock.patch.object(
        farmer_router,
        "verify_otp_challenge",
        return_value={"challenge_id": "chk_s1_ext", "verified": True},
    ):
        ver_res = client.post(
            "/api/auth/register/verify-otp",
            json={"email": email, "otp": "123456", "channel": reg_payload.get("verificationChannel", "email")},
        )
    if ver_res.status_code != 200:
        return {"_error_status": ver_res.status_code, "_error": ver_res.json()}
    return ver_res.json()


class TestSession1RegistrationAndLandDB(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_s1_ext.db"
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

    def test_1_register_with_multiple_crops_cultivable_land_login_and_crud(self) -> None:
        reg_payload = {
            "name": "Kiran Pawar",
            "mobile": "9876509001",
            "email": "kiran.pawar@example.com",
            "password": "Kiran2026Pass",
            "country": "India",
            "state": "Maharashtra",
            "district": "Kolhapur",
            "taluka": "Karvir",
            "village": "Kagal",
            "farmArea": "10 acres",
            "totalFarmAcres": 10.0,
            "cultivableAcres": 9.0,
            "nonCultivableAcres": 1.0,
            "soilType": "Black Cotton Soil",
            "soilTestInfo": "pH 7.1, Organic Carbon 0.65%",
            "water": "Abundant (canal + borewell)",
            "waterSource": "Canal",
            "irrigationFacilities": "Drip Irrigation",
            "farmingExperience": "10–20 years",
            "farmingType": "Integrated Farming (Crop + Livestock)",
            "language": "मराठी (Marathi)",
            "initialCrops": [
                {
                    "cropName": "Soybean",
                    "allocatedAcres": 3.0,
                    "sowingDate": "2026-06-20",
                    "currentGrowthStage": "Vegetative",
                    "expectedHarvestDate": "2026-10-15",
                },
                {
                    "cropName": "Cotton",
                    "allocatedAcres": 2.0,
                    "sowingDate": "2026-06-25",
                    "currentGrowthStage": "Flowering",
                },
                {
                    "cropName": "Turmeric",
                    "allocatedAcres": 1.0,
                    "sowingDate": "2026-05-15",
                    "currentGrowthStage": "Vegetative",
                    "expectedHarvestDate": "2027-01-20",
                },
            ],
        }
        ver = _mock_otp_and_register(self.client, reg_payload)
        self.assertNotIn("_error_status", ver, ver)
        token = ver["token"]
        farmer = ver["farmer"]
        self.assertEqual(farmer["totalFarmAcres"], 10.0)
        self.assertEqual(farmer["cultivableAcres"], 9.0)
        self.assertEqual(farmer["nonCultivableAcres"], 1.0)
        self.assertEqual(farmer["allocatedAcres"], 6.0)
        self.assertEqual(farmer["remainingAcres"], 3.0)  # 9.0 cultivable - 6.0 allocated
        self.assertEqual(farmer["farmingExperience"], "10–20 years")
        self.assertEqual(farmer["farmingType"], "Integrated Farming (Crop + Livestock)")
        self.assertEqual(farmer["soilTestInfo"], "pH 7.1, Organic Carbon 0.65%")
        self.assertEqual(len(farmer["allocations"]), 3)
        soy = next(a for a in farmer["allocations"] if a["cropName"] == "Soybean")
        self.assertEqual(soy["expectedHarvestDate"], "2026-10-15")

        # Existing farmer login returns same complete farm data
        login_res = self.client.post(
            "/api/auth/login",
            json={"email": "kiran.pawar@example.com", "password": "Kiran2026Pass"},
        )
        self.assertEqual(login_res.status_code, 200, login_res.text)
        login_farmer = login_res.json()["farmer"]
        self.assertEqual(login_farmer["cultivableAcres"], 9.0)
        self.assertEqual(login_farmer["remainingAcres"], 3.0)

        headers = {"Authorization": f"Bearer {token}"}

        # Allocation exceeding cultivable land (3.0 remaining out of 9.0 cultivable, even though total=10.0)
        over_res = self.client.post(
            "/api/farmer/allocations",
            headers=headers,
            json={"cropName": "Onion", "allocatedAcres": 3.5, "cropStatus": "active"},
        )
        self.assertEqual(over_res.status_code, 422, over_res.text)

        # Adding 2.5 acres leaves 0.5 acres remaining
        add_res = self.client.post(
            "/api/farmer/allocations",
            headers=headers,
            json={
                "cropName": "Onion",
                "allocatedAcres": 2.5,
                "sowingDate": "2026-07-01",
                "expectedHarvestDate": "2026-11-10",
                "currentGrowthStage": "Sowing",
                "cropStatus": "active",
            },
        )
        self.assertEqual(add_res.status_code, 201, add_res.text)
        self.assertEqual(add_res.json()["summary"]["remainingAcres"], 0.5)
        self.assertEqual(add_res.json()["allocation"]["expectedHarvestDate"], "2026-11-10")
        onion_id = add_res.json()["allocation"]["id"]

        # Update allocation growth stage, dates & acreage cleanly
        upd_res = self.client.put(
            f"/api/farmer/allocations/{onion_id}",
            headers=headers,
            json={
                "allocatedAcres": 1.5,
                "currentGrowthStage": "Vegetative",
                "expectedHarvestDate": "2026-11-15",
                "confirm": True,
            },
        )
        self.assertEqual(upd_res.status_code, 200, upd_res.text)
        self.assertEqual(upd_res.json()["summary"]["remainingAcres"], 1.5)
        self.assertEqual(upd_res.json()["allocation"]["expectedHarvestDate"], "2026-11-15")

        # Shrinking cultivableAcres below active allocations (7.5) is rejected
        bad_cult = self.client.put(
            "/api/farmer/profile",
            headers=headers,
            json={"totalFarmAcres": 10.0, "cultivableAcres": 7.0, "nonCultivableAcres": 3.0},
        )
        self.assertEqual(bad_cult.status_code, 422)

        # Profile editing updates new fields cleanly
        ok_prof = self.client.put(
            "/api/farmer/profile",
            headers=headers,
            json={
                "farmingExperience": "20+ years",
                "farmingType": "Organic Farming",
                "soilTestInfo": "pH 6.9, High Organic Carbon",
                "totalFarmAcres": 10.0,
                "cultivableAcres": 8.0,
                "nonCultivableAcres": 2.0,
            },
        )
        self.assertEqual(ok_prof.status_code, 200, ok_prof.text)
        prof_body = ok_prof.json()
        self.assertEqual(prof_body["farmingExperience"], "20+ years")
        self.assertEqual(prof_body["cultivableAcres"], 8.0)
        self.assertEqual(prof_body["nonCultivableAcres"], 2.0)
        self.assertEqual(prof_body["remainingAcres"], 0.5)  # 8.0 cultivable - 7.5 allocated

        # Delete allocation recalculates remaining land cleanly
        del_res = self.client.delete(f"/api/farmer/allocations/{onion_id}?confirm=true", headers=headers)
        self.assertEqual(del_res.status_code, 200, del_res.text)
        self.assertEqual(del_res.json()["summary"]["remainingAcres"], 2.0)  # 8.0 - 6.0

    def test_2_registration_without_crops_and_validation_rejections_and_isolation(self) -> None:
        # 1. Registration without any crop allocations succeeds cleanly
        no_crop_ver = _mock_otp_and_register(
            self.client,
            {
                "name": "Meera Kulkarni",
                "mobile": "9876509002",
                "email": "meera@example.com",
                "password": "Meera2026Pass",
                "state": "Maharashtra",
                "district": "Pune",
                "village": "Junnar",
                "farmArea": "5 acres",
                "totalFarmAcres": 5.0,
                "cultivableAcres": 4.5,
                "nonCultivableAcres": 0.5,
                "initialCrops": [],
            },
        )
        self.assertNotIn("_error_status", no_crop_ver, no_crop_ver)
        self.assertEqual(no_crop_ver["farmer"]["allocations"], [])
        self.assertEqual(no_crop_ver["farmer"]["remainingAcres"], 4.5)

        # 2. Invalid registrations: exceeding cultivable, zero/negative acres, cultivable+nonCultivable mismatch
        bad_payloads = [
            {
                "name": "Bad Over",
                "mobile": "9876509003",
                "email": "bad1@example.com",
                "password": "Pass2026word",
                "totalFarmAcres": 10.0,
                "cultivableAcres": 6.0,
                "nonCultivableAcres": 4.0,
                "initialCrops": [
                    {"cropName": "Soybean", "allocatedAcres": 4.0},
                    {"cropName": "Cotton", "allocatedAcres": 2.5},
                ],
            },
            {
                "name": "Bad Zero",
                "mobile": "9876509004",
                "email": "bad2@example.com",
                "password": "Pass2026word",
                "totalFarmAcres": 10.0,
                "initialCrops": [{"cropName": "Soybean", "allocatedAcres": 0}],
            },
            {
                "name": "Bad Negative",
                "mobile": "9876509005",
                "email": "bad3@example.com",
                "password": "Pass2026word",
                "totalFarmAcres": 10.0,
                "initialCrops": [{"cropName": "Soybean", "allocatedAcres": -1.5}],
            },
            {
                "name": "Bad Breakdown",
                "mobile": "9876509006",
                "email": "bad4@example.com",
                "password": "Pass2026word",
                "totalFarmAcres": 10.0,
                "cultivableAcres": 8.0,
                "nonCultivableAcres": 3.0,
            },
            {
                "name": "Bad Dates",
                "mobile": "9876509007",
                "email": "bad5@example.com",
                "password": "Pass2026word",
                "totalFarmAcres": 10.0,
                "initialCrops": [
                    {
                        "cropName": "Soybean",
                        "allocatedAcres": 2.0,
                        "sowingDate": "2026-08-10",
                        "expectedHarvestDate": "2026-07-01",
                    }
                ],
            },
        ]
        for bp in bad_payloads:
            res = self.client.post("/api/auth/register/request-otp", json=bp)
            self.assertEqual(res.status_code, 422, (bp["name"], res.text))

        # 3. Cross-farmer data isolation: second farmer cannot touch first farmer's profile/allocations
        meera_tok = no_crop_ver["token"]
        meera_headers = {"Authorization": f"Bearer {meera_tok}"}
        add_m = self.client.post(
            "/api/farmer/allocations",
            headers=meera_headers,
            json={"cropName": "Tomato", "allocatedAcres": 1.5, "cropStatus": "active"},
        )
        self.assertEqual(add_m.status_code, 201)
        meera_alloc_id = add_m.json()["allocation"]["id"]

        other = _mock_otp_and_register(
            self.client,
            {
                "name": "Other Farmer",
                "mobile": "9876509008",
                "email": "other.farmer@example.com",
                "password": "Other2026Pass",
                "totalFarmAcres": 6.0,
            },
        )
        other_headers = {"Authorization": f"Bearer {other['token']}"}
        self.assertEqual(
            self.client.put(
                f"/api/farmer/allocations/{meera_alloc_id}",
                headers=other_headers,
                json={"allocatedAcres": 2.0, "confirm": True},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(
                f"/api/farmer/allocations/{meera_alloc_id}?confirm=true",
                headers=other_headers,
            ).status_code,
            404,
        )

    def test_3_json_fallback_mode_full_parity(self) -> None:
        farmers_file = self.data_dir / "farmers.json"
        with (
            mock.patch.object(db_mod, "get_raw_database_url", return_value=""),
            mock.patch.object(db_mod, "is_database_configured", return_value=False),
            mock.patch.object(farmer_router, "is_database_configured", return_value=False),
            mock.patch.object(otp_service, "is_database_configured", return_value=False),
            mock.patch.object(farmer_router, "FARMERS_FILE", farmers_file),
        ):
            db_mod.reset_engine_cache()
            ver = _mock_otp_and_register(
                self.client,
                {
                    "name": "JSON Farmer",
                    "mobile": "9876509010",
                    "email": "json.farmer@example.com",
                    "password": "Json2026Pass",
                    "totalFarmAcres": 10.0,
                    "cultivableAcres": 8.5,
                    "nonCultivableAcres": 1.5,
                    "farmingExperience": "5–10 years",
                    "farmingType": "Organic Farming",
                    "soilTestInfo": "pH 7.0",
                    "initialCrops": [
                        {
                            "cropName": "Soybean",
                            "allocatedAcres": 3.0,
                            "sowingDate": "2026-06-15",
                            "expectedHarvestDate": "2026-10-05",
                            "currentGrowthStage": "Vegetative",
                        },
                        {"cropName": "Cotton", "allocatedAcres": 2.0},
                    ],
                },
            )
            self.assertNotIn("_error_status", ver, ver)
            tok = ver["token"]
            farmer = ver["farmer"]
            self.assertEqual(farmer["cultivableAcres"], 8.5)
            self.assertEqual(farmer["nonCultivableAcres"], 1.5)
            self.assertEqual(farmer["remainingAcres"], 3.5)
            self.assertEqual(len(farmer["allocations"]), 2)

            headers = {"Authorization": f"Bearer {tok}"}
            over = self.client.post(
                "/api/farmer/allocations",
                headers=headers,
                json={"cropName": "Wheat", "allocatedAcres": 4.0, "cropStatus": "active"},
            )
            self.assertEqual(over.status_code, 422)

            ok = self.client.post(
                "/api/farmer/allocations",
                headers=headers,
                json={
                    "cropName": "Turmeric",
                    "allocatedAcres": 1.0,
                    "expectedHarvestDate": "2027-01-15",
                    "cropStatus": "active",
                },
            )
            self.assertEqual(ok.status_code, 201)
            self.assertEqual(ok.json()["summary"]["remainingAcres"], 2.5)
            tid = ok.json()["allocation"]["id"]

            del_res = self.client.delete(f"/api/farmer/allocations/{tid}?confirm=true", headers=headers)
            self.assertEqual(del_res.status_code, 200)
            self.assertEqual(del_res.json()["summary"]["remainingAcres"], 3.5)

    def test_4_legacy_0001_schema_compatibility_with_session1_fields(self) -> None:
        legacy_db = Path(self._tmpdir.name) / "legacy_0001_s1.db"
        legacy_url = f"sqlite:///{legacy_db}"
        eng = create_engine(legacy_url, future=True)
        with eng.begin() as conn:
            conn.execute(text(
                "CREATE TABLE users ("
                "id VARCHAR(64) PRIMARY KEY, email VARCHAR(254) UNIQUE NOT NULL, "
                "mobile VARCHAR(20), password_hash VARCHAR(255) NOT NULL, "
                "verified BOOLEAN NOT NULL DEFAULT 1, verified_via VARCHAR(20), "
                "registered_at VARCHAR(32), created_at DATETIME, updated_at DATETIME)"
            ))
            conn.execute(text(
                "CREATE TABLE farmer_profiles ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, user_id VARCHAR(64) UNIQUE NOT NULL, "
                "farmer_code VARCHAR(64), name VARCHAR(160) NOT NULL, phone VARCHAR(32), "
                "state VARCHAR(80), district VARCHAR(80), taluka VARCHAR(80), village VARCHAR(120), "
                "farm_area VARCHAR(64), soil_type VARCHAR(80), water_availability VARCHAR(120), "
                "current_crop VARCHAR(80), current_crop_id VARCHAR(64), season VARCHAR(64), "
                "language VARCHAR(32) NOT NULL DEFAULT 'English', weather_location VARCHAR(120), "
                "total_budget FLOAT, budget_plan_json JSON, budget_revisions_json JSON, "
                "seasonal_plan_json JSON, selected_crop_requirements_json JSON, "
                "crop_recommendation_inputs_json JSON, active_crop_recommendation_json JSON, updated_at DATETIME)"
            ))
            conn.execute(text(
                "CREATE TABLE user_preferences ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, user_id VARCHAR(64) UNIQUE NOT NULL, "
                "preferred_language VARCHAR(32) NOT NULL DEFAULT 'English', weather_location VARCHAR(120), "
                "preferred_chat_model VARCHAR(120), theme VARCHAR(20) NOT NULL DEFAULT 'light', "
                "extra_json JSON, updated_at DATETIME)"
            ))
            conn.execute(text(
                "CREATE TABLE crop_recommendations ("
                "id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, farmer_code VARCHAR(64), "
                "budget FLOAT NOT NULL DEFAULT 0, farm_details_json JSON, farmer_selected_crops_json JSON, "
                "ai_alternatives_json JSON, final_plan_json JSON, financial_summary_json JSON, created_at VARCHAR(64))"
            ))
            conn.execute(text(
                "CREATE TABLE farming_records ("
                "id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, season VARCHAR(80) NOT NULL, "
                "crop VARCHAR(80) NOT NULL, yield_text VARCHAR(80) NOT NULL, revenue VARCHAR(64) NOT NULL, "
                "profit VARCHAR(64) NOT NULL, risk VARCHAR(32) NOT NULL, score INTEGER NOT NULL DEFAULT 0, logged_at VARCHAR(64))"
            ))
            conn.execute(text(
                "CREATE TABLE otp_records ("
                "challenge_key VARCHAR(320) PRIMARY KEY, challenge_id VARCHAR(64) NOT NULL, "
                "purpose VARCHAR(32) NOT NULL, channel VARCHAR(16) NOT NULL, "
                "target VARCHAR(254) NOT NULL, salt VARCHAR(64) NOT NULL, "
                "otp_hash VARCHAR(128) NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, "
                "verified BOOLEAN NOT NULL DEFAULT 0, consumed BOOLEAN NOT NULL DEFAULT 0, "
                "created_at_ts BIGINT NOT NULL, last_sent_at_ts BIGINT NOT NULL, "
                "expires_at_ts BIGINT NOT NULL, send_history_json JSON NOT NULL)"
            ))
            conn.execute(text(
                "CREATE TABLE pending_registrations ("
                "email VARCHAR(254) PRIMARY KEY, mobile VARCHAR(20), "
                "payload_json JSON NOT NULL, created_at_ts BIGINT NOT NULL)"
            ))
            conn.execute(text(
                "CREATE TABLE farm_reports ("
                "id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, title VARCHAR(160) NOT NULL, "
                "report_format VARCHAR(32) NOT NULL DEFAULT 'JSON/PDF', source VARCHAR(64) NOT NULL DEFAULT 'AgroTech AI', "
                "summary_json JSON, generated_at VARCHAR(64))"
            ))
        eng.dispose()

        with mock.patch.dict(os.environ, {"DATABASE_URL": legacy_url}, clear=False):
            db_mod.reset_engine_cache()
            ver = _mock_otp_and_register(
                self.client,
                {
                    "name": "Legacy Schema Farmer",
                    "mobile": "9876509020",
                    "email": "legacy.s1@example.com",
                    "password": "Legacy2026Pass",
                    "totalFarmAcres": 6.0,
                    "farmingExperience": "10–20 years",
                    "farmingType": "Organic Farming",
                    "soilTestInfo": "pH 7.2",
                },
            )
            self.assertNotIn("_error_status", ver, ver)
            self.assertEqual(ver["farmer"]["farmingExperience"], "10–20 years")
            self.assertEqual(ver["farmer"]["farmingType"], "Organic Farming")
            self.assertEqual(ver["farmer"]["soilTestInfo"], "pH 7.2")


if __name__ == "__main__":
    unittest.main()
