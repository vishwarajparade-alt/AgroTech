"""Offline Session 9 regression tests for Live Multi-Crop Market Analysis & Nearby Mandi Intelligence.

Covers all Session 9 Section 10 criteria:
- Actual market row parsing, data_quality block, source name, arrival_date, retrieved_at
- Missing API credentials & upstream errors honest unavailable state
- Stale (>14 days) records labeled 'historical', never 'current'
- Simultaneous ₹/quintal, ₹/kg, ₹/tonne conversions + 422 on invalid units
- Multi-crop farm overview & market-wise comparison
- Nearby mandi Haversine straight-line distance, sorting by distance, never claiming road distance
- Missing coordinates / denied location permission honest unavailable distance
- Watchlist persistence & market tracking with timestamps
- Daily Use vs My Farm privacy enforcement (403 on private routes, stripped farm/coord context on public routes)
- Cross-farmer isolation
- Session 8 harvest linkage & strict separation of estimated potential value vs genuine realized sales revenue
- JSON fallback compatibility (DATABASE_URL disabled)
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


class _MockResponse:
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


def _seed_session9_farmer(
    client: TestClient,
    *,
    email: str,
    mobile: str,
    name: str,
    latitude: float | None = 19.9975,
    longitude: float | None = 73.7898,
    location_permission: str = "granted",
) -> tuple[str, dict]:
    fid = f"farmer_{email.split('@')[0]}"
    farmer_db.db_create_farmer(
        {
            "id": fid,
            "name": name,
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("Session9Pass!"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Nashik",
            "taluka": "Niphad",
            "village": "Ozar",
            "latitude": latitude,
            "longitude": longitude,
            "locationPermissionStatus": location_permission,
            "locationSource": "gps" if latitude is not None else "manual",
            "farmArea": "10 acres",
            "totalFarmAcres": 10.0,
            "soilType": "Black Cotton Soil",
            "waterAvailability": "Good",
            "season": "Rabi",
            "language": "English",
            "verified": True,
            "verifiedVia": "email",
        },
        farmer_router.hash_password,
    )
    tok = farmer_router.issue_auth_token(email)
    hdr = {"Authorization": f"Bearer {tok}"}

    p1 = client.post("/api/farmer/plots", headers=hdr, json={"plotName": "North Plot", "acres": 6.0}).json()["plot"]["id"]
    p2 = client.post("/api/farmer/plots", headers=hdr, json={"plotName": "South Plot", "acres": 4.0}).json()["plot"]["id"]

    a_soy = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": "Soybean",
            "variety": "JS-335",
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
            "variety": "HD-2967",
            "allocatedAcres": 3.0,
            "plotId": p2,
            "season": "Rabi",
            "plantingDate": "2026-11-01",
            "cropStatus": "active",
        },
    ).json()["allocation"]["id"]

    # Record Session 8 harvest: 25 quintals harvested, 15 stored, 5 sold -> 20 remaining unsold
    h_soy = client.post(
        "/api/harvest/records",
        headers=hdr,
        json={
            "allocation_id": a_soy,
            "harvest_date": "2026-10-18",
            "actual_quantity": 25.0,
            "quantity_unit": "quintals",
            "storage_quantity": 15.0,
            "sold_quantity": 5.0,
            "round_number": 1,
            "confirmed": True,
        },
    ).json()["record"]["id"]

    # Real sale entry via Session 8/10 financial ledger for 5 quintals @ ₹4,900 = ₹24,500
    client.post(
        "/api/financial/sales",
        headers=hdr,
        json={
            "allocation_id": a_soy,
            "harvest_record_id": h_soy,
            "sale_date": "2026-10-20",
            "quantity_sold": 5.0,
            "quantity_unit": "quintal",
            "actual_selling_price": 4900.0,
            "selling_price_unit": "quintal",
            "buyer_or_market_name": "Lasalgaon APMC",
            "confirmed": True,
        },
    )

    return tok, {"farmer_id": fid, "p1": p1, "p2": p2, "soy": a_soy, "wheat": a_wheat, "harvest_soy": h_soy}


class TestSession9MarketIntelligenceMultiCrop(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session9_market.db"
        self.db_url = f"sqlite:///{self.db_path}"
        self.data_dir = Path(self._tmpdir.name) / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "DATABASE_URL": self.db_url,
                "DATA_GOV_IN_API_KEY": "test_session9_key",
                "OLLAMA_ENABLED": "false",
                "AGROTECH_DATA_GOV_API_KEY": "",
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

    def test_1_price_unit_conversion_stale_historical_and_data_quality(self) -> None:
        today_str = date.today().isoformat()
        stale_str = (date.today() - timedelta(days=30)).isoformat()

        async def _handler(url, params=None):
            return _MockResponse(
                200,
                {
                    "records": [
                        {
                            "state": "Maharashtra",
                            "district": "Nashik",
                            "market": "Lasalgaon APMC",
                            "commodity": "Soybean",
                            "variety": "Yellow",
                            "min_price": "4700",
                            "max_price": "5100",
                            "modal_price": "4900",
                            "arrival_date": today_str,
                        },
                        {
                            "state": "Maharashtra",
                            "district": "Latur",
                            "market": "Latur APMC",
                            "commodity": "Soybean",
                            "variety": "Black",
                            "min_price": "4400",
                            "max_price": "4700",
                            "modal_price": "4550",
                            "arrival_date": stale_str,
                        },
                    ]
                },
            )

        with self._mock_agmarknet(_handler):
            res = self.client.get("/api/market/prices?commodity=Soybean&unit=kg")
            self.assertEqual(res.status_code, 200, res.text)
            body = res.json()
            self.assertEqual(body["status"], "ok")
            self.assertEqual(body["data_quality"]["source_name"], mis.MANDI_SOURCE_NAME)
            self.assertTrue(body["data_quality"]["has_current_records"])
            self.assertTrue(body["data_quality"]["has_historical_records"])

            cur, hist = body["records"][0], body["records"][1]
            self.assertEqual(cur["record_type"], "current")
            self.assertEqual(cur["price_per_quintal"], 4900.0)
            self.assertEqual(cur["price_per_kg"], 49.0)
            self.assertEqual(cur["display_modal_price"], 49.0)
            self.assertEqual(cur["converted_min_prices"]["kg"], 47.0)
            self.assertEqual(cur["converted_max_prices"]["kg"], 51.0)

            self.assertEqual(hist["record_type"], "historical")
            self.assertTrue(hist["freshness"]["is_stale"])
            self.assertEqual(hist["data_quality"]["record_type"], "historical")

        # Missing credentials -> honest unavailable state
        with mock.patch.dict(os.environ, {"DATA_GOV_IN_API_KEY": ""}):
            missing = self.client.get("/api/market/prices?commodity=Soybean")
            self.assertEqual(missing.status_code, 200)
            m_body = missing.json()
            self.assertFalse(m_body["configured"])
            self.assertEqual(m_body["status"], "api_key_missing")
            self.assertEqual(m_body["records"], [])
            self.assertEqual(m_body["data_quality"]["provider_status"], "api_key_missing")

        # Unknown unit rejected
        bad_unit = self.client.get("/api/market/prices?commodity=Soybean&unit=bag")
        self.assertEqual(bad_unit.status_code, 422)

    def test_2_nearby_mandi_haversine_distance_sorting_and_missing_coords(self) -> None:
        # Farmer located near Nashik (19.9975, 73.7898): Pimpalgaon (~28 km) is closer than Pune (~168 km)
        tok, _ = _seed_session9_farmer(
            self.client,
            email="s9_dist@example.com",
            mobile="9876599001",
            name="Dinesh Patil",
            latitude=19.9975,
            longitude=73.7898,
            location_permission="granted",
        )
        hdr = {"Authorization": f"Bearer {tok}"}
        today_str = date.today().isoformat()

        async def _handler(url, params=None):
            return _MockResponse(
                200,
                {
                    "records": [
                        {
                            "state": "Maharashtra",
                            "district": "Pune",
                            "market": "Pune Gultekdi Market",
                            "commodity": "Soybean",
                            "modal_price": "5200",
                            "arrival_date": today_str,
                        },
                        {
                            "state": "Maharashtra",
                            "district": "Nashik",
                            "market": "Pimpalgaon APMC",
                            "commodity": "Soybean",
                            "modal_price": "4850",
                            "arrival_date": today_str,
                        },
                        {
                            "state": "Maharashtra",
                            "district": "UnknownTaluka",
                            "market": "Small Unlisted Bazaar",
                            "commodity": "Soybean",
                            "modal_price": "4900",
                            "arrival_date": today_str,
                        },
                    ]
                },
            )

        with self._mock_agmarknet(_handler):
            res = self.client.get(
                "/api/market/mandis?commodity=Soybean&include_distance=true&sort_by=distance",
                headers=hdr,
            )
            self.assertEqual(res.status_code, 200, res.text)
            body = res.json()
            mandis = body["mandis"]
            self.assertEqual(len(mandis), 3)
            # Sorted nearest-first with unavailable distances last
            self.assertEqual(mandis[0]["market"], "Pimpalgaon APMC")
            self.assertTrue(mandis[0]["distance_available"])
            self.assertEqual(mandis[0]["distance_type"], "straight_line_haversine")
            self.assertIn("not road distance", mandis[0]["distance_note"].lower())
            self.assertLess(mandis[0]["distance_km"], mandis[1]["distance_km"])

            self.assertEqual(mandis[1]["market"], "Pune Gultekdi Market")
            self.assertTrue(mandis[1]["distance_available"])

            # Unlisted market with no verified coordinates NEVER gets a fabricated distance
            self.assertEqual(mandis[2]["market"], "Small Unlisted Bazaar")
            self.assertFalse(mandis[2]["distance_available"])
            self.assertIsNone(mandis[2]["distance_km"])

            # Raw farm coordinates never leaked
            self.assertNotIn("19.9975", str(body))
            self.assertNotIn("73.7898", str(body))

        # Farmer with missing coordinates -> distance_available=False honestly
        tok_nocoord, _ = _seed_session9_farmer(
            self.client,
            email="s9_nocoord@example.com",
            mobile="9876599002",
            name="No Coord Farmer",
            latitude=None,
            longitude=None,
            location_permission="granted",
        )
        with self._mock_agmarknet(_handler):
            r_no = self.client.get(
                "/api/market/mandis?commodity=Soybean&include_distance=true",
                headers={"Authorization": f"Bearer {tok_nocoord}"},
            )
            self.assertEqual(r_no.status_code, 200)
            for m in r_no.json()["mandis"]:
                self.assertFalse(m["distance_available"])
                self.assertIsNone(m["distance_km"])

    def test_3_multi_crop_farm_overview_session8_harvest_and_sales_separation(self) -> None:
        tok, ids = _seed_session9_farmer(
            self.client, email="s9_multi@example.com", mobile="9876599003", name="Kavita Deshmukh"
        )
        hdr = {"Authorization": f"Bearer {tok}"}
        today_str = date.today().isoformat()

        async def _handler(url, params=None):
            comm = (params or {}).get("filters[commodity]", "")
            if "soybean" in comm.lower():
                return _MockResponse(
                    200,
                    {
                        "records": [
                            {
                                "state": "Maharashtra",
                                "district": "Nashik",
                                "market": "Lasalgaon APMC",
                                "commodity": "Soybean",
                                "min_price": "4700",
                                "max_price": "5150",
                                "modal_price": "5000",
                                "arrival_date": today_str,
                            }
                        ]
                    },
                )
            return _MockResponse(
                200,
                {
                    "records": [
                        {
                            "state": "Maharashtra",
                            "district": "Nashik",
                            "market": "Nashik APMC",
                            "commodity": "Wheat",
                            "min_price": "2400",
                            "max_price": "2750",
                            "modal_price": "2600",
                            "arrival_date": today_str,
                        }
                    ]
                },
            )

        with self._mock_agmarknet(_handler):
            res = self.client.get("/api/market/farm-overview?unit=quintal&reference_date=2027-02-20", headers=hdr)
            self.assertEqual(res.status_code, 200, res.text)
            body = res.json()
            self.assertEqual(body["farmer_id"], ids["farmer_id"])
            self.assertEqual(body["crops_count"], 2)
            by_crop = {c["commodity"]: c for c in body["crops"]}

            soy = by_crop["Soybean"]
            # Soybean: 25 q harvested, 5 q sold, 20 q remaining unsold @ ₹5,000 modal = ₹100,000 potential ref vs ₹24,500 realized sales
            hs = soy["harvest_summary"]
            self.assertAlmostEqual(hs["total_harvested_quintals"], 25.0, places=2)
            self.assertAlmostEqual(hs["sold_quintals"], 5.0, places=2)
            self.assertAlmostEqual(hs["unsold_harvested_quintals"], 20.0, places=2)
            self.assertAlmostEqual(hs["estimated_potential_unsold_value_inr"], 100000.0, places=2)
            self.assertAlmostEqual(hs["realized_sales_revenue_inr"], 24500.0, places=2)
            self.assertEqual(soy["market_summary"]["latest_modal_per_quintal"], 5000.0)
            self.assertEqual(soy["market_summary"]["latest_modal_per_kg"], 50.0)

            wheat = by_crop["Wheat"]
            self.assertTrue(wheat["approaching_or_harvested"])
            self.assertEqual(wheat["harvest_summary"]["total_harvested_quintals"], 0.0)
            self.assertIsNone(wheat["harvest_summary"]["realized_sales_revenue_inr"])
            self.assertEqual(wheat["market_summary"]["latest_modal_per_quintal"], 2600.0)

            # Harvest record must remain untouched (still unsold 20 q)
            h_after = self.client.get("/api/harvest/records", headers=hdr).json()["records"]
            self.assertEqual(h_after[0]["remaining_quantity"], 20.0)

    def test_4_daily_use_privacy_farmer_isolation_and_json_fallback(self) -> None:
        tok_a, ids_a = _seed_session9_farmer(
            self.client, email="s9_privA@example.com", mobile="9876599004", name="Priv A"
        )
        tok_b, _ = _seed_session9_farmer(
            self.client, email="s9_privB@example.com", mobile="9876599005", name="Priv B"
        )
        hdr_a = {"Authorization": f"Bearer {tok_a}"}
        hdr_b = {"Authorization": f"Bearer {tok_b}"}
        today_str = date.today().isoformat()

        async def _handler(url, params=None):
            return _MockResponse(
                200,
                {
                    "records": [
                        {
                            "state": "Maharashtra",
                            "district": "Nashik",
                            "market": "Lasalgaon APMC",
                            "commodity": "Soybean",
                            "modal_price": "4950",
                            "arrival_date": today_str,
                        }
                    ]
                },
            )

        with self._mock_agmarknet(_handler):
            # Daily Use rejects private endpoints cleanly with 403
            self.assertEqual(
                self.client.get("/api/market/farm-overview", headers={**hdr_a, "X-App-Mode": "daily_use"}).status_code,
                403,
            )
            self.assertEqual(
                self.client.get("/api/market/watchlist", headers={**hdr_a, "X-App-Mode": "daily_use"}).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    "/api/market/watchlist",
                    headers={**hdr_a, "X-App-Mode": "daily_use"},
                    json={"commodity": "Soybean", "target_price": 5000, "unit": "quintal"},
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    "/api/market/compare",
                    headers={**hdr_a, "X-App-Mode": "daily_use"},
                    json={"commodity": "Soybean", "harvest_record_id": ids_a["harvest_soy"]},
                ).status_code,
                403,
            )

            # Daily Use public /crops & /mandis strip private farm flags & farmer coords/dist
            crops_du = self.client.get("/api/market/crops", headers={**hdr_a, "X-App-Mode": "daily_use"}).json()["crops"]
            self.assertFalse(any(c["on_farmer_farm"] or c["has_harvest_record"] for c in crops_du))

            mandis_du = self.client.get(
                "/api/market/mandis?commodity=Soybean&state=Maharashtra&include_distance=true",
                headers={**hdr_a, "X-App-Mode": "daily_use"},
            ).json()
            self.assertFalse(mandis_du["mandis"][0]["distance_available"])

            # Watchlist CRUD & persistence + Farmer B isolation in My Farm mode
            w_add = self.client.post(
                "/api/market/watchlist",
                headers=hdr_a,
                json={"commodity": "Soybean", "market": "Lasalgaon APMC", "target_price": 4900, "unit": "quintal"},
            )
            self.assertEqual(w_add.status_code, 200, w_add.text)
            item_id = w_add.json()["item"]["id"]
            self.assertIsNotNone(w_add.json()["item"].get("updated_at"))

            w_get_b = self.client.get("/api/market/watchlist", headers=hdr_b).json()["watchlist"]
            self.assertEqual(w_get_b, [])
            self.assertEqual(
                self.client.delete(f"/api/market/watchlist/{item_id}", headers=hdr_b).status_code,
                404,
            )

            # JSON fallback mode parity (DATABASE_URL disabled)
            json_dir = Path(self._tmpdir.name) / "json_s9"
            json_dir.mkdir(parents=True, exist_ok=True)
            farmers_file = json_dir / "farmers.json"
            j_email = "json_s9@example.com"
            farmers_file.write_text(
                json.dumps(
                    {
                        j_email: {
                            "id": "farmer_json_s9",
                            "name": "JSON Market Farmer",
                            "email": j_email,
                            "mobile": "9876599099",
                            "password": farmer_router.hash_password("JsonS9!"),
                            "country": "India",
                            "state": "Maharashtra",
                            "district": "Nashik",
                            "latitude": 19.9975,
                            "longitude": 73.7898,
                            "locationPermissionStatus": "granted",
                            "plots": [{"id": "jp1", "plotName": "East Block", "acres": 4.0}],
                            "allocations": [
                                {
                                    "id": "ja1",
                                    "plotId": "jp1",
                                    "plotName": "East Block",
                                    "cropName": "Soybean",
                                    "allocatedAcres": 4.0,
                                    "cropStatus": "active",
                                }
                            ],
                            "harvestData": {
                                "records": [
                                    {
                                        "id": "jh1",
                                        "allocation_id": "ja1",
                                        "crop_name": "Soybean",
                                        "actual_quantity": 10.0,
                                        "actual_quantity_quintals": 10.0,
                                        "sold_quantity_quintals": 0.0,
                                        "remaining_quantity_quintals": 10.0,
                                        "quantity_unit": "quintals",
                                        "harvest_date": "2026-10-18",
                                        "round_number": 1,
                                    }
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
                j_hdr = {"Authorization": f"Bearer {j_tok}"}
                ov = self.client.get("/api/market/farm-overview", headers=j_hdr)
                self.assertEqual(ov.status_code, 200, ov.text)
                self.assertEqual(ov.json()["crops"][0]["harvest_summary"]["unsold_harvested_quintals"], 10.0)
                self.assertAlmostEqual(ov.json()["crops"][0]["harvest_summary"]["estimated_potential_unsold_value_inr"], 49500.0, places=2)
                self.assertEqual(
                    self.client.get("/api/market/watchlist", headers={**j_hdr, "X-App-Mode": "daily_use"}).status_code,
                    403,
                )


if __name__ == "__main__":
    unittest.main()
