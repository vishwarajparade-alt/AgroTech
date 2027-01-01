"""Offline Session 8 regression tests for Market Intelligence & Mandi Price Analysis.

Covers:
1. Missing DATA_GOV_IN_API_KEY, upstream timeouts, HTTP errors, and empty AGMARKNET results (never fabricating prices).
2. Strict price & quantity unit conversions (`1 quintal = 100 kg`, `1 tonne = 10 quintals`) & unknown-unit HTTP 422 rejection.
3. Arrival-date freshness tagging & filtering missing/zero/"NA" prices safely.
4. Crop discovery endpoint highlighting authenticated farmer's active/harvested crops.
5. Mandi comparison engine: incomplete-input guards, non-guarantee disclosure, farmer-entered expenses proving higher modal price != best net return, & invalid expense validation.
6. Session 7 actual harvest record linking (read-only integration, distinct from expected yield, farmer-isolated).
7. Location-aware nearby mandis: permission enforcement, zero GPS/coordinate exposure, & no invented distances.
8. Chronological historical trends: exact insufficient-data forecast message & no fabricated future prices.
9. Farmer Watchlist CRUD, validation, live in-app refresh evaluation, strict farmer isolation, & SQLite/JSON fallback parity.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database as db_mod  # noqa: E402
import main as app_main  # noqa: E402
from routers import farmer as farmer_router  # noqa: E402
from services import farmer_db  # noqa: E402
from services import market_intelligence_service as mis  # noqa: E402


class _MockAsyncResponse:
    def __init__(self, status_code: int = 200, payload=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {"records": []}

    def raise_for_status(self):
        if self.status_code >= 400:
            req = httpx.Request("GET", mis.MANDI_PRICE_URL)
            resp = httpx.Response(self.status_code, request=req)
            raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=req, response=resp)

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def _seed_market_farmer(
    client: TestClient,
    *,
    email: str,
    mobile: str,
    name: str,
    location_permission: str = "granted",
    latitude: float = 20.0059,
    longitude: float = 73.7910,
) -> tuple[str, dict]:
    farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": name,
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("MarketPass2026"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Nashik",
            "taluka": "Niphad",
            "village": "Ozar",
            "latitude": latitude if location_permission == "granted" else None,
            "longitude": longitude if location_permission == "granted" else None,
            "locationPermissionStatus": location_permission,
            "locationSource": "gps" if location_permission == "granted" else "manual",
            "farmArea": "8 acres",
            "totalFarmAcres": 8.0,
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

    plot_id = client.post(
        "/api/farmer/plots",
        headers=hdr,
        json={"plotName": "East Block", "acres": 5.0},
    ).json()["plot"]["id"]

    alloc_id = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": "Soybean",
            "variety": "JS-335",
            "allocatedAcres": 4.0,
            "plotId": plot_id,
            "season": "Kharif",
            "plantingDate": "2026-06-25",
            "currentGrowthStage": "Maturity",
            "cropStatus": "active",
        },
    ).json()["allocation"]["id"]

    harvest_resp = client.post(
        "/api/harvest/records",
        headers=hdr,
        json={
            "allocation_id": alloc_id,
            "plot_id": plot_id,
            "harvest_date": "2026-10-18",
            "actual_quantity": 30.0,
            "quantity_unit": "quintals",
            "quality_grade": "Grade A",
            "damaged_quantity": 0.5,
            "wastage_quantity": 0.2,
            "round_number": 1,
            "confirmed": True,
        },
    )
    harvest_id = harvest_resp.json()["record"]["id"]
    return token, {"plot_id": plot_id, "alloc_id": alloc_id, "harvest_id": harvest_id}


class TestSession8MarketIntelligence(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session8.db"
        self.db_url = f"sqlite:///{self.db_path}"
        self.data_dir = Path(self._tmpdir.name) / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.farmers_file = self.data_dir / "farmers.json"
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "DATABASE_URL": self.db_url,
                "DATA_GOV_IN_API_KEY": "test-agmarknet-key",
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

    def _mock_httpx_get(self, handler):
        mock_client_instance = mock.MagicMock()
        mock_client_instance.get = mock.AsyncMock(side_effect=handler)
        cm = mock.MagicMock()
        cm.__aenter__ = mock.AsyncMock(return_value=mock_client_instance)
        cm.__aexit__ = mock.AsyncMock(return_value=False)
        return mock.patch("services.market_intelligence_service.httpx.AsyncClient", return_value=cm)

    def test_1_missing_api_key_never_fabricates_prices(self) -> None:
        with mock.patch.dict(os.environ, {"DATA_GOV_IN_API_KEY": ""}):
            resp = self.client.get("/api/market/prices?commodity=Soybean&state=Maharashtra")
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertFalse(body["configured"])
            self.assertEqual(body["status"], "api_key_missing")
            self.assertEqual(body["records"], [])
            self.assertIn("non_guarantee_notice", body)

            # Preserved chat/budget reference contract remains safe
            ref = self.client.get("/api/market/budget-reference?commodity=Soybean").json()
            self.assertFalse(ref["configured"])
            self.assertEqual(ref["records"], [])

    def test_2_live_agmarknet_fetch_normalization_and_bad_rows_filtered(self) -> None:
        today_str = datetime.now(timezone.utc).date().isoformat()
        stale_str = (datetime.now(timezone.utc).date() - timedelta(days=25)).isoformat()

        async def _fake_get(url, params=None):
            return _MockAsyncResponse(
                200,
                {
                    "records": [
                        {
                            "state": "Maharashtra",
                            "district": "Nashik",
                            "market": "Lasalgaon APMC",
                            "commodity": "Soybean",
                            "variety": "Yellow",
                            "grade": "FAQ",
                            "arrival_date": today_str,
                            "min_price": "4500",
                            "max_price": "5100",
                            "modal_price": "4850",
                        },
                        {
                            "state": "Maharashtra",
                            "district": "Pune",
                            "market": "Pune Yard",
                            "commodity": "Soybean",
                            "variety": "Local",
                            "grade": "Fair",
                            "arrival_date": stale_str,
                            "min_price": "4200",
                            "max_price": "4700",
                            "modal_price": "4600",
                        },
                        {
                            "state": "Maharashtra",
                            "district": "Nashik",
                            "market": "Invalid Zero Mandi",
                            "commodity": "Soybean",
                            "arrival_date": today_str,
                            "min_price": "0",
                            "max_price": "NA",
                            "modal_price": "0",
                        },
                    ]
                },
            )

        with self._mock_httpx_get(_fake_get):
            resp = self.client.get("/api/market/prices?commodity=Soybean&unit=kg")
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertTrue(body["configured"])
            self.assertEqual(body["status"], "ok")
            self.assertEqual(body["display_unit"], "kg")
            self.assertEqual(len(body["records"]), 2)
            top = body["records"][0]
            self.assertEqual(top["market"], "Lasalgaon APMC")
            self.assertEqual(top["source_unit"], "quintal")
            self.assertEqual(top["modal_price"], 4850.0)
            self.assertEqual(top["display_modal_price"], 48.5)
            self.assertEqual(top["converted_modal_prices"]["tonne"], 48500.0)
            self.assertFalse(top["freshness"]["is_stale"])
            self.assertTrue(body["records"][1]["freshness"]["is_stale"])

    def test_3_timeout_http_error_and_no_records_states(self) -> None:
        async def _timeout_get(url, params=None):
            raise httpx.ReadTimeout("timed out")

        with self._mock_httpx_get(_timeout_get):
            r_to = self.client.get("/api/market/prices?commodity=Wheat")
            self.assertEqual(r_to.status_code, 200)
            self.assertEqual(r_to.json()["status"], "timeout")
            self.assertEqual(r_to.json()["records"], [])

        async def _err_get(url, params=None):
            return _MockAsyncResponse(503, {})

        with self._mock_httpx_get(_err_get):
            r_err = self.client.get("/api/market/prices?commodity=Wheat")
            self.assertEqual(r_err.status_code, 200)
            self.assertEqual(r_err.json()["status"], "source_unavailable")
            self.assertEqual(r_err.json()["records"], [])

        async def _empty_get(url, params=None):
            return _MockAsyncResponse(200, {"records": []})

        with self._mock_httpx_get(_empty_get):
            r_empty = self.client.get("/api/market/prices?commodity=RareCrop")
            self.assertEqual(r_empty.status_code, 200)
            self.assertEqual(r_empty.json()["status"], "no_records")
            self.assertEqual(r_empty.json()["records"], [])

    def test_4_unit_conversions_and_unknown_unit_rejected_with_422(self) -> None:
        self.assertEqual(mis.convert_price_value(2500, "quintal", "kg"), 25.0)
        self.assertEqual(mis.convert_price_value(2500, "quintal", "tonne"), 25000.0)
        self.assertEqual(mis.convert_price_value(40, "kg", "quintal"), 4000.0)
        self.assertEqual(mis.convert_quantity_to_unit(2.5, "tonne", "quintal"), 25.0)
        self.assertEqual(mis.convert_quantity_to_unit(500, "kg", "quintal"), 5.0)

        with self.assertRaises(HTTPException) as ctx:
            mis.convert_price_value(1200, "bag", "quintal")
        self.assertEqual(ctx.exception.status_code, 422)

        r_bad_unit = self.client.get("/api/market/prices?commodity=Soybean&unit=bag")
        self.assertEqual(r_bad_unit.status_code, 422)

        r_bad_compare = self.client.post(
            "/api/market/compare",
            json={
                "commodity": "Soybean",
                "mandis": [{"market": "Test", "modal_price": 1500, "unit": "sack"}],
            },
        )
        self.assertEqual(r_bad_compare.status_code, 422)

    def test_5_freshness_levels(self) -> None:
        ref = date(2026, 12, 29)
        self.assertEqual(mis._compute_freshness("2026-12-29", today=ref)["status"], "current")
        self.assertEqual(mis._compute_freshness("2026-12-27", today=ref)["status"], "recent")
        self.assertEqual(mis._compute_freshness("2026-12-20", today=ref)["status"], "aged")
        self.assertEqual(mis._compute_freshness("2026-12-01", today=ref)["status"], "historical")
        self.assertTrue(mis._compute_freshness("2026-12-01", today=ref)["is_stale"])
        self.assertEqual(mis._compute_freshness("", today=ref)["status"], "date_unavailable")

    def test_6_supported_crops_prioritizes_farmer_farm_and_harvests(self) -> None:
        token_a, _ = _seed_market_farmer(
            self.client, email="m8crops@example.com", mobile="9876588001", name="Ramesh Kadam"
        )
        resp = self.client.get("/api/market/crops", headers={"Authorization": f"Bearer {token_a}"})
        self.assertEqual(resp.status_code, 200)
        crops = resp.json()["crops"]
        self.assertGreater(len(crops), 5)
        soy = next((c for c in crops if c["name"].lower().startswith("soybean")), None)
        self.assertIsNotNone(soy)
        self.assertTrue(soy["on_farmer_farm"])
        self.assertTrue(soy["has_harvest_record"])

        # Unauthenticated farmer sees catalog cleanly without another user's farm flags
        anon_crops = self.client.get("/api/market/crops").json()["crops"]
        self.assertFalse(any(c["on_farmer_farm"] for c in anon_crops))

    def test_7_mandi_comparison_expenses_incomplete_inputs_and_highest_modal_caveat(self) -> None:
        mandis = [
            {
                "market": "Far High Modal Mandi",
                "district": "Indore",
                "state": "Madhya Pradesh",
                "modal_price": 5100,
                "source_unit": "quintal",
                "arrival_date": "2026-12-28",
            },
            {
                "market": "Local Nashik APMC",
                "district": "Nashik",
                "state": "Maharashtra",
                "modal_price": 4950,
                "source_unit": "quintal",
                "arrival_date": "2026-12-28",
            },
        ]

        # Missing transport_cost -> net_estimated_realization stays None
        r_no_exp = self.client.post(
            "/api/market/compare",
            json={"commodity": "Soybean", "quantity": 20, "quantity_unit": "quintal", "mandis": mandis},
        )
        self.assertEqual(r_no_exp.status_code, 200)
        body_no_exp = r_no_exp.json()
        self.assertEqual(body_no_exp["comparisons"][0]["gross_estimated_value"], 102000.0)
        self.assertIsNone(body_no_exp["comparisons"][0]["net_estimated_realization"])
        self.assertEqual(body_no_exp["comparisons"][0]["net_status"], "incomplete_inputs")
        self.assertIn("transport_cost", body_no_exp["comparisons"][0]["missing_for_net_calculation"])

        # Missing quantity -> neither gross nor net is calculated
        r_no_qty = self.client.post(
            "/api/market/compare",
            json={"commodity": "Soybean", "shared_expenses": {"transport_cost": 1500}, "mandis": mandis},
        )
        self.assertEqual(r_no_qty.status_code, 200)
        self.assertIsNone(r_no_qty.json()["comparisons"][0]["gross_estimated_value"])
        self.assertIn("quantity", r_no_qty.json()["comparisons"][0]["missing_for_net_calculation"])

        # With per-market transport cost: higher modal mandi yields LOWER net realization
        r_full = self.client.post(
            "/api/market/compare",
            json={
                "commodity": "Soybean",
                "quantity": 20,
                "quantity_unit": "quintal",
                "shared_expenses": {"commission_pct": 2.0, "market_fee_pct": 1.0, "other_selling_expenses": 500},
                "expenses_by_market": {
                    "Far High Modal Mandi": {"transport_cost": 9000},
                    "Local Nashik APMC": {"transport_cost": 1500},
                },
                "mandis": mandis,
            },
        )
        self.assertEqual(r_full.status_code, 200)
        res_full = r_full.json()
        self.assertEqual(res_full["highest_modal_mandi"]["market"], "Far High Modal Mandi")
        self.assertIn("does NOT guarantee best net return", res_full["highest_modal_mandi"]["note"])
        # Sorted by highest net_estimated_realization first -> Local Nashik APMC wins
        self.assertEqual(res_full["highest_net_mandi"]["market"], "Local Nashik APMC")
        self.assertEqual(res_full["comparisons"][0]["market"], "Local Nashik APMC")

        # Negative expense rejected cleanly
        r_neg = self.client.post(
            "/api/market/compare",
            json={
                "commodity": "Soybean",
                "quantity": 10,
                "quantity_unit": "quintal",
                "shared_expenses": {"transport_cost": -200},
                "mandis": mandis,
            },
        )
        self.assertEqual(r_neg.status_code, 422)

    def test_8_session7_harvest_record_link_readonly_and_isolated(self) -> None:
        token_a, ids_a = _seed_market_farmer(
            self.client, email="m8harvestA@example.com", mobile="9876588002", name="Suresh Patil"
        )
        token_b, _ = _seed_market_farmer(
            self.client, email="m8harvestB@example.com", mobile="9876588003", name="Kavita More"
        )
        mandis = [{"market": "Nashik APMC", "modal_price": 5000, "source_unit": "quintal", "arrival_date": "2026-12-28"}]

        # Farmer A links actual harvest record (30.0 quintals)
        comp = self.client.post(
            "/api/market/compare",
            headers={"Authorization": f"Bearer {token_a}"},
            json={
                "commodity": "Soybean",
                "harvest_record_id": ids_a["harvest_id"],
                "shared_expenses": {"transport_cost": 2000},
                "mandis": mandis,
            },
        )
        self.assertEqual(comp.status_code, 200)
        c_body = comp.json()
        self.assertEqual(c_body["linked_harvest_record"]["id"], ids_a["harvest_id"])
        self.assertEqual(c_body["comparisons"][0]["quantity_used"], 30.0)
        self.assertEqual(c_body["comparisons"][0]["quantity_source"], "actual_harvest_record")
        self.assertEqual(c_body["comparisons"][0]["gross_estimated_value"], 150000.0)
        self.assertEqual(c_body["comparisons"][0]["net_estimated_realization"], 148000.0)

        # Verify Session 7 harvest record remains unmodified
        h_after = self.client.get("/api/harvest/records", headers={"Authorization": f"Bearer {token_a}"}).json()["records"]
        self.assertEqual(len(h_after), 1)
        self.assertEqual(h_after[0]["actual_quantity"], 30.0)

        # Farmer B cannot access Farmer A's harvest record
        cross = self.client.post(
            "/api/market/compare",
            headers={"Authorization": f"Bearer {token_b}"},
            json={"commodity": "Soybean", "harvest_record_id": ids_a["harvest_id"], "mandis": mandis},
        )
        self.assertEqual(cross.status_code, 404)

    def test_9_location_privacy_permission_and_no_gps_or_fake_distances(self) -> None:
        token_denied, _ = _seed_market_farmer(
            self.client,
            email="m8locdenied@example.com",
            mobile="9876588004",
            name="Prakash Mane",
            location_permission="denied",
            latitude=19.9975,
            longitude=73.7898,
        )
        r_denied = self.client.get(
            "/api/market/mandis?commodity=Soybean",
            headers={"Authorization": f"Bearer {token_denied}"},
        )
        self.assertEqual(r_denied.status_code, 200)
        denied_body = r_denied.json()
        self.assertEqual(denied_body["status"], "location_confirmation_required")
        self.assertTrue(denied_body["location"]["requires_manual_selection"])
        self.assertNotIn("latitude", str(denied_body))
        self.assertNotIn("longitude", str(denied_body))
        self.assertNotIn("19.9975", str(denied_body))

        token_granted, _ = _seed_market_farmer(
            self.client,
            email="m8locok@example.com",
            mobile="9876588005",
            name="Sunil Pawar",
            location_permission="granted",
            latitude=20.1234,
            longitude=73.5678,
        )

        async def _fake_get(url, params=None):
            return _MockAsyncResponse(
                200,
                {
                    "records": [
                        {
                            "state": "Maharashtra",
                            "district": "Nashik",
                            "market": "Pimpalgaon APMC",
                            "commodity": "Soybean",
                            "modal_price": "4900",
                            "arrival_date": "2026-12-28",
                        }
                    ]
                },
            )

        with self._mock_httpx_get(_fake_get):
            r_ok = self.client.get(
                "/api/market/mandis?commodity=Soybean",
                headers={"Authorization": f"Bearer {token_granted}"},
            )
            self.assertEqual(r_ok.status_code, 200)
            ok_body = r_ok.json()
            self.assertEqual(ok_body["location"]["state"], "Maharashtra")
            self.assertEqual(ok_body["location"]["district"], "Nashik")
            self.assertEqual(ok_body["mandis"][0]["distance_available"], False)
            self.assertIsNone(ok_body["mandis"][0]["distance_km"])
            self.assertNotIn("20.1234", str(ok_body))
            self.assertNotIn("73.5678", str(ok_body))

    def test_10_historical_trends_no_fabricated_forecast(self) -> None:
        async def _short_hist(url, params=None):
            return _MockAsyncResponse(
                200,
                {
                    "records": [
                        {"market": "Nashik", "modal_price": "5000", "min_price": "4800", "max_price": "5200", "arrival_date": "2026-12-28"},
                        {"market": "Nashik", "modal_price": "4800", "min_price": "4600", "max_price": "4950", "arrival_date": "2026-12-24"},
                    ]
                },
            )

        with self._mock_httpx_get(_short_hist):
            r_trend = self.client.get("/api/market/trends?commodity=Soybean")
            self.assertEqual(r_trend.status_code, 200)
            t_body = r_trend.json()
            self.assertTrue(t_body["history_available"])
            self.assertEqual(t_body["series"][0]["date"], "2026-12-24")
            self.assertEqual(t_body["series"][1]["date"], "2026-12-28")
            self.assertEqual(t_body["historical_high"], 5200.0)
            self.assertEqual(t_body["historical_low"], 4600.0)
            self.assertEqual(t_body["price_movement_pct"], 4.17)
            self.assertFalse(t_body["forecast_available"])
            self.assertEqual(t_body["forecast_message"], mis.INSUFFICIENT_FORECAST_MESSAGE)
            self.assertEqual(t_body["forecast_points"], [])

    def test_11_watchlist_crud_refresh_and_farmer_isolation_in_db_mode(self) -> None:
        token_a, _ = _seed_market_farmer(
            self.client, email="m8watchA@example.com", mobile="9876588006", name="Anil Thorat"
        )
        token_b, _ = _seed_market_farmer(
            self.client, email="m8watchB@example.com", mobile="9876588007", name="Meena Gaikwad"
        )

        # Auth required
        self.assertEqual(self.client.get("/api/market/watchlist").status_code, 401)

        # Invalid unit / target_price rejected
        self.assertEqual(
            self.client.post(
                "/api/market/watchlist",
                headers={"Authorization": f"Bearer {token_a}"},
                json={"commodity": "Soybean", "unit": "bag", "target_price": 5000},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/api/market/watchlist",
                headers={"Authorization": f"Bearer {token_a}"},
                json={"commodity": "Soybean", "unit": "quintal", "target_price": 0},
            ).status_code,
            422,
        )

        # Create watchlist item
        r_add = self.client.post(
            "/api/market/watchlist",
            headers={"Authorization": f"Bearer {token_a}"},
            json={
                "commodity": "Soybean",
                "state": "Maharashtra",
                "district": "Nashik",
                "target_price": 5000,
                "unit": "quintal",
                "notes": "Wait for 5000",
            },
        )
        self.assertEqual(r_add.status_code, 200)
        item_id = r_add.json()["item"]["id"]

        # Refresh evaluates live price against target
        async def _watch_get(url, params=None):
            return _MockAsyncResponse(
                200,
                {
                    "records": [
                        {
                            "state": "Maharashtra",
                            "district": "Nashik",
                            "market": "Lasalgaon APMC",
                            "commodity": "Soybean",
                            "modal_price": "5150",
                            "arrival_date": "2026-12-28",
                        }
                    ]
                },
            )

        with self._mock_httpx_get(_watch_get):
            r_list = self.client.get(
                "/api/market/watchlist?refresh=true",
                headers={"Authorization": f"Bearer {token_a}"},
            )
            self.assertEqual(r_list.status_code, 200)
            w_item = r_list.json()["watchlist"][0]
            self.assertTrue(w_item["live_evaluation"]["target_price_reached"])
            self.assertEqual(w_item["live_evaluation"]["delta_from_target"], 150.0)
            self.assertEqual(w_item["live_evaluation"]["delivery_channel"], "in_app_refresh")

        # Farmer B sees empty list and cannot delete Farmer A's item
        self.assertEqual(
            self.client.get("/api/market/watchlist", headers={"Authorization": f"Bearer {token_b}"}).json()["count"],
            0,
        )
        self.assertEqual(
            self.client.delete(
                f"/api/market/watchlist/{item_id}",
                headers={"Authorization": f"Bearer {token_b}"},
            ).status_code,
            404,
        )

        # Farmer A deletes own item
        r_del = self.client.delete(
            f"/api/market/watchlist/{item_id}",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(r_del.status_code, 200)
        self.assertEqual(r_del.json()["count"], 0)

    def test_12_json_fallback_mode_parity_for_watchlist_and_harvest_compare(self) -> None:
        with mock.patch("database.is_database_configured", return_value=False), \
             mock.patch("routers.farmer.is_database_configured", return_value=False), \
             mock.patch("routers.harvest.is_database_configured", return_value=False), \
             mock.patch("routers.market.is_database_configured", return_value=False):
            email = "m8json@example.com"
            farmer_router.save_farmers({
                email: {
                    "id": "farmer_json_8",
                    "name": "Vijay Bhosale",
                    "email": email,
                    "mobile": "9876588099",
                    "password": farmer_router.hash_password("JsonPass2026"),
                    "state": "Maharashtra",
                    "district": "Satara",
                    "farmArea": "5 acres",
                    "totalFarmAcres": 5.0,
                    "plots": [{"id": "plot_j1", "plotName": "Satara Plot", "acres": 5.0}],
                    "allocations": [{
                        "id": "alloc_j1",
                        "cropName": "Soybean",
                        "allocatedAcres": 3.0,
                        "plotId": "plot_j1",
                        "cropStatus": "active",
                    }],
                    "harvestData": {
                        "planners": {},
                        "checklists": {},
                        "farmer_yield_estimates": {},
                        "records": [{
                            "id": "hrec_j1",
                            "allocation_id": "alloc_j1",
                            "plot_id": "plot_j1",
                            "crop_name": "Soybean",
                            "actual_quantity": 20.0,
                            "quantity_unit": "quintals",
                            "quality_grade": "Grade A",
                            "harvest_date": "2026-10-15",
                            "round_number": 1,
                        }],
                    },
                }
            })
            token = farmer_router.issue_auth_token(email)
            hdr = {"Authorization": f"Bearer {token}"}

            add_w = self.client.post(
                "/api/market/watchlist",
                headers=hdr,
                json={"commodity": "Soybean", "target_price": 4900, "unit": "quintal"},
            )
            self.assertEqual(add_w.status_code, 200)
            wid = add_w.json()["item"]["id"]

            list_w = self.client.get("/api/market/watchlist", headers=hdr)
            self.assertEqual(list_w.status_code, 200)
            self.assertEqual(list_w.json()["count"], 1)

            comp_j = self.client.post(
                "/api/market/compare",
                headers=hdr,
                json={
                    "commodity": "Soybean",
                    "harvest_record_id": "hrec_j1",
                    "shared_expenses": {"transport_cost": 1000},
                    "mandis": [{"market": "Satara APMC", "modal_price": 4800, "source_unit": "quintal", "arrival_date": "2026-12-28"}],
                },
            )
            self.assertEqual(comp_j.status_code, 200)
            self.assertEqual(comp_j.json()["comparisons"][0]["net_estimated_realization"], 95000.0)

            del_w = self.client.delete(f"/api/market/watchlist/{wid}", headers=hdr)
            self.assertEqual(del_w.status_code, 200)
            self.assertEqual(del_w.json()["count"], 0)

    def test_13_upstream_headers_timeout_retry_cache_and_soyabean_alias(self) -> None:
        today_str = datetime.now(timezone.utc).date().isoformat()
        seen_client_kwargs = []
        seen_commodities = []
        attempts = {"count": 0}

        class _TransientClient:
            def __init__(self, *args, **kwargs):
                seen_client_kwargs.append(kwargs)

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def get(self, url, params=None):
                attempts["count"] += 1
                seen_commodities.append((params or {}).get("filters[commodity]"))
                if attempts["count"] == 1:
                    return _MockAsyncResponse(503, {})
                if (params or {}).get("filters[commodity]") == "Soybean":
                    return _MockAsyncResponse(200, {"records": []})
                return _MockAsyncResponse(
                    200,
                    {
                        "records": [
                            {
                                "state": "Madhya Pradesh",
                                "district": "Indore",
                                "market": "Indore APMC",
                                "commodity": "Soyabean",
                                "variety": "Yellow",
                                "min_price": "4400",
                                "max_price": "4900",
                                "modal_price": "4700",
                                "arrival_date": today_str,
                            }
                        ]
                    },
                )

        mis.clear_live_market_cache()
        with (
            mock.patch.object(mis, "_ALLOW_MOCKED_CACHE", True),
            mock.patch("services.market_intelligence_service.httpx.AsyncClient", _TransientClient),
        ):
            r1 = self.client.get("/api/market/prices?commodity=Soybean&unit=quintal")
            self.assertEqual(r1.status_code, 200)
            b1 = r1.json()
            self.assertEqual(b1["status"], "ok")
            self.assertFalse(b1["cache_hit"])
            self.assertEqual(b1["records"][0]["market"], "Indore APMC")
            # 1st attempt: 503 on Soybean -> retry -> 200 [] on Soybean -> fallback Soyabean -> 200 record
            self.assertEqual(attempts["count"], 3)
            self.assertEqual(seen_commodities, ["Soybean", "Soybean", "Soyabean"])
            self.assertTrue(len(seen_client_kwargs) >= 1)
            hdrs = seen_client_kwargs[0].get("headers") or {}
            self.assertNotIn("python-httpx", hdrs.get("User-Agent", "").lower())
            self.assertIn("AgroTechAI", hdrs.get("User-Agent", ""))
            timeout_cfg = seen_client_kwargs[0].get("timeout")
            self.assertIsInstance(timeout_cfg, httpx.Timeout)
            self.assertEqual(timeout_cfg.connect, 10.0)
            self.assertEqual(timeout_cfg.read, 20.0)

            # Second request with smaller limit & different unit hits short-TTL cache cleanly (no extra HTTP call)
            before_cache = attempts["count"]
            r2 = self.client.get("/api/market/prices?commodity=Soybean&unit=kg&limit=50")
            self.assertEqual(r2.status_code, 200)
            b2 = r2.json()
            self.assertTrue(b2["cache_hit"])
            self.assertEqual(b2["display_unit"], "kg")
            self.assertEqual(b2["records"][0]["display_modal_price"], 47.0)
            self.assertEqual(attempts["count"], before_cache)

            # Explicit refresh=true bypasses cache
            r3 = self.client.get("/api/market/prices?commodity=Soybean&refresh=true")
            self.assertEqual(r3.status_code, 200)
            self.assertFalse(r3.json()["cache_hit"])
            self.assertGreater(attempts["count"], before_cache)

        # 401 auth error must NOT retry and must NEVER leak the API key
        auth_calls = {"count": 0}

        async def _auth_fail(url, params=None):
            auth_calls["count"] += 1
            req = httpx.Request("GET", f"{mis.MANDI_PRICE_URL}?api-key=super-secret-agmarknet-value")
            resp = httpx.Response(401, request=req)
            raise httpx.HTTPStatusError("401 Unauthorized", request=req, response=resp)

        mis.clear_live_market_cache()
        with self._mock_httpx_get(_auth_fail):
            r_auth = self.client.get("/api/market/prices?commodity=Onion")
            self.assertEqual(r_auth.status_code, 200)
            ba = r_auth.json()
            self.assertEqual(ba["status"], "source_unavailable")
            self.assertEqual(ba["data_quality"].get("upstream_http_status"), 401)
            self.assertEqual(auth_calls["count"], 1)
            self.assertNotIn("super-secret-agmarknet-value", repr(ba))


if __name__ == "__main__":
    unittest.main()
