"""Offline Session 4 regression tests for Crop-Wise Budget Optimizer, 13 Expense Categories,
Break-Even Price, Financial Scenarios, Confirmation Gating, Budget History, Revision Deltas,
Actual Expense Tracking, Prevention of Fabricated Financials, and SQLite / JSON Parity.

Runs strictly against temporary isolated SQLite DB & temp JSON files — never touches
production Aiven MySQL, Render, Vercel, or external paid services.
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


def _seed_budget_farmer(
    *,
    email: str = "s4budget@example.com",
    mobile: str = "9876598765",
    total_acres: float = 8.0,
) -> tuple[str, dict]:
    created = farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": "Mahesh Kulkarni",
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("BudgetPass2026"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Nashik",
            "taluka": "Sinnar",
            "village": "Sinnar",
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


class TestSession4BudgetOptimizer(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session4.db"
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

    def test_1_13_categories_per_acre_multi_acre_revenue_profit_breakeven_and_scenarios(self):
        # 1. Verify all 13 expense categories are exposed
        cat_res = self.client.get("/api/budget/categories")
        self.assertEqual(cat_res.status_code, 200)
        cat_keys = [c["key"] for c in cat_res.json()["categories"]]
        self.assertEqual(len(cat_keys), 13)
        self.assertEqual(
            set(cat_keys),
            {
                "seeds_planting_material",
                "land_preparation",
                "fertilizers",
                "organic_manure",
                "pesticides_protection",
                "irrigation_water",
                "electricity_fuel",
                "labour",
                "machinery_rental",
                "transportation",
                "packaging",
                "storage",
                "other_expenses",
            },
        )

        # 2. Per-acre input mode across 2.5 acres with all 13 categories + yield + selling price
        # Sum per acre = 1500+1200+1800+1000+800+600+400+2500+1200+500+200+150+150 = 12,000/acre
        # Across 2.5 acres => total_investment = 30,000.00
        # Yield = 12 q/acre * 2.5 ac = 30 q total
        # Break-even price = 30,000 / 30 = ₹1,000.00 / quintal
        # Price = ₹4,500 / q => Revenue = 30 * 4,500 = ₹135,000, Profit = ₹105,000
        expenses_per_acre = {
            "seeds_planting_material": 1500,
            "land_preparation": 1200,
            "fertilizers": 1800,
            "organic_manure": 1000,
            "pesticides_protection": 800,
            "irrigation_water": 600,
            "electricity_fuel": 400,
            "labour": 2500,
            "machinery_rental": 1200,
            "transportation": 500,
            "packaging": 200,
            "storage": 150,
            "other_expenses": 150,
        }
        calc_res = self.client.post(
            "/api/budget/calculate",
            json={
                "state_country": "Maharashtra",
                "crops": [
                    {
                        "crop_name": "Soybean",
                        "acres": 2.5,
                        "expense_input_mode": "per_acre",
                        "expenses": expenses_per_acre,
                        "expected_yield_per_acre": 12.0,
                        "expected_price_per_quintal": 4500.0,
                    }
                ],
                "shared_expenses": [
                    {"category": "electricity_fuel", "label": "Shared Pump Maintenance", "amount": 5000}
                ],
            },
        )
        self.assertEqual(calc_res.status_code, 200, calc_res.text)
        body = calc_res.json()
        self.assertEqual(body["crop_direct_investment"], 30000.0)
        self.assertEqual(body["shared_farm_expenses_total"], 5000.0)
        # Shared expense added ONCE (30,000 + 5,000 = 35,000), never doubled per crop
        self.assertEqual(body["total_farm_investment"], 35000.0)

        sb = body["crop_budgets"][0]
        self.assertEqual(sb["expense_source"], "farmer_entered")
        self.assertEqual(sb["expense_confidence"], "complete_quotes")
        self.assertEqual(sb["per_acre_investment"], 12000.0)
        self.assertEqual(sb["total_investment"], 30000.0)
        # Historical 2018-19 ref kept separate with source URL & year
        self.assertEqual(sb["historical_reference"]["status"], "available")
        self.assertEqual(sb["historical_reference"]["reference_year"], "2018-19")
        self.assertIn("mahades.maharashtra.gov.in", sb["historical_reference"]["source_url"])

        self.assertEqual(sb["break_even_price"]["status"], "available")
        self.assertEqual(sb["break_even_price"]["price_per_quintal"], 1000.0)
        self.assertEqual(sb["expected_revenue"]["total"], 135000.0)
        self.assertEqual(sb["estimated_profit"]["total"], 105000.0)
        self.assertEqual(body["overall_estimated_profit"]["total"], 100000.0)  # 135,000 - 35,000

        # Conservative / Expected / Optimistic scenarios
        self.assertEqual(sb["scenarios"]["status"], "available")
        sc_map = {s["id"]: s for s in sb["scenarios"]["items"]}
        # Conservative: 30 * 0.85 = 25.5 q, price 4500 * 0.9 = 4050, exp 30000 * 1.1 = 33000 => rev 103275, profit 70275
        self.assertEqual(sc_map["conservative"]["yield_quintals"], 25.5)
        self.assertEqual(sc_map["conservative"]["price_per_quintal"], 4050.0)
        self.assertEqual(sc_map["conservative"]["expenses"], 33000.0)
        self.assertEqual(sc_map["conservative"]["revenue"], 103275.0)
        self.assertEqual(sc_map["conservative"]["profit_or_loss"], 70275.0)
        # Expected: rev 135,000, profit 105,000
        self.assertEqual(sc_map["expected"]["profit_or_loss"], 105000.0)
        # Optimistic: 30 * 1.1 = 33 q, price 4500 * 1.1 = 4950, exp 30000 => rev 163350, profit 133350
        self.assertEqual(sc_map["optimistic"]["profit_or_loss"], 133350.0)

    def test_2_missing_costs_yields_and_prices_never_fabricate_financials(self):
        # A) Known crop (Lentil) has NO historical 2018-19 Maharashtra cost, and NO farmer quotes or selling price supplied
        no_cost_no_price = self.client.post(
            "/api/budget/calculate",
            json={
                "crops": [
                    {
                        "crop_name": "Lentil (Masoor)",
                        "acres": 2.0,
                        "use_historical_reference": True,
                    }
                ]
            },
        )
        self.assertEqual(no_cost_no_price.status_code, 200, no_cost_no_price.text)
        c0 = no_cost_no_price.json()["crop_budgets"][0]
        self.assertEqual(c0["historical_reference"]["status"], "unavailable")
        self.assertIsNone(c0["total_investment"])
        self.assertEqual(c0["price_data"]["status"], "unavailable")
        self.assertEqual(c0["break_even_price"]["status"], "unavailable")
        self.assertEqual(c0["expected_revenue"]["status"], "unavailable")
        self.assertEqual(c0["estimated_profit"]["status"], "unavailable")
        self.assertEqual(c0["scenarios"]["status"], "unavailable")

        # B) Unknown crop missing BOTH yield & price & cost
        unknown = self.client.post(
            "/api/budget/calculate",
            json={
                "crops": [
                    {
                        "crop_name": "UnknownExoticGrain",
                        "acres": 1.5,
                        "expenses": {"seeds_planting_material": 3000},
                    }
                ]
            },
        )
        self.assertEqual(unknown.status_code, 200)
        cu = unknown.json()["crop_budgets"][0]
        self.assertEqual(cu["total_investment"], 3000.0)
        self.assertEqual(cu["yield_data"]["status"], "unavailable")
        self.assertEqual(cu["price_data"]["status"], "unavailable")
        self.assertEqual(cu["break_even_price"]["status"], "unavailable")
        self.assertEqual(cu["expected_revenue"]["status"], "unavailable")
        self.assertEqual(cu["estimated_profit"]["status"], "unavailable")

        # C) Multi-crop plan where Crop 1 has complete revenue & Crop 2 is missing price -> overall revenue & profit must stay unavailable
        partial_multi = self.client.post(
            "/api/budget/calculate",
            json={
                "state_country": "Maharashtra",
                "crops": [
                    {
                        "crop_name": "Soybean",
                        "acres": 2.0,
                        "use_historical_reference": True,
                        "expected_yield_per_acre": 10.0,
                        "expected_price_per_quintal": 4600.0,
                    },
                    {
                        "crop_name": "Onion",
                        "acres": 1.0,
                        "use_historical_reference": True,
                    },
                ],
            },
        )
        self.assertEqual(partial_multi.status_code, 200)
        pm = partial_multi.json()
        self.assertEqual(pm["total_expected_revenue"]["status"], "unavailable")
        self.assertEqual(pm["total_expected_revenue"]["ready_crops"], 1)
        self.assertEqual(pm["total_expected_revenue"]["total_crops"], 2)
        self.assertEqual(pm["overall_estimated_profit"]["status"], "unavailable")

    def test_3_confirmation_plot_bounds_persistence_history_actuals_and_deltas_db_mode(self):
        token, _ = _seed_budget_farmer(total_acres=8.0)
        headers = {"Authorization": f"Bearer {token}"}

        # Unauthenticated history/save -> 401
        self.assertEqual(self.client.get("/api/budget/history").status_code, 401)
        self.assertEqual(
            self.client.post("/api/budget/save", json={"confirmed": True, "crops": [{"crop_name": "Soybean", "acres": 1.0}]}).status_code,
            401,
        )

        # Create 2 plots
        p1 = self.client.post("/api/farmer/plots", headers=headers, json={"plotName": "North Plot", "acres": 4.0}).json()["plot"]
        p2 = self.client.post("/api/farmer/plots", headers=headers, json={"plotName": "South Plot", "acres": 4.0}).json()["plot"]

        # Unconfirmed budget save -> 409 CONFIRMATION_REQUIRED
        unconf = self.client.post(
            "/api/budget/save",
            headers=headers,
            json={"confirmed": False, "crops": [{"crop_name": "Soybean", "acres": 3.0, "plot_id": p1["id"]}]},
        )
        self.assertEqual(unconf.status_code, 409)
        self.assertEqual(unconf.json()["detail"]["code"], "CONFIRMATION_REQUIRED")

        # Over plot capacity (5.0 > 4.0 on North Plot) -> 422
        over_plot = self.client.post(
            "/api/budget/save",
            headers=headers,
            json={"confirmed": True, "crops": [{"crop_name": "Soybean", "acres": 5.0, "plot_id": p1["id"]}]},
        )
        self.assertEqual(over_plot.status_code, 422)

        # Save v1 multi-crop budget plan (Total investment = 40,000 + 25,000 + 5,000 shared = 70,000)
        save_v1 = self.client.post(
            "/api/budget/save",
            headers=headers,
            json={
                "confirmed": True,
                "available_budget": 120000,
                "revision_note": "Initial Kharif plan",
                "crops": [
                    {
                        "crop_name": "Soybean",
                        "acres": 4.0,
                        "plot_id": p1["id"],
                        "expenses": {"seeds_planting_material": 12000, "fertilizers": 16000, "labour": 12000},
                        "expected_yield_per_acre": 11.0,
                        "expected_price_per_quintal": 4500.0,
                    },
                    {
                        "crop_name": "Onion",
                        "acres": 2.0,
                        "plot_id": p2["id"],
                        "expenses": {"seeds_planting_material": 10000, "labour": 15000},
                        "expected_yield_per_acre": 120.0,
                        "expected_price_per_quintal": 1500.0,
                    },
                ],
                "shared_expenses": [{"category": "machinery_rental", "label": "Shared Tractor", "amount": 5000}],
            },
        )
        self.assertEqual(save_v1.status_code, 201, save_v1.text)
        rev1 = save_v1.json()["revision"]
        self.assertEqual(rev1["version"], 1)
        self.assertEqual(rev1["total_farm_investment"], 70000.0)
        self.assertEqual(len(rev1["plot_wise_investment"]), 2)

        # Log actual expense without confirmation -> 409
        unconf_act = self.client.put(
            "/api/budget/actual-expenses",
            headers=headers,
            json={"confirmed": False, "crop_name": "Soybean", "category": "seeds_planting_material", "amount": 11500},
        )
        self.assertEqual(unconf_act.status_code, 409)

        # Confirmed actual expense log -> creates v2 & preserves v1
        act_res = self.client.put(
            "/api/budget/actual-expenses",
            headers=headers,
            json={
                "confirmed": True,
                "crop_name": "Soybean",
                "category": "seeds_planting_material",
                "amount": 11500,
                "description": "Paid Krushi Kendra bill #88",
            },
        )
        self.assertEqual(act_res.status_code, 200, act_res.text)
        rev2 = act_res.json()["revision"]
        self.assertEqual(rev2["version"], 2)
        self.assertEqual(rev2["actual_spent_total"], 11500.0)

        # Simulate restart & re-login -> inspect history + compare revisions
        farmer_router.TOKEN_STORE.clear()
        db_mod.reset_engine_cache()
        relog = self.client.post("/api/auth/login", json={"email": "s4budget@example.com", "password": "BudgetPass2026"})
        self.assertEqual(relog.status_code, 200)
        fresh_headers = {"Authorization": f"Bearer {relog.json()['token']}"}

        hist = self.client.get("/api/budget/history", headers=fresh_headers)
        self.assertEqual(hist.status_code, 200)
        revs = hist.json()["revisions"]
        self.assertEqual(len(revs), 2)
        self.assertEqual(revs[0]["version"], 2)
        self.assertEqual(revs[1]["version"], 1)

        cmp_res = self.client.get(
            f"/api/budget/compare-revisions?revision_a={rev1['id']}&revision_b={rev2['id']}",
            headers=fresh_headers,
        )
        self.assertEqual(cmp_res.status_code, 200, cmp_res.text)
        self.assertEqual(cmp_res.json()["deltas"]["actual_spent_delta"], 11500.0)

    def test_4_json_fallback_parity_for_budget_save_history_actuals_and_compare(self):
        json_dir = Path(self._tmpdir.name) / "json_s4"
        json_dir.mkdir(parents=True, exist_ok=True)
        farmers_file = json_dir / "farmers.json"
        email = "jsons4@example.com"
        farmers_file.write_text(
            json.dumps(
                {
                    email: {
                        "id": "farmer_json_s4",
                        "name": "Json S4 Farmer",
                        "email": email,
                        "mobile": "9876541122",
                        "phone": "9876541122",
                        "password": farmer_router.hash_password("BudgetJson2026"),
                        "country": "India",
                        "state": "Maharashtra",
                        "district": "Pune",
                        "village": "Baramati",
                        "farmArea": "5 acres",
                        "totalFarmAcres": 5.0,
                        "plots": [{"id": "plot_j1", "plotName": "Canal Block", "acres": 3.0}],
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
            mock.patch.object(farmer_router, "DATA_DIR", json_dir),
            mock.patch.object(farmer_router, "FARMERS_FILE", farmers_file),
            mock.patch("routers.budget.is_database_configured", return_value=False),
        ):
            # Over farm limit (6.0 > 5.0) rejected
            over_farm = self.client.post(
                "/api/budget/save",
                headers=headers,
                json={"confirmed": True, "crops": [{"crop_name": "Soybean", "acres": 6.0}]},
            )
            self.assertEqual(over_farm.status_code, 422)

            # Save v1
            s1 = self.client.post(
                "/api/budget/save",
                headers=headers,
                json={
                    "confirmed": True,
                    "crops": [
                        {
                            "crop_name": "Soybean",
                            "acres": 3.0,
                            "plot_id": "plot_j1",
                            "expense_input_mode": "per_acre",
                            "expenses": {"seeds_planting_material": 2000, "labour": 3000},
                            "expected_yield_per_acre": 10.0,
                            "expected_price_per_quintal": 4500.0,
                        }
                    ],
                },
            )
            self.assertEqual(s1.status_code, 201, s1.text)
            r1 = s1.json()["revision"]
            self.assertEqual(r1["total_farm_investment"], 15000.0)

            # Log actual expense -> v2
            a1 = self.client.put(
                "/api/budget/actual-expenses",
                headers=headers,
                json={"confirmed": True, "crop_name": "Soybean", "category": "labour", "amount": 4500},
            )
            self.assertEqual(a1.status_code, 200, a1.text)
            r2 = a1.json()["revision"]

            # History & compare
            hist = self.client.get("/api/budget/history", headers=headers).json()
            self.assertEqual(len(hist["revisions"]), 2)
            cmp_res = self.client.get("/api/budget/compare-revisions", headers=headers)
            self.assertEqual(cmp_res.status_code, 200)
            self.assertEqual(cmp_res.json()["deltas"]["actual_spent_delta"], 4500.0)
            # Silence unused r2 check cleanly
            self.assertEqual(cmp_res.json()["current_revision"]["id"], r2["id"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
