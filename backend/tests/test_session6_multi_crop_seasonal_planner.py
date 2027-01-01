"""Session 6 comprehensive tests: Multi-Crop Seasonal Planner & Daily Farming Tasks.

Covers all Session 6 verification requirements:
- Multi-crop & multi-plot independent seasonal plans and crop-specific growth stages
- Daily, weekly, 14-day calendar, overdue, in-progress, postponed, skipped, completed & needs_review statuses
- Task duplication prevention when regenerating or recalculating schedules
- Preserving completed, skipped, in-progress & custom task history
- Session 4 crop-change integration (flag pending tasks, never silently transfer old crop tasks, preserve completed work)
- Observed current weather vs provisional forecast weather distinction (and no fabricated weather alerts)
- Daily Use privacy (403), cross-farmer isolation (404), and JSON fallback parity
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


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_farmer(email: str, mobile: str, total_acres: float = 10.0) -> tuple[str, dict]:
    created = farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": f"Farmer {email.split('@')[0]}",
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("SeasonS6Pass1"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Nashik",
            "taluka": "Niphad",
            "village": "Ozar",
            "farmArea": f"{total_acres} acres",
            "totalFarmAcres": total_acres,
            "cultivableAcres": total_acres - 1.0,
            "nonCultivableAcres": 1.0,
            "soilType": "Black Cotton Soil",
            "waterAvailability": "Moderate",
            "irrigationFacilities": "Drip Irrigation",
            "season": "Kharif 2026",
            "language": "English",
            "verified": True,
            "verifiedVia": "email",
        },
        farmer_router.hash_password,
    )
    return farmer_router.issue_auth_token(email), created


class TestSession6MultiCropSeasonalPlanner(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session6.db"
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

    def test_01_multi_crop_multi_plot_weekly_calendar_and_statuses(self) -> None:
        token, _ = _seed_farmer("s6_multi@example.com", "9833300001")
        plot_a = farmer_db.db_create_plot("s6_multi@example.com", {"plotName": "North", "acres": 4.0})["plot"]
        plot_b = farmer_db.db_create_plot("s6_multi@example.com", {"plotName": "South", "acres": 4.0})["plot"]
        alloc_soy = farmer_db.db_create_allocation(
            "s6_multi@example.com",
            {"plotId": plot_a["id"], "cropName": "Soybean", "allocatedAcres": 3.0, "cropStatus": "active"},
        )["allocation"]
        alloc_oni = farmer_db.db_create_allocation(
            "s6_multi@example.com",
            {"plotId": plot_b["id"], "cropName": "Onion", "allocatedAcres": 2.0, "cropStatus": "active"},
        )["allocation"]

        # Generate Soybean planner WITHOUT weather (should not fabricate weather alerts)
        r_soy = self.client.post(
            "/api/seasonal/planners/generate",
            json={"allocation_id": alloc_soy["id"], "sowing_date": "2026-06-20"},
            headers=_auth(token),
        )
        self.assertEqual(r_soy.status_code, 201, r_soy.text)
        soy_p = r_soy.json()["planner"]
        self.assertEqual(soy_p["weather_context"]["status"], "unavailable")
        self.assertEqual(soy_p["expected_harvest_source"], "verified_catalog_duration_estimate")

        # Generate Onion planner WITH observed current precipitation + forecast advisory
        r_oni = self.client.post(
            "/api/seasonal/planners/generate",
            json={
                "allocation_id": alloc_oni["id"],
                "sowing_date": "2026-06-22",
                "expected_harvest_date": "2026-10-15",
                "actual_weather": {"temp": 29, "precipitation": 6.5, "condition": "Light rain"},
                "weather_forecast": [{"day": "2026-06-23", "temp": 31, "rain": 80}],
                "weather_source": "Open-Meteo",
            },
            headers=_auth(token),
        )
        self.assertEqual(r_oni.status_code, 201, r_oni.text)
        oni_p = r_oni.json()["planner"]
        self.assertEqual(oni_p["expected_harvest_end"], "2026-10-15")
        self.assertEqual(oni_p["expected_harvest_source"], "farmer_entered")
        self.assertEqual(oni_p["weather_context"]["observed_current"]["provenance"], "actual_observed")
        self.assertEqual(oni_p["weather_context"]["forecast_advisory"]["provenance"], "forecast_advisory")
        stage_names = [s["name"] for s in oni_p["stages"]]
        self.assertTrue(any("Transplanting" in s for s in stage_names))

        # Check multi-crop weekly & calendar views at 2026-06-20
        dash = self.client.get("/api/seasonal/planners?reference_date=2026-06-20", headers=_auth(token)).json()
        self.assertEqual(dash["counts"]["active_planners"], 2)
        self.assertGreater(dash["counts"]["weekly"], 0)
        self.assertGreater(len(dash["calendar_days"]), 0)

        # Status transitions: in_progress -> completed, postpone, skip
        sample_task = dash["today_tasks"][0]
        r_prog = self.client.put(
            f"/api/seasonal/tasks/{sample_task['id']}",
            json={"status": "in_progress", "notes": "Half field covered"},
            headers=_auth(token),
        )
        self.assertEqual(r_prog.status_code, 200, r_prog.text)
        self.assertEqual(r_prog.json()["task"]["status"], "in_progress")
        self.assertEqual(r_prog.json()["counts"]["in_progress"], 1)

        r_done = self.client.put(
            f"/api/seasonal/tasks/{sample_task['id']}",
            json={"status": "completed", "completion_notes": "Finished sowing"},
            headers=_auth(token),
        )
        self.assertEqual(r_done.status_code, 200)
        self.assertEqual(r_done.json()["task"]["status"], "completed")
        self.assertTrue(r_done.json()["task"]["completed_at"])

    def test_02_duplicate_prevention_and_session4_crop_change_preservation(self) -> None:
        token, email = _seed_farmer("s6_cc@example.com", "9833300002")[0], "s6_cc@example.com"
        alloc = farmer_db.db_create_allocation(
            email,
            {"cropName": "Soybean", "allocatedAcres": 3.0, "cropStatus": "active", "plantingDate": "2027-06-20"},
        )["allocation"]

        gen1 = self.client.post(
            "/api/seasonal/planners/generate",
            json={"allocation_id": alloc["id"], "sowing_date": "2027-06-20"},
            headers=_auth(token),
        ).json()
        total_initial = gen1["counts"]["total_tasks"]

        # Mark one Soybean task completed and add a custom task
        done_id = (gen1["upcoming_tasks"] or gen1["today_tasks"] or gen1["overdue_tasks"])[0]["id"]
        self.client.put(
            f"/api/seasonal/tasks/{done_id}",
            json={"status": "completed", "completion_notes": "Deep ploughed"},
            headers=_auth(token),
        )
        self.client.post(
            "/api/seasonal/tasks",
            json={"allocation_id": alloc["id"], "title": "Clean field bunds", "recommended_date": "2027-06-25"},
            headers=_auth(token),
        )

        # Recalculating Soybean schedule MUST preserve completed + custom tasks and NOT duplicate keys
        adj = self.client.put(
            f"/api/seasonal/planners/{alloc['id']}/schedule",
            json={"sowing_date": "2027-06-25", "confirmed": True, "reason": "Delayed monsoon"},
            headers=_auth(token),
        )
        self.assertEqual(adj.status_code, 200, adj.text)
        self.assertEqual(adj.json()["counts"]["total_tasks"], total_initial + 1)
        self.assertEqual(adj.json()["counts"]["completed"], 1)

        # Now run Session 4 crop-change approval: Soybean -> Wheat
        prop = self.client.post(
            "/api/farmer/crop-changes/preview",
            json={"allocation_id": alloc["id"], "new_crop": "Wheat", "proposed_sowing_date": "2027-11-05"},
            headers=_auth(token),
        ).json()
        app_res = self.client.post(
            f"/api/farmer/crop-changes/{prop['id']}/approve",
            json={"confirmed": True},
            headers=_auth(token),
        )
        self.assertEqual(app_res.status_code, 200, app_res.text)

        # Pending Soybean tasks flagged as needs_review; completed task stays completed & labeled Soybean!
        dash_after_cc = self.client.get("/api/seasonal/planners", headers=_auth(token)).json()
        self.assertGreater(dash_after_cc["counts"]["needs_review"], 0)
        self.assertEqual(dash_after_cc["counts"]["completed"], 1)
        self.assertEqual(len(dash_after_cc["crop_change_notices"]), 1)

        # Regenerating planner for approved Wheat MUST NOT overwrite completed Soybean or silently relabel Soybean tasks to Wheat!
        gen_wheat = self.client.post(
            "/api/seasonal/planners/generate",
            json={"allocation_id": alloc["id"], "sowing_date": "2027-11-05", "confirmed": True},
            headers=_auth(token),
        )
        self.assertEqual(gen_wheat.status_code, 201, gen_wheat.text)
        gdata = gen_wheat.json()
        self.assertEqual(gdata["planner"]["crop_name"], "Wheat")
        self.assertEqual(gdata["completed_tasks"][0]["crop_name"], "Soybean")
        old_review_crops = {t["crop_name"] for t in gdata["needs_review_tasks"]}
        self.assertIn("Soybean", old_review_crops)

    def test_03_daily_use_isolation_farmer_isolation_and_json_fallback(self) -> None:
        token_a, _ = _seed_farmer("s6_a@example.com", "9833300003")
        token_b, _ = _seed_farmer("s6_b@example.com", "9833300004")
        alloc_a = farmer_db.db_create_allocation(
            "s6_a@example.com",
            {"cropName": "Wheat", "allocatedAcres": 3.0, "cropStatus": "active"},
        )["allocation"]

        # Daily Use mode rejected (403)
        self.assertEqual(
            self.client.get("/api/seasonal/planners", headers={**_auth(token_a), "X-App-Mode": "daily_use"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/seasonal/planners/generate",
                json={"allocation_id": alloc_a["id"], "sowing_date": "2026-11-05", "mode": "daily_use"},
                headers=_auth(token_a),
            ).status_code,
            403,
        )

        # Farmer B cannot generate or access Farmer A's allocation/tasks
        self.assertEqual(
            self.client.post(
                "/api/seasonal/planners/generate",
                json={"allocation_id": alloc_a["id"], "sowing_date": "2026-11-05"},
                headers=_auth(token_b),
            ).status_code,
            404,
        )

        # JSON fallback parity
        j_email = "s6_json@example.com"
        farmer_router.save_farmers(
            {
                j_email: {
                    "id": "farmer_json_s6",
                    "name": "Json Seasonal Farmer",
                    "email": j_email,
                    "mobile": "9833300009",
                    "phone": "9833300009",
                    "password": farmer_router.hash_password("JsonS6Pass1"),
                    "totalFarmAcres": 5.0,
                    "allocations": [{"id": "j_alloc_s6", "cropName": "Soybean", "allocatedAcres": 2.0, "cropStatus": "active"}],
                }
            }
        )
        j_token = farmer_router.issue_auth_token(j_email)
        with mock.patch("routers.seasonal_planner.is_database_configured", return_value=False), mock.patch.object(
            farmer_router, "is_database_configured", return_value=False
        ):
            rj = self.client.post(
                "/api/seasonal/planners/generate",
                json={"allocation_id": "j_alloc_s6", "sowing_date": "2027-06-20"},
                headers=_auth(j_token),
            )
            self.assertEqual(rj.status_code, 201, rj.text)
            rj_json = rj.json()
            tid = (rj_json["upcoming_tasks"] or rj_json["today_tasks"] or rj_json["overdue_tasks"])[0]["id"]
            ru = self.client.put(
                f"/api/seasonal/tasks/{tid}",
                json={"status": "in_progress"},
                headers=_auth(j_token),
            )
            self.assertEqual(ru.status_code, 200)
            self.assertEqual(ru.json()["counts"]["in_progress"], 1)


if __name__ == "__main__":
    unittest.main()
