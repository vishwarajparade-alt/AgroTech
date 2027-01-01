"""Offline Session 1 unit & concurrency tests for farmer auth hardening, location fields,
multi-crop acreage allocations, remaining-land enforcement, and Alembic schema migration.

All tests run against isolated temporary SQLite databases & mocked OTP delivery — never
touching production Aiven MySQL, Render, Vercel, or paid external services.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database as db_mod  # noqa: E402
import main as app_main  # noqa: E402
from routers import farmer as farmer_router  # noqa: E402
from services import farmer_db  # noqa: E402


def _create_farmer_in_test_db(email: str, mobile: str, password: str, total_acres: float = 10.0) -> tuple[str, dict]:
    pw_hash = farmer_router.hash_password(password)
    created = farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": f"Farmer {email.split('@')[0]}",
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": pw_hash,
            "state": "Maharashtra",
            "district": "Nashik",
            "village": "Sinnar",
            "farmArea": f"{total_acres} acres",
            "totalFarmAcres": total_acres,
            "soilType": "Black Cotton Soil",
            "waterAvailability": "Drip",
            "currentCrop": "Onion",
            "season": "Kharif 2026",
            "language": "English",
            "verified": True,
            "verifiedVia": "email",
        },
        farmer_router.hash_password,
    )
    token = farmer_router.issue_auth_token(email)
    return token, created


class TestSession1FarmerProfileAndAllocations(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session1.db"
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
        self.client = TestClient(app_main.app)

    def tearDown(self) -> None:
        self._data_dir_patch.stop()
        db_mod.reset_engine_cache()
        self._env_patch.stop()
        self._tmpdir.cleanup()

    def test_1_unauthenticated_profile_and_demo_token_return_401(self):
        # 1. Missing auth header -> 401 on GET/PUT profile & allocations
        self.assertEqual(self.client.get("/api/farmer/profile").status_code, 401)
        self.assertEqual(self.client.put("/api/farmer/profile", json={"name": "Attacker"}).status_code, 401)
        self.assertEqual(self.client.get("/api/farmer/allocations").status_code, 401)
        self.assertEqual(
            self.client.post("/api/farmer/allocations", json={"cropName": "Onion", "allocatedAcres": 1}).status_code,
            401,
        )

        # 2. Hardcoded legacy "demo-token" must be rejected with 401
        demo_headers = {"Authorization": "Bearer demo-token"}
        self.assertEqual(self.client.get("/api/farmer/profile", headers=demo_headers).status_code, 401)
        self.assertEqual(
            self.client.put("/api/farmer/profile", headers=demo_headers, json={"farmArea": "99 acres"}).status_code,
            401,
        )

    def test_2_authenticated_profile_location_and_acreage_validation(self):
        token, _ = _create_farmer_in_test_db("asha@example.com", "9876543201", "Pass1234", total_acres=10.0)
        headers = {"Authorization": f"Bearer {token}"}

        res = self.client.get("/api/farmer/profile", headers=headers)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["email"], "asha@example.com")
        self.assertEqual(body["totalFarmAcres"], 10.0)
        self.assertEqual(body["allocatedAcres"], 0.0)
        self.assertEqual(body["remainingAcres"], 10.0)
        self.assertEqual(body["locationPermissionStatus"], "unknown")
        self.assertEqual(body["locationSource"], "manual")

        # GPS coordinates without granted permission -> 422
        bad_gps = self.client.put(
            "/api/farmer/profile",
            headers=headers,
            json={
                "latitude": 19.9975,
                "longitude": 73.7898,
                "locationPermissionStatus": "denied",
                "locationSource": "gps",
            },
        )
        self.assertEqual(bad_gps.status_code, 422)

        # Granted permission with GPS coordinates succeeds; protected email cannot be overwritten
        ok_gps = self.client.put(
            "/api/farmer/profile",
            headers=headers,
            json={
                "email": "hijack@example.com",
                "totalFarmAcres": 12.5,
                "latitude": 19.9975,
                "longitude": 73.7898,
                "locationPermissionStatus": "granted",
                "locationSource": "gps",
            },
        )
        self.assertEqual(ok_gps.status_code, 200)
        updated = ok_gps.json()
        self.assertEqual(updated["email"], "asha@example.com")
        self.assertEqual(updated["totalFarmAcres"], 12.5)
        self.assertEqual(updated["remainingAcres"], 12.5)
        self.assertAlmostEqual(updated["latitude"], 19.9975, places=4)
        self.assertEqual(updated["locationPermissionStatus"], "granted")
        self.assertEqual(updated["locationSource"], "gps")

    def test_3_4_5_6_7_allocations_isolation_remaining_land_update_delete_and_confirm(self):
        token_a, _ = _create_farmer_in_test_db("farmera@example.com", "9876543211", "Pass1234", total_acres=10.0)
        token_b, _ = _create_farmer_in_test_db("farmerb@example.com", "9876543212", "Pass1234", total_acres=8.0)
        headers_a = {"Authorization": f"Bearer {token_a}"}
        headers_b = {"Authorization": f"Bearer {token_b}"}

        # 5. Remaining acreage math: 10 - (3 Mango + 2 Onion + 1 Tomato) = 4 acres
        for crop_name, acres, status_val in [
            ("Mango", 3.0, "active"),
            ("Onion", 2.0, "planned"),
            ("Tomato", 1.0, "active"),
        ]:
            create_res = self.client.post(
                "/api/farmer/allocations",
                headers=headers_a,
                json={"cropName": crop_name, "allocatedAcres": acres, "cropStatus": status_val, "season": "Kharif 2026"},
            )
            self.assertEqual(create_res.status_code, 201)

        list_a = self.client.get("/api/farmer/allocations", headers=headers_a).json()
        self.assertEqual(list_a["totalAcres"], 10.0)
        self.assertEqual(list_a["allocatedAcres"], 6.0)
        self.assertEqual(list_a["remainingAcres"], 4.0)
        self.assertEqual(len(list_a["allocations"]), 3)
        onion_alloc = next(a for a in list_a["allocations"] if a["cropName"] == "Onion")

        # 4. Over-allocation rejected (4.5 > 4.0 remaining)
        over_res = self.client.post(
            "/api/farmer/allocations",
            headers=headers_a,
            json={"cropName": "Soybean", "allocatedAcres": 4.5, "cropStatus": "planned"},
        )
        self.assertEqual(over_res.status_code, 422)
        self.assertIn("exceeds remaining land", over_res.json()["detail"].lower())

        # Shrinking total farm acreage below allocated 6.0 acres rejected
        shrink_res = self.client.put("/api/farmer/profile", headers=headers_a, json={"totalFarmAcres": 5.0})
        self.assertEqual(shrink_res.status_code, 422)

        # 3. Farmer B cannot view, update, or delete Farmer A's allocations
        self.assertEqual(len(self.client.get("/api/farmer/allocations", headers=headers_b).json()["allocations"]), 0)
        self.assertEqual(
            self.client.put(
                f"/api/farmer/allocations/{onion_alloc['id']}",
                headers=headers_b,
                json={"allocatedAcres": 1.0},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(f"/api/farmer/allocations/{onion_alloc['id']}", headers=headers_b).status_code,
            404,
        )

        # 6. Updating an allocation recalculates remaining acreage cleanly
        upd_res = self.client.put(
            f"/api/farmer/allocations/{onion_alloc['id']}",
            headers=headers_a,
            json={"allocatedAcres": 3.5},
        )
        self.assertEqual(upd_res.status_code, 200)
        self.assertEqual(upd_res.json()["summary"]["allocatedAcres"], 7.5)
        self.assertEqual(upd_res.json()["summary"]["remainingAcres"], 2.5)

        # Updating beyond remaining land rejected cleanly
        bad_upd = self.client.put(
            f"/api/farmer/allocations/{onion_alloc['id']}",
            headers=headers_a,
            json={"allocatedAcres": 6.5},
        )
        self.assertEqual(bad_upd.status_code, 422)

        # Save a dependent budget plan -> subsequent allocation edit/delete requires confirm=true
        self.client.put(
            "/api/farmer/profile",
            headers=headers_a,
            json={"budgetPlan": {"seeds": 12000}},
        )
        unconfirmed_upd = self.client.put(
            f"/api/farmer/allocations/{onion_alloc['id']}",
            headers=headers_a,
            json={"allocatedAcres": 2.0},
        )
        self.assertEqual(unconfirmed_upd.status_code, 409)
        self.assertEqual(unconfirmed_upd.json()["detail"]["code"], "CONFIRMATION_REQUIRED")

        confirmed_upd = self.client.put(
            f"/api/farmer/allocations/{onion_alloc['id']}",
            headers=headers_a,
            json={"allocatedAcres": 2.0, "confirm": True},
        )
        self.assertEqual(confirmed_upd.status_code, 200)
        self.assertEqual(confirmed_upd.json()["summary"]["remainingAcres"], 4.0)

        # 7. Deleting allocation frees acreage cleanly (with confirmation gate when dependent plan exists)
        self.assertEqual(
            self.client.delete(f"/api/farmer/allocations/{onion_alloc['id']}", headers=headers_a).status_code,
            409,
        )
        del_res = self.client.delete(
            f"/api/farmer/allocations/{onion_alloc['id']}?confirm=true",
            headers=headers_a,
        )
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(del_res.json()["summary"]["allocatedAcres"], 4.0)
        self.assertEqual(del_res.json()["summary"]["remainingAcres"], 6.0)

    def test_8_concurrent_allocations_cannot_overallocate(self):
        token, _ = _create_farmer_in_test_db("race@example.com", "9876543219", "Pass1234", total_acres=10.0)
        headers = {"Authorization": f"Bearer {token}"}

        def _try_allocate(crop_name: str) -> int:
            local_client = TestClient(app_main.app)
            r = local_client.post(
                "/api/farmer/allocations",
                headers=headers,
                json={"cropName": crop_name, "allocatedAcres": 6.0, "cropStatus": "active"},
            )
            return r.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_try_allocate, "Cotton")
            f2 = pool.submit(_try_allocate, "Soybean")
            statuses = sorted([f1.result(), f2.result()])

        self.assertEqual(statuses, [201, 422])
        summary = self.client.get("/api/farmer/allocations", headers=headers).json()
        self.assertEqual(summary["allocatedAcres"], 6.0)
        self.assertEqual(summary["remainingAcres"], 4.0)

    def test_9_existing_auth_otp_registration_and_login_preserved(self):
        # Capture the real generated OTP code at the final delivery transport so DB OTP hashing/verification runs end-to-end
        captured_otps: list[str] = []

        def _capture_email_otp(recipient_email: str, code: str, purpose_label: str) -> None:
            captured_otps.append(code)

        with mock.patch("services.otp_service._send_real_email_otp", side_effect=_capture_email_otp):
            req_res = self.client.post(
                "/api/auth/register/request-otp",
                json={
                    "name": "Ravi Kulkarni",
                    "mobile": "9876543299",
                    "email": "ravi@example.com",
                    "password": "Pass1234",
                    "verificationChannel": "email",
                    "state": "Maharashtra",
                    "district": "Pune",
                    "village": "Baramati",
                    "farmArea": "8 acres",
                    "totalFarmAcres": 8.0,
                    "locationPermissionStatus": "denied",
                    "locationSource": "manual",
                },
            )
            self.assertEqual(req_res.status_code, 200)
            self.assertEqual(len(captured_otps), 1)

        ver_res = self.client.post(
            "/api/auth/register/verify-otp",
            json={
                "email": "ravi@example.com",
                "mobile": "9876543299",
                "channel": "email",
                "otp": captured_otps[0],
            },
        )
        self.assertEqual(ver_res.status_code, 200)
        ver_body = ver_res.json()
        self.assertIn("token", ver_body)
        self.assertIn("refresh_token", ver_body)
        self.assertEqual(ver_body["farmer"]["totalFarmAcres"], 8.0)

        # Login + Refresh + Session check + Forgot Password OTP & Reset
        login_res = self.client.post(
            "/api/auth/login",
            json={"email": "ravi@example.com", "password": "Pass1234"},
        )
        self.assertEqual(login_res.status_code, 200)
        tok = login_res.json()["token"]
        rf = login_res.json()["refresh_token"]

        sess_res = self.client.get("/api/auth/session", headers={"Authorization": f"Bearer {tok}"})
        self.assertEqual(sess_res.status_code, 200)
        self.assertTrue(sess_res.json()["authenticated"])

        ref_res = self.client.post("/api/auth/refresh", json={"refresh_token": rf})
        self.assertEqual(ref_res.status_code, 200)
        self.assertIn("token", ref_res.json())

        with mock.patch("services.otp_service._send_real_email_otp", side_effect=_capture_email_otp):
            fp_req = self.client.post(
                "/api/auth/forgot-password/request-otp",
                json={"identifier": "ravi@example.com", "channel": "email"},
            )
            self.assertEqual(fp_req.status_code, 200)
            self.assertEqual(len(captured_otps), 2)

        fp_ver = self.client.post(
            "/api/auth/forgot-password/verify-otp",
            json={"identifier": "ravi@example.com", "channel": "email", "otp": captured_otps[1]},
        )
        self.assertEqual(fp_ver.status_code, 200)
        reset_tok = fp_ver.json()["reset_token"]

        fp_reset = self.client.post(
            "/api/auth/forgot-password/reset",
            json={"reset_token": reset_tok, "new_password": "NewPass567", "confirm_password": "NewPass567"},
        )
        self.assertEqual(fp_reset.status_code, 200)
        relogin = self.client.post(
            "/api/auth/login",
            json={"email": "ravi@example.com", "password": "NewPass567"},
        )
        self.assertEqual(relogin.status_code, 200)

    def test_alembic_0001_to_0002_upgrade_and_downgrade_on_temp_sqlite(self):
        alembic_db = Path(self._tmpdir.name) / "alembic_verify.db"
        cfg = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        cfg.set_main_option("sqlalchemy.url", f"sqlite:///{alembic_db}")

        alembic_command.upgrade(cfg, "0001_initial_agrotech")
        alembic_command.upgrade(cfg, "head")

        from sqlalchemy import create_engine, inspect as sa_inspect
        eng = create_engine(f"sqlite:///{alembic_db}")
        insp = sa_inspect(eng)
        tables = set(insp.get_table_names())
        self.assertIn("farm_crop_allocations", tables)
        profile_cols = {c["name"] for c in insp.get_columns("farmer_profiles")}
        self.assertTrue(
            {"total_farm_acres", "latitude", "longitude", "location_permission_status", "location_source"}.issubset(
                profile_cols
            )
        )

        # Confirm clean reversible downgrade back to 0001
        alembic_command.downgrade(cfg, "0001_initial_agrotech")
        insp2 = sa_inspect(eng)
        self.assertNotIn("farm_crop_allocations", set(insp2.get_table_names()))
        eng.dispose()

    def test_acreage_rounding_rejects_sub_centiacre_allocation(self):
        from decimal import Decimal
        from fastapi import HTTPException

        # Sub-0.01 acres rounding to 0.00 must be rejected when allow_zero=False
        with self.assertRaises(HTTPException) as ctx:
            farmer_db.parse_acreage_decimal("0.004", allow_zero=False)
        self.assertEqual(ctx.exception.status_code, 422)

        self.assertEqual(farmer_db.parse_acreage_decimal("0.005", allow_zero=False), Decimal("0.01"))
        self.assertEqual(farmer_db.parse_acreage_decimal("0.004", allow_zero=True), Decimal("0.00"))

        token, _ = _create_farmer_in_test_db("tiny@example.com", "9876543288", "Pass1234", total_acres=5.0)
        headers = {"Authorization": f"Bearer {token}"}
        api_res = self.client.post(
            "/api/farmer/allocations",
            headers=headers,
            json={"cropName": "Tomato", "allocatedAcres": 0.004, "cropStatus": "planned"},
        )
        self.assertEqual(api_res.status_code, 422)
        summary = self.client.get("/api/farmer/allocations", headers=headers).json()
        self.assertEqual(summary["allocatedAcres"], 0.0)
        self.assertEqual(len(summary["allocations"]), 0)

    def test_json_fallback_profile_farm_area_null_parity(self):
        json_data_dir = Path(self._tmpdir.name) / "json_only_data"
        json_data_dir.mkdir(parents=True, exist_ok=True)
        farmers_file = json_data_dir / "farmers.json"
        email = "jsonfarmer@example.com"
        farmers_file.write_text(
            farmer_router.json.dumps(
                {
                    email: {
                        "id": "farmer_json_01",
                        "name": "Json Farmer",
                        "email": email,
                        "mobile": "9876543277",
                        "phone": "9876543277",
                        "password": farmer_router.hash_password("Pass1234"),
                        "farmArea": "5 acres",
                        "totalFarmAcres": 5.0,
                        "allocations": [],
                    }
                }
            ),
            encoding="utf-8",
        )
        tok = farmer_router.issue_auth_token(email)
        headers = {"Authorization": f"Bearer {tok}"}

        with (
            mock.patch.object(farmer_router, "is_database_configured", return_value=False),
            mock.patch.object(farmer_router, "DATA_DIR", json_data_dir),
            mock.patch.object(farmer_router, "FARMERS_FILE", farmers_file),
        ):

            # 1. Create an active allocation (2.5 acres)
            c_res = self.client.post(
                "/api/farmer/allocations",
                headers=headers,
                json={"cropName": "Soybean", "allocatedAcres": 2.5, "cropStatus": "active"},
            )
            self.assertEqual(c_res.status_code, 201)

            # 2. Clearing farmArea=None while active allocation exists must be rejected (422) and preserve allocation
            rej_res = self.client.put("/api/farmer/profile", headers=headers, json={"farmArea": None})
            self.assertEqual(rej_res.status_code, 422)
            allocs_after_rej = self.client.get("/api/farmer/allocations", headers=headers).json()
            self.assertEqual(len(allocs_after_rej["allocations"]), 1)
            self.assertEqual(allocs_after_rej["allocatedAcres"], 2.5)

            # 3. Valid profile updates continue working cleanly
            ok_upd = self.client.put(
                "/api/farmer/profile",
                headers=headers,
                json={"village": "Kalwan", "totalFarmAcres": 6.0},
            )
            self.assertEqual(ok_upd.status_code, 200)
            self.assertEqual(ok_upd.json()["village"], "Kalwan")
            self.assertEqual(ok_upd.json()["remainingAcres"], 3.5)

            # 4. Mark allocation harvested -> no active/planned acres -> farmArea=None now succeeds & preserves harvested record
            alloc_id = allocs_after_rej["allocations"][0]["id"]
            harv_res = self.client.put(
                f"/api/farmer/allocations/{alloc_id}",
                headers=headers,
                json={"cropStatus": "harvested"},
            )
            self.assertEqual(harv_res.status_code, 200)
            clear_res = self.client.put("/api/farmer/profile", headers=headers, json={"farmArea": None})
            self.assertEqual(clear_res.status_code, 200)
            self.assertIsNone(clear_res.json()["totalFarmAcres"])
            self.assertEqual(len(clear_res.json()["allocations"]), 1)
            self.assertEqual(clear_res.json()["allocations"][0]["cropStatus"], "harvested")


if __name__ == "__main__":
    unittest.main(verbosity=2)
