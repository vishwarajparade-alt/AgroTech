"""Offline Session 14 tests for Complete Farm Lifecycle Financial & Operational Report.

Covers:
1. Full 24-section lifecycle report assembly across profile, Decimal land/plots, allocations, tasks, disease, harvest, sales, budget, market & governance.
2. Strict financial separation: estimated budget/value & potential unsold benchmark value NEVER treated as realized revenue or profit.
3. Incomplete financial handling: profit never claimed when sales or cultivation expenses are missing.
4. Independent crop-wise allocation isolation across historical vs active/replacement crops.
5. Multi-page PDF export (%PDF-1.4, TOC, Page X of Y, Indian currency formatting, provenance & graceful empty-farmer export) + CSV export.
6. Daily Use privacy block (403), cross-farmer isolation, non-PII/no-secret scrubbing, & JSON fallback parity.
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


def _seed_lifecycle_farmer(client: TestClient, *, email: str, mobile: str, name: str) -> tuple[str, dict]:
    farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": name,
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("Lifecycle2026"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Pune",
            "taluka": "Baramati",
            "village": "Malegaon",
            "latitude": 18.1512,
            "longitude": 74.5778,
            "locationPermissionStatus": "granted",
            "locationSource": "gps",
            "farmArea": "12.0 acres",
            "totalFarmAcres": 12.0,
            "cultivableAcres": 10.5,
            "nonCultivableAcres": 1.5,
            "soilType": "Black",
            "waterAvailability": "Drip + Canal",
            "irrigationFacilities": "Inline Drip",
            "farmingExperience": "12 years",
            "farmingType": "Mixed Commercial",
            "season": "Kharif",
            "language": "English",
        },
        farmer_router.hash_password,
    )
    login = client.post("/api/auth/login", json={"email": email, "password": "Lifecycle2026"})
    assert login.status_code == 200, login.text
    token = login.json()["token"]
    hdr = {"Authorization": f"Bearer {token}"}

    p1 = client.post(
        "/api/farmer/plots",
        headers=hdr,
        json={"plotName": "CanalBlockNorth", "acres": 6.0, "soilType": "Black", "waterSource": "Canal"},
    ).json()["plot"]["id"]
    p2 = client.post(
        "/api/farmer/plots",
        headers=hdr,
        json={"plotName": "WellBlockSouth", "acres": 4.5, "soilType": "Loam", "waterSource": "Borewell"},
    ).json()["plot"]["id"]

    # Allocation 1: Soybean (with expenses, harvest, partial sale -> unsold benchmark + realized P/L)
    a1 = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": "Soybean",
            "variety": "JS-335",
            "allocatedAcres": 5.0,
            "plotId": p1,
            "season": "Kharif",
            "plantingDate": "2026-06-22",
            "expectedHarvestDate": "2026-10-12",
            "cropStatus": "active",
        },
    ).json()["allocation"]["id"]

    # Allocation 2: Cotton (historical/completed or separate crop with expenses ONLY -> NO sales yet -> incomplete!)
    a2 = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": "Cotton",
            "variety": "Bt-Hybrid",
            "allocatedAcres": 4.0,
            "plotId": p2,
            "season": "Kharif",
            "plantingDate": "2026-06-15",
            "cropStatus": "active",
        },
    ).json()["allocation"]["id"]

    # Budget Plan with both crops + actual expense for Soybean (55,000 -> total 100,000 estimated? Let's set exact integers!)
    client.post(
        "/api/budget/save",
        headers=hdr,
        json={
            "confirmed": True,
            "revision_note": "Kharif baseline budget",
            "crops": [
                {
                    "crop_name": "Soybean",
                    "allocation_id": a1,
                    "acres": 5.0,
                    "plot_id": p1,
                    "expenses": {"seeds_planting_material": 5000, "fertilizers": 8000, "labour": 12000},
                    "expected_yield_per_acre": 8.0,
                    "expected_price_per_quintal": 5000,
                },
                {
                    "crop_name": "Cotton",
                    "allocation_id": a2,
                    "acres": 4.0,
                    "plot_id": p2,
                    "expenses": {"seeds_planting_material": 6000, "fertilizers": 10000, "labour": 14000},
                    "expected_yield_per_acre": 7.0,
                    "expected_price_per_quintal": 7200,
                },
            ],
        },
    )
    client.put(
        "/api/budget/actual-expenses",
        headers=hdr,
        json={
            "confirmed": True,
            "crop_name": "Soybean",
            "category": "fertilizers",
            "amount": 15000.50,
            "description": "Soybean input invoices",
        },
    )

    # Seasonal planner + completed task
    sp = client.post(
        "/api/seasonal/planners/generate",
        headers=hdr,
        json={
            "allocation_id": a1,
            "sowing_date": "2026-06-22",
            "actual_weather": {"temp": 29.0, "humidity": 68, "condition": "Partly Cloudy"},
            "weather_source": "Open-Meteo Verified Forecast",
            "confirmed": True,
        },
    )
    assert sp.status_code in (200, 201), sp.text
    tasks = (sp.json().get("overdue_tasks") or []) + (sp.json().get("today_tasks") or []) + (sp.json().get("upcoming_tasks") or [])
    if tasks:
        client.put(
            f"/api/seasonal/tasks/{tasks[0]['id']}",
            headers=hdr,
            json={"status": "completed", "completion_notes": "Done on time"},
        )

    # Actual harvest for Soybean (35.0 quintals -> 20 sold, 15 remaining unsold)
    h1 = client.post(
        "/api/harvest/records",
        headers=hdr,
        json={
            "allocation_id": a1,
            "plot_id": p1,
            "harvest_date": "2026-10-14",
            "actual_quantity": 35.0,
            "quantity_unit": "quintals",
            "quality_grade": "Grade A",
            "storage_quantity": 15.0,
            "round_number": 1,
            "confirmed": True,
        },
    ).json()["record"]["id"]

    # Record actual Soybean sale (20 qtl @ 4850 = 97,000 gross, 2,500 selling exp => 94,500 net)
    s1 = client.post(
        "/api/financial/sales",
        headers=hdr,
        json={
            "allocation_id": a1,
            "harvest_record_id": h1,
            "sale_date": "2026-10-20",
            "quantity_sold": 20.0,
            "quantity_unit": "quintal",
            "actual_selling_price": 4850.0,
            "selling_price_unit": "quintal",
            "buyer_or_market_name": "Baramati APMC",
            "mandi_name": "Baramati APMC",
            "transport_expenses": 1500.0,
            "commission": 1000.0,
            "confirmed": True,
        },
    )
    assert s1.status_code == 201, s1.text

    # Add market watchlist + Session 13 proposal
    client.post(
        "/api/market/watchlist",
        headers=hdr,
        json={"commodity": "Soybean", "district": "Pune", "target_price": 5200, "unit": "quintal"},
    )
    client.post(
        "/api/proposals",
        headers=hdr,
        json={
            "proposal_type": "harvest_correction",
            "reference_id": h1,
            "proposed_changes": {"notes": "Verified warehouse storage slip"},
            "reason": "Attach warehouse memo",
            "submit_now": True,
        },
    )

    return token, {"p1": p1, "p2": p2, "a1": a1, "a2": a2, "h1": h1}


class TestSession14LifecycleReportAndPDF(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmpdir.name) / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(self.tmpdir.name) / "session14_test.db"
        self.farmers_file = self.data_dir / "farmers.json"

        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "DATABASE_URL": f"sqlite:///{self.db_path}",
                "GMAIL_OAUTH_ADMIN_SECRET": "test-admin-secret-s14",
                "OLLAMA_ENABLED": "false",
                "AGROTECH_DATA_DIR": str(self.data_dir),
            },
        )
        self._env_patch.start()
        db_mod.reset_engine_cache()
        db_mod.init_db_schema()
        self._data_dir_patch = mock.patch.object(farmer_router, "DATA_DIR", self.data_dir)
        self._farmers_file_patch = mock.patch.object(farmer_router, "FARMERS_FILE", self.farmers_file)
        self._data_dir_patch.start()
        self._farmers_file_patch.start()
        farmer_router.TOKEN_STORE.clear()

        self.client = TestClient(app_main.app)
        self.token_a, self.ids_a = _seed_lifecycle_farmer(
            self.client,
            email="prakash.s14@example.com",
            mobile="+919822334455",
            name="Prakash Pawar",
        )
        self.hdr_a = {"Authorization": f"Bearer {self.token_a}"}

        # Minimal empty second farmer (no budgets/sales/harvests) to test isolation & incomplete financial guard
        farmer_db.db_create_farmer(
            {
                "id": "farmer_empty_s14",
                "name": "Neha Shinde",
                "email": "neha.s14@example.com",
                "mobile": "+919822334499",
                "phone": "+919822334499",
                "password": farmer_router.hash_password("Lifecycle2026"),
                "state": "Maharashtra",
                "district": "Satara",
                "farmArea": "3.0 acres",
                "totalFarmAcres": 3.0,
                "language": "English",
            },
            farmer_router.hash_password,
        )
        self.token_b = self.client.post("/api/auth/login", json={"email": "neha.s14@example.com", "password": "Lifecycle2026"}).json()["token"]
        self.hdr_b = {"Authorization": f"Bearer {self.token_b}"}

    def tearDown(self) -> None:
        farmer_router.TOKEN_STORE.clear()
        db_mod.reset_engine_cache()
        self._farmers_file_patch.stop()
        self._data_dir_patch.stop()
        self._env_patch.stop()
        self.tmpdir.cleanup()

    def test_01_complete_lifecycle_sections_decimal_separation_and_crop_isolation(self):
        r = self.client.get("/api/financial/lifecycle-report", headers=self.hdr_a)
        self.assertEqual(r.status_code, 200, r.text)
        rep = r.json()

        # Verify metadata & non-PII profile (no email, phone, password, raw GPS coordinates)
        self.assertEqual(rep["report_type"], "complete_farm_lifecycle")
        self.assertEqual(rep["currency"], "INR")
        serialized = str(rep)
        for pii_or_secret in ("prakash.s14@example.com", "9822334455", "Lifecycle2026", "18.1512", "74.5778", "test-admin-secret"):
            self.assertNotIn(pii_or_secret, serialized)

        # Verify all 24 section completeness indicators exist
        dc = rep["data_completeness"]
        self.assertEqual(dc["total_sections"], 24)
        self.assertEqual(len(dc["section_flags"]), 24)
        self.assertGreaterEqual(dc["sections_populated"], 16)

        # Verify Decimal whole-farm cashflow separation
        wf = rep["whole_farm_financial_summary"]
        self.assertEqual(wf["estimated_budget"], 55000.0)
        # 5*8*5000 + 4*7*7200 = 200,000 + 201,600 = 401,600 (NEVER mixed into realized revenue!)
        self.assertEqual(wf["estimated_crop_value"], 401600.0)
        self.assertEqual(wf["actual_realized_revenue"], 97000.0)
        self.assertEqual(wf["actual_farming_expenses"], 15000.5)
        self.assertEqual(wf["actual_selling_expenses"], 2500.0)
        self.assertEqual(wf["realized_expenses"], 17500.5)
        self.assertEqual(wf["realized_net_cash_position"], 79499.5)
        self.assertTrue(wf["profit_claim_allowed"])

        # Potential value of 15 unsold Soybean quintals stays strictly separate from realized revenue!
        if wf["potential_value_of_unsold_harvest"] is not None:
            self.assertGreater(wf["potential_value_of_unsold_harvest"], 0)
            self.assertNotEqual(wf["actual_realized_revenue"], 97000.0 + wf["potential_value_of_unsold_harvest"])

        # Verify independent crop-wise isolation: Soybean complete vs Cotton incomplete (no Soybean cost/sale bleed!)
        crops = {c["allocation_id"]: c for c in rep["crop_lifecycles"]}
        self.assertEqual(len(crops), 2)
        soy = crops[self.ids_a["a1"]]
        cot = crops[self.ids_a["a2"]]

        self.assertEqual(soy["financial_summary"]["actual_farming_expenses"], 15000.5)
        self.assertEqual(soy["financial_summary"]["actual_realized_revenue"], 97000.0)
        self.assertEqual(soy["financial_summary"]["realized_net_cash_position"], 79499.5)
        self.assertEqual(soy["harvest_summary"]["remaining_unsold_quintals"], 15.0)
        self.assertGreaterEqual(soy["tasks_summary"]["completed"], 1)

        self.assertEqual(cot["financial_summary"]["actual_realized_revenue"], 0.0)
        self.assertIsNone(cot["financial_summary"]["realized_net_cash_position"])
        self.assertFalse(cot["financial_summary"]["profit_claim_supported"])

        # Weather & governance sections preserved genuinely
        self.assertTrue(rep["weather_observations"]["available"])
        self.assertEqual(rep["weather_observations"]["records"][0]["source"], "Open-Meteo Verified Forecast")
        self.assertEqual(rep["governance_and_audit"]["unified_proposals_count"], 1)

    def test_02_incomplete_farmer_never_claims_profit_and_pdf_csv_export_succeeds(self):
        # Empty/minimal farmer B must NOT falsely claim profit!
        rb = self.client.get("/api/financial/lifecycle-report", headers=self.hdr_b)
        self.assertEqual(rb.status_code, 200, rb.text)
        rep_b = rb.json()
        wf_b = rep_b["whole_farm_financial_summary"]
        self.assertFalse(wf_b["profit_claim_allowed"])
        self.assertIsNone(wf_b["realized_net_cash_position"])
        self.assertEqual(wf_b["realized_net_cash_label"], "Incomplete financial data")
        self.assertGreater(len(rep_b["data_completeness"]["unavailable_sections"]), 5)

        # Multi-page PDF export for complete farmer A
        pdf_a = self.client.get("/api/financial/lifecycle-report/export?format=pdf", headers=self.hdr_a)
        self.assertEqual(pdf_a.status_code, 200)
        self.assertEqual(pdf_a.headers["content-type"], "application/pdf")
        raw = pdf_a.content
        self.assertTrue(raw.startswith(b"%PDF-1.4"))
        self.assertIn(b"AGROTECH AI - COMPLETE FARM LIFECYCLE REPORT", raw)
        self.assertIn(b"TABLE OF CONTENTS", raw)
        self.assertIn(b"Page 1 of ", raw)
        self.assertIn(b"Page 2 of ", raw)
        self.assertIn(b"Rs. 97,000.00", raw)
        # Never leaks farmer A PII into PDF
        self.assertNotIn(b"prakash.s14@example.com", raw)
        self.assertNotIn(b"9822334455", raw)

        # Graceful PDF export for incomplete farmer B
        pdf_b = self.client.get("/api/financial/lifecycle-report/export?format=pdf", headers=self.hdr_b)
        self.assertEqual(pdf_b.status_code, 200)
        self.assertTrue(pdf_b.content.startswith(b"%PDF-1.4"))
        self.assertIn(b"Neha Shinde", pdf_b.content)
        self.assertNotIn(b"Prakash Pawar", pdf_b.content)

        # CSV export
        csv_a = self.client.get("/api/financial/lifecycle-report/export?format=csv", headers=self.hdr_a)
        self.assertEqual(csv_a.status_code, 200)
        self.assertIn("WHOLE-FARM FINANCIAL SEPARATION SUMMARY", csv_a.text)
        self.assertIn("Soybean", csv_a.text)

    def test_03_daily_use_privacy_cross_farmer_isolation_and_json_fallback_parity(self):
        # Daily Use mode blocked on JSON report and PDF export (403)
        self.assertEqual(self.client.get("/api/financial/lifecycle-report?mode=daily_use", headers=self.hdr_a).status_code, 403)
        self.assertEqual(
            self.client.get("/api/financial/lifecycle-report/export?format=pdf", headers={**self.hdr_a, "X-App-Mode": "daily_use"}).status_code,
            403,
        )
        # Unauthenticated request rejected (401)
        self.assertEqual(self.client.get("/api/financial/lifecycle-report").status_code, 401)

        # Cross-farmer isolation: farmer B cannot see farmer A's allocation/sales
        rep_b = self.client.get("/api/financial/lifecycle-report", headers=self.hdr_b).json()
        self.assertEqual(rep_b["crop_allocations_count"], 0)
        self.assertEqual(len(rep_b["actual_crop_sales"]), 0)

        # JSON Fallback Parity without DATABASE_URL
        with tempfile.TemporaryDirectory() as jtmp:
            jdata = Path(jtmp) / "data"
            jdata.mkdir(parents=True, exist_ok=True)
            jfarmers = jdata / "farmers.json"
            j_farmer = {
                "id": "farmer_json_s14",
                "name": "Suresh Kale",
                "email": "suresh.s14@example.com",
                "mobile": "9811002233",
                "password": farmer_router.hash_password("JsonLife2026"),
                "state": "Maharashtra",
                "district": "Nashik",
                "farmArea": "5.0 acres",
                "totalFarmAcres": 5.0,
                "plots": [{"id": "jp1", "plotName": "JsonWest", "acres": 5.0}],
                "allocations": [{
                    "id": "ja1",
                    "cropName": "Onion",
                    "allocatedAcres": 3.0,
                    "plotId": "jp1",
                    "season": "Rabi",
                    "plantingDate": "2026-11-15",
                    "cropStatus": "active",
                }],
                "verified": True,
            }
            with (
                mock.patch.object(farmer_router, "DATA_DIR", jdata),
                mock.patch.object(farmer_router, "FARMERS_FILE", jfarmers),
                mock.patch("database.is_database_configured", return_value=False),
                mock.patch("routers.farmer.is_database_configured", return_value=False),
                mock.patch("routers.financial_reports.is_database_configured", return_value=False),
                mock.patch("services.disease_health_service.is_database_configured", return_value=False),
            ):
                farmer_router.save_farmers({"suresh.s14@example.com": j_farmer, "9811002233": j_farmer})
                tok = self.client.post("/api/auth/login", json={"email": "suresh.s14@example.com", "password": "JsonLife2026"}).json()["token"]
                jhdr = {"Authorization": f"Bearer {tok}"}
                jr = self.client.get("/api/financial/lifecycle-report", headers=jhdr)
                self.assertEqual(jr.status_code, 200, jr.text)
                self.assertEqual(jr.json()["farmer_profile"]["farmer_name"], "Suresh Kale")
                self.assertEqual(jr.json()["crop_allocations_count"], 1)
                jpdf = self.client.get("/api/financial/lifecycle-report/export?format=pdf", headers=jhdr)
                self.assertEqual(jpdf.status_code, 200)
                self.assertTrue(jpdf.content.startswith(b"%PDF-1.4"))


if __name__ == "__main__":
    unittest.main()
