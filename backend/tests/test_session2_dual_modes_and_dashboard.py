"""Session 2 tests: Dual Application Modes (Daily Use vs My Farm), mode preference persistence
across DB and JSON fallback, real Farm Dashboard Intelligence metrics (including empty profile
and populated farm/budget/financial records), cross-farmer isolation, legacy 0001 compatibility,
and AI chat Daily Use vs My Farm privacy/context separation.

All tests run offline against isolated temporary SQLite databases & temporary data directories,
and mock AI provider inference — never touching production Aiven MySQL or spending credits.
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
from routers import chat as chat_router  # noqa: E402
from routers import farmer as farmer_router  # noqa: E402
from services import farmer_db, otp_service  # noqa: E402


def _create_verified_farmer(email: str, mobile: str, *, with_land: bool = True) -> tuple[str, dict]:
    payload = {
        "id": f"farmer_{email.split('@')[0]}",
        "name": f"Farmer {email.split('@')[0].title()}",
        "email": email,
        "mobile": mobile,
        "phone": mobile,
        "password": "Pass2026Strong",
        "state": "Maharashtra",
        "district": "Nashik",
        "village": "Sinnar",
        "language": "English",
        "verified": True,
        "verifiedVia": "email",
    }
    if with_land:
        payload.update(
            {
                "totalFarmAcres": 10.0,
                "cultivableAcres": 8.0,
                "nonCultivableAcres": 2.0,
                "soilType": "Black Cotton Soil",
                "waterAvailability": "Canal + Borewell",
                "farmingType": "Mixed",
                "allocations": [
                    {
                        "id": f"alloc_{email.split('@')[0]}_1",
                        "cropName": "Soybean",
                        "allocatedAcres": 4.0,
                        "cropStatus": "active",
                        "season": "Kharif 2026",
                        "currentGrowthStage": "Flowering",
                    }
                ],
            }
        )
    created = farmer_db.db_create_farmer(payload, farmer_router.hash_password)
    token = farmer_router.issue_auth_token(email)
    return token, created


class TestSession2DualModesAndDashboard(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_s2_modes.db"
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

    def test_1_mode_preference_persistence_auth_active_and_validation(self) -> None:
        tok, _ = _create_verified_farmer("mode.farmer@example.com", "9876511001", with_land=False)
        headers = {"Authorization": f"Bearer {tok}"}

        # Initial profile has unset appMode (lets client start in Daily Use when farm empty)
        prof0 = self.client.get("/api/farmer/profile", headers=headers)
        self.assertEqual(prof0.status_code, 200)
        self.assertIsNone(prof0.json()["preferences"]["appMode"])

        # Switch to my_farm -> persisted across /profile and /auth/session
        upd1 = self.client.put("/api/farmer/profile", headers=headers, json={"appMode": "my_farm"})
        self.assertEqual(upd1.status_code, 200)
        self.assertEqual(upd1.json()["preferences"]["appMode"], "my_farm")

        sess = self.client.get("/api/auth/session", headers=headers)
        self.assertEqual(sess.status_code, 200)
        self.assertEqual(sess.json()["farmer"]["preferences"]["appMode"], "my_farm")

        # Switch back to daily_use
        upd2 = self.client.put("/api/farmer/profile", headers=headers, json={"appMode": "daily_use"})
        self.assertEqual(upd2.status_code, 200)
        self.assertEqual(upd2.json()["preferences"]["appMode"], "daily_use")

        # Invalid appMode must be rejected cleanly (422)
        bad = self.client.put("/api/farmer/profile", headers=headers, json={"appMode": "invalid_mode"})
        self.assertEqual(bad.status_code, 422)

    def test_2_dashboard_summary_real_metrics_empty_vs_populated_and_isolation(self) -> None:
        tok_empty, _ = _create_verified_farmer("empty.s2@example.com", "9876511002", with_land=False)
        hdr_empty = {"Authorization": f"Bearer {tok_empty}"}
        empty_sum = self.client.get("/api/farmer/dashboard-summary", headers=hdr_empty).json()

        self.assertIsNone(empty_sum["totalAcres"])
        self.assertEqual(empty_sum["utilizationPct"], 0.0)
        self.assertEqual(empty_sum["activeCropCount"], 0)
        self.assertEqual(empty_sum["farmStatus"], "No land configured")
        self.assertLess(empty_sum["profileCompleteness"]["percentage"], 100)
        self.assertFalse(empty_sum["budgetSummary"]["hasPlan"])
        self.assertEqual(empty_sum["financialSummary"]["salesCount"], 0)
        self.assertIsNone(empty_sum["financialSummary"]["netProfitLoss"])

        # Populated farmer with 8 cultivable acres, 4 allocated -> 50% utilization
        tok_full, _ = _create_verified_farmer("full.s2@example.com", "9876511003", with_land=True)
        hdr_full = {"Authorization": f"Bearer {tok_full}"}

        # Save confirmed budget plan
        b_save = self.client.post(
            "/api/budget/save",
            headers=hdr_full,
            json={
                "confirmed": True,
                "available_budget": 90000,
                "crops": [
                    {
                        "crop_name": "Soybean",
                        "acres": 4.0,
                        "expenses": {"seeds_planting_material": 8000, "fertilizers": 6000},
                    }
                ],
            },
        )
        self.assertEqual(b_save.status_code, 201, b_save.text)

        exp_res = self.client.put(
            "/api/budget/actual-expenses",
            headers=hdr_full,
            json={
                "confirmed": True,
                "crop_name": "Soybean",
                "category": "seeds_planting_material",
                "amount": 7500,
            },
        )
        self.assertEqual(exp_res.status_code, 200, exp_res.text)

        full_sum = self.client.get("/api/farmer/dashboard-summary", headers=hdr_full).json()
        self.assertEqual(full_sum["totalAcres"], 10.0)
        self.assertEqual(full_sum["cultivableAcres"], 8.0)
        self.assertEqual(full_sum["nonCultivableAcres"], 2.0)
        self.assertEqual(full_sum["occupiedAcres"], 4.0)
        self.assertEqual(full_sum["remainingAcres"], 4.0)
        self.assertEqual(full_sum["utilizationPct"], 50.0)
        self.assertEqual(full_sum["activeCropCount"], 1)
        self.assertEqual(full_sum["farmStatus"], "Active cultivation")
        self.assertEqual(full_sum["profileCompleteness"]["percentage"], 100)
        self.assertTrue(full_sum["budgetSummary"]["hasPlan"])
        self.assertGreater(full_sum["budgetSummary"]["estimatedInvestment"], 0)
        self.assertEqual(full_sum["financialSummary"]["actualExpensesTotal"], 7500.0)

        # Isolation check: empty farmer still sees only zero/empty data
        empty_again = self.client.get("/api/farmer/dashboard-summary", headers=hdr_empty).json()
        self.assertEqual(empty_again["activeCropCount"], 0)
        self.assertFalse(empty_again["budgetSummary"]["hasPlan"])

    def test_3_chat_daily_use_vs_my_farm_context_separation(self) -> None:
        tok, _ = _create_verified_farmer("chatmode@example.com", "9876511004", with_land=True)
        headers = {"Authorization": f"Bearer {tok}"}

        # Add persistent farm knowledge note in My Farm
        fk = self.client.post(
            "/api/farm-knowledge",
            headers=headers,
            json={
                "category": "irrigation",
                "title": "Drip Feeder Line North",
                "value": "4-hour morning drip irrigation every Tuesday on North Block",
                "confirmed": True,
            },
        )
        self.assertEqual(fk.status_code, 201, fk.text)

        captured_prompts = []

        async def _fake_completion(**kwargs):
            captured_prompts.append(kwargs.get("system_prompt", ""))
            return {"content": "General agricultural advice response.", "source": "gemini", "model": "Gemini", "model_id": "gemini-3.5-flash-lite"}

        with (
            mock.patch.object(chat_router, "generate_ai_completion", side_effect=_fake_completion),
            mock.patch.object(chat_router, "search_relevant_images", return_value=[]),
        ):
            # Daily Use mode must NOT auto-load private farm allocations or farm knowledge
            res_daily = self.client.post(
                "/api/chat",
                headers=headers,
                json={
                    "message": "How do I manage irrigation for soybean?",
                    "mode": "daily_use",
                    "farmer": {"name": "Farmer SecretName", "farmArea": "10 acres", "state": "Maharashtra"},
                },
            )
            self.assertEqual(res_daily.status_code, 200, res_daily.text)
            body_daily = res_daily.json()
            self.assertEqual(body_daily["farm_context"]["mode"], "daily_use")
            self.assertFalse(body_daily["farm_context"]["authenticated"])
            self.assertNotIn("Drip Feeder Line North", captured_prompts[-1])
            self.assertIn("Daily Use (AgroTech Guide)", captured_prompts[-1])

            # My Farm mode loads farmer's authenticated farm knowledge & allocations
            res_farm = self.client.post(
                "/api/chat",
                headers=headers,
                json={
                    "message": "What is my irrigation schedule and allocated soybean area?",
                    "mode": "my_farm",
                },
            )
            self.assertEqual(res_farm.status_code, 200, res_farm.text)
            body_farm = res_farm.json()
            self.assertEqual(body_farm["farm_context"]["mode"], "my_farm")
            self.assertTrue(body_farm["farm_context"]["authenticated"])
            self.assertIn("Drip Feeder Line North", captured_prompts[-1])
            self.assertIn("Soybean", captured_prompts[-1])

    def test_4_json_fallback_and_legacy_0001_mode_parity(self) -> None:
        farmers_file = self.data_dir / "farmers.json"
        email = "json.s2@example.com"
        farmers_file.write_text(
            farmer_router.json.dumps(
                {
                    email: {
                        "id": "farmer_json_s2",
                        "name": "Json S2",
                        "email": email,
                        "mobile": "9876511005",
                        "phone": "9876511005",
                        "password": farmer_router.hash_password("Pass2026Strong"),
                        "totalFarmAcres": 5.0,
                        "cultivableAcres": 5.0,
                        "nonCultivableAcres": 0.0,
                        "allocations": [],
                    }
                }
            ),
            encoding="utf-8",
        )
        tok = farmer_router.issue_auth_token(email)
        headers = {"Authorization": f"Bearer {tok}"}

        with (
            mock.patch.object(db_mod, "get_raw_database_url", return_value=""),
            mock.patch.object(db_mod, "is_database_configured", return_value=False),
            mock.patch.object(farmer_router, "is_database_configured", return_value=False),
            mock.patch.object(otp_service, "is_database_configured", return_value=False),
            mock.patch.object(farmer_router, "FARMERS_FILE", farmers_file),
        ):
            upd = self.client.put("/api/farmer/profile", headers=headers, json={"appMode": "my_farm"})
            self.assertEqual(upd.status_code, 200)
            self.assertEqual(upd.json()["preferences"]["appMode"], "my_farm")
            dash = self.client.get("/api/farmer/dashboard-summary", headers=headers).json()
            self.assertEqual(dash["totalAcres"], 5.0)
            self.assertEqual(dash["farmStatus"], "Setup needed")


if __name__ == "__main__":
    unittest.main()
