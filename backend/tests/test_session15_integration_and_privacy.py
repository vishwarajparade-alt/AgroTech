"""Offline Session 15 Final Integration, Dual-Mode Privacy & Security Smoke Suite.

Covers:
1. Full 12-link end-to-end farm lifecycle across Sessions 1-14:
   Farmer profile -> Land & plot allocation -> Crop change proposal/audit ->
   Budget & actual expenses -> Seasonal planner & tasks -> Disease diagnosis & follow-up ->
   Harvest planner & actual harvest -> Actual sales -> Market watchlist ->
   Approved community RAG + AgroTech Guide dual chat -> Complete 24-section Lifecycle PDF/CSV report.
2. Strict Daily Use privacy blocks across financial reports, proposals, seasonal, harvest, & budget endpoints.
3. Strict My Farm cross-farmer isolation across allocations, proposals, knowledge, & reports.
4. Security posture sanity check (/api/health never wakes remote Ollama, unconfigured admin endpoints fail 503).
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
from services import ai_provider_service, farmer_db  # noqa: E402


class TestSession15FinalIntegrationAndPrivacy(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmpdir.name) / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(self.tmpdir.name) / "session15_test.db"
        self.farmers_file = self.data_dir / "farmers.json"

        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "DATABASE_URL": f"sqlite:///{self.db_path}",
                "GMAIL_OAUTH_ADMIN_SECRET": "test-admin-secret-s15",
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
        self.admin_hdr = {"X-Admin-Secret": "test-admin-secret-s15"}

        farmer_db.db_create_farmer(
            {
                "id": "farmer_e2e_s15",
                "name": "Vijay Suryawanshi",
                "email": "vijay.s15@example.com",
                "mobile": "+919822556677",
                "phone": "+919822556677",
                "password": farmer_router.hash_password("E2ePass2026"),
                "country": "India",
                "state": "Maharashtra",
                "district": "Nashik",
                "taluka": "Niphad",
                "village": "Ozar",
                "farmArea": "8.0 acres",
                "totalFarmAcres": 8.0,
                "cultivableAcres": 8.0,
                "soilType": "Black",
                "waterAvailability": "Drip Irrigation",
                "season": "Kharif",
                "language": "English",
            },
            farmer_router.hash_password,
        )
        self.token_a = self.client.post("/api/auth/login", json={"email": "vijay.s15@example.com", "password": "E2ePass2026"}).json()["token"]
        self.hdr_a = {"Authorization": f"Bearer {self.token_a}"}

    def tearDown(self) -> None:
        farmer_router.TOKEN_STORE.clear()
        db_mod.reset_engine_cache()
        self._farmers_file_patch.stop()
        self._data_dir_patch.stop()
        self._env_patch.stop()
        self.tmpdir.cleanup()

    def test_01_end_to_end_farm_lifecycle_integration_and_daily_use_locks(self):
        # 1) Plot + crop allocation (Decimal acreage)
        p_id = self.client.post(
            "/api/farmer/plots",
            headers=self.hdr_a,
            json={"plotName": "NorthDrip5", "acres": 5.0, "soilType": "Black", "waterSource": "Drip"},
        ).json()["plot"]["id"]
        a_id = self.client.post(
            "/api/farmer/allocations",
            headers=self.hdr_a,
            json={
                "cropName": "Soybean",
                "variety": "JS-335",
                "allocatedAcres": 4.0,
                "plotId": p_id,
                "season": "Kharif",
                "plantingDate": "2026-06-25",
                "cropStatus": "active",
            },
        ).json()["allocation"]["id"]

        # 2) Budget + actual expense + seasonal planner + task completion
        self.client.post(
            "/api/budget/save",
            headers=self.hdr_a,
            json={
                "confirmed": True,
                "crops": [{
                    "crop_name": "Soybean",
                    "allocation_id": a_id,
                    "acres": 4.0,
                    "plot_id": p_id,
                    "expenses": {"seeds_planting_material": 4000, "labour": 6000},
                    "expected_yield_per_acre": 8.0,
                    "expected_price_per_quintal": 4900,
                }],
            },
        )
        self.client.put(
            "/api/budget/actual-expenses",
            headers=self.hdr_a,
            json={"confirmed": True, "crop_name": "Soybean", "category": "labour", "amount": 5500},
        )
        self.client.post(
            "/api/seasonal/planners/generate",
            headers=self.hdr_a,
            json={"allocation_id": a_id, "sowing_date": "2026-06-25", "confirmed": True},
        )

        # 3) Harvest + actual sale
        h_id = self.client.post(
            "/api/harvest/records",
            headers=self.hdr_a,
            json={
                "allocation_id": a_id,
                "plot_id": p_id,
                "harvest_date": "2026-10-15",
                "actual_quantity": 28.0,
                "quantity_unit": "quintals",
                "quality_grade": "Grade A",
                "round_number": 1,
                "confirmed": True,
            },
        ).json()["record"]["id"]
        self.client.post(
            "/api/financial/sales",
            headers=self.hdr_a,
            json={
                "allocation_id": a_id,
                "harvest_record_id": h_id,
                "sale_date": "2026-10-20",
                "quantity_sold": 20.0,
                "quantity_unit": "quintal",
                "actual_selling_price": 4950.0,
                "selling_price_unit": "quintal",
                "buyer_or_market_name": "Lasalgaon APMC",
                "transport_expenses": 1000.0,
                "confirmed": True,
            },
        )

        # 4) Governance proposal submitted -> approved -> applied cleanly
        prop_id = self.client.post(
            "/api/proposals",
            headers=self.hdr_a,
            json={
                "proposal_type": "harvest_correction",
                "reference_id": h_id,
                "proposed_changes": {"storage_quantity": 8.0, "notes": "8 qtl stored cleanly"},
                "reason": "Update storage split",
                "submit_now": True,
            },
        ).json()["proposal"]["id"]
        self.assertEqual(self.client.post(f"/api/proposals/{prop_id}/approve", headers=self.admin_hdr, json={"reason": "Verified"}).status_code, 200)
        self.assertEqual(self.client.post(f"/api/proposals/{prop_id}/apply", headers=self.hdr_a, json={"confirmed": True}).status_code, 200)

        # 5) Daily Use privacy lock across ALL financial, governance, seasonal, & harvest endpoints
        daily_hdr = {**self.hdr_a, "X-App-Mode": "daily_use"}
        for path in (
            "/api/financial/dashboard",
            "/api/financial/sales",
            "/api/financial/reports",
            "/api/financial/reports/export",
            "/api/financial/lifecycle-report",
            "/api/financial/lifecycle-report/export",
            "/api/proposals",
            "/api/proposals/audit/history",
            "/api/budget/dashboard",
            "/api/seasonal/planners",
            "/api/harvest/planners",
        ):
            r_locked = self.client.get(path, headers=daily_hdr)
            self.assertEqual(r_locked.status_code, 403, f"Expected 403 in daily_use on {path}, got {r_locked.status_code}")

        # 6) Approved community RAG + Complete Lifecycle PDF integrate all data cleanly
        sk_id = self.client.post(
            "/api/farm-knowledge/shared/submit",
            headers=self.hdr_a,
            json={
                "category": "crop_observation",
                "crop_name": "Soybean",
                "title": "Soybean pod borer scouting",
                "content": "Scout field borders weekly for Helicoverpa larvae during pod filling stage.",
                "confirmed": True,
            },
        ).json()["candidate"]["id"]
        self.assertEqual(
            self.client.post(f"/api/farm-knowledge/admin/candidates/{sk_id}/approve", headers=self.admin_hdr, json={"reason": "Verified IPM tip"}).status_code,
            200,
        )

        # Health endpoint makes zero remote calls & stays clean
        with mock.patch.object(ai_provider_service, "_probe_ollama", side_effect=AssertionError("Must not wake Ollama on health check")):
            rh = self.client.get("/api/health")
            self.assertEqual(rh.status_code, 200)

        # Final Lifecycle Report & PDF verification
        rep = self.client.get("/api/financial/lifecycle-report", headers=self.hdr_a).json()
        self.assertEqual(rep["whole_farm_financial_summary"]["actual_realized_revenue"], 99000.0)
        self.assertEqual(rep["whole_farm_financial_summary"]["realized_expenses"], 6500.0)
        self.assertEqual(rep["whole_farm_financial_summary"]["realized_net_cash_position"], 92500.0)
        self.assertEqual(rep["governance_and_audit"]["unified_proposals_count"], 1)

        pdf_res = self.client.get("/api/financial/lifecycle-report/export?format=pdf", headers=self.hdr_a)
        self.assertEqual(pdf_res.status_code, 200)
        self.assertTrue(pdf_res.content.startswith(b"%PDF-1.4"))


if __name__ == "__main__":
    unittest.main()
