"""Offline Session 2 regression tests for Farmer Profile, Farm Plots, Existing Crop
Allocations, Dashboard Summary, Persistence Across Restarts/Re-logins, and Dual Mode Parity.

All tests run against isolated temporary SQLite databases & mocked JSON storage — never
touching production Aiven MySQL, Render, Vercel, or external paid services.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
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


class TestSession2FarmManagement(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session2.db"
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

    def _register_and_login_farmer(
        self,
        *,
        email: str = "s2farmer@example.com",
        mobile: str = "9876501234",
        password: str = "Farm2026Pass",
        total_acres: float = 10.0,
    ) -> tuple[str, dict]:
        reg_payload = {
            "name": "Suresh Deshmukh",
            "mobile": mobile,
            "email": email,
            "password": password,
            "country": "India",
            "state": "Maharashtra",
            "district": "Pune",
            "taluka": "Baramati",
            "village": "Malegaon",
            "farmArea": f"{total_acres} acres",
            "totalFarmAcres": total_acres,
            "soilType": "Black Cotton Soil",
            "water": "Moderate (borewell + canal)",
            "waterSource": "Borewell + Canal",
            "irrigationFacilities": "Drip & Sprinkler",
            "currentCrop": "Soybean",
            "season": "Kharif 2026",
            "language": "मराठी (Marathi)",
            "latitude": 18.1517,
            "longitude": 74.5777,
            "locationPermissionStatus": "granted",
            "locationSource": "gps",
            "verificationChannel": "email",
        }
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
            req_res = self.client.post("/api/auth/register/request-otp", json=reg_payload)
        self.assertEqual(req_res.status_code, 200, req_res.text)

        with mock.patch.object(
            farmer_router,
            "verify_otp_challenge",
            return_value={"challenge_id": "chk_s2_01", "verified": True},
        ):
            ver_res = self.client.post(
                "/api/auth/register/verify-otp",
                json={"email": email, "otp": "123456", "channel": "email"},
            )
        self.assertEqual(ver_res.status_code, 200, ver_res.text)
        body = ver_res.json()
        return body["token"], body["farmer"]

    def test_1_full_registration_profile_plots_crops_dashboard_and_restart_persistence_db_mode(self):
        # 1. Register farmer with country, taluka, waterSource, irrigationFacilities, GPS, language
        token, farmer = self._register_and_login_farmer(total_acres=10.0)
        headers = {"Authorization": f"Bearer {token}"}
        self.assertEqual(farmer["country"], "India")
        self.assertEqual(farmer["taluka"], "Baramati")
        self.assertEqual(farmer["waterSource"], "Borewell + Canal")
        self.assertEqual(farmer["irrigationFacilities"], "Drip & Sprinkler")
        self.assertEqual(farmer["totalFarmAcres"], 10.0)
        self.assertEqual(farmer["locationSource"], "gps")
        self.assertEqual(farmer["locationPermissionStatus"], "granted")

        # 2. Unauthenticated dashboard summary must return 401
        self.assertEqual(self.client.get("/api/farmer/dashboard-summary").status_code, 401)
        self.assertEqual(self.client.get("/api/farmer/plots").status_code, 401)

        # 3. Create 2 farm plots totaling 8.00 acres (valid within 10.00 farm)
        p1_res = self.client.post(
            "/api/farmer/plots",
            headers=headers,
            json={
                "plotName": "North Canal Block A",
                "acres": 5.5,
                "soilType": "Black Cotton Soil",
                "waterAvailability": "Abundant",
                "waterSource": "Canal",
                "irrigationFacility": "Drip Irrigation",
                "notes": "Fertile black soil block",
            },
        )
        self.assertEqual(p1_res.status_code, 201, p1_res.text)
        plot_a_id = p1_res.json()["plot"]["id"]

        p2_res = self.client.post(
            "/api/farmer/plots",
            headers=headers,
            json={
                "plotName": "South Well Block B",
                "acres": 2.5,
                "soilType": "Clay Loam",
                "waterSource": "Borewell",
                "irrigationFacility": "Sprinkler",
            },
        )
        self.assertEqual(p2_res.status_code, 201, p2_res.text)
        plot_b_id = p2_res.json()["plot"]["id"]

        # Exceeding total farm acreage with another plot -> 422
        over_plot = self.client.post(
            "/api/farmer/plots",
            headers=headers,
            json={"plotName": "Excess Block C", "acres": 2.5},
        )
        self.assertEqual(over_plot.status_code, 422)

        # Invalid/zero/sub-0.01 plot acreage rejected -> 422
        for bad_acre in [0, -1.5, 0.004]:
            res = self.client.post(
                "/api/farmer/plots",
                headers=headers,
                json={"plotName": "Bad Plot", "acres": bad_acre},
            )
            self.assertEqual(res.status_code, 422)

        # 4. Add multiple crop allocations with variety, sowingDate, currentGrowthStage, irrigationMethod & plotId
        c1 = self.client.post(
            "/api/farmer/allocations",
            headers=headers,
            json={
                "plotId": plot_a_id,
                "cropName": "Soybean",
                "variety": "JS-335",
                "allocatedAcres": 3.25,
                "season": "Kharif 2026",
                "sowingDate": "2026-06-20",
                "currentGrowthStage": "Vegetative",
                "cropStatus": "active",
                "irrigationMethod": "Drip Irrigation",
                "soilNotes": "Basal DAP applied",
            },
        )
        self.assertEqual(c1.status_code, 201, c1.text)
        self.assertEqual(c1.json()["allocation"]["plotId"], plot_a_id)
        self.assertEqual(c1.json()["allocation"]["plotName"], "North Canal Block A")
        self.assertEqual(c1.json()["allocation"]["variety"], "JS-335")
        self.assertEqual(c1.json()["allocation"]["sowingDate"], "2026-06-20")
        self.assertEqual(c1.json()["allocation"]["currentGrowthStage"], "Vegetative")
        self.assertEqual(c1.json()["allocation"]["irrigationMethod"], "Drip Irrigation")

        # Exceeding plot capacity (3.00 on Plot A where 2.25 remains) -> 422
        over_plot_crop = self.client.post(
            "/api/farmer/allocations",
            headers=headers,
            json={
                "plotId": plot_a_id,
                "cropName": "Cotton",
                "allocatedAcres": 3.0,
                "cropStatus": "planned",
            },
        )
        self.assertEqual(over_plot_crop.status_code, 422)
        self.assertIn("north canal block a", over_plot_crop.json()["detail"].lower())

        # Valid allocation on Plot B + Farm-level allocation + Harvested historical crop
        c2 = self.client.post(
            "/api/farmer/allocations",
            headers=headers,
            json={
                "plotId": plot_b_id,
                "cropName": "Onion",
                "variety": "Bhima Kiran",
                "allocatedAcres": 2.50,
                "cropStatus": "planned",
                "sowingDate": "2026-10-15",
                "currentGrowthStage": "Land Preparation",
                "irrigationMethod": "Sprinkler",
            },
        )
        self.assertEqual(c2.status_code, 201, c2.text)

        c3 = self.client.post(
            "/api/farmer/allocations",
            headers=headers,
            json={
                "cropName": "Mango",
                "variety": "Kesar",
                "allocatedAcres": 1.15,
                "cropStatus": "active",
                "irrigationMethod": "Drip Irrigation",
            },
        )
        self.assertEqual(c3.status_code, 201, c3.text)

        c4_harvested = self.client.post(
            "/api/farmer/allocations",
            headers=headers,
            json={
                "cropName": "Wheat",
                "allocatedAcres": 4.0,
                "cropStatus": "harvested",
            },
        )
        self.assertEqual(c4_harvested.status_code, 201, c4_harvested.text)

        # Decimal exact math: 10.00 - (3.25 + 2.50 + 1.15) = 3.10 remaining, 6.90 occupied
        dash = self.client.get("/api/farmer/dashboard-summary", headers=headers)
        self.assertEqual(dash.status_code, 200, dash.text)
        summary = dash.json()
        self.assertEqual(summary["totalAcres"], 10.0)
        self.assertEqual(summary["occupiedAcres"], 6.9)
        self.assertEqual(summary["remainingAcres"], 3.1)
        self.assertEqual(summary["utilizationPct"], 69.0)
        self.assertEqual(summary["plotCount"], 2)
        self.assertEqual(summary["totalPlotAcres"], 8.0)
        self.assertEqual(summary["activeCropCount"], 3)
        self.assertEqual(summary["totalCropCount"], 4)
        self.assertEqual(summary["location"]["taluka"], "Baramati")
        self.assertEqual(summary["location"]["country"], "India")
        self.assertEqual(summary["soilAndWater"]["waterSource"], "Borewell + Canal")
        self.assertEqual(summary["soilAndWater"]["irrigationFacilities"], "Drip & Sprinkler")

        # Shrinking total farm acres below mapped plots (8.00) or occupied crops rejected -> 422
        self.assertEqual(
            self.client.put("/api/farmer/profile", headers=headers, json={"totalFarmAcres": 7.5}).status_code,
            422,
        )

        # Increasing total farm acres updates remaining land AND preserves all crops & plots
        inc_res = self.client.put(
            "/api/farmer/profile",
            headers=headers,
            json={"totalFarmAcres": 12.5, "waterSource": "Farm Pond + Borewell"},
        )
        self.assertEqual(inc_res.status_code, 200, inc_res.text)
        self.assertEqual(inc_res.json()["totalFarmAcres"], 12.5)
        self.assertEqual(inc_res.json()["remainingAcres"], 5.6)
        self.assertEqual(inc_res.json()["waterSource"], "Farm Pond + Borewell")
        self.assertEqual(len(inc_res.json()["allocations"]), 4)

        # Deleting a plot with linked crops requires confirmation (409), then keeps crops detached
        del_unconfirmed = self.client.delete(f"/api/farmer/plots/{plot_b_id}", headers=headers)
        self.assertEqual(del_unconfirmed.status_code, 409)
        self.assertEqual(del_unconfirmed.json()["detail"]["code"], "CONFIRMATION_REQUIRED")

        del_confirmed = self.client.delete(f"/api/farmer/plots/{plot_b_id}?confirm=true", headers=headers)
        self.assertEqual(del_confirmed.status_code, 200, del_confirmed.text)
        self.assertEqual(len(del_confirmed.json()["plots"]), 1)
        onion_after = next(
            a for a in del_confirmed.json()["summary"]["allocations"] if a["cropName"] == "Onion"
        )
        self.assertEqual(onion_after["plotId"], "")
        self.assertEqual(onion_after["plotName"], "")
        self.assertEqual(onion_after["allocatedAcres"], 2.5)

        # 5. Simulate backend restart + logout/re-login persistence
        farmer_router.TOKEN_STORE.clear()
        db_mod.reset_engine_cache()

        login_res = self.client.post(
            "/api/auth/login",
            json={"email": "s2farmer@example.com", "password": "Farm2026Pass"},
        )
        self.assertEqual(login_res.status_code, 200, login_res.text)
        fresh_token = login_res.json()["token"]
        fresh_headers = {"Authorization": f"Bearer {fresh_token}"}

        reloaded_dash = self.client.get("/api/farmer/dashboard-summary", headers=fresh_headers)
        self.assertEqual(reloaded_dash.status_code, 200)
        reloaded = reloaded_dash.json()
        self.assertEqual(reloaded["totalAcres"], 12.5)
        self.assertEqual(reloaded["occupiedAcres"], 6.9)
        self.assertEqual(reloaded["remainingAcres"], 5.6)
        self.assertEqual(reloaded["plotCount"], 1)
        self.assertEqual(reloaded["totalCropCount"], 4)
        self.assertEqual(reloaded["soilAndWater"]["waterSource"], "Farm Pond + Borewell")

    def test_2_json_fallback_mode_parity_for_plots_crops_dashboard_and_relogin(self):
        json_dir = Path(self._tmpdir.name) / "json_s2"
        json_dir.mkdir(parents=True, exist_ok=True)
        farmers_file = json_dir / "farmers.json"
        farmers_file.write_text(json.dumps({}), encoding="utf-8")

        with (
            mock.patch.object(farmer_router, "is_database_configured", return_value=False),
            mock.patch.object(farmer_router, "DATA_DIR", json_dir),
            mock.patch.object(farmer_router, "FARMERS_FILE", farmers_file),
            mock.patch.object(farmer_router, "TOKEN_STORE", {}),
        ):
            token, _ = self._register_and_login_farmer(
                email="json_s2@example.com",
                mobile="9876509988",
                total_acres=8.0,
            )
            headers = {"Authorization": f"Bearer {token}"}

            p_res = self.client.post(
                "/api/farmer/plots",
                headers=headers,
                json={"plotName": "East Block", "acres": 4.0, "soilType": "Red Soil", "waterSource": "Open Well"},
            )
            self.assertEqual(p_res.status_code, 201, p_res.text)
            plot_id = p_res.json()["plot"]["id"]

            a1 = self.client.post(
                "/api/farmer/allocations",
                headers=headers,
                json={
                    "plotId": plot_id,
                    "cropName": "Pomegranate",
                    "variety": "Bhagwa",
                    "allocatedAcres": 2.75,
                    "cropStatus": "active",
                    "sowingDate": "2026-07-01",
                    "currentGrowthStage": "Flowering",
                    "irrigationMethod": "Drip Irrigation",
                },
            )
            self.assertEqual(a1.status_code, 201, a1.text)
            self.assertEqual(a1.json()["summary"]["occupiedAcres"], 2.75)
            self.assertEqual(a1.json()["summary"]["remainingAcres"], 5.25)

            # Over plot capacity rejected in JSON mode too
            over = self.client.post(
                "/api/farmer/allocations",
                headers=headers,
                json={"plotId": plot_id, "cropName": "Chili", "allocatedAcres": 1.5, "cropStatus": "planned"},
            )
            self.assertEqual(over.status_code, 422)

            # Re-login verifies full persistence from farmers.json
            login_res = self.client.post(
                "/api/auth/login",
                json={"email": "json_s2@example.com", "password": "Farm2026Pass"},
            )
            self.assertEqual(login_res.status_code, 200)
            fresh_headers = {"Authorization": f"Bearer {login_res.json()['token']}"}
            dash = self.client.get("/api/farmer/dashboard-summary", headers=fresh_headers)
            self.assertEqual(dash.status_code, 200)
            d = dash.json()
            self.assertEqual(d["totalAcres"], 8.0)
            self.assertEqual(d["occupiedAcres"], 2.75)
            self.assertEqual(d["remainingAcres"], 5.25)
            self.assertEqual(d["plotCount"], 1)
            self.assertEqual(d["allocations"][0]["variety"], "Bhagwa")
            self.assertEqual(d["allocations"][0]["currentGrowthStage"], "Flowering")

            # Deleting allocation in JSON mode returns accurate plot count & remaining acres
            alloc_id = d["allocations"][0]["id"]
            del_a = self.client.delete(f"/api/farmer/allocations/{alloc_id}?confirm=true", headers=fresh_headers)
            self.assertEqual(del_a.status_code, 200, del_a.text)
            self.assertEqual(del_a.json()["summary"]["plotCount"], 1)
            self.assertEqual(del_a.json()["summary"]["occupiedAcres"], 0.0)
            self.assertEqual(del_a.json()["summary"]["remainingAcres"], 8.0)

    def test_3_alembic_0003_upgrade_and_downgrade_on_temp_sqlite(self):
        mig_db = Path(self._tmpdir.name) / "alembic_s2.db"
        cfg = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))

        with mock.patch.dict(os.environ, {"DATABASE_URL": f"sqlite:///{mig_db}"}):
            db_mod.reset_engine_cache()
            alembic_command.upgrade(cfg, "head")

            import sqlite3

            with sqlite3.connect(str(mig_db)) as conn:
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertIn("farm_plots", tables)
                prof_cols = {r[1] for r in conn.execute("PRAGMA table_info(farmer_profiles)")}
                self.assertTrue({"country", "irrigation_facilities", "water_source"}.issubset(prof_cols))
                alloc_cols = {r[1] for r in conn.execute("PRAGMA table_info(farm_crop_allocations)")}
                self.assertTrue({"plot_id", "variety", "current_growth_stage"}.issubset(alloc_cols))

            alembic_command.downgrade(cfg, "0001_initial_agrotech")
            with sqlite3.connect(str(mig_db)) as conn:
                tables_after = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertNotIn("farm_plots", tables_after)


if __name__ == "__main__":
    unittest.main(verbosity=2)
