"""Offline Session 11 regression tests for Genuine Market Timing & Selling Decision Intelligence.

Covers all Session 11 Section 11 criteria:
- Genuine historical price analysis, observation counts, coverage dates, missing period gaps, and volatility calculation
- Evidence classification (strong_historical_evidence, limited_historical_evidence, stale_market_data, insufficient_evidence) without synthetic confidence %
- Transparent deterministic selling decisions (sell_now, consider_waiting, compare_another_mandi, monitor_prices, insufficient_evidence)
- Session 8 harvest readiness & unsold stock protection (never recommending selling unharvested stock, never auto-marking sold)
- Session 9/10 mandi comparison without fabricated transport charges
- Session 5 + 8 financial separation (actual realized sales & actual recorded expenses kept separate from potential unsold values)
- Daily Use privacy (403 on private allocation/harvest links, no farmer data leaked in public mode), farmer isolation, & JSON fallback parity
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import httpx
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database as db_mod  # noqa: E402
import main as app_main  # noqa: E402
from routers import farmer as farmer_router  # noqa: E402
from routers import harvest as harvest_router  # noqa: E402
from routers import market as market_router  # noqa: E402
from services import disease_health_service  # noqa: E402
from services import farmer_db  # noqa: E402
from services import market_intelligence_service as mis  # noqa: E402


class _MockResp:
    def __init__(self, status_code: int = 200, payload=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {"records": []}

    def raise_for_status(self):
        if self.status_code >= 400:
            req = httpx.Request("GET", mis.MANDI_PRICE_URL)
            resp = httpx.Response(self.status_code, request=req)
            raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=req, response=resp)

    def json(self):
        return self._payload


def _seed_timing_farmer(client: TestClient, *, email: str, mobile: str, name: str) -> tuple[str, dict]:
    farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": name,
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("TimingPass2027!"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Nashik",
            "farmArea": "10 acres",
            "totalFarmAcres": 10.0,
            "season": "Kharif",
            "verified": True,
            "verifiedVia": "email",
        },
        farmer_router.hash_password,
    )
    tok = farmer_router.issue_auth_token(email)
    hdr = {"Authorization": f"Bearer {tok}"}

    p1 = client.post("/api/farmer/plots", headers=hdr, json={"plotName": "Block A", "acres": 5.0}).json()["plot"]["id"]
    p2 = client.post("/api/farmer/plots", headers=hdr, json={"plotName": "Block B", "acres": 5.0}).json()["plot"]["id"]

    a_soy = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": "Soybean",
            "allocatedAcres": 4.0,
            "plotId": p1,
            "season": "Kharif",
            "plantingDate": "2026-06-20",
            "cropStatus": "active",
        },
    ).json()["allocation"]["id"]

    a_wheat = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": "Wheat",
            "allocatedAcres": 3.0,
            "plotId": p2,
            "season": "Rabi",
            "plantingDate": "2026-11-10",
            "cropStatus": "active",
        },
    ).json()["allocation"]["id"]

    # Soybean harvest: 30 q harvested, 10 q sold -> 20 q unsold remaining
    h_soy = client.post(
        "/api/harvest/records",
        headers=hdr,
        json={
            "allocation_id": a_soy,
            "harvest_date": "2026-10-18",
            "actual_quantity": 30.0,
            "quantity_unit": "quintals",
            "storage_quantity": 20.0,
            "sold_quantity": 10.0,
            "round_number": 1,
            "confirmed": True,
        },
    ).json()["record"]["id"]

    # Genuine realized crop sale of 10 q @ ₹4,800 = ₹48,000
    client.post(
        "/api/financial/sales",
        headers=hdr,
        json={
            "allocation_id": a_soy,
            "harvest_record_id": h_soy,
            "sale_date": "2026-10-22",
            "quantity_sold": 10.0,
            "quantity_unit": "quintal",
            "actual_selling_price": 4800.0,
            "selling_price_unit": "quintal",
            "buyer_or_market_name": "Lasalgaon APMC",
            "confirmed": True,
        },
    )

    # Seed genuine Session 5 budget actual expenses on Soybean (matching Budget Optimizer schema)
    farmer_db.db_update_farmer_profile(
        email,
        {
            "budgetPlan": {
                "cropsInput": [
                    {
                        "allocation_id": a_soy,
                        "crop_name": "Soybean",
                        "plot_id": p1,
                        "actual_expenses": [
                            {"id": "exp1", "category": "seeds", "amount": 12000.0, "paid_at": "2026-06-21"},
                            {"id": "exp2", "category": "fertilizer", "amount": 18000.0, "paid_at": "2026-07-15"},
                        ],
                    }
                ],
                "calculated": {
                    "crop_budgets": [
                        {
                            "allocation_id": a_soy,
                            "crop_name": "Soybean",
                            "plot_id": p1,
                            "total_investment": 32000.0,
                        }
                    ]
                },
            }
        },
    )

    return tok, {"soy": a_soy, "wheat": a_wheat, "h_soy": h_soy}


class TestSession11MarketTimingDecisions(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session11.db"
        self.db_url = f"sqlite:///{self.db_path}"
        self.data_dir = Path(self._tmpdir.name) / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "DATABASE_URL": self.db_url,
                "DATA_GOV_IN_API_KEY": "test_s11_key",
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
        db_mod.reset_engine_cache()
        self._data_dir_patch.stop()
        self._env_patch.stop()
        self._tmpdir.cleanup()

    @contextmanager
    def _mock_agmarknet(self, fn):
        async def _fake_get(client_self, url, params=None, **kwargs):
            return await fn(url, params=params)

        with mock.patch("httpx.AsyncClient.get", new=_fake_get):
            yield

    def test_1_strong_evidence_rising_trend_volatility_missing_gaps_and_decision(self) -> None:
        tok, ids = _seed_timing_farmer(
            self.client, email="s11_strong@example.com", mobile="9876511001", name="Vijay Shinde"
        )
        hdr = {"Authorization": f"Bearer {tok}"}
        today = date.today()
        # 8 distinct dates with a 5-day missing period gap and steady +8% rising trend (4600 -> 4968)
        offsets_prices = [
            (13, 4600),
            (12, 4640),
            (11, 4680),
            (5, 4760),  # 6-day gap from day 11 -> day 5
            (4, 4820),
            (2, 4880),
            (1, 4920),
            (0, 4970),
        ]
        recs = [
            {
                "state": "Maharashtra",
                "district": "Nashik",
                "market": "Lasalgaon APMC",
                "commodity": "Soybean",
                "min_price": str(p - 150),
                "max_price": str(p + 150),
                "modal_price": str(p),
                "arrival_date": (today - timedelta(days=d)).isoformat(),
            }
            for d, p in offsets_prices
        ]

        async def _handler(url, params=None):
            return _MockResp(200, {"records": recs})

        with self._mock_agmarknet(_handler):
            res = self.client.get("/api/market/timing-decision?commodity=Soybean", headers=hdr)
            self.assertEqual(res.status_code, 200, res.text)
            body = res.json()

            self.assertEqual(body["evidence_quality"]["code"], "strong_historical_evidence")
            self.assertEqual(body["evidence_used"]["observation_count"], 8)
            self.assertEqual(body["evidence_used"]["coverage_period"]["distinct_dates"], 8)
            self.assertEqual(len(body["evidence_used"]["missing_periods"]), 1)
            self.assertIsNotNone(body["evidence_used"]["volatility_pct"])
            self.assertEqual(body["recommendation"]["code"], "consider_waiting")

            # Financial separation: unsold=20q * 4970 = 99400 potential vs 48000 realized & 30000 expenses
            fin = body["financial_context"]
            self.assertAlmostEqual(fin["estimated_potential_unsold_value_inr"], 99400.0, places=2)
            self.assertAlmostEqual(fin["actual_realized_sales_revenue_inr"], 48000.0, places=2)
            self.assertAlmostEqual(fin["actual_recorded_expenses_inr"], 30000.0, places=2)
            self.assertAlmostEqual(fin["realized_net_cash_position_inr"], 18000.0, places=2)

            # No fabricated transport charges when omitted
            for opt in body["mandi_comparison"]:
                self.assertIsNone(opt["transport_cost_used"])
                self.assertIsNone(opt["estimated_net_realization_inr"])

            # Verify no synthetic confidence percentage leaked anywhere
            self.assertNotIn("88.4", str(body))
            self.assertNotIn("confidence_pct", str(body))

    def test_2_stale_insufficient_evidence_spread_and_preharvest_protection(self) -> None:
        tok, ids = _seed_timing_farmer(
            self.client, email="s11_cases@example.com", mobile="9876511002", name="Neha Kulkarni"
        )
        hdr = {"Authorization": f"Bearer {tok}"}
        today = date.today()
        stale = (today - timedelta(days=25)).isoformat()

        # Case A: Stale only -> insufficient_evidence decision + stale_market_data classification
        async def _stale_handler(url, params=None):
            return _MockResp(
                200,
                {
                    "records": [
                        {"state": "Maharashtra", "district": "Nashik", "market": "Nashik APMC", "commodity": "Soybean", "modal_price": "4500", "arrival_date": stale}
                    ]
                },
            )

        with self._mock_agmarknet(_stale_handler):
            r_stale = self.client.get("/api/market/timing-decision?commodity=Soybean", headers=hdr).json()
            self.assertEqual(r_stale["evidence_quality"]["code"], "stale_market_data")
            self.assertEqual(r_stale["recommendation"]["code"], "insufficient_evidence")

        # Case B: Missing upstream records -> insufficient_evidence
        async def _empty_handler(url, params=None):
            return _MockResp(200, {"records": []})

        with self._mock_agmarknet(_empty_handler):
            r_empty = self.client.get("/api/market/timing-decision?commodity=Soybean", headers=hdr).json()
            self.assertEqual(r_empty["evidence_quality"]["code"], "insufficient_evidence")
            self.assertEqual(r_empty["recommendation"]["code"], "insufficient_evidence")

        # Case C: Pre-harvest Wheat allocation (0 harvested) with current quotes -> monitor_prices (never sell_now!)
        async def _wheat_handler(url, params=None):
            return _MockResp(
                200,
                {
                    "records": [
                        {"state": "Maharashtra", "district": "Nashik", "market": "Nashik APMC", "commodity": "Wheat", "modal_price": "2600", "arrival_date": today.isoformat()},
                        {"state": "Maharashtra", "district": "Nashik", "market": "Lasalgaon APMC", "commodity": "Wheat", "modal_price": "2750", "arrival_date": (today - timedelta(days=2)).isoformat()},
                    ]
                },
            )

        with self._mock_agmarknet(_wheat_handler):
            r_wheat = self.client.get("/api/market/timing-decision?commodity=Wheat", headers=hdr).json()
            self.assertEqual(r_wheat["harvest_context"]["stock_status"], "pre_harvest_not_ready")
            self.assertEqual(r_wheat["harvest_context"]["unsold_harvested_quintals"], 0.0)
            self.assertEqual(r_wheat["recommendation"]["code"], "monitor_prices")

        # Case D: Wide current mandi price spread (> 8%) on Soybean -> compare_another_mandi + explicit transport cost
        async def _spread_handler(url, params=None):
            return _MockResp(
                200,
                {
                    "records": [
                        {"state": "Maharashtra", "district": "Nashik", "market": "Lasalgaon APMC", "commodity": "Soybean", "modal_price": "5300", "arrival_date": today.isoformat()},
                        {"state": "Maharashtra", "district": "Nashik", "market": "Pimpalgaon APMC", "commodity": "Soybean", "modal_price": "4700", "arrival_date": today.isoformat()},
                    ]
                },
            )

        with self._mock_agmarknet(_spread_handler):
            r_spread = self.client.get("/api/market/timing-decision?commodity=Soybean&transport_cost=2500", headers=hdr).json()
            self.assertEqual(r_spread["evidence_quality"]["code"], "limited_historical_evidence")
            self.assertEqual(r_spread["recommendation"]["code"], "compare_another_mandi")
            self.assertEqual(r_spread["mandi_comparison"][0]["transport_cost_used"], 2500.0)
            self.assertAlmostEqual(r_spread["mandi_comparison"][0]["estimated_net_realization_inr"], 103500.0, places=2)

    def test_3_daily_use_privacy_farmer_isolation_and_json_fallback(self) -> None:
        tok_a, ids_a = _seed_timing_farmer(
            self.client, email="s11_a@example.com", mobile="9876511003", name="Farmer A"
        )
        tok_b, _ = _seed_timing_farmer(
            self.client, email="s11_b@example.com", mobile="9876511004", name="Farmer B"
        )
        hdr_a = {"Authorization": f"Bearer {tok_a}"}
        hdr_b = {"Authorization": f"Bearer {tok_b}"}
        today_str = date.today().isoformat()

        async def _handler(url, params=None):
            return _MockResp(
                200,
                {
                    "records": [
                        {"state": "Maharashtra", "district": "Nashik", "market": "Lasalgaon APMC", "commodity": "Soybean", "modal_price": "4900", "arrival_date": today_str}
                    ]
                },
            )

        with self._mock_agmarknet(_handler):
            # Daily Use permits public crop timing without exposing any private farm harvest/expense data
            r_du = self.client.get("/api/market/timing-decision?commodity=Soybean", headers={**hdr_a, "X-App-Mode": "daily_use"})
            self.assertEqual(r_du.status_code, 200)
            du_body = r_du.json()
            self.assertEqual(du_body["mode"], "daily_use_public")
            self.assertFalse(du_body["harvest_context"]["allocation_matched"])
            self.assertIsNone(du_body["financial_context"]["actual_realized_sales_revenue_inr"])
            self.assertIsNone(du_body["financial_context"]["actual_recorded_expenses_inr"])

            # Daily Use rejects explicit private allocation_id or harvest_record_id with 403
            self.assertEqual(
                self.client.get(
                    f"/api/market/timing-decision?commodity=Soybean&allocation_id={ids_a['soy']}",
                    headers={**hdr_a, "X-App-Mode": "daily_use"},
                ).status_code,
                403,
            )

            # Farmer B isolation -> 404 when querying Farmer A's allocation/harvest
            self.assertEqual(
                self.client.get(f"/api/market/timing-decision?commodity=Soybean&allocation_id={ids_a['soy']}", headers=hdr_b).status_code,
                404,
            )
            self.assertEqual(
                self.client.get(f"/api/market/timing-decision?commodity=Soybean&harvest_record_id={ids_a['h_soy']}", headers=hdr_b).status_code,
                404,
            )

            # JSON fallback mode compatibility
            json_dir = Path(self._tmpdir.name) / "json_s11"
            json_dir.mkdir(parents=True, exist_ok=True)
            farmers_file = json_dir / "farmers.json"
            j_email = "json_s11@example.com"
            farmers_file.write_text(
                json.dumps(
                    {
                        j_email: {
                            "id": "farmer_json_s11",
                            "name": "JSON S11 Farmer",
                            "email": j_email,
                            "mobile": "9876511099",
                            "password": farmer_router.hash_password("JsonS11!"),
                            "state": "Maharashtra",
                            "district": "Nashik",
                            "plots": [{"id": "jp1", "plotName": "East", "acres": 4.0}],
                            "allocations": [{"id": "ja1", "plotId": "jp1", "plotName": "East", "cropName": "Soybean", "allocatedAcres": 4.0, "cropStatus": "active"}],
                            "harvestData": {
                                "records": [
                                    {"id": "jh1", "allocation_id": "ja1", "crop_name": "Soybean", "actual_quantity": 12.0, "actual_quantity_quintals": 12.0, "sold_quantity_quintals": 0.0, "remaining_quantity_quintals": 12.0, "quantity_unit": "quintals", "harvest_date": "2026-10-18", "round_number": 1}
                                ]
                            },
                        }
                    }
                ),
                encoding="utf-8",
            )
            with (
                mock.patch.object(market_router, "is_database_configured", return_value=False),
                mock.patch.object(farmer_router, "is_database_configured", return_value=False),
                mock.patch.object(harvest_router, "is_database_configured", return_value=False),
                mock.patch.object(disease_health_service, "is_database_configured", return_value=False),
                mock.patch.object(farmer_router, "DATA_DIR", json_dir),
                mock.patch.object(farmer_router, "FARMERS_FILE", farmers_file),
            ):
                j_tok = farmer_router.issue_auth_token(j_email)
                j_res = self.client.get("/api/market/timing-decision?commodity=Soybean", headers={"Authorization": f"Bearer {j_tok}"})
                self.assertEqual(j_res.status_code, 200, j_res.text)
                self.assertEqual(j_res.json()["harvest_context"]["unsold_harvested_quintals"], 12.0)


if __name__ == "__main__":
    unittest.main()
