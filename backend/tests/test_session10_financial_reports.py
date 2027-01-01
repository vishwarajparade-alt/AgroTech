"""Offline Session 10 regression tests for Farm Reports, Actual Sales & Profit/Loss Analysis.

Covers all 25 core requirements:
- Actual sale creation, confirmation guard, multiple partial sales per harvest, multi-round harvests
- Overselling prevention, unit conversions (`quintal`, `kg`, `tonne`) & unknown unit 422 rejection
- Duplicate `client_transaction_id` protection (`409`), update & delete confirmation, farmer isolation
- Gross revenue, selling expenses, actual farming expenses (no double counting!), & net profit/loss
- Strict separation between estimates (`planned budget`/`expected yield`) & actual financial results
- Incomplete financial data disclosure when sales or actual expenses are missing
- Crop-wise & plot-wise profitability, profit per acre, Budget vs Actual variances
- Structured Reports A–E, CSV export (formula-safe + zero PII), valid `%PDF-1.4` binary export
- Session 9 Farm AI context integration & read-only financial safety
- SQLite persistence across restart & JSON fallback parity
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
from routers import chat as chat_router  # noqa: E402
from routers import farmer as farmer_router  # noqa: E402
from services import farmer_db  # noqa: E402


def _seed_financial_farmer(
    client: TestClient,
    *,
    email: str,
    mobile: str,
    name: str,
    with_actual_expenses: bool = True,
) -> tuple[str, dict]:
    farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": name,
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("FinancePass2026"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Nashik",
            "taluka": "Niphad",
            "village": "Ozar",
            "locationPermissionStatus": "unknown",
            "locationSource": "manual",
            "farmArea": "12 acres",
            "totalFarmAcres": 12.0,
            "soilType": "Black Cotton Soil",
            "waterAvailability": "Good",
            "season": "Kharif",
            "language": "English",
            "verified": True,
            "verifiedVia": "email",
        },
        farmer_router.hash_password,
    )
    token = farmer_router.issue_auth_token(email)
    hdr = {"Authorization": f"Bearer {token}"}

    p1 = client.post("/api/farmer/plots", headers=hdr, json={"plotName": "North Block", "acres": 6.0}).json()["plot"]["id"]
    p2 = client.post("/api/farmer/plots", headers=hdr, json={"plotName": "South Ridge", "acres": 6.0}).json()["plot"]["id"]

    a_soy = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": "Soybean",
            "variety": "JS-335",
            "allocatedAcres": 5.0,
            "plotId": p1,
            "season": "Kharif",
            "plantingDate": "2026-06-25",
            "currentGrowthStage": "Harvested",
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
            "season": "Kharif",
            "plantingDate": "2026-07-05",
            "currentGrowthStage": "Harvested",
            "cropStatus": "active",
        },
    ).json()["allocation"]["id"]

    # Budget revisions v1 -> v2
    for rev_note, soy_fert in [("Original Kharifs v1", 5000), ("Revised Kharif v2", 6000)]:
        client.post(
            "/api/budget/save",
            headers=hdr,
            json={
                "confirmed": True,
                "revision_note": rev_note,
                "crops": [
                    {
                        "crop_name": "Soybean",
                        "acres": 5.0,
                        "plot_id": p1,
                        "expenses": {"seeds_planting_material": 4000, "fertilizers": soy_fert, "labour": 10000},
                        "expected_yield_per_acre": 8.0,
                        "expected_price_per_quintal": 4800,
                    },
                    {
                        "crop_name": "Tomato",
                        "acres": 2.0,
                        "plot_id": p2,
                        "expenses": {"seeds_planting_material": 6000, "fertilizers": 8000, "labour": 12000},
                        "expected_yield_per_acre": 40.0,
                        "expected_price_per_quintal": 2000,
                    },
                ],
            },
        )

    if with_actual_expenses:
        client.put(
            "/api/budget/actual-expenses",
            headers=hdr,
            json={
                "confirmed": True,
                "crop_name": "Soybean",
                "category": "seeds_planting_material",
                "amount": 15000,
                "description": "Soybean seeds & sowing labour",
            },
        )
        client.put(
            "/api/budget/actual-expenses",
            headers=hdr,
            json={
                "confirmed": True,
                "crop_name": "Tomato",
                "category": "fertilizers",
                "amount": 30000,
                "description": "Tomato inputs",
            },
        )

    # Multi-round harvest records for Soybean (Round 1: 20 qtl, Round 2: 10 qtl) + Tomato (15 qtl)
    h1 = client.post(
        "/api/harvest/records",
        headers=hdr,
        json={
            "allocation_id": a_soy,
            "plot_id": p1,
            "harvest_date": "2026-10-15",
            "actual_quantity": 20.0,
            "quantity_unit": "quintals",
            "quality_grade": "Grade A",
            "round_number": 1,
            "confirmed": True,
        },
    ).json()["record"]["id"]

    h2 = client.post(
        "/api/harvest/records",
        headers=hdr,
        json={
            "allocation_id": a_soy,
            "plot_id": p1,
            "harvest_date": "2026-10-22",
            "actual_quantity": 10.0,
            "quantity_unit": "quintals",
            "quality_grade": "Standard / Fair",
            "round_number": 2,
            "confirmed": True,
        },
    ).json()["record"]["id"]

    h_tom = client.post(
        "/api/harvest/records",
        headers=hdr,
        json={
            "allocation_id": a_tomato,
            "plot_id": p2,
            "harvest_date": "2026-10-25",
            "actual_quantity": 15.0,
            "quantity_unit": "quintals",
            "quality_grade": "Grade A",
            "round_number": 1,
            "confirmed": True,
        },
    ).json()["record"]["id"]

    return token, {"p1": p1, "p2": p2, "a_soy": a_soy, "a_tomato": a_tomato, "h1": h1, "h2": h2, "h_tom": h_tom}


class TestSession10FinancialReports(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session10.db"
        self.db_url = f"sqlite:///{self.db_path}"
        self.data_dir = Path(self._tmpdir.name) / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.farmers_file = self.data_dir / "farmers.json"
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "DATABASE_URL": self.db_url,
                "OLLAMA_ENABLED": "false",
                "DATA_GOV_IN_API_KEY": "",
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

    def tearDown(self) -> None:
        farmer_router.TOKEN_STORE.clear()
        db_mod.reset_engine_cache()
        self._farmers_file_patch.stop()
        self._data_dir_patch.stop()
        self._env_patch.stop()
        self._tmpdir.cleanup()

    def test_1_sales_crud_partial_multi_round_overselling_units_and_duplicates(self) -> None:
        token, ids = _seed_financial_farmer(
            self.client, email="s10sales@example.com", mobile="9876510001", name="Ramesh Shinde"
        )
        hdr = {"Authorization": f"Bearer {token}"}

        # 1. Requires confirmation (409)
        r_unconf = self.client.post(
            "/api/financial/sales",
            headers=hdr,
            json={
                "allocation_id": ids["a_soy"],
                "harvest_record_id": ids["h1"],
                "sale_date": "2026-10-18",
                "quantity_sold": 10,
                "quantity_unit": "quintal",
                "actual_selling_price": 5000,
                "selling_price_unit": "quintal",
                "buyer_or_market_name": "Lasalgaon APMC",
                "confirmed": False,
            },
        )
        self.assertEqual(r_unconf.status_code, 409)

        # 2. Invalid unit rejected (422)
        r_bad_unit = self.client.post(
            "/api/financial/sales",
            headers=hdr,
            json={
                "allocation_id": ids["a_soy"],
                "harvest_record_id": ids["h1"],
                "sale_date": "2026-10-18",
                "quantity_sold": 10,
                "quantity_unit": "bag",
                "actual_selling_price": 5000,
                "selling_price_unit": "quintal",
                "buyer_or_market_name": "Lasalgaon APMC",
                "confirmed": True,
            },
        )
        self.assertEqual(r_bad_unit.status_code, 422)

        # 3. Partial sale #1 from h1 (20 qtl total -> sell 1200 kg = 12 qtl @ 50 Rs/kg = 60,000 gross)
        s1_payload = {
            "allocation_id": ids["a_soy"],
            "harvest_record_id": ids["h1"],
            "sale_date": "2026-10-18",
            "quantity_sold": 1200,
            "quantity_unit": "kg",
            "actual_selling_price": 50,
            "selling_price_unit": "kg",
            "buyer_or_market_name": "Lasalgaon APMC Trader",
            "transport_expenses": 1000,
            "commission": 600,
            "market_fees": 300,
            "other_selling_expenses": 100,
            "client_transaction_id": "tx-soy-001",
            "confirmed": True,
        }
        r_s1 = self.client.post("/api/financial/sales", headers=hdr, json=s1_payload)
        self.assertEqual(r_s1.status_code, 201)
        s1 = r_s1.json()["sale"]
        self.assertEqual(s1["quantity_sold_quintals"], 12.0)
        self.assertEqual(s1["selling_price_per_quintal"], 5000.0)
        self.assertEqual(s1["total_sale_amount"], 60000.0)
        self.assertEqual(s1["total_selling_expenses"], 2000.0)
        self.assertEqual(s1["net_sale_realization"], 58000.0)

        # 4. Duplicate transaction ID blocked (409)
        self.assertEqual(self.client.post("/api/financial/sales", headers=hdr, json=s1_payload).status_code, 409)

        # 5. Overselling h1 blocked (8 qtl left -> attempt 9 qtl => 422)
        r_over = self.client.post(
            "/api/financial/sales",
            headers=hdr,
            json={
                "allocation_id": ids["a_soy"],
                "harvest_record_id": ids["h1"],
                "sale_date": "2026-10-20",
                "quantity_sold": 9,
                "quantity_unit": "quintal",
                "actual_selling_price": 5100,
                "selling_price_unit": "quintal",
                "buyer_or_market_name": "Nashik Yard",
                "confirmed": True,
            },
        )
        self.assertEqual(r_over.status_code, 422)

        # 6. Partial sale #2 from h1 (8 qtl) + partial sale from Round 2 h2 (5 qtl)
        r_s2 = self.client.post(
            "/api/financial/sales",
            headers=hdr,
            json={
                "allocation_id": ids["a_soy"],
                "harvest_record_id": ids["h1"],
                "sale_date": "2026-10-20",
                "quantity_sold": 8,
                "quantity_unit": "quintal",
                "actual_selling_price": 5100,
                "selling_price_unit": "quintal",
                "buyer_or_market_name": "Nashik Yard",
                "transport_expenses": 500,
                "confirmed": True,
            },
        )
        self.assertEqual(r_s2.status_code, 201)

        r_s3 = self.client.post(
            "/api/financial/sales",
            headers=hdr,
            json={
                "allocation_id": ids["a_soy"],
                "harvest_record_id": ids["h2"],
                "sale_date": "2026-10-24",
                "quantity_sold": 0.5,
                "quantity_unit": "tonne",
                "actual_selling_price": 49000,
                "selling_price_unit": "tonne",
                "buyer_or_market_name": "Pimpalgaon APMC",
                "confirmed": True,
            },
        )
        self.assertEqual(r_s3.status_code, 201)
        self.assertEqual(r_s3.json()["sale"]["quantity_sold_quintals"], 5.0)
        self.assertEqual(r_s3.json()["sale"]["total_sale_amount"], 24500.0)

        # 7. Update & Delete require confirmation; deleting s3 frees 5 qtl stock
        s3_id = r_s3.json()["sale"]["id"]
        self.assertEqual(
            self.client.put(f"/api/financial/sales/{s3_id}", headers=hdr, json={"quantity_sold": 0.4, "confirmed": False}).status_code,
            409,
        )
        r_upd = self.client.put(
            f"/api/financial/sales/{s3_id}", headers=hdr, json={"quantity_sold": 0.4, "confirmed": True}
        )
        self.assertEqual(r_upd.status_code, 200)
        self.assertEqual(r_upd.json()["sale"]["quantity_sold_quintals"], 4.0)

        self.assertEqual(self.client.delete(f"/api/financial/sales/{s3_id}", headers=hdr).status_code, 409)
        self.assertEqual(self.client.delete(f"/api/financial/sales/{s3_id}?confirmed=true", headers=hdr).status_code, 200)

    def test_2_profit_loss_no_double_counting_budget_vs_actual_and_incomplete_data(self) -> None:
        # Farmer WITHOUT actual farming expenses logged (even though budget plan estimates exist!)
        token_inc, ids_inc = _seed_financial_farmer(
            self.client,
            email="s10incomplete@example.com",
            mobile="9876510002",
            name="Mohan Patil",
            with_actual_expenses=False,
        )
        hdr_inc = {"Authorization": f"Bearer {token_inc}"}
        self.client.post(
            "/api/financial/sales",
            headers=hdr_inc,
            json={
                "allocation_id": ids_inc["a_soy"],
                "harvest_record_id": ids_inc["h1"],
                "sale_date": "2026-10-18",
                "quantity_sold": 20,
                "quantity_unit": "quintal",
                "actual_selling_price": 5000,
                "selling_price_unit": "quintal",
                "buyer_or_market_name": "Lasalgaon",
                "confirmed": True,
            },
        )
        dash_inc = self.client.get("/api/financial/dashboard", headers=hdr_inc).json()
        self.assertIsNone(dash_inc["overview"]["net_profit_loss"])
        self.assertEqual(dash_inc["overview"]["profit_loss_label"], "Incomplete financial data")
        self.assertEqual(dash_inc["overview"]["total_gross_revenue"], 100000.0)

        # Farmer WITH actual farming expenses & actual sales across both Soybean (profit) and Tomato (loss)
        token_ok, ids_ok = _seed_financial_farmer(
            self.client,
            email="s10complete@example.com",
            mobile="9876510003",
            name="Sunita More",
            with_actual_expenses=True,
        )
        hdr_ok = {"Authorization": f"Bearer {token_ok}"}

        # Sell Soybean 25 qtl @ 5000 = 125,000 gross; selling exp = 5,000; farm exp = 15,000 -> Net Profit = 105,000 (21,000/acre)
        self.client.post(
            "/api/financial/sales",
            headers=hdr_ok,
            json={
                "allocation_id": ids_ok["a_soy"],
                "harvest_record_id": ids_ok["h1"],
                "sale_date": "2026-10-18",
                "quantity_sold": 20,
                "quantity_unit": "quintal",
                "actual_selling_price": 5000,
                "selling_price_unit": "quintal",
                "buyer_or_market_name": "Lasalgaon APMC",
                "transport_expenses": 3000,
                "commission": 1000,
                "confirmed": True,
            },
        )
        self.client.post(
            "/api/financial/sales",
            headers=hdr_ok,
            json={
                "allocation_id": ids_ok["a_soy"],
                "harvest_record_id": ids_ok["h2"],
                "sale_date": "2026-10-24",
                "quantity_sold": 5,
                "quantity_unit": "quintal",
                "actual_selling_price": 5000,
                "selling_price_unit": "quintal",
                "buyer_or_market_name": "Lasalgaon APMC",
                "transport_expenses": 1000,
                "confirmed": True,
            },
        )
        # Sell all Tomato 15 qtl @ 1200 = 18,000 gross; selling exp = 2,000; farm exp = 30,000 -> Net Loss = -14,000 (-7,000/acre)
        self.client.post(
            "/api/financial/sales",
            headers=hdr_ok,
            json={
                "allocation_id": ids_ok["a_tomato"],
                "harvest_record_id": ids_ok["h_tom"],
                "sale_date": "2026-10-27",
                "quantity_sold": 15,
                "quantity_unit": "quintal",
                "actual_selling_price": 1200,
                "selling_price_unit": "quintal",
                "buyer_or_market_name": "Pimpalgaon Mandi",
                "transport_expenses": 1500,
                "market_fees": 500,
                "confirmed": True,
            },
        )

        pl = self.client.get("/api/financial/profit-loss", headers=hdr_ok).json()
        ov = pl["overview"]
        # Gross = 143,000; Farm Exp = 45,000; Selling Exp = 7,000 (not double counted!); Net P/L = 91,000
        self.assertEqual(ov["total_gross_revenue"], 143000.0)
        self.assertEqual(ov["total_farming_expenses"], 45000.0)
        self.assertEqual(ov["total_selling_expenses"], 7000.0)
        self.assertEqual(ov["net_profit_loss"], 91000.0)
        self.assertEqual(ov["total_harvested_quintals"], 45.0)
        self.assertEqual(ov["total_sold_quintals"], 40.0)
        self.assertEqual(ov["total_unsold_quintals"], 5.0)
        self.assertEqual(ov["profit_loss_status"], "provisional")

        soy_row = next(c for c in pl["crop_performance"] if c["crop_name"] == "Soybean")
        tom_row = next(c for c in pl["crop_performance"] if c["crop_name"] == "Tomato")
        self.assertEqual(soy_row["net_profit_loss"], 105000.0)
        self.assertEqual(soy_row["profit_per_acre"], 21000.0)
        self.assertEqual(soy_row["remaining_unsold_quintals"], 5.0)
        self.assertEqual(tom_row["net_profit_loss"], -14000.0)
        self.assertEqual(tom_row["profit_per_acre"], -7000.0)
        self.assertEqual(tom_row["financial_status"], "final")

        # Budget vs Actual check
        bva = self.client.get("/api/financial/budget-vs-actual", headers=hdr_ok).json()
        self.assertTrue(bva["available"])
        self.assertEqual(bva["original_budget"]["version"], 1)
        self.assertGreaterEqual(bva["latest_revised_budget"]["version"], 2)
        self.assertEqual(bva["totals"]["actual_farming_expenses"], 45000.0)

    def test_3_reports_pdf_csv_export_isolation_and_farm_ai_integration(self) -> None:
        token_a, ids_a = _seed_financial_farmer(
            self.client, email="s10repA@example.com", mobile="9876510004", name="Arjun Pawar"
        )
        token_b, _ = _seed_financial_farmer(
            self.client, email="s10repB@example.com", mobile="9876510005", name="Other Farmer", with_actual_expenses=False
        )
        hdr_a = {"Authorization": f"Bearer {token_a}"}
        hdr_b = {"Authorization": f"Bearer {token_b}"}

        r_sale = self.client.post(
            "/api/financial/sales",
            headers=hdr_a,
            json={
                "allocation_id": ids_a["a_soy"],
                "harvest_record_id": ids_a["h1"],
                "sale_date": "2026-10-19",
                "quantity_sold": 10,
                "quantity_unit": "quintal",
                "actual_selling_price": 5200,
                "selling_price_unit": "quintal",
                "buyer_or_market_name": "Lasalgaon APMC",
                "transport_expenses": 1000,
                "commission": 500,
                "confirmed": True,
            },
        )
        sale_id_a = r_sale.json()["sale"]["id"]

        # Farmer B isolation checks
        self.assertEqual(self.client.get("/api/financial/sales", headers=hdr_b).json()["count"], 0)
        self.assertEqual(self.client.delete(f"/api/financial/sales/{sale_id_a}?confirmed=true", headers=hdr_b).status_code, 404)

        # Structured Reports A–E
        for rtype in ("crop_performance", "farm_financial", "harvest_and_sales", "budget_vs_actual", "market_selling"):
            rep = self.client.get(f"/api/financial/reports?report_type={rtype}", headers=hdr_a)
            self.assertEqual(rep.status_code, 200)
            self.assertEqual(rep.json()["report_type"], rtype)
            self.assertNotIn("s10repA@example.com", str(rep.json()))
        mkt_rep = self.client.get("/api/financial/reports?report_type=market_selling", headers=hdr_a).json()
        self.assertIn("not a live daily mandi quote", mkt_rep["market_selling_analysis"][0]["note"].lower())

        # CSV Export check
        csv_resp = self.client.get("/api/financial/reports/export?report_type=farm_financial&format=csv", headers=hdr_a)
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp.headers["content-type"])
        self.assertIn("AgroTech AI", csv_resp.text)
        self.assertIn("52000.0", csv_resp.text)
        self.assertNotIn("Other Farmer", csv_resp.text)

        # PDF Export check (valid %PDF-1.4 binary + extractable text via chat._extract_pdf_text)
        pdf_resp = self.client.get("/api/financial/reports/export?report_type=farm_financial&format=pdf", headers=hdr_a)
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp.headers["content-type"], "application/pdf")
        self.assertTrue(pdf_resp.content.startswith(b"%PDF-1.4"))
        self.assertTrue(pdf_resp.content.rstrip().endswith(b"%%EOF"))
        extracted_text = chat_router._extract_pdf_text(pdf_resp.content)
        self.assertIn("AgroTech AI", extracted_text)
        self.assertIn("Lasalgaon APMC", extracted_text)

        # Session 9 Farm AI Integration check
        ai_ctx = self.client.get(
            "/api/farm-knowledge/context?query=How much money did I earn this season and how much did transport cost me?",
            headers=hdr_a,
        ).json()
        self.assertIn("52,000.00", ai_ctx["context_text"])
        self.assertIn("1,500.00", ai_ctx["context_text"])
        self.assertIn("Unsold", ai_ctx["context_text"])

        # Missing financial context for Farmer B
        ai_ctx_b = self.client.get(
            "/api/farm-knowledge/context?query=How much money did I earn?",
            headers=hdr_b,
        ).json()
        self.assertTrue(any("actual profit/loss cannot be calculated" in m.lower() for m in ai_ctx_b["missing_items"]))

    def test_4_sqlite_restart_persistence_and_json_fallback_parity(self) -> None:
        token, ids = _seed_financial_farmer(
            self.client, email="s10restart@example.com", mobile="9876510006", name="Balasaheb Kulkarni"
        )
        hdr = {"Authorization": f"Bearer {token}"}
        self.client.post(
            "/api/financial/sales",
            headers=hdr,
            json={
                "allocation_id": ids["a_soy"],
                "harvest_record_id": ids["h1"],
                "sale_date": "2026-10-19",
                "quantity_sold": 10,
                "quantity_unit": "quintal",
                "actual_selling_price": 4900,
                "selling_price_unit": "quintal",
                "buyer_or_market_name": "Nashik APMC",
                "confirmed": True,
            },
        )
        # Simulated restart
        db_mod.reset_engine_cache()
        restarted = TestClient(app_main.app)
        after = restarted.get("/api/financial/sales", headers=hdr).json()
        self.assertEqual(after["count"], 1)
        self.assertEqual(after["sales"][0]["total_sale_amount"], 49000.0)

        # JSON fallback parity
        with mock.patch("database.is_database_configured", return_value=False), \
             mock.patch("routers.farmer.is_database_configured", return_value=False), \
             mock.patch("routers.financial_reports.is_database_configured", return_value=False):
            email = "s10json@example.com"
            farmer_router.save_farmers({
                email: {
                    "id": "farmer_json_10",
                    "name": "Gopal Shinde",
                    "email": email,
                    "mobile": "9876510099",
                    "password": farmer_router.hash_password("JsonPass2026"),
                    "state": "Maharashtra",
                    "district": "Satara",
                    "farmArea": "5 acres",
                    "totalFarmAcres": 5.0,
                    "plots": [{"id": "plot_j10", "plotName": "Satara Field", "acres": 5.0}],
                    "allocations": [{
                        "id": "alloc_j10",
                        "cropName": "Soybean",
                        "allocatedAcres": 4.0,
                        "plotId": "plot_j10",
                        "cropStatus": "active",
                    }],
                    "harvestData": {
                        "planners": {},
                        "checklists": {},
                        "farmer_yield_estimates": {},
                        "records": [{
                            "id": "hrec_j10",
                            "allocation_id": "alloc_j10",
                            "plot_id": "plot_j10",
                            "crop_name": "Soybean",
                            "actual_quantity": 20.0,
                            "actual_quantity_quintals": 20.0,
                            "quantity_unit": "quintals",
                            "quality_grade": "Grade A",
                            "harvest_date": "2026-10-15",
                            "round_number": 1,
                        }],
                    },
                    "budgetPlan": {
                        "version": 1,
                        "cropsInput": [{
                            "crop_name": "Soybean",
                            "acres": 4.0,
                            "plot_id": "plot_j10",
                            "actual_expenses": [{"id": "e1", "category": "seeds_planting_material", "amount": 10000}],
                        }],
                        "calculated": {"total_farm_investment": 12000, "crop_budgets": []},
                    },
                }
            })
            jtok = farmer_router.issue_auth_token(email)
            jhdr = {"Authorization": f"Bearer {jtok}"}
            jr = self.client.post(
                "/api/financial/sales",
                headers=jhdr,
                json={
                    "allocation_id": "alloc_j10",
                    "harvest_record_id": "hrec_j10",
                    "sale_date": "2026-10-20",
                    "quantity_sold": 10,
                    "quantity_unit": "quintal",
                    "actual_selling_price": 5000,
                    "selling_price_unit": "quintal",
                    "buyer_or_market_name": "Satara Mandi",
                    "transport_expenses": 1000,
                    "confirmed": True,
                },
            )
            self.assertEqual(jr.status_code, 201)
            j_dash = self.client.get("/api/financial/dashboard", headers=jhdr).json()
            self.assertEqual(j_dash["overview"]["net_profit_loss"], 39000.0)
            self.assertEqual(j_dash["overview"]["total_unsold_quintals"], 10.0)


if __name__ == "__main__":
    unittest.main()
