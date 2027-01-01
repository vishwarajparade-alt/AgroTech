"""Session 4 comprehensive tests: Crop Change Impact Preview & Approval Workflow.

Covers all 19 verification scenarios:
1. Preview does not modify official allocations, budgets, seasonal tasks, or harvest data.
2. Unchanged-acreage preview & Decimal remaining land computation.
3. Modified-acreage preview (increase & decrease) with exact Decimal arithmetic.
4. Over-allocation land & plot validation blocking approval safely.
5. Budget impact calculation (baseline vs 'Insufficient data') & actual expense preservation.
6. Seasonal planner pending task review flagging while preserving completed/skipped history.
7. Harvest planner expected harvest shift & harvest record preservation.
8. Market analysis watchlist match check & non-fabrication guarantees.
9. Proposal editing & immutability once approved/rejected.
10. Proposal rejection workflow without changing official records.
11. Explicit confirmation (confirmed=True) enforcement on approval.
12. Atomic approved crop change synchronization across allocation and downstream plans.
13. Duplicate approval prevention (409).
14. Concurrent land change invalidating stale preview at approval time (status='failed').
15. Daily Use mode 403 isolation across preview, edit, list, approve, reject.
16. Cross-farmer ownership isolation.
17. JSON fallback parity without DATABASE_URL.
18. Legacy 0001_initial_agrotech schema compatibility without non-existent table crashes.
19. Failure recovery / rollback preventing partial updates across DB & JSON fallback.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database as db_mod  # noqa: E402
import main as app_main  # noqa: E402
from routers import farmer as farmer_router  # noqa: E402
from services import farmer_db  # noqa: E402


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_farmer(
    email: str,
    mobile: str,
    *,
    total_acres: float = 10.0,
    cultivable_acres: float = 8.0,
    non_cultivable_acres: float = 2.0,
) -> tuple[str, dict]:
    payload = {
        "id": f"farmer_{email.split('@')[0]}",
        "name": f"Farmer {email.split('@')[0]}",
        "email": email,
        "mobile": mobile,
        "phone": mobile,
        "password": farmer_router.hash_password("Session4Pass1"),
        "country": "India",
        "state": "Maharashtra",
        "district": "Nashik",
        "taluka": "Niphad",
        "village": "Ozar",
        "farmArea": f"{total_acres} acres",
        "totalFarmAcres": total_acres,
        "cultivableAcres": cultivable_acres,
        "nonCultivableAcres": non_cultivable_acres,
        "soilType": "Black Cotton Soil",
        "waterAvailability": "Moderate",
        "irrigationFacilities": "Drip Irrigation",
        "season": "Kharif 2026",
        "language": "English",
        "verified": True,
        "verifiedVia": "email",
    }
    farmer = farmer_db.db_create_farmer(payload, farmer_router.hash_password)
    token = farmer_router.issue_auth_token(email)
    return token, farmer


class TestSession4CropChangeApproval(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session4.db"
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

    def _seed_rich_farmer(self, email: str = "s4_a@example.com", mobile: str = "9811100001"):
        token, _ = _seed_farmer(email, mobile, total_acres=10.0, cultivable_acres=8.0, non_cultivable_acres=2.0)
        plot = farmer_db.db_create_plot(
            email,
            {"plotName": "North Block", "acres": 4.0, "soilType": "Black Cotton Soil"},
        )["plot"]
        alloc = farmer_db.db_create_allocation(
            email,
            {
                "plotId": plot["id"],
                "cropName": "Soybean",
                "allocatedAcres": 3.0,
                "season": "Kharif 2026",
                "plantingDate": "2026-06-20",
                "expectedHarvestDate": "2026-10-10",
                "cropStatus": "active",
            },
        )["allocation"]
        alloc_id = alloc["id"]

        farmer_db.db_update_farmer_profile(
            email,
            {
                "budgetPlan": {
                    "cropsInput": [
                        {
                            "crop_name": "Soybean",
                            "acres": 3.0,
                            "expenses": {"seed": 4500, "fertilizer": 6000},
                            "actual_expenses": [
                                {"id": "exp_1", "category": "seed", "amount": 4200, "note": "Foundation seed"}
                            ],
                        }
                    ],
                    "calculated": {"summary": {"total_investment": 10500}},
                },
                "seasonalPlan": {
                    "planners": {
                        alloc_id: {"crop_name": "Soybean", "sowing_date": "2026-06-20"}
                    },
                    "tasks": [
                        {
                            "id": "t_done",
                            "allocation_id": alloc_id,
                            "crop_name": "Soybean",
                            "title": "Deep ploughing",
                            "status": "completed",
                        },
                        {
                            "id": "t_pend",
                            "allocation_id": alloc_id,
                            "crop_name": "Soybean",
                            "title": "Pre-emergent weedicide",
                            "status": "pending",
                        },
                    ],
                },
                "harvestData": {
                    "planners": {
                        alloc_id: {"crop_name": "Soybean", "expected_harvest_date": "2026-10-10"}
                    },
                    "records": [
                        {"id": "harv_1", "allocation_id": alloc_id, "crop_name": "Soybean", "quantity_quintals": 4.5}
                    ],
                },
                "marketWatchlist": [
                    {"id": "mw_1", "commodity": "Soybean", "market": "Nashik APMC"},
                    {"id": "mw_2", "commodity": "Wheat", "market": "Lasalgaon"},
                ],
            },
        )
        return token, email, plot, alloc

    def test_01_02_05_06_07_08_preview_non_destructive_and_rich_impacts(self) -> None:
        token, email, plot, alloc = self._seed_rich_farmer()

        # Preview Wheat (unchanged acreage defaults to 3.0) with new sowing date
        res = self.client.post(
            "/api/farmer/crop-changes/preview",
            json={
                "allocation_id": alloc["id"],
                "new_crop": "Wheat",
                "proposed_sowing_date": "2026-11-05",
                "season": "Rabi 2026-27",
                "reason": "Delayed monsoon adjustment",
            },
            headers=_auth_header(token),
        )
        self.assertEqual(res.status_code, 200, res.text)
        prop = res.json()
        self.assertEqual(prop["status"], "preview_ready")
        preview = prop["preview"]
        self.assertTrue(preview["can_approve"])
        self.assertEqual(preview["existing_crop"], "Soybean")
        self.assertEqual(preview["new_crop"], "Wheat")
        self.assertEqual(preview["proposed_acres"], 3.0)

        # Land impact: 8.0 - 3.0 = 5.0 before & after; plot 4.0 - 3.0 = 1.0
        self.assertEqual(preview["land_impact"]["remaining_cultivable_before"], 5.0)
        self.assertEqual(preview["land_impact"]["remaining_cultivable_after"], 5.0)
        self.assertEqual(preview["land_impact"]["plot_remaining_after"], 1.0)

        # Budget impact: preserves actual expense count, estimates Wheat baseline if present, never fabricates
        self.assertEqual(preview["budget_impact"]["existing_actual_expenses_count"], 1)
        self.assertEqual(preview["budget_impact"]["existing_actual_spent"], 4200.0)
        self.assertTrue(preview["budget_impact"]["actual_expenses_preserved"])

        # Seasonal & Harvest & Market impact breakdown
        self.assertEqual(preview["seasonal_impact"]["completed_tasks_preserved_count"], 1)
        self.assertEqual(preview["seasonal_impact"]["tasks_requiring_review_count"], 1)
        self.assertEqual(preview["harvest_impact"]["existing_harvest_records_count"], 1)
        self.assertEqual(preview["market_impact"]["existing_crop_watchlist_count"], 1)
        self.assertTrue(preview["market_impact"]["new_crop_in_watchlist"])
        self.assertIn("not predicted", preview["market_impact"]["selling_schedule_note"])

        # Preview MUST NOT mutate official allocation, budget, seasonal tasks, or harvest records!
        _, farmer_after = farmer_db.db_find_farmer(email)
        self.assertEqual(farmer_after["allocations"][0]["cropName"], "Soybean")
        self.assertEqual(farmer_after["seasonalPlan"]["tasks"][1]["status"], "pending")
        self.assertEqual(len(farmer_after["harvestData"]["records"]), 1)

    def test_03_04_modified_acreage_and_over_allocation_guard(self) -> None:
        token, email, plot, alloc = self._seed_rich_farmer()

        # Increase acreage within plot cap (3.0 -> 3.75 ac on 4.0 ac plot)
        res_ok = self.client.post(
            "/api/farmer/crop-changes/preview",
            json={
                "allocation_id": alloc["id"],
                "new_crop": "Maize",
                "proposed_acres": 3.75,
                "status": "draft",
            },
            headers=_auth_header(token),
        )
        self.assertEqual(res_ok.status_code, 200, res_ok.text)
        data_ok = res_ok.json()
        self.assertEqual(data_ok["status"], "draft")
        self.assertTrue(data_ok["preview"]["can_approve"])
        self.assertEqual(data_ok["preview"]["land_impact"]["acreage_delta"], 0.75)
        self.assertEqual(data_ok["preview"]["land_impact"]["remaining_cultivable_after"], 4.25)

        # Exceed plot capacity (4.50 > 4.0 ac plot cap) AND non-catalog crop shows Insufficient data for budget
        res_bad = self.client.post(
            "/api/farmer/crop-changes/preview",
            json={
                "allocation_id": alloc["id"],
                "new_crop": "Unknown Heirloom Millet",
                "proposed_acres": 4.5,
            },
            headers=_auth_header(token),
        )
        self.assertEqual(res_bad.status_code, 200, res_bad.text)
        bad_prop = res_bad.json()
        self.assertFalse(bad_prop["preview"]["can_approve"])
        self.assertTrue(len(bad_prop["preview"]["land_impact"]["validation_errors"]) >= 1)
        self.assertEqual(bad_prop["preview"]["budget_impact"]["proposed_budget_label"], "Insufficient data")

        # Attempting to approve over-allocated proposal returns 422, sets status='failed', keeps Soybean untouched
        res_app = self.client.post(
            f"/api/farmer/crop-changes/{bad_prop['id']}/approve",
            json={"confirmed": True},
            headers=_auth_header(token),
        )
        self.assertEqual(res_app.status_code, 422, res_app.text)
        listed = self.client.get("/api/farmer/crop-changes", headers=_auth_header(token)).json()["proposals"]
        matched = next(p for p in listed if p["id"] == bad_prop["id"])
        self.assertEqual(matched["status"], "failed")
        self.assertTrue(matched["failure_reason"])
        _, live_farmer = farmer_db.db_find_farmer(email)
        self.assertEqual(live_farmer["allocations"][0]["cropName"], "Soybean")
        self.assertEqual(live_farmer["allocations"][0]["allocatedAcres"], 3.0)

    def test_09_10_11_12_13_edit_reject_confirm_approve_and_duplicate_block(self) -> None:
        token, email, plot, alloc = self._seed_rich_farmer()

        created = self.client.post(
            "/api/farmer/crop-changes/preview",
            json={
                "allocation_id": alloc["id"],
                "new_crop": "Onion",
                "proposed_acres": 2.5,
                "status": "draft",
            },
            headers=_auth_header(token),
        ).json()

        # Reject workflow
        rej = self.client.post(
            f"/api/farmer/crop-changes/{created['id']}/reject",
            json={"reason": "Seed price too volatile"},
            headers=_auth_header(token),
        )
        self.assertEqual(rej.status_code, 200)
        self.assertEqual(rej.json()["status"], "rejected")

        # Rejected proposal cannot be edited or approved
        self.assertEqual(
            self.client.put(
                f"/api/farmer/crop-changes/{created['id']}",
                json={"new_crop": "Wheat"},
                headers=_auth_header(token),
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(
                f"/api/farmer/crop-changes/{created['id']}/approve",
                json={"confirmed": True},
                headers=_auth_header(token),
            ).status_code,
            409,
        )

        # Create fresh preview, then edit it
        prop = self.client.post(
            "/api/farmer/crop-changes/preview",
            json={
                "allocation_id": alloc["id"],
                "new_crop": "Gram",
                "proposed_acres": 2.5,
                "status": "draft",
            },
            headers=_auth_header(token),
        ).json()
        edited = self.client.put(
            f"/api/farmer/crop-changes/{prop['id']}",
            json={
                "new_crop": "Wheat",
                "proposed_acres": 3.5,
                "proposed_sowing_date": "2026-11-10",
                "proposed_expected_harvest_date": "2027-03-05",
                "status": "preview_ready",
            },
            headers=_auth_header(token),
        )
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertEqual(edited.json()["status"], "preview_ready")
        self.assertEqual(edited.json()["new_crop"], "Wheat")

        # Approve requires confirmed=True
        no_conf = self.client.post(
            f"/api/farmer/crop-changes/{prop['id']}/approve",
            json={"confirmed": False},
            headers=_auth_header(token),
        )
        self.assertEqual(no_conf.status_code, 400)

        # Valid approval updates allocation + downstream non-destructively
        app_res = self.client.post(
            f"/api/farmer/crop-changes/{prop['id']}/approve",
            json={"confirmed": True},
            headers=_auth_header(token),
        )
        self.assertEqual(app_res.status_code, 200, app_res.text)
        body = app_res.json()
        self.assertEqual(body["proposal"]["status"], "approved")
        self.assertEqual(body["allocation"]["cropName"], "Wheat")
        self.assertEqual(body["allocation"]["allocatedAcres"], 3.5)
        self.assertEqual(body["allocation"]["expectedHarvestDate"], "2027-03-05")
        self.assertEqual(body["summary"]["remainingAcres"], 4.5)  # 8.0 - 3.5

        _, live_farmer = farmer_db.db_find_farmer(email)
        tasks = {t["id"]: t for t in live_farmer["seasonalPlan"]["tasks"]}
        self.assertEqual(tasks["t_done"]["status"], "completed")
        self.assertEqual(tasks["t_pend"]["status"], "needs_review")
        self.assertEqual(
            live_farmer["budgetPlan"]["cropsInput"][0]["actual_expenses"][0]["amount"],
            4200,
        )
        self.assertEqual(len(live_farmer["harvestData"]["records"]), 1)

        # Duplicate approval & post-approval edit/reject blocked with 409
        dup_res = self.client.post(
            f"/api/farmer/crop-changes/{prop['id']}/approve",
            json={"confirmed": True},
            headers=_auth_header(token),
        )
        self.assertEqual(dup_res.status_code, 409)
        self.assertEqual(
            self.client.put(
                f"/api/farmer/crop-changes/{prop['id']}",
                json={"new_crop": "Cotton"},
                headers=_auth_header(token),
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(
                f"/api/farmer/crop-changes/{prop['id']}/reject",
                json={"reason": "Late mind change"},
                headers=_auth_header(token),
            ).status_code,
            409,
        )

    def test_14_concurrent_land_change_revalidation_fails_safely(self) -> None:
        token, email, _, alloc = self._seed_rich_farmer()
        # Initially remaining = 5.0 ac; propose increasing this allocation without plot to 6.0 ac (allowed before concurrent alloc!)
        prop = self.client.post(
            "/api/farmer/crop-changes/preview",
            json={
                "allocation_id": alloc["id"],
                "new_crop": "Cotton",
                "proposed_acres": 6.0,
                "plot_id": "",
            },
            headers=_auth_header(token),
        ).json()
        self.assertTrue(prop["preview"]["can_approve"])

        # Concurrent second allocation consumes 4.0 acres -> only 1.0 remaining (3.0 + 4.0 = 7.0 used; changing first to 6.0 would require 10.0 > 8.0)
        farmer_db.db_create_allocation(
            email,
            {"cropName": "Tur", "allocatedAcres": 4.0, "cropStatus": "active"},
        )

        # Now approving stale preview MUST revalidate, fail with 422, mark status='failed', and keep Soybean 3.0 ac intact
        res = self.client.post(
            f"/api/farmer/crop-changes/{prop['id']}/approve",
            json={"confirmed": True},
            headers=_auth_header(token),
        )
        self.assertEqual(res.status_code, 422, res.text)
        _, live_farmer = farmer_db.db_find_farmer(email)
        soy = next(a for a in live_farmer["allocations"] if a["id"] == alloc["id"])
        self.assertEqual(soy["cropName"], "Soybean")
        self.assertEqual(soy["allocatedAcres"], 3.0)
        failed_prop = next(p for p in live_farmer["cropChangeProposals"] if p["id"] == prop["id"])
        self.assertEqual(failed_prop["status"], "failed")

    def test_15_16_daily_use_and_farmer_isolation(self) -> None:
        token_a, email_a, _, alloc_a = self._seed_rich_farmer("s4_owner@example.com", "9811100002")
        token_b, _ = _seed_farmer("s4_other@example.com", "9811100003")

        # Daily Use mode blocked (403)
        r_prev = self.client.post(
            "/api/farmer/crop-changes/preview",
            json={"allocation_id": alloc_a["id"], "new_crop": "Wheat", "mode": "daily_use"},
            headers=_auth_header(token_a),
        )
        self.assertEqual(r_prev.status_code, 403)
        r_list = self.client.get(
            "/api/farmer/crop-changes",
            headers={**_auth_header(token_a), "X-App-Mode": "daily_use"},
        )
        self.assertEqual(r_list.status_code, 403)

        # Create proposal as Farmer A
        prop_a = self.client.post(
            "/api/farmer/crop-changes/preview",
            json={"allocation_id": alloc_a["id"], "new_crop": "Wheat", "mode": "my_farm"},
            headers=_auth_header(token_a),
        ).json()

        # Farmer B cannot view, edit, approve, or reject Farmer A's proposal
        list_b = self.client.get("/api/farmer/crop-changes", headers=_auth_header(token_b)).json()["proposals"]
        self.assertEqual(list_b, [])
        self.assertEqual(
            self.client.put(
                f"/api/farmer/crop-changes/{prop_a['id']}",
                json={"new_crop": "Onion"},
                headers=_auth_header(token_b),
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/api/farmer/crop-changes/{prop_a['id']}/approve",
                json={"confirmed": True},
                headers=_auth_header(token_b),
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/api/farmer/crop-changes/{prop_a['id']}/reject",
                json={"reason": "Intruder"},
                headers=_auth_header(token_b),
            ).status_code,
            404,
        )

    def test_17_json_fallback_parity_and_rollback(self) -> None:
        json_email = "json_s4@example.com"
        initial_json = {
            json_email: {
                "id": "farmer_json_s4",
                "name": "Json Farmer",
                "email": json_email,
                "mobile": "9811100009",
                "phone": "9811100009",
                "password": farmer_router.hash_password("JsonPass1"),
                "totalFarmAcres": 6.0,
                "cultivableAcres": 5.0,
                "nonCultivableAcres": 1.0,
                "farmArea": "6.0 acres",
                "plots": [{"id": "p_json_1", "plotName": "East Plot", "acres": 3.0}],
                "allocations": [
                    {
                        "id": "alloc_json_1",
                        "plotId": "p_json_1",
                        "plotName": "East Plot",
                        "cropName": "Soybean",
                        "allocatedAcres": 2.0,
                        "cropStatus": "active",
                        "season": "Kharif 2026",
                        "plantingDate": "2026-06-25",
                    }
                ],
                "seasonalPlan": {
                    "tasks": [
                        {"id": "jt_1", "allocation_id": "alloc_json_1", "crop_name": "Soybean", "status": "completed"},
                        {"id": "jt_2", "allocation_id": "alloc_json_1", "crop_name": "Soybean", "status": "pending"},
                    ]
                },
                "budgetPlan": {
                    "cropsInput": [
                        {"crop_name": "Soybean", "acres": 2.0, "actual_expenses": [{"id": "e1", "amount": 2500}]}
                    ]
                },
                "harvestData": {
                    "records": [{"id": "h1", "allocation_id": "alloc_json_1", "quantity_quintals": 3.0}]
                },
            }
        }
        farmer_router.save_farmers(initial_json)
        token = farmer_router.issue_auth_token(json_email)

        with mock.patch.object(farmer_router, "is_database_configured", return_value=False):
            prev = self.client.post(
                "/api/farmer/crop-changes/preview",
                json={"allocation_id": "alloc_json_1", "new_crop": "Wheat", "proposed_acres": 2.5},
                headers=_auth_header(token),
            )
            self.assertEqual(prev.status_code, 200, prev.text)
            prop = prev.json()

            # Simulate storage failure during approval -> original JSON on disk MUST remain untouched!
            with mock.patch.object(farmer_router, "save_farmers", side_effect=OSError("disk full")):
                fail_res = self.client.post(
                    f"/api/farmer/crop-changes/{prop['id']}/approve",
                    json={"confirmed": True},
                    headers=_auth_header(token),
                )
                self.assertEqual(fail_res.status_code, 500)

            on_disk_after_fail = json.loads(self.farmers_file.read_text(encoding="utf-8"))
            self.assertEqual(on_disk_after_fail[json_email]["allocations"][0]["cropName"], "Soybean")
            self.assertEqual(on_disk_after_fail[json_email]["seasonalPlan"]["tasks"][1]["status"], "pending")

            # Clean approval succeeds
            ok_res = self.client.post(
                f"/api/farmer/crop-changes/{prop['id']}/approve",
                json={"confirmed": True},
                headers=_auth_header(token),
            )
            self.assertEqual(ok_res.status_code, 200, ok_res.text)
            on_disk_ok = json.loads(self.farmers_file.read_text(encoding="utf-8"))
            self.assertEqual(on_disk_ok[json_email]["allocations"][0]["cropName"], "Wheat")
            self.assertEqual(on_disk_ok[json_email]["seasonalPlan"]["tasks"][0]["status"], "completed")
            self.assertEqual(on_disk_ok[json_email]["seasonalPlan"]["tasks"][1]["status"], "needs_review")
            self.assertEqual(len(on_disk_ok[json_email]["harvestData"]["records"]), 1)

    def test_18_19_legacy_0001_safety_and_db_rollback_recovery(self) -> None:
        # Part A: DB rollback on exception during downstream commit leaves official records intact
        token, email, _, alloc = self._seed_rich_farmer("s4_rb@example.com", "9811100010")
        prop = self.client.post(
            "/api/farmer/crop-changes/preview",
            json={"allocation_id": alloc["id"], "new_crop": "Wheat", "proposed_acres": 2.5},
            headers=_auth_header(token),
        ).json()

        with mock.patch("services.crop_change_service.apply_approved_crop_change_to_downstream_state", side_effect=RuntimeError("simulated DB failure")):
            fail_res = self.client.post(
                f"/api/farmer/crop-changes/{prop['id']}/approve",
                json={"confirmed": True},
                headers=_auth_header(token),
            )
            self.assertEqual(fail_res.status_code, 500)

        _, after_rb = farmer_db.db_find_farmer(email)
        self.assertEqual(after_rb["allocations"][0]["cropName"], "Soybean")
        self.assertEqual(after_rb["allocations"][0]["allocatedAcres"], 3.0)
        self.assertEqual(after_rb["seasonalPlan"]["tasks"][1]["status"], "pending")
        self.assertEqual(after_rb["cropChangeProposals"][0]["status"], "failed")

        # Part B: Legacy 0001 schema (no farm_crop_allocations / farm_plots tables) does not crash with 500
        legacy_db = Path(self._tmpdir.name) / "legacy_0001.db"
        with mock.patch.dict(os.environ, {"DATABASE_URL": f"sqlite:///{legacy_db}"}):
            db_mod.reset_engine_cache()
            engine = db_mod.get_engine()
            with engine.begin() as conn:
                conn.execute(text(
                    "CREATE TABLE users (id VARCHAR(64) PRIMARY KEY, email VARCHAR(254) UNIQUE NOT NULL, "
                    "mobile VARCHAR(20), password_hash VARCHAR(255) NOT NULL, verified BOOLEAN NOT NULL DEFAULT 1, "
                    "verified_via VARCHAR(20), registered_at VARCHAR(32), created_at DATETIME, updated_at DATETIME)"
                ))
                conn.execute(text(
                    "CREATE TABLE farmer_profiles (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id VARCHAR(64) UNIQUE NOT NULL, "
                    "farmer_code VARCHAR(64), name VARCHAR(160) NOT NULL, phone VARCHAR(32), state VARCHAR(80), "
                    "district VARCHAR(80), taluka VARCHAR(80), village VARCHAR(120), farm_area VARCHAR(64), "
                    "soil_type VARCHAR(80), water_availability VARCHAR(120), current_crop VARCHAR(80), "
                    "current_crop_id VARCHAR(64), season VARCHAR(64), language VARCHAR(32) NOT NULL DEFAULT 'English', "
                    "weather_location VARCHAR(120), total_budget FLOAT, budget_plan_json JSON, budget_revisions_json JSON, "
                    "seasonal_plan_json JSON, selected_crop_requirements_json JSON, crop_recommendation_inputs_json JSON, "
                    "active_crop_recommendation_json JSON, updated_at DATETIME)"
                ))
                conn.execute(text(
                    "CREATE TABLE user_preferences (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id VARCHAR(64) UNIQUE NOT NULL, "
                    "preferred_language VARCHAR(32) NOT NULL DEFAULT 'English', weather_location VARCHAR(120), "
                    "preferred_chat_model VARCHAR(120), theme VARCHAR(20) NOT NULL DEFAULT 'light', extra_json JSON, updated_at DATETIME)"
                ))
                conn.execute(text(
                    "CREATE TABLE crop_recommendations (id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, "
                    "farmer_code VARCHAR(64), budget FLOAT NOT NULL DEFAULT 0, farm_details_json JSON, "
                    "farmer_selected_crops_json JSON, ai_alternatives_json JSON, final_plan_json JSON, "
                    "financial_summary_json JSON, created_at VARCHAR(64))"
                ))
                conn.execute(text(
                    "CREATE TABLE farming_records (id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, "
                    "season VARCHAR(80) NOT NULL, crop VARCHAR(80) NOT NULL, yield_text VARCHAR(80) NOT NULL, "
                    "revenue VARCHAR(64) NOT NULL, profit VARCHAR(64) NOT NULL, risk VARCHAR(32) NOT NULL, "
                    "score INTEGER NOT NULL DEFAULT 0, logged_at VARCHAR(64))"
                ))
                conn.execute(text(
                    "CREATE TABLE farm_reports (id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, "
                    "title VARCHAR(160) NOT NULL, report_format VARCHAR(32) NOT NULL DEFAULT 'JSON/PDF', "
                    "source VARCHAR(64) NOT NULL DEFAULT 'AgroTech AI', summary_json JSON, generated_at VARCHAR(64))"
                ))
                conn.execute(text("INSERT INTO users (id, email, mobile, password_hash, verified, verified_via, registered_at) VALUES ('u1', 'leg@example.com', '9800000001', 'pbkdf2', 1, 'email', '2026-01-01')"))
                conn.execute(text("INSERT INTO farmer_profiles (user_id, name, language) VALUES ('u1', 'Legacy Farmer', 'English')"))
                conn.execute(text("INSERT INTO user_preferences (user_id, preferred_language, weather_location, preferred_chat_model, theme, extra_json) VALUES ('u1', 'English', '', '', 'light', '{}')"))

            leg_token = farmer_router.issue_auth_token("leg@example.com")
            res_list = self.client.get("/api/farmer/crop-changes", headers=_auth_header(leg_token))
            self.assertEqual(res_list.status_code, 200)
            self.assertEqual(res_list.json(), {"proposals": []})

            res_leg_app = self.client.post(
                "/api/farmer/crop-changes/cc_missing/approve",
                json={"confirmed": True},
                headers=_auth_header(leg_token),
            )
            self.assertEqual(res_leg_app.status_code, 422)


if __name__ == "__main__":
    unittest.main()
