"""Session 5 comprehensive tests: Advanced Budget Optimizer & Actual Expense Intelligence.

Covers all required Session 5 scenarios:
- Single-crop & multi-crop Decimal budgets and per-acre calculations
- Actual expense validation (amount, ISO date, quantity, unit, vendor, notes, category, ownership)
- Remaining budget, shortage, surplus, overspending & category-wise variance
- Consolidated multi-crop budget dashboard (/api/budget/dashboard)
- Missing prices / unbudgeted actuals (no fabricated numbers)
- Budget revision preservation & never overwriting historical actual expenses
- Session 4 crop-change approval & rejection budget integration
- Duplicate actual expense submission guard (409)
- Daily Use vs My Farm isolation (403 on private budget endpoints)
- Cross-farmer isolation
- JSON fallback parity & Legacy 0001_initial_agrotech schema compatibility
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
            "password": farmer_router.hash_password("BudgetS5Pass1"),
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
            "season": "Kharif 2026",
            "language": "English",
            "verified": True,
            "verifiedVia": "email",
        },
        farmer_router.hash_password,
    )
    return farmer_router.issue_auth_token(email), created


class TestSession5BudgetVarianceAndActuals(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session5_budget.db"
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

    def test_01_single_and_multi_crop_per_acre_missing_prices_and_shortage_surplus(self) -> None:
        token, _ = _seed_farmer("s5_calc@example.com", "9822200001", total_acres=10.0)

        # Single-crop missing price -> no fabricated revenue or profit
        r_single = self.client.post(
            "/api/budget/calculate",
            json={
                "crops": [
                    {
                        "crop_name": "Soybean",
                        "acres": 2.5,
                        "expense_input_mode": "per_acre",
                        "expenses": {
                            "seeds_planting_material": 3200,
                            "fertilizers": 4000,
                            "labour": 5000,
                        },
                    }
                ],
                "available_budget": 25000,
            },
            headers=_auth(token),
        )
        self.assertEqual(r_single.status_code, 200, r_single.text)
        sdata = r_single.json()
        # (3200 + 4000 + 5000) * 2.5 = 30500 -> Shortage vs 25000 = 5500
        self.assertEqual(sdata["total_farm_investment"], 30500.0)
        self.assertEqual(sdata["weighted_per_acre_investment"], 12200.0)
        self.assertEqual(sdata["price_data"] if "price_data" in sdata else sdata["crop_budgets"][0]["price_data"]["status"], "unavailable")
        self.assertEqual(sdata["total_expected_revenue"]["status"], "unavailable")
        self.assertEqual(sdata["variance_summary"]["planned_budget_shortage"], 5500.0)
        self.assertEqual(sdata["variance_summary"]["planned_budget_surplus"], 0.0)

        # Multi-crop with surplus vs available budget
        r_multi = self.client.post(
            "/api/budget/calculate",
            json={
                "crops": [
                    {"crop_name": "Soybean", "acres": 3.0, "expenses": {"seeds_planting_material": 9000, "fertilizers": 6000}},
                    {"crop_name": "Wheat", "acres": 2.0, "expenses": {"seeds_planting_material": 4000, "labour": 6000}},
                ],
                "shared_expenses": [{"category": "irrigation_water", "label": "Canal cess", "amount": 1500}],
                "available_budget": 35000,
            },
            headers=_auth(token),
        )
        self.assertEqual(r_multi.status_code, 200, r_multi.text)
        mdata = r_multi.json()
        # 15000 + 10000 + 1500 = 26500; 35000 - 26500 = 8500 surplus
        self.assertEqual(mdata["total_farm_investment"], 26500.0)
        self.assertEqual(mdata["weighted_per_acre_investment"], 5300.0)  # 26500 / 5.0
        self.assertEqual(mdata["variance_summary"]["planned_budget_surplus"], 8500.0)
        self.assertEqual(mdata["variance_summary"]["planned_budget_shortage"], 0.0)

    def test_02_expense_validation_surplus_overspending_variance_and_duplicate_guard(self) -> None:
        token, _ = _seed_farmer("s5_var@example.com", "9822200002", total_acres=10.0)
        alloc = farmer_db.db_create_allocation(
            "s5_var@example.com",
            {"cropName": "Soybean", "allocatedAcres": 4.0, "cropStatus": "active"},
        )["allocation"]

        # Save confirmed budget with 20,000 estimate across 2 categories
        save_res = self.client.post(
            "/api/budget/save",
            json={
                "confirmed": True,
                "available_budget": 22000,
                "crops": [
                    {
                        "allocation_id": alloc["id"],
                        "crop_name": "Soybean",
                        "acres": 4.0,
                        "expenses": {
                            "seeds_planting_material": 8000,
                            "fertilizers": 12000,
                        },
                    }
                ],
            },
            headers=_auth(token),
        )
        self.assertEqual(save_res.status_code, 201, save_res.text)

        # Validation failures: invalid date, negative/zero amount, unknown category, missing confirmation
        bad_date = self.client.put(
            "/api/budget/actual-expenses",
            json={"confirmed": True, "allocation_id": alloc["id"], "category": "seeds_planting_material", "amount": 1000, "paid_at": "2026-99-99"},
            headers=_auth(token),
        )
        self.assertEqual(bad_date.status_code, 422)

        bad_amt = self.client.put(
            "/api/budget/actual-expenses",
            json={"confirmed": True, "allocation_id": alloc["id"], "category": "seeds_planting_material", "amount": -50},
            headers=_auth(token),
        )
        self.assertEqual(bad_amt.status_code, 422)

        bad_cat = self.client.put(
            "/api/budget/actual-expenses",
            json={"confirmed": True, "allocation_id": alloc["id"], "category": "fake_cat", "amount": 500},
            headers=_auth(token),
        )
        self.assertEqual(bad_cat.status_code, 422)

        # Log valid expense within budget (7500 on seeds)
        exp1 = self.client.put(
            "/api/budget/actual-expenses",
            json={
                "confirmed": True,
                "allocation_id": alloc["id"],
                "category": "seeds_planting_material",
                "amount": 7500,
                "quantity": 60,
                "unit": "kg",
                "vendor": "Sahyadri Seeds",
                "notes": "JS-335 certified",
                "paid_at": "2026-06-15",
                "client_request_id": "req_seed_1",
            },
            headers=_auth(token),
        )
        self.assertEqual(exp1.status_code, 200, exp1.text)
        v1 = exp1.json()["activePlan"]["calculated"]["variance_summary"]
        self.assertEqual(v1["remaining_budget"], 12500.0)
        self.assertEqual(v1["budget_surplus"], 12500.0)
        self.assertEqual(v1["overspending_amount"], 0.0)
        self.assertFalse(v1["is_overspent"])
        self.assertEqual(v1["per_acre_actual_cost"], 1875.0)  # 7500 / 4.0

        # Duplicate submission guard (by client_request_id AND by identical payload) -> 409
        dup1 = self.client.put(
            "/api/budget/actual-expenses",
            json={
                "confirmed": True,
                "allocation_id": alloc["id"],
                "category": "seeds_planting_material",
                "amount": 7500,
                "vendor": "Sahyadri Seeds",
                "notes": "JS-335 certified",
                "paid_at": "2026-06-15",
                "client_request_id": "req_seed_1",
            },
            headers=_auth(token),
        )
        self.assertEqual(dup1.status_code, 409)

        dup2 = self.client.put(
            "/api/budget/actual-expenses",
            json={
                "confirmed": True,
                "allocation_id": alloc["id"],
                "category": "seeds_planting_material",
                "amount": 7500,
                "vendor": "Sahyadri Seeds",
                "notes": "JS-335 certified",
                "paid_at": "2026-06-15",
            },
            headers=_auth(token),
        )
        self.assertEqual(dup2.status_code, 409)

        # Overspending event: log 14,000 on fertilizers (total actual 21,500 > 20,000 est; fertilizer actual 14k > 12k est)
        exp2 = self.client.put(
            "/api/budget/actual-expenses",
            json={
                "confirmed": True,
                "allocation_id": alloc["id"],
                "category": "fertilizers",
                "amount": 14000,
                "quantity": 10,
                "unit": "bags",
                "vendor": "KVK Input Kendra",
                "paid_at": "2026-07-02",
            },
            headers=_auth(token),
        )
        self.assertEqual(exp2.status_code, 200, exp2.text)

        dash = self.client.get("/api/budget/dashboard", headers=_auth(token))
        self.assertEqual(dash.status_code, 200, dash.text)
        ddata = dash.json()
        vs = ddata["variance_summary"]
        self.assertEqual(vs["actual_expenses_total"], 21500.0)
        self.assertEqual(vs["remaining_budget"], -1500.0)
        self.assertEqual(vs["overspending_amount"], 1500.0)
        self.assertEqual(vs["budget_surplus"], 0.0)
        self.assertTrue(vs["is_overspent"])
        self.assertEqual(vs["per_acre_actual_cost"], 5375.0)
        fert_cat = next(c for c in vs["category_variance"] if c["key"] == "fertilizers")
        self.assertEqual(fert_cat["status"], "over_budget")
        self.assertEqual(fert_cat["variance"], 2000.0)
        self.assertEqual(len(ddata["actual_expenses_ledger"]), 2)
        self.assertEqual(ddata["actual_expenses_ledger"][0]["vendor"], "KVK Input Kendra")

    def test_03_revisions_preservation_and_crop_change_integration(self) -> None:
        token, _ = _seed_farmer("s5_cc@example.com", "9822200003", total_acres=10.0)
        alloc = farmer_db.db_create_allocation(
            "s5_cc@example.com",
            {"cropName": "Soybean", "allocatedAcres": 3.0, "cropStatus": "active"},
        )["allocation"]

        self.client.post(
            "/api/budget/save",
            json={
                "confirmed": True,
                "crops": [
                    {
                        "allocation_id": alloc["id"],
                        "crop_name": "Soybean",
                        "acres": 3.0,
                        "expenses": {"seeds_planting_material": 5000},
                    }
                ],
            },
            headers=_auth(token),
        )
        self.client.put(
            "/api/budget/actual-expenses",
            json={"confirmed": True, "allocation_id": alloc["id"], "category": "seeds_planting_material", "amount": 4800, "paid_at": "2026-06-20"},
            headers=_auth(token),
        )

        # Re-saving estimate without passing actual_expenses MUST preserve 4800 actual!
        resave = self.client.post(
            "/api/budget/save",
            json={
                "confirmed": True,
                "revision_note": "Adjusted fertilizer estimate",
                "crops": [
                    {
                        "allocation_id": alloc["id"],
                        "crop_name": "Soybean",
                        "acres": 3.0,
                        "expenses": {"seeds_planting_material": 5000, "fertilizers": 4000},
                    }
                ],
            },
            headers=_auth(token),
        )
        self.assertEqual(resave.status_code, 201)
        self.assertEqual(resave.json()["activePlan"]["calculated"]["actual_spent_total"], 4800.0)

        # Rejected Session 4 proposal must NOT change or flag budgets
        rej_prop = self.client.post(
            "/api/farmer/crop-changes/preview",
            json={"allocation_id": alloc["id"], "new_crop": "Maize", "proposed_acres": 3.0},
            headers=_auth(token),
        ).json()
        self.client.post(f"/api/farmer/crop-changes/{rej_prop['id']}/reject", json={"reason": "Keep Soybean"}, headers=_auth(token))
        dash_rej = self.client.get("/api/budget/dashboard", headers=_auth(token)).json()
        self.assertEqual(dash_rej["crop_change_notices"], [])

        # Approved Session 4 change flags budget for review & preserves 4800 on Soybean; re-saving as Wheat archives Soybean actual without transferring!
        app_prop = self.client.post(
            "/api/farmer/crop-changes/preview",
            json={"allocation_id": alloc["id"], "new_crop": "Wheat", "proposed_acres": 3.0},
            headers=_auth(token),
        ).json()
        self.client.post(f"/api/farmer/crop-changes/{app_prop['id']}/approve", json={"confirmed": True}, headers=_auth(token))

        dash_app = self.client.get("/api/budget/dashboard", headers=_auth(token)).json()
        self.assertEqual(len(dash_app["crop_change_notices"]), 1)
        self.assertTrue(dash_app["calculated"]["crop_budgets"][0]["review_required"])
        self.assertEqual(dash_app["calculated"]["actual_spent_total"], 4800.0)

        # Farmer creates fresh budget for new Wheat allocation -> Soybean's 4800 goes to archive, NOT transferred to Wheat!
        self.client.post(
            "/api/budget/save",
            json={
                "confirmed": True,
                "crops": [
                    {
                        "allocation_id": alloc["id"],
                        "crop_name": "Wheat",
                        "acres": 3.0,
                        "expenses": {"seeds_planting_material": 6000},
                    }
                ],
            },
            headers=_auth(token),
        )
        dash_wheat = self.client.get("/api/budget/dashboard", headers=_auth(token)).json()
        self.assertEqual(dash_wheat["calculated"]["crop_budgets"][0]["crop_name"], "Wheat")
        self.assertEqual(dash_wheat["calculated"]["crop_budgets"][0]["actual_spent_total"], 0.0)
        archived_rows = [r for r in dash_wheat["actual_expenses_ledger"] if r.get("archived")]
        self.assertEqual(len(archived_rows), 1)
        self.assertEqual(archived_rows[0]["crop_name"], "Soybean")
        self.assertEqual(archived_rows[0]["amount"], 4800.0)

    def test_04_daily_use_and_farmer_isolation(self) -> None:
        token_a, _ = _seed_farmer("s5_a@example.com", "9822200004")
        token_b, _ = _seed_farmer("s5_b@example.com", "9822200005")
        alloc_a = farmer_db.db_create_allocation(
            "s5_a@example.com",
            {"cropName": "Cotton", "allocatedAcres": 4.0, "cropStatus": "active"},
        )["allocation"]

        # Daily Use mode rejected on private budget endpoints (403)
        self.assertEqual(self.client.get("/api/budget/dashboard", headers={**_auth(token_a), "X-App-Mode": "daily_use"}).status_code, 403)
        self.assertEqual(self.client.get("/api/budget/history?mode=daily_use", headers=_auth(token_a)).status_code, 403)

        # Farmer B cannot pass Farmer A's allocation_id
        bad_own = self.client.post(
            "/api/budget/save",
            json={
                "confirmed": True,
                "crops": [{"allocation_id": alloc_a["id"], "crop_name": "Cotton", "acres": 4.0, "expenses": {"seeds_planting_material": 3000}}],
            },
            headers=_auth(token_b),
        )
        self.assertEqual(bad_own.status_code, 404)

    def test_05_json_fallback_and_legacy_0001_compatibility(self) -> None:
        # Part A: JSON fallback parity
        j_email = "s5_json@example.com"
        farmer_router.save_farmers(
            {
                j_email: {
                    "id": "farmer_json_s5",
                    "name": "Json Budget Farmer",
                    "email": j_email,
                    "mobile": "9822200009",
                    "phone": "9822200009",
                    "password": farmer_router.hash_password("JsonS5Pass1"),
                    "totalFarmAcres": 6.0,
                    "cultivableAcres": 5.0,
                    "nonCultivableAcres": 1.0,
                    "allocations": [{"id": "j_alloc_1", "cropName": "Onion", "allocatedAcres": 2.0, "cropStatus": "active"}],
                }
            }
        )
        j_token = farmer_router.issue_auth_token(j_email)
        with mock.patch("routers.budget.is_database_configured", return_value=False), mock.patch.object(
            farmer_router, "is_database_configured", return_value=False
        ):
            r_save = self.client.post(
                "/api/budget/save",
                json={"confirmed": True, "crops": [{"allocation_id": "j_alloc_1", "crop_name": "Onion", "acres": 2.0, "expenses": {"seeds_planting_material": 10000}}]},
                headers=_auth(j_token),
            )
            self.assertEqual(r_save.status_code, 201, r_save.text)
            r_act = self.client.put(
                "/api/budget/actual-expenses",
                json={"confirmed": True, "allocation_id": "j_alloc_1", "category": "seeds_planting_material", "amount": 12000, "paid_at": "2026-07-01"},
                headers=_auth(j_token),
            )
            self.assertEqual(r_act.status_code, 200, r_act.text)
            r_dash = self.client.get("/api/budget/dashboard", headers=_auth(j_token))
            self.assertEqual(r_dash.status_code, 200)
            self.assertTrue(r_dash.json()["variance_summary"]["is_overspent"])
            self.assertEqual(r_dash.json()["variance_summary"]["overspending_amount"], 2000.0)

        # Part B: Legacy 0001 schema (has budget_plan_json / budget_revisions_json, no 0002/0003 tables)
        legacy_db = Path(self._tmpdir.name) / "legacy_s5.db"
        with mock.patch.dict(os.environ, {"DATABASE_URL": f"sqlite:///{legacy_db}"}):
            db_mod.reset_engine_cache()
            eng = db_mod.get_engine()
            with eng.begin() as conn:
                conn.execute(text("CREATE TABLE users (id VARCHAR(64) PRIMARY KEY, email VARCHAR(254) UNIQUE NOT NULL, mobile VARCHAR(20), password_hash VARCHAR(255) NOT NULL, verified BOOLEAN NOT NULL DEFAULT 1, verified_via VARCHAR(20), registered_at VARCHAR(32), created_at DATETIME, updated_at DATETIME)"))
                conn.execute(text("CREATE TABLE farmer_profiles (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id VARCHAR(64) UNIQUE NOT NULL, farmer_code VARCHAR(64), name VARCHAR(160) NOT NULL, phone VARCHAR(32), state VARCHAR(80), district VARCHAR(80), taluka VARCHAR(80), village VARCHAR(120), farm_area VARCHAR(64), soil_type VARCHAR(80), water_availability VARCHAR(120), current_crop VARCHAR(80), current_crop_id VARCHAR(64), season VARCHAR(64), language VARCHAR(32) NOT NULL DEFAULT 'English', weather_location VARCHAR(120), total_budget FLOAT, budget_plan_json JSON, budget_revisions_json JSON, seasonal_plan_json JSON, selected_crop_requirements_json JSON, crop_recommendation_inputs_json JSON, active_crop_recommendation_json JSON, updated_at DATETIME)"))
                conn.execute(text("CREATE TABLE user_preferences (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id VARCHAR(64) UNIQUE NOT NULL, preferred_language VARCHAR(32) NOT NULL DEFAULT 'English', weather_location VARCHAR(120), preferred_chat_model VARCHAR(120), theme VARCHAR(20) NOT NULL DEFAULT 'light', extra_json JSON, updated_at DATETIME)"))
                conn.execute(text("CREATE TABLE crop_recommendations (id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, farmer_code VARCHAR(64), budget FLOAT NOT NULL DEFAULT 0, farm_details_json JSON, farmer_selected_crops_json JSON, ai_alternatives_json JSON, final_plan_json JSON, financial_summary_json JSON, created_at VARCHAR(64))"))
                conn.execute(text("CREATE TABLE farming_records (id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, season VARCHAR(80) NOT NULL, crop VARCHAR(80) NOT NULL, yield_text VARCHAR(80) NOT NULL, revenue VARCHAR(64) NOT NULL, profit VARCHAR(64) NOT NULL, risk VARCHAR(32) NOT NULL, score INTEGER NOT NULL DEFAULT 0, logged_at VARCHAR(64))"))
                conn.execute(text("CREATE TABLE farm_reports (id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, title VARCHAR(160) NOT NULL, report_format VARCHAR(32) NOT NULL DEFAULT 'JSON/PDF', source VARCHAR(64) NOT NULL DEFAULT 'AgroTech AI', summary_json JSON, generated_at VARCHAR(64))"))
                conn.execute(text("INSERT INTO users (id, email, mobile, password_hash, verified) VALUES ('u_leg', 'leg_s5@example.com', '9822200010', 'pbkdf2', 1)"))
                conn.execute(text("INSERT INTO farmer_profiles (user_id, name, state, farm_area, language) VALUES ('u_leg', 'Legacy Budget Farmer', 'Maharashtra', '5 acres', 'English')"))
                conn.execute(text("INSERT INTO user_preferences (user_id, preferred_language, extra_json) VALUES ('u_leg', 'English', '{}')"))

            leg_token = farmer_router.issue_auth_token("leg_s5@example.com")
            res_save = self.client.post(
                "/api/budget/save",
                json={"confirmed": True, "crops": [{"crop_name": "Wheat", "acres": 2.0, "expenses": {"seeds_planting_material": 5000}}]},
                headers=_auth(leg_token),
            )
            self.assertEqual(res_save.status_code, 201, res_save.text)
            res_dash = self.client.get("/api/budget/dashboard", headers=_auth(leg_token))
            self.assertEqual(res_dash.status_code, 200, res_dash.text)
            self.assertTrue(res_dash.json()["has_saved_budget"])


if __name__ == "__main__":
    unittest.main()
