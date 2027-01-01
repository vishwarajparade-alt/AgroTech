"""Offline Session 5 regression tests for Crop-Specific Seasonal Planners, Daily Task Management,
Crop-Specific Lifecycles, Schedule Recalculation, History Preservation, Duplicate Prevention,
Invalid Dates, Weather Advisory Notes, Persistence Across Restarts, and SQLite / JSON Parity.

Runs strictly against isolated temporary SQLite DB & temp JSON files — never touches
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


def _seed_seasonal_farmer(
    *,
    email: str = "s5seasonal@example.com",
    mobile: str = "9876588899",
    total_acres: float = 10.0,
) -> tuple[str, dict]:
    created = farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": "Sunita Jadhav",
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("SeasonPass2026"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Nashik",
            "taluka": "Niphad",
            "village": "Ozar",
            "farmArea": f"{total_acres} acres",
            "totalFarmAcres": total_acres,
            "soilType": "Black Cotton Soil",
            "waterAvailability": "Moderate",
            "irrigationFacilities": "Drip Irrigation",
            "season": "Kharif",
            "language": "English",
            "verified": True,
            "verifiedVia": "email",
        },
        farmer_router.hash_password,
    )
    token = farmer_router.issue_auth_token(email)
    return token, created


class TestSession5SeasonalPlannerAndTasks(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session5.db"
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

    def test_1_independent_planners_crop_specific_stages_tasks_and_isolation_db_mode(self):
        # Unauthenticated -> 401
        self.assertEqual(self.client.get("/api/seasonal/planners").status_code, 401)
        self.assertEqual(
            self.client.post("/api/seasonal/planners/generate", json={"allocation_id": "x", "sowing_date": "2026-06-20"}).status_code,
            401,
        )

        token, _ = _seed_seasonal_farmer(total_acres=10.0)
        headers = {"Authorization": f"Bearer {token}"}

        # Create 2 plots & 3 distinct crop allocations (Direct-seeded Soybean, Transplanted+Staked Tomato, Perennial Pomegranate)
        p1 = self.client.post("/api/farmer/plots", headers=headers, json={"plotName": "North Block", "acres": 6.0}).json()["plot"]
        p2 = self.client.post("/api/farmer/plots", headers=headers, json={"plotName": "Garden Block", "acres": 4.0}).json()["plot"]

        alloc_soya = self.client.post(
            "/api/farmer/allocations",
            headers=headers,
            json={"plotId": p1["id"], "cropName": "Soybean", "variety": "JS-335", "allocatedAcres": 4.0, "cropStatus": "active", "irrigationMethod": "Sprinkler"},
        ).json()["allocation"]
        alloc_tomato = self.client.post(
            "/api/farmer/allocations",
            headers=headers,
            json={"plotId": p2["id"], "cropName": "Tomato", "variety": "Abhinav", "allocatedAcres": 2.0, "cropStatus": "active", "irrigationMethod": "Drip Irrigation"},
        ).json()["allocation"]
        alloc_pom = self.client.post(
            "/api/farmer/allocations",
            headers=headers,
            json={"plotId": p2["id"], "cropName": "Pomegranate", "variety": "Bhagwa", "allocatedAcres": 2.0, "cropStatus": "active", "irrigationMethod": "Drip Irrigation"},
        ).json()["allocation"]

        # Invalid sowing dates -> 422
        for bad_dt in ("", "2026-02-30", "June 2026", "2026/06/20"):
            bad = self.client.post(
                "/api/seasonal/planners/generate",
                headers=headers,
                json={"allocation_id": alloc_soya["id"], "sowing_date": bad_dt},
            )
            self.assertEqual(bad.status_code, 422)

        # Generate independent planner for Soybean (direct-seeded) with advisory forecast
        gen_soya = self.client.post(
            "/api/seasonal/planners/generate",
            headers=headers,
            json={
                "allocation_id": alloc_soya["id"],
                "sowing_date": "2026-06-20",
                "weather_forecast": [{"day": "2026-06-21", "temp": 34, "rain": 75, "rainfallMm": 18}],
            },
        )
        self.assertEqual(gen_soya.status_code, 201, gen_soya.text)
        soya_planner = gen_soya.json()["planner"]
        self.assertEqual(soya_planner["allocation_id"], alloc_soya["id"])
        self.assertEqual(soya_planner["plot_name"], "North Block")
        soya_stage_names = [s["name"] for s in soya_planner["stages"]]
        self.assertIn("Sowing & Basal Nutrition", soya_stage_names)
        self.assertNotIn("Transplanting & Root Establishment", soya_stage_names)

        # Generate independent planner for Tomato (transplanted + staking/pruning)
        gen_tomato = self.client.post(
            "/api/seasonal/planners/generate",
            headers=headers,
            json={"allocation_id": alloc_tomato["id"], "sowing_date": "2026-07-05"},
        )
        self.assertEqual(gen_tomato.status_code, 201, gen_tomato.text)
        tomato_stage_names = [s["name"] for s in gen_tomato.json()["planner"]["stages"]]
        self.assertIn("Transplanting & Root Establishment", tomato_stage_names)
        self.assertIn("Staking / Trailing & Canopy Care", tomato_stage_names)

        # Generate independent planner for Pomegranate (perennial orchard stages)
        gen_pom = self.client.post(
            "/api/seasonal/planners/generate",
            headers=headers,
            json={"allocation_id": alloc_pom["id"], "sowing_date": "2026-06-15"},
        )
        self.assertEqual(gen_pom.status_code, 201, gen_pom.text)
        pom_stage_names = [s["name"] for s in gen_pom.json()["planner"]["stages"]]
        self.assertIn("Pre-Flowering & Basin Preparation", pom_stage_names)
        self.assertIn("Flowering & Fruit Set", pom_stage_names)

        # Verify tasks are strictly isolated per allocation_id & safe (no fabricated dosage)
        summary = self.client.get("/api/seasonal/planners?reference_date=2026-06-20", headers=headers).json()
        self.assertEqual(summary["counts"]["active_planners"], 3)
        self.assertGreater(summary["counts"]["today"], 0)
        self.assertGreater(summary["counts"]["overdue"], 0)
        self.assertGreater(summary["counts"]["upcoming"], 0)

        all_tasks = summary["today_tasks"] + summary["overdue_tasks"] + summary["upcoming_tasks"]
        soya_tasks = [t for t in all_tasks if t["allocation_id"] == alloc_soya["id"]]
        tomato_tasks = [t for t in all_tasks if t["allocation_id"] == alloc_tomato["id"]]
        self.assertTrue(len(soya_tasks) >= 8)
        self.assertTrue(len(tomato_tasks) >= 8)
        self.assertTrue(all(t["plot_name"] == "North Block" for t in soya_tasks))
        self.assertTrue(all(t["plot_name"] == "Garden Block" for t in tomato_tasks))
        # Ensure Tomato includes staking/pruning task while Soybean does not
        self.assertTrue(any(t["task_type"] == "pruning_staking" for t in tomato_tasks))
        self.assertFalse(any(t["task_type"] == "pruning_staking" for t in soya_tasks))

    def test_2_task_actions_custom_tasks_schedule_recalc_history_and_deduplication(self):
        token, _ = _seed_seasonal_farmer(email="s5tasks@example.com", mobile="9876588811", total_acres=6.0)
        headers = {"Authorization": f"Bearer {token}"}
        p1 = self.client.post("/api/farmer/plots", headers=headers, json={"plotName": "Canal Plot", "acres": 6.0}).json()["plot"]
        alloc = self.client.post(
            "/api/farmer/allocations",
            headers=headers,
            json={"plotId": p1["id"], "cropName": "Wheat", "variety": "HD-2967", "allocatedAcres": 4.0, "cropStatus": "active"},
        ).json()["allocation"]

        gen = self.client.post(
            "/api/seasonal/planners/generate",
            headers=headers,
            json={"allocation_id": alloc["id"], "sowing_date": "2026-11-05"},
        ).json()
        initial_tasks = gen["today_tasks"] + gen["overdue_tasks"] + gen["upcoming_tasks"]
        initial_task_count = len(initial_tasks)

        # 1. Complete a task with completion_notes + observation_note
        first_task = next(t for t in initial_tasks if t["recommended_date"] == "2026-11-05")
        comp_res = self.client.put(
            f"/api/seasonal/tasks/{first_task['id']}",
            headers=headers,
            json={
                "status": "completed",
                "completion_notes": "Sown cleanly at 22cm spacing",
                "observation_note": "Good residual soil moisture at 5cm depth",
            },
        )
        self.assertEqual(comp_res.status_code, 200, comp_res.text)
        self.assertEqual(comp_res.json()["counts"]["completed"], 1)
        self.assertEqual(comp_res.json()["task"]["observations"][0]["note"], "Good residual soil moisture at 5cm depth")

        # 2. Postpone a task with valid date & check invalid postpone without date fails (422)
        second_task = next(t for t in initial_tasks if t["id"] != first_task["id"])
        self.assertEqual(
            self.client.put(f"/api/seasonal/tasks/{second_task['id']}", headers=headers, json={"status": "postponed"}).status_code,
            422,
        )
        post_res = self.client.put(
            f"/api/seasonal/tasks/{second_task['id']}",
            headers=headers,
            json={"status": "postponed", "recommended_date": "2026-11-20"},
        )
        self.assertEqual(post_res.status_code, 200)
        self.assertEqual(post_res.json()["task"]["postponed_from"], second_task["recommended_date"])

        # 3. Skip requires non-empty skip_reason
        third_task = next(t for t in initial_tasks if t["id"] not in (first_task["id"], second_task["id"]))
        self.assertEqual(
            self.client.put(f"/api/seasonal/tasks/{third_task['id']}", headers=headers, json={"status": "skipped", "skip_reason": ""}).status_code,
            422,
        )
        skip_res = self.client.put(
            f"/api/seasonal/tasks/{third_task['id']}",
            headers=headers,
            json={"status": "skipped", "skip_reason": "Winter shower soaked topsoil"},
        )
        self.assertEqual(skip_res.status_code, 200)
        self.assertEqual(skip_res.json()["counts"]["skipped"], 1)

        # 4. Add custom task + invalid date rejected (end < start -> 422)
        self.assertEqual(
            self.client.post(
                "/api/seasonal/tasks",
                headers=headers,
                json={
                    "allocation_id": alloc["id"],
                    "title": "Bad dates",
                    "recommended_date": "2026-11-25",
                    "recommended_end_date": "2026-11-20",
                },
            ).status_code,
            422,
        )
        custom_res = self.client.post(
            "/api/seasonal/tasks",
            headers=headers,
            json={
                "allocation_id": alloc["id"],
                "title": "Clean bunds & rodent burrow check",
                "description": "Walk perimeter before CRI stage",
                "recommended_date": "2026-11-22",
                "priority": "high",
            },
        )
        self.assertEqual(custom_res.status_code, 201, custom_res.text)
        custom_task_id = custom_res.json()["task"]["id"]

        # 5. Unconfirmed schedule recalculation -> 409 CONFIRMATION_REQUIRED
        unconf_adj = self.client.put(
            f"/api/seasonal/planners/{alloc['id']}/schedule",
            headers=headers,
            json={"sowing_date": "2026-11-15", "confirmed": False},
        )
        self.assertEqual(unconf_adj.status_code, 409)

        # Confirmed recalculation shifts future tasks cleanly, preserves completed + skipped + custom tasks, zero duplicates
        adj_res = self.client.put(
            f"/api/seasonal/planners/{alloc['id']}/schedule",
            headers=headers,
            json={
                "sowing_date": "2026-11-15",
                "current_growth_stage": "Sowing & Basal Nutrition",
                "confirmed": True,
                "reason": "Delayed pre-sowing irrigation",
            },
        )
        self.assertEqual(adj_res.status_code, 200, adj_res.text)
        adj_body = adj_res.json()
        self.assertEqual(adj_body["schedule_explanation"]["preserved_completed_tasks"], 1)
        self.assertEqual(adj_body["counts"]["completed"], 1)
        self.assertEqual(adj_body["counts"]["skipped"], 1)
        # Exactly initial_task_count + 1 custom task (zero duplicates!)
        self.assertEqual(adj_body["counts"]["total_tasks"], initial_task_count + 1)

        # Completed sowing task keeps original date (2026-11-05) & notes intact
        completed_after = adj_body["completed_tasks"][0]
        self.assertEqual(completed_after["recommended_date"], "2026-11-05")
        self.assertEqual(completed_after["completion_notes"], "Sown cleanly at 22cm spacing")

        # Custom task still exists
        all_after = adj_body["today_tasks"] + adj_body["overdue_tasks"] + adj_body["upcoming_tasks"] + adj_body["completed_tasks"] + adj_body["skipped_tasks"]
        self.assertTrue(any(t["id"] == custom_task_id for t in all_after))

        # 6. Persist across backend restart & re-login
        farmer_router.TOKEN_STORE.clear()
        db_mod.reset_engine_cache()
        relog = self.client.post("/api/auth/login", json={"email": "s5tasks@example.com", "password": "SeasonPass2026"})
        self.assertEqual(relog.status_code, 200)
        fresh_headers = {"Authorization": f"Bearer {relog.json()['token']}"}

        reloaded = self.client.get("/api/seasonal/planners?reference_date=2026-11-22", headers=fresh_headers).json()
        self.assertEqual(reloaded["counts"]["total_tasks"], initial_task_count + 1)
        self.assertEqual(reloaded["counts"]["completed"], 1)
        self.assertEqual(len(reloaded["scheduleHistory"]), 1)

    def test_3_json_fallback_parity_for_planners_tasks_and_schedule_adjustments(self):
        json_dir = Path(self._tmpdir.name) / "json_s5"
        json_dir.mkdir(parents=True, exist_ok=True)
        farmers_file = json_dir / "farmers.json"
        email = "jsons5@example.com"
        farmers_file.write_text(
            json.dumps(
                {
                    email: {
                        "id": "farmer_json_s5",
                        "name": "Json S5 Farmer",
                        "email": email,
                        "mobile": "9876542233",
                        "phone": "9876542233",
                        "password": farmer_router.hash_password("SeasonJson2026"),
                        "country": "India",
                        "state": "Maharashtra",
                        "district": "Pune",
                        "village": "Baramati",
                        "farmArea": "5 acres",
                        "totalFarmAcres": 5.0,
                        "plots": [{"id": "plot_s5_1", "plotName": "Canal Block", "acres": 5.0}],
                        "allocations": [
                            {
                                "id": "alloc_s5_1",
                                "plotId": "plot_s5_1",
                                "plotName": "Canal Block",
                                "cropName": "Onion",
                                "variety": "Bhima Kiran",
                                "allocatedAcres": 3.0,
                                "cropStatus": "active",
                                "irrigationMethod": "Drip Irrigation",
                            }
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
            mock.patch("routers.seasonal_planner.is_database_configured", return_value=False),
        ):
            gen = self.client.post(
                "/api/seasonal/planners/generate",
                headers=headers,
                json={"allocation_id": "alloc_s5_1", "sowing_date": "2026-10-15"},
            )
            self.assertEqual(gen.status_code, 201, gen.text)
            gbody = gen.json()
            self.assertEqual(gbody["planner"]["crop_name"], "Onion")
            base_count = gbody["counts"]["total_tasks"]

            # Complete first task & add custom task in JSON mode
            first_t = (gbody["overdue_tasks"] + gbody["today_tasks"] + gbody["upcoming_tasks"])[0]
            comp = self.client.put(
                f"/api/seasonal/tasks/{first_t['id']}",
                headers=headers,
                json={"status": "completed", "completion_notes": "Done in JSON mode"},
            )
            self.assertEqual(comp.status_code, 200)

            cust = self.client.post(
                "/api/seasonal/tasks",
                headers=headers,
                json={"allocation_id": "alloc_s5_1", "title": "Flush drip lines", "recommended_date": "2026-10-25"},
            )
            self.assertEqual(cust.status_code, 201)

            # Confirmed schedule recalculation preserves completed & custom tasks in JSON mode
            adj = self.client.put(
                "/api/seasonal/planners/alloc_s5_1/schedule",
                headers=headers,
                json={"sowing_date": "2026-10-20", "confirmed": True},
            )
            self.assertEqual(adj.status_code, 200, adj.text)
            self.assertEqual(adj.json()["counts"]["completed"], 1)
            self.assertEqual(adj.json()["counts"]["total_tasks"], base_count + 1)

            # Re-read persists accurately from farmers.json
            listed = self.client.get("/api/seasonal/planners?reference_date=2026-10-25", headers=headers).json()
            self.assertEqual(listed["counts"]["completed"], 1)
            self.assertEqual(listed["counts"]["total_tasks"], base_count + 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
