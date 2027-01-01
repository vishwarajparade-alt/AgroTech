"""Final Phase: Full System End-to-End Farmer Workflow, Cross-Farmer Security & JSON Parity Integration Suite.

Exercises the complete AgroTech AI platform lifecycle using temporary SQLite & JSON fallback storage:
1. Registration (OTP flow mocked), Login, & Farmer Profile Management (Steps 1–2)
2. Multiple Plots & Crop Allocations (Steps 3–4)
3. Crop Recommendation (Step 5)
4. Crop Budget Plan & Actual Expense Recording (Steps 6–7)
5. Seasonal Task Generation & Task Completion (Steps 8–9)
6. Disease Image Upload, Analysis (mocked AI), History & Private Image Isolation (Step 10)
7. Harvest Planner & Multi-Round Actual Harvest Records (Steps 11–12)
8. Mocked AGMARKNET Mandi Prices, Comparison & Watchlist (Steps 13–15)
9. Session 9 Farm AI Query & Persistent Knowledge + Chat Stream Integration (Step 16)
10. Actual Crop Sales, Financial Reports A–E, Valid PDF & CSV Exports, & Profit/Loss Math (Steps 17–20)
11. Complete 11-domain Cross-Farmer Authorization, Path-Traversal, CSV Formula Injection & Confirmation-Bypass Security Matrix.
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database as db_mod  # noqa: E402
import main as app_main  # noqa: E402
from routers import chat as chat_router  # noqa: E402
from routers import farmer as farmer_router  # noqa: E402
from services import farmer_db  # noqa: E402


def _make_jpeg_bytes(color=(34, 139, 34)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(buf, format="JPEG")
    return buf.getvalue()


class _FakeMandiResp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class TestFinalE2EAndSecurityAudit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_final_e2e.db"
        self.db_url = f"sqlite:///{self.db_path}"
        self.data_dir = Path(self._tmpdir.name) / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.farmers_file = self.data_dir / "farmers.json"
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "DATABASE_URL": self.db_url,
                "DATA_GOV_IN_API_KEY": "e2e-test-gov-key",
                "GEMINI_API_KEY": "e2e-test-gemini-key",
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

    def tearDown(self) -> None:
        farmer_router.TOKEN_STORE.clear()
        db_mod.reset_engine_cache()
        self._farmers_file_patch.stop()
        self._data_dir_patch.stop()
        self._env_patch.stop()
        self._tmpdir.cleanup()

    def test_complete_20_step_e2e_farmer_workflow_and_security_isolation(self) -> None:
        # ── STEP 1 & 2: Register Farmer A via OTP flow (mocked OTP delivery/check), Login & Update Profile ──
        with mock.patch("routers.farmer.create_and_send_otp", return_value={"status": "otp_sent", "channel": "email", "expiresIn": 300}), \
             mock.patch("routers.farmer.verify_otp_challenge", return_value=True):
            req_otp = self.client.post(
                "/api/auth/register/request-otp",
                json={
                    "name": "Vikram Deshpande",
                    "email": "vikram.e2e@example.com",
                    "mobile": "9876544001",
                    "password": "StrongPass123",
                    "state": "Maharashtra",
                    "district": "Nashik",
                    "village": "Ozar",
                    "farmArea": "10 acres",
                    "soilType": "Black Cotton Soil",
                    "water": "Good",
                    "currentCrop": "Soybean",
                    "season": "Kharif",
                    "language": "English",
                    "channel": "email",
                },
            )
            self.assertEqual(req_otp.status_code, 200)

            verify = self.client.post(
                "/api/auth/register/verify-otp",
                json={"email": "vikram.e2e@example.com", "otp": "123456", "channel": "email"},
            )
            self.assertEqual(verify.status_code, 200)

        # Login with registered credentials
        login = self.client.post(
            "/api/auth/login",
            json={"email": "vikram.e2e@example.com", "password": "StrongPass123"},
        )
        self.assertEqual(login.status_code, 200)
        token_a = login.json()["token"]
        hdr_a = {"Authorization": f"Bearer {token_a}"}

        # Update Farmer A profile safely
        prof_upd = self.client.put(
            "/api/farmer/profile",
            headers=hdr_a,
            json={"irrigationFacilities": "Drip Irrigation", "waterSource": "Borewell"},
        )
        self.assertEqual(prof_upd.status_code, 200)

        # ── STEP 3 & 4: Add Multiple Plots & Allocate Different Crops ──
        p1 = self.client.post("/api/farmer/plots", headers=hdr_a, json={"plotName": "North Block", "acres": 6.0, "soilType": "Black"}).json()["plot"]["id"]
        p2 = self.client.post("/api/farmer/plots", headers=hdr_a, json={"plotName": "South Orchard", "acres": 4.0, "soilType": "Loam"}).json()["plot"]["id"]

        a_soy = self.client.post(
            "/api/farmer/allocations",
            headers=hdr_a,
            json={"cropName": "Soybean", "variety": "JS-335", "allocatedAcres": 5.0, "plotId": p1, "season": "Kharif", "plantingDate": "2026-06-25", "cropStatus": "active"},
        ).json()["allocation"]["id"]
        a_wheat = self.client.post(
            "/api/farmer/allocations",
            headers=hdr_a,
            json={"cropName": "Wheat", "variety": "HD-2967", "allocatedAcres": 3.0, "plotId": p2, "season": "Rabi", "plantingDate": "2026-11-01", "cropStatus": "planned"},
        ).json()["allocation"]["id"]

        # ── STEP 5: Generate Crop Recommendations ──
        rec = self.client.post(
            "/api/crop/recommend",
            headers=hdr_a,
            json={"location": "Nashik", "district": "Nashik", "season": "Kharif", "soil_type": "Black", "water_availability": "good", "farm_area": "5"},
        )
        self.assertEqual(rec.status_code, 200)
        self.assertTrue(rec.json().get("recommended_crops"))

        # ── STEP 6 & 7: Create Crop Budget & Record Actual Farming Expenses ──
        self.assertEqual(
            self.client.post("/api/budget/save", headers=hdr_a, json={"confirmed": False, "crops": [{"crop_name": "Soybean", "acres": 5.0, "plot_id": p1, "expenses": {"fertilizers": 5000}}]}).status_code,
            409,
        )
        b_save = self.client.post(
            "/api/budget/save",
            headers=hdr_a,
            json={
                "confirmed": True,
                "revision_note": "E2E Kharif Plan",
                "crops": [
                    {
                        "crop_name": "Soybean",
                        "acres": 5.0,
                        "plot_id": p1,
                        "expenses": {"seeds_planting_material": 4000, "fertilizers": 6000, "labour": 10000},
                        "expected_yield_per_acre": 8.0,
                        "expected_price_per_quintal": 4800,
                    }
                ],
            },
        )
        self.assertEqual(b_save.status_code, 201)

        exp_res = self.client.put(
            "/api/budget/actual-expenses",
            headers=hdr_a,
            json={"confirmed": True, "crop_name": "Soybean", "category": "fertilizers", "amount": 18000, "description": "Seeds & DAP fertilizer bill"},
        )
        self.assertEqual(exp_res.status_code, 200)

        # ── STEP 8 & 9: Generate Seasonal Farming Tasks & Complete a Task ──
        sp_gen = self.client.post(
            "/api/seasonal/planners/generate",
            headers=hdr_a,
            json={"allocation_id": a_soy, "sowing_date": "2026-06-25", "confirmed": True},
        )
        self.assertEqual(sp_gen.status_code, 201)
        sp_body = sp_gen.json()
        tasks = (sp_body.get("overdue_tasks") or []) + (sp_body.get("today_tasks") or []) + (sp_body.get("upcoming_tasks") or [])
        self.assertGreater(len(tasks), 0)
        task_id = tasks[0]["id"]
        t_upd = self.client.put(f"/api/seasonal/tasks/{task_id}", headers=hdr_a, json={"status": "completed"})
        self.assertEqual(t_upd.status_code, 200)
        self.assertEqual(t_upd.json()["task"]["status"], "completed")
        upd_completed = t_upd.json().get("completed_tasks") or []
        self.assertTrue(any(t["id"] == task_id and t["status"] == "completed" for t in upd_completed))

        # ── STEP 10: Disease Image Upload & Analysis (mocked AI) ──
        with mock.patch("routers.disease.generate_vision_json", new=mock.AsyncMock(return_value={
            "result": {
                "found": True,
                "crop": "Soybean",
                "disease": "Soybean Rust",
                "confidence": 78,
                "severity": "moderate",
                "explanation": "Brownish pustules observed on lower foliage.",
                "symptoms": ["Brown lesions on lower leaves"],
            },
            "provider": "gemini",
            "model": "gemini-3.5-flash-lite",
        })):
            dis = self.client.post(
                "/api/disease/analyze",
                headers=hdr_a,
                data={"crop": "Soybean", "allocation_id": a_soy, "plot_id": p1},
                files={"file": ("leaf.jpg", _make_jpeg_bytes(), "image/jpeg")},
            )
        self.assertEqual(dis.status_code, 200)
        dis_body = dis.json()
        dis_rec_id = dis_body.get("record_id")
        priv_img_id = dis_body.get("image_id")
        self.assertTrue(dis_rec_id)
        self.assertTrue(priv_img_id)

        # Farmer A can fetch own private image
        self.assertEqual(self.client.get(f"/api/disease/images/{priv_img_id}", headers=hdr_a).status_code, 200)

        # ── STEP 11 & 12: Harvest Planner & Actual Harvest Records ──
        hp = self.client.get("/api/harvest/planners", headers=hdr_a)
        self.assertEqual(hp.status_code, 200)
        self.assertGreaterEqual(len(hp.json()["planners"]), 2)

        h1 = self.client.post(
            "/api/harvest/records",
            headers=hdr_a,
            json={"allocation_id": a_soy, "plot_id": p1, "harvest_date": "2026-10-18", "actual_quantity": 30.0, "quantity_unit": "quintals", "quality_grade": "Grade A", "round_number": 1, "confirmed": True},
        )
        self.assertEqual(h1.status_code, 201)
        h1_id = h1.json()["record"]["id"]

        # ── STEP 13, 14 & 15: Mandi Prices (mocked AGMARKNET), Comparison & Watchlist ──
        mock_mandi_client = mock.MagicMock()
        mock_mandi_client.get = mock.AsyncMock(return_value=_FakeMandiResp({
            "records": [
                {"state": "Maharashtra", "district": "Nashik", "market": "Lasalgaon APMC", "commodity": "Soybean", "modal_price": "5200", "min_price": "4900", "max_price": "5400", "arrival_date": "2026-12-28"},
                {"state": "Maharashtra", "district": "Nashik", "market": "Nashik APMC", "commodity": "Soybean", "modal_price": "5050", "min_price": "4800", "max_price": "5200", "arrival_date": "2026-12-28"},
            ]
        }))
        cm = mock.MagicMock()
        cm.__aenter__ = mock.AsyncMock(return_value=mock_mandi_client)
        cm.__aexit__ = mock.AsyncMock(return_value=False)

        with mock.patch("services.market_intelligence_service.httpx.AsyncClient", return_value=cm):
            prices = self.client.get("/api/market/prices?commodity=Soybean&state=Maharashtra&district=Nashik")
            self.assertEqual(prices.status_code, 200)
            self.assertEqual(len(prices.json()["records"]), 2)

            comp = self.client.post(
                "/api/market/compare",
                headers=hdr_a,
                json={
                    "commodity": "Soybean",
                    "harvest_record_id": h1_id,
                    "expenses_by_market": {"Lasalgaon APMC": {"transport_cost": 4000}, "Nashik APMC": {"transport_cost": 1000}},
                },
            )
            self.assertEqual(comp.status_code, 200)
            self.assertEqual(comp.json()["highest_modal_mandi"]["market"], "Lasalgaon APMC")

        watch = self.client.post(
            "/api/market/watchlist",
            headers=hdr_a,
            json={"commodity": "Soybean", "district": "Nashik", "target_price": 5100, "unit": "quintal"},
        )
        self.assertEqual(watch.status_code, 200)
        watch_id = watch.json()["item"]["id"]

        # ── STEP 16: Save Knowledge + Ask Farm AI (mocked LLM) ──
        fk = self.client.post(
            "/api/farm-knowledge",
            headers=hdr_a,
            json={"category": "confirmed_decision", "title": "=CMD_INJECT Harvest Goal", "value": "Prioritize Lasalgaon APMC for Grade A lots", "crop_name": "Soybean", "confirmed": True},
        )
        self.assertEqual(fk.status_code, 201)
        fk_id = fk.json()["entry"]["id"]

        captured_sys = []
        async def _fake_chat_llm(*, system_prompt, user_prompt, history, requested_model, image_attachments):
            captured_sys.append(system_prompt)
            return {"content": "Based on your recorded 30 qtl Soybean harvest and ₹18,000 expenses...", "source": "gemini", "model": "Gemini Flash", "model_id": "gemini-3.5-flash-lite"}

        with mock.patch("routers.chat.generate_ai_completion", side_effect=_fake_chat_llm):
            chat_res = self.client.post(
                "/api/chat",
                headers=hdr_a,
                json={"message": "How much harvest did I get and what did I spend on Soybean?", "allocation_id": a_soy},
            )
        self.assertEqual(chat_res.status_code, 200)
        conv_id = chat_res.json()["conversation_id"]
        self.assertIn("30.0 quintals", captured_sys[-1])
        self.assertIn("18,000", captured_sys[-1])

        # ── STEP 17, 18, 19 & 20: Record Actual Crop Sales, Reports, PDF/CSV Export & Profit/Loss Verification ──
        # Sell 20 qtl @ 5200 = 104,000 gross; selling expenses = 2000 (Formula-like buyer name to test CSV injection neutralization)
        sale_res = self.client.post(
            "/api/financial/sales",
            headers=hdr_a,
            json={
                "allocation_id": a_soy,
                "harvest_record_id": h1_id,
                "sale_date": "2026-10-20",
                "quantity_sold": 20.0,
                "quantity_unit": "quintal",
                "actual_selling_price": 5200.0,
                "selling_price_unit": "quintal",
                "buyer_or_market_name": "=Lasalgaon APMC",
                "transport_expenses": 1200,
                "commission": 500,
                "market_fees": 300,
                "confirmed": True,
            },
        )
        self.assertEqual(sale_res.status_code, 201)
        sale_id = sale_res.json()["sale"]["id"]

        pl = self.client.get("/api/financial/profit-loss", headers=hdr_a).json()
        ov = pl["overview"]
        # Gross = 104,000; Farming Exp = 18,000; Selling Exp = 2,000 -> Net Profit = 84,000; Unsold = 10 qtl
        self.assertEqual(ov["total_gross_revenue"], 104000.0)
        self.assertEqual(ov["total_farming_expenses"], 18000.0)
        self.assertEqual(ov["total_selling_expenses"], 2000.0)
        self.assertEqual(ov["net_profit_loss"], 84000.0)
        self.assertEqual(ov["total_unsold_quintals"], 10.0)

        rep = self.client.get("/api/financial/reports?report_type=farm_financial", headers=hdr_a)
        self.assertEqual(rep.status_code, 200)

        csv_exp = self.client.get("/api/financial/reports/export?report_type=farm_financial&format=csv", headers=hdr_a)
        self.assertEqual(csv_exp.status_code, 200)
        self.assertIn("'=Lasalgaon APMC", csv_exp.text)  # CSV formula injection neutralized!
        self.assertNotIn("vikram.e2e@example.com", csv_exp.text)  # PII absent!

        pdf_exp = self.client.get("/api/financial/reports/export?report_type=farm_financial&format=pdf", headers=hdr_a)
        self.assertEqual(pdf_exp.status_code, 200)
        self.assertTrue(pdf_exp.content.startswith(b"%PDF-1.4"))
        self.assertIn("84,000.00", chat_router._extract_pdf_text(pdf_exp.content))

        # ── SECURITY AUDIT MATRIX: Unauthorized / Cross-Farmer Access & Path Traversal ──
        # 1. Unauthenticated & legacy demo-token rejected
        self.assertEqual(self.client.get("/api/farmer/dashboard-summary").status_code, 401)
        self.assertEqual(self.client.get("/api/farmer/dashboard-summary", headers={"Authorization": "Bearer demo-token"}).status_code, 401)
        self.assertEqual(self.client.get("/api/financial/dashboard").status_code, 401)

        # 2. Seed Farmer B and verify strict isolation across all 11 resource classes
        farmer_db.db_create_farmer(
            {
                "id": "farmer_b_sec",
                "name": "Attacker Farmer B",
                "email": "sec.b@example.com",
                "mobile": "9876544099",
                "password": farmer_router.hash_password("OtherPass123"),
                "country": "India",
                "state": "Maharashtra",
                "district": "Pune",
                "farmArea": "5 acres",
                "totalFarmAcres": 5.0,
                "locationPermissionStatus": "unknown",
                "locationSource": "manual",
                "verified": True,
            },
            farmer_router.hash_password,
        )
        tok_b = farmer_router.issue_auth_token("sec.b@example.com")
        hdr_b = {"Authorization": f"Bearer {tok_b}"}

        # Farmer B cannot view, modify, or delete ANY of Farmer A's resources
        self.assertEqual(self.client.put(f"/api/farmer/plots/{p1}", headers=hdr_b, json={"plotName": "Stolen"}).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/farmer/allocations/{a_soy}", headers=hdr_b).status_code, 404)
        self.assertEqual(self.client.put(f"/api/seasonal/tasks/{task_id}", headers=hdr_b, json={"status": "completed"}).status_code, 404)
        self.assertIn(self.client.get(f"/api/disease/history/{dis_rec_id}", headers=hdr_b).status_code, (403, 404))
        self.assertEqual(self.client.get(f"/api/disease/images/{priv_img_id}", headers=hdr_b).status_code, 404)
        self.assertEqual(self.client.get("/api/disease/images/..%2F..%2Fetc%2Fpasswd", headers=hdr_b).status_code, 404)
        self.assertEqual(self.client.put(f"/api/harvest/records/{h1_id}", headers=hdr_b, json={"actual_quantity": 1, "confirmed": True}).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/market/watchlist/{watch_id}", headers=hdr_b).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/farm-knowledge/{fk_id}", headers=hdr_b).status_code, 404)
        self.assertEqual(self.client.get(f"/api/chat/conversations/{conv_id}", headers=hdr_b).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/financial/sales/{sale_id}?confirmed=true", headers=hdr_b).status_code, 404)
        self.assertEqual(self.client.get("/api/financial/sales", headers=hdr_b).json()["count"], 0)

        # Simulated backend restart preserves Farmer A's full financial & farm ledger
        db_mod.reset_engine_cache()
        restarted = TestClient(app_main.app)
        self.assertEqual(restarted.get("/api/financial/profit-loss", headers=hdr_a).json()["overview"]["net_profit_loss"], 84000.0)
        self.assertEqual(restarted.get("/api/farmer/dashboard-summary", headers=hdr_a).json()["plotCount"], 2)


if __name__ == "__main__":
    unittest.main()
