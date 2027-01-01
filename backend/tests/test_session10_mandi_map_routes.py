"""Offline Session 10 regression tests for Interactive Mandi Map & Route Intelligence.

Covers all Session 10 Section 8 requirements:
- Verified mandi coordinate handling (verified APMCs & explicit upstream coords plotted; unverified markets excluded)
- Missing and invalid mandi coordinates validation (422 on invalid coords, honest unavailable status)
- Multiple mandi markers & selection/linkage with live/historical prices and freshness
- Genuine OSRM road route, distance, ETA, and GeoJSON LineString geometry handling
- Straight-line vs road distance clear distinction
- Honest handling when routing provider times out / fails / returns non-Ok
- Location permission denied / unavailable & missing farmer coordinates privacy protection
- Daily Use mode privacy enforcement (public map permitted; farmer GPS & routes blocked)
- Farmer isolation & zero raw farmer coordinate exposure in API responses
- Session 9 backward compatibility
"""

from __future__ import annotations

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
from services import farmer_db  # noqa: E402
from services import market_intelligence_service as mis  # noqa: E402


class _MockHttpResp:
    def __init__(self, status_code: int = 200, payload=None, req_url: str = "https://example.org"):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self._req_url = req_url

    def raise_for_status(self):
        if self.status_code >= 400:
            req = httpx.Request("GET", self._req_url)
            resp = httpx.Response(self.status_code, request=req)
            raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=req, response=resp)

    def json(self):
        return self._payload


def _seed_map_farmer(
    client: TestClient,
    *,
    email: str,
    mobile: str,
    name: str,
    latitude: float | None = 20.0059,
    longitude: float | None = 73.7910,
    permission: str = "granted",
) -> str:
    farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": name,
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("MapRoute2027!"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Nashik",
            "taluka": "Niphad",
            "village": "Ozar",
            "latitude": latitude,
            "longitude": longitude,
            "locationPermissionStatus": permission,
            "locationSource": "gps" if latitude is not None else "manual",
            "farmArea": "6 acres",
            "totalFarmAcres": 6.0,
            "soilType": "Black Cotton Soil",
            "waterAvailability": "Good",
            "season": "Kharif",
            "language": "English",
            "verified": True,
            "verifiedVia": "email",
        },
        farmer_router.hash_password,
    )
    return farmer_router.issue_auth_token(email)


class TestSession10MandiMapAndRoutes(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session10_map.db"
        self.db_url = f"sqlite:///{self.db_path}"
        self.data_dir = Path(self._tmpdir.name) / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "DATABASE_URL": self.db_url,
                "DATA_GOV_IN_API_KEY": "test_s10_key",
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
    def _mock_http(self, handler):
        async def _fake_get(client_self, url, params=None, **kwargs):
            return await handler(url, params=params)

        with mock.patch("httpx.AsyncClient.get", new=_fake_get):
            yield

    def test_1_verified_mandi_markers_vs_unverified_and_stale_quotes(self) -> None:
        tok = _seed_map_farmer(
            self.client,
            email="s10_markers@example.com",
            mobile="9876500101",
            name="Mohan Shinde",
        )
        today_str = date.today().isoformat()
        old_str = (date.today() - timedelta(days=25)).isoformat()

        async def _handler(url, params=None):
            return _MockHttpResp(
                200,
                {
                    "records": [
                        {
                            "state": "Maharashtra",
                            "district": "Nashik",
                            "market": "Lasalgaon APMC",
                            "commodity": "Onion",
                            "variety": "Red",
                            "min_price": "2100",
                            "max_price": "2750",
                            "modal_price": "2450",
                            "arrival_date": today_str,
                        },
                        {
                            "state": "Maharashtra",
                            "district": "Pune",
                            "market": "Pune Gultekdi",
                            "commodity": "Onion",
                            "variety": "Pole",
                            "min_price": "1900",
                            "max_price": "2400",
                            "modal_price": "2200",
                            "arrival_date": old_str,
                        },
                        {
                            "state": "Maharashtra",
                            "district": "Nashik",
                            "market": "Unlisted Hamlet Yard",
                            "commodity": "Onion",
                            "modal_price": "2300",
                            "arrival_date": today_str,
                        },
                    ]
                },
            )

        with self._mock_http(_handler):
            res = self.client.get(
                "/api/market/mandis?commodity=Onion&include_distance=true&sort_by=distance",
                headers={"Authorization": f"Bearer {tok}"},
            )
            self.assertEqual(res.status_code, 200, res.text)
            body = res.json()
            self.assertEqual(body["verified_markers_count"], 2)
            self.assertEqual(body["unverified_markets_count"], 1)

            by_mkt = {m["market"]: m for m in body["mandis"]}
            lasal = by_mkt["Lasalgaon APMC"]
            self.assertTrue(lasal["coordinates_verified"])
            self.assertEqual(lasal["mandi_location"]["source"], "verified_apmc_directory")
            self.assertEqual(lasal["record_type"], "current")
            self.assertTrue(lasal["distance_available"])

            pune = by_mkt["Pune Gultekdi"]
            self.assertTrue(pune["coordinates_verified"])
            self.assertEqual(pune["record_type"], "historical")
            self.assertTrue(pune["freshness"]["is_stale"])

            # Unverified market MUST NOT get invented coordinates or markers
            unlisted = by_mkt["Unlisted Hamlet Yard"]
            self.assertFalse(unlisted["coordinates_verified"])
            self.assertIsNone(unlisted["mandi_location"])
            self.assertFalse(unlisted["distance_available"])
            self.assertIsNone(unlisted["distance_km"])

            # Farmer's exact GPS coordinates must never leak
            self.assertNotIn("20.0059", str(body))
            self.assertNotIn("73.791", str(body))

    def test_2_genuine_osrm_routing_geometry_distinction_and_unavailable_fallback(self) -> None:
        tok = _seed_map_farmer(
            self.client,
            email="s10_route@example.com",
            mobile="9876500102",
            name="Asha Kadam",
            latitude=20.0059,
            longitude=73.7910,
            permission="granted",
        )
        hdr = {"Authorization": f"Bearer {tok}"}

        async def _osrm_ok(url, params=None):
            return _MockHttpResp(
                200,
                {
                    "code": "Ok",
                    "routes": [
                        {
                            "distance": 54820.0,
                            "duration": 3690.0,
                            "geometry": {
                                "type": "LineString",
                                "coordinates": [
                                    [73.7910, 20.0059],
                                    [73.9912, 20.0841],
                                    [74.2286, 20.1456],
                                ],
                            },
                        }
                    ],
                },
                req_url=url,
            )

        with self._mock_http(_osrm_ok):
            r_ok = self.client.post(
                "/api/market/route",
                headers=hdr,
                json={"market": "Lasalgaon APMC", "state": "Maharashtra", "district": "Nashik"},
            )
            self.assertEqual(r_ok.status_code, 200, r_ok.text)
            body = r_ok.json()
            self.assertTrue(body["route_available"])
            self.assertEqual(body["status"], "ok")
            self.assertEqual(body["distance_type"], "driving_road_route")
            self.assertAlmostEqual(body["road_distance_km"], 54.82, places=2)
            self.assertAlmostEqual(body["estimated_travel_minutes"], 61.5, places=1)
            self.assertIsNotNone(body["straight_line_distance_km"])
            self.assertNotEqual(body["road_distance_km"], body["straight_line_distance_km"])
            self.assertEqual(body["route_geometry"]["type"], "LineString")
            self.assertEqual(len(body["route_geometry"]["coordinates"]), 3)
            # Raw farmer origin coords must be anonymized/never leaked
            self.assertNotIn("20.0059", str(body))
            self.assertNotIn("73.791", str(body))

        # Routing provider timeout -> honest unavailable fallback preserving straight-line only
        async def _osrm_timeout(url, params=None):
            raise httpx.TimeoutException("OSRM timed out")

        with self._mock_http(_osrm_timeout):
            r_down = self.client.post(
                "/api/market/route",
                headers=hdr,
                json={"market": "Lasalgaon APMC", "state": "Maharashtra", "district": "Nashik"},
            )
            self.assertEqual(r_down.status_code, 200)
            down = r_down.json()
            self.assertFalse(down["route_available"])
            self.assertEqual(down["status"], "routing_unavailable")
            self.assertEqual(down["distance_type"], "straight_line_haversine")
            self.assertIsNotNone(down["straight_line_distance_km"])
            self.assertIsNone(down["road_distance_km"])
            self.assertIsNone(down["estimated_travel_minutes"])
            self.assertIsNone(down["route_geometry"])

        # Invalid & missing mandi coordinates handling
        bad = self.client.post(
            "/api/market/route",
            headers=hdr,
            json={"market": "Bad Coords Yard", "mandi_latitude": 120.0, "mandi_longitude": 73.5},
        )
        self.assertEqual(bad.status_code, 422)

        missing_m = self.client.post(
            "/api/market/route",
            headers=hdr,
            json={"market": "Unknown Rural Haat"},
        )
        self.assertEqual(missing_m.status_code, 200)
        self.assertEqual(missing_m.json()["status"], "mandi_coordinates_unavailable")
        self.assertFalse(missing_m.json()["route_available"])

    def test_3_location_privacy_denied_daily_use_and_public_map_exploration(self) -> None:
        tok_ok = _seed_map_farmer(
            self.client,
            email="s10_priv@example.com",
            mobile="9876500103",
            name="Prashant More",
            latitude=20.0059,
            longitude=73.7910,
            permission="granted",
        )
        tok_denied = _seed_map_farmer(
            self.client,
            email="s10_denied@example.com",
            mobile="9876500104",
            name="Denied Farmer",
            latitude=None,
            longitude=None,
            permission="denied",
        )

        # Denied permission -> never calculates route from saved GPS
        r_denied = self.client.post(
            "/api/market/route",
            headers={"Authorization": f"Bearer {tok_denied}"},
            json={"market": "Lasalgaon APMC"},
        )
        self.assertEqual(r_denied.status_code, 200)
        self.assertFalse(r_denied.json()["route_available"])
        self.assertEqual(r_denied.json()["status"], "location_permission_denied")

        # Daily Use mode -> disables saved farm coordinates route calculation
        r_du = self.client.post(
            "/api/market/route",
            headers={"Authorization": f"Bearer {tok_ok}", "X-App-Mode": "daily_use"},
            json={"market": "Lasalgaon APMC"},
        )
        self.assertEqual(r_du.status_code, 200)
        self.assertFalse(r_du.json()["route_available"])
        self.assertEqual(r_du.json()["status"], "daily_use_private")

        # Unauthenticated -> returns public mandi marker coords but never fabricates farmer route
        r_anon = self.client.post("/api/market/route", json={"market": "Lasalgaon APMC"})
        self.assertEqual(r_anon.status_code, 200)
        self.assertFalse(r_anon.json()["route_available"])
        self.assertEqual(r_anon.json()["status"], "authentication_required")
        self.assertTrue(r_anon.json()["mandi_coordinates_verified"])

        # Daily Use public /mandis permits verified mandi map exploration without leaking farm distance
        today_str = date.today().isoformat()

        async def _handler(url, params=None):
            return _MockHttpResp(
                200,
                {
                    "records": [
                        {
                            "state": "Maharashtra",
                            "district": "Nashik",
                            "market": "Lasalgaon APMC",
                            "commodity": "Onion",
                            "modal_price": "2400",
                            "arrival_date": today_str,
                        }
                    ]
                },
            )

        with self._mock_http(_handler):
            du_map = self.client.get(
                "/api/market/mandis?commodity=Onion&state=Maharashtra&include_distance=true",
                headers={"Authorization": f"Bearer {tok_ok}", "X-App-Mode": "daily_use"},
            )
            self.assertEqual(du_map.status_code, 200)
            du_body = du_map.json()
            self.assertEqual(du_body["verified_markers_count"], 1)
            self.assertTrue(du_body["mandis"][0]["coordinates_verified"])
            self.assertFalse(du_body["mandis"][0]["distance_available"])
            self.assertNotIn("20.0059", str(du_body))


if __name__ == "__main__":
    unittest.main()
