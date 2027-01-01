"""Offline Session 8 regression tests for Crop-Specific Harvest Planner & Actual Harvest Lifecycle.

Covers:
1. Farmer-entered expected_harvest_date provenance vs catalog-estimated maturity window + multi-plot independence + explicit farmer_id/planning_notes.
2. Decimal-accurate quantity conversion, storage_quantity + sold_quantity <= harvested validation (422), and no auto-selling assumption.
3. Multi-round harvest tracking, cumulative stored/sold/remaining totals, and client_request_id + date/round duplicate prevention (409).
4. Genuine financial linkage from recorded crop sales (/api/financial/sales) without fabricating prices or revenue.
5. Session 4 crop change integration: preserves historical harvest records as prior-crop history, prevents silent transfer to new crop, flags review_required & cropChangeNotices.
6. Daily Use mode privacy enforcement (403 on private endpoints, 200 on general guide), cross-farmer isolation, and JSON fallback parity.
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
from routers import harvest as harvest_router  # noqa: E402
from services import disease_health_service  # noqa: E402
from services import farmer_db  # noqa: E402


def _seed_farmer(client: TestClient, *, email: str, mobile: str, name: str) -> tuple[str, str, dict]:
    farmer_id = f"farmer_{email.split('@')[0]}"
    farmer_db.db_create_farmer(
        {
            "id": farmer_id,
            "name": name,
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("HarvestS8Pass!"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Nashik",
            "taluka": "Niphad",
            "village": "Ozar",
            "farmArea": "10 acres",
            "totalFarmAcres": 10.0,
            "soilType": "Black Cotton Soil",
            "waterAvailability": "Good",
            "irrigationFacilities": "Drip Irrigation",
            "season": "Rabi",
            "language": "English",
            "verified": True,
            "verifiedVia": "email",
        },
        farmer_router.hash_password,
    )
    token = farmer_router.issue_auth_token(email)
    hdr = {"Authorization": f"Bearer {token}"}
    p1 = client.post("/api/farmer/plots", headers=hdr, json={"plotName": "East Block", "acres": 5.0}).json()["plot"]["id"]
    p2 = client.post("/api/farmer/plots", headers=hdr, json={"plotName": "West Shed Plot", "acres": 5.0}).json()["plot"]["id"]

    a_wheat = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": "Wheat",
            "variety": "HD-2967",
            "allocatedAcres": 4.0,
            "plotId": p1,
            "season": "Rabi",
            "plantingDate": "2026-11-01",
            "currentGrowthStage": "Dough Stage",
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
            "season": "Rabi",
            "plantingDate": "2026-10-05",
            "currentGrowthStage": "Fruiting",
            "cropStatus": "active",
        },
    ).json()["allocation"]["id"]

    a_custom = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": "Heirloom Amaranth",
            "allocatedAcres": 1.0,
            "plotId": p2,
            "season": "Rabi",
            "cropStatus": "active",
        },
    ).json()["allocation"]["id"]

    return farmer_id, token, {"p1": p1, "p2": p2, "wheat": a_wheat, "tomato": a_tomato, "custom": a_custom}


class TestSession8HarvestLifecycle(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session8.db"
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
        db_mod.reset_engine_cache()
        self._data_dir_patch.stop()
        self._env_patch.stop()
        self._tmpdir.cleanup()

    def test_1_farmer_expected_harvest_date_vs_catalog_estimate_and_plot_fields(self) -> None:
        farmer_id, token, ids = _seed_farmer(
            self.client, email="s8_one@example.com", mobile="9876588001", name="Ramesh Kale"
        )
        hdr = {"Authorization": f"Bearer {token}"}

        res = self.client.get("/api/harvest/planners?reference_date=2027-02-15", headers=hdr)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["farmer_id"], farmer_id)
        planners = {p["allocation_id"]: p for p in body["planners"]}

        wheat = planners[ids["wheat"]]
        self.assertEqual(wheat["farmer_id"], farmer_id)
        self.assertEqual(wheat["plot_id"], ids["p1"])
        self.assertEqual(wheat["harvest_window"]["expected_date_provenance"], "verified_catalog_estimate")
        self.assertIsNone(wheat["harvest_window"]["farmer_expected_harvest_date"])

        # Custom crop without sowing date or target does not fabricate dates
        custom = planners[ids["custom"]]
        self.assertEqual(custom["harvest_window"]["expected_date_provenance"], "unavailable")
        self.assertIsNone(custom["harvest_window"]["expected_window_start"])

        # Save explicit farmer expected_harvest_date and notes on Wheat
        upd = self.client.put(
            f"/api/harvest/planners/{ids['wheat']}",
            headers=hdr,
            json={
                "expected_harvest_date": "2027-03-18",
                "notes": "Monitor grain moisture below 14% before combine entry.",
                "confirmed": True,
            },
        )
        self.assertEqual(upd.status_code, 200, upd.text)
        upd_wheat = next(p for p in upd.json()["planners"] if p["allocation_id"] == ids["wheat"])
        self.assertEqual(upd_wheat["harvest_window"]["farmer_expected_harvest_date"], "2027-03-18")
        self.assertEqual(upd_wheat["harvest_window"]["expected_date_provenance"], "farmer_entered")
        self.assertEqual(upd_wheat["planning_notes"], "Monitor grain moisture below 14% before combine entry.")

    def test_2_decimal_storage_sold_remaining_and_validation(self) -> None:
        _, token, ids = _seed_farmer(
            self.client, email="s8_two@example.com", mobile="9876588002", name="Sunita More"
        )
        hdr = {"Authorization": f"Bearer {token}"}

        # Reject stored + sold > harvested (422)
        bad = self.client.post(
            "/api/harvest/records",
            headers=hdr,
            json={
                "allocation_id": ids["wheat"],
                "harvest_date": "2027-03-20",
                "actual_quantity": 25.0,
                "quantity_unit": "quintals",
                "storage_quantity": 18.0,
                "sold_quantity": 8.0,
                "round_number": 1,
                "confirmed": True,
            },
        )
        self.assertEqual(bad.status_code, 422, bad.text)

        # Valid Decimal record: 2.345 tonnes -> 23.45 quintals, stored=1.500 t (15.0 q), sold=0.500 t (5.0 q)
        ok = self.client.post(
            "/api/harvest/records",
            headers=hdr,
            json={
                "allocation_id": ids["wheat"],
                "harvest_date": "2027-03-20",
                "actual_quantity": 2.345,
                "quantity_unit": "tonnes",
                "quality_grade": "Grade A",
                "damaged_quantity": 0.045,
                "wastage_quantity": 0.025,
                "storage_quantity": 1.5,
                "sold_quantity": 0.5,
                "round_number": 1,
                "notes": "Dry lot bagged cleanly.",
                "confirmed": True,
            },
        )
        self.assertEqual(ok.status_code, 201, ok.text)
        rec = ok.json()["record"]
        self.assertAlmostEqual(rec["actual_quantity_quintals"], 23.45, places=3)
        self.assertAlmostEqual(rec["storage_quantity_quintals"], 15.0, places=3)
        self.assertAlmostEqual(rec["sold_quantity_quintals"], 5.0, places=3)
        self.assertAlmostEqual(rec["remaining_quantity_quintals"], 18.45, places=3)
        self.assertAlmostEqual(rec["unallocated_quantity_quintals"], 3.45, places=3)

        # Harvest with sold_quantity=0 stays unsold (never auto-marked sold)
        unsold = self.client.post(
            "/api/harvest/records",
            headers=hdr,
            json={
                "allocation_id": ids["tomato"],
                "harvest_date": "2027-01-10",
                "actual_quantity": 12.5,
                "quantity_unit": "quintals",
                "storage_quantity": 10.0,
                "sold_quantity": 0.0,
                "round_number": 1,
                "confirmed": True,
            },
        )
        self.assertEqual(unsold.status_code, 201, unsold.text)
        t_rec = unsold.json()["record"]
        self.assertEqual(t_rec["sold_quantity"], 0.0)
        self.assertEqual(t_rec["remaining_quantity"], 12.5)

    def test_3_multi_round_cumulative_rollups_and_duplicate_idempotency(self) -> None:
        _, token, ids = _seed_farmer(
            self.client, email="s8_three@example.com", mobile="9876588003", name="Vikas Pawar"
        )
        hdr = {"Authorization": f"Bearer {token}"}

        r1 = self.client.post(
            "/api/harvest/records",
            headers=hdr,
            json={
                "allocation_id": ids["tomato"],
                "harvest_date": "2027-01-05",
                "actual_quantity": 8.0,
                "quantity_unit": "quintals",
                "storage_quantity": 3.0,
                "sold_quantity": 5.0,
                "round_number": 1,
                "client_request_id": "req-tom-round1",
                "confirmed": True,
            },
        )
        self.assertEqual(r1.status_code, 201, r1.text)

        # Duplicate client_request_id rejected (409)
        dup_id = self.client.post(
            "/api/harvest/records",
            headers=hdr,
            json={
                "allocation_id": ids["tomato"],
                "harvest_date": "2027-01-06",
                "actual_quantity": 4.0,
                "quantity_unit": "quintals",
                "round_number": 9,
                "client_request_id": "req-tom-round1",
                "confirmed": True,
            },
        )
        self.assertEqual(dup_id.status_code, 409)

        # Round 2 adds cleanly
        r2 = self.client.post(
            "/api/harvest/records",
            headers=hdr,
            json={
                "allocation_id": ids["tomato"],
                "harvest_date": "2027-01-12",
                "actual_quantity": 10.25,
                "quantity_unit": "quintals",
                "storage_quantity": 7.0,
                "sold_quantity": 2.25,
                "round_number": 2,
                "client_request_id": "req-tom-round2",
                "confirmed": True,
            },
        )
        self.assertEqual(r2.status_code, 201, r2.text)
        t_planner = next(p for p in r2.json()["planners"] if p["allocation_id"] == ids["tomato"])
        summary = t_planner["actual_summary"]
        self.assertEqual(summary["record_count"], 2)
        self.assertEqual(summary["rounds_recorded"], [1, 2])
        self.assertAlmostEqual(summary["total_actual_quintals"], 18.25, places=2)
        self.assertAlmostEqual(summary["total_stored_quintals"], 10.0, places=2)
        self.assertAlmostEqual(summary["total_sold_quintals"], 7.25, places=2)
        self.assertAlmostEqual(summary["total_remaining_quintals"], 11.0, places=2)

    def test_4_genuine_sales_linkage_without_fabricated_revenue(self) -> None:
        _, token, ids = _seed_farmer(
            self.client, email="s8_four@example.com", mobile="9876588004", name="Anil Kulkarni"
        )
        hdr = {"Authorization": f"Bearer {token}"}

        harv = self.client.post(
            "/api/harvest/records",
            headers=hdr,
            json={
                "allocation_id": ids["wheat"],
                "harvest_date": "2027-03-22",
                "actual_quantity": 30.0,
                "quantity_unit": "quintals",
                "storage_quantity": 20.0,
                "sold_quantity": 0.0,
                "round_number": 1,
                "confirmed": True,
            },
        )
        self.assertEqual(harv.status_code, 201, harv.text)
        rec_id = harv.json()["record"]["id"]
        wheat_p = next(p for p in harv.json()["planners"] if p["allocation_id"] == ids["wheat"])
        self.assertEqual(wheat_p["actual_summary"]["linked_sales_count"], 0)
        self.assertIsNone(wheat_p["actual_summary"]["linked_realized_revenue_inr"])
        self.assertEqual(wheat_p["actual_summary"]["revenue_status"], "not_sold_yet")

        # Record a real crop sale via Session 10 endpoint
        sale = self.client.post(
            "/api/financial/sales",
            headers=hdr,
            json={
                "allocation_id": ids["wheat"],
                "harvest_record_id": rec_id,
                "sale_date": "2027-03-25",
                "quantity_sold": 10.0,
                "quantity_unit": "quintal",
                "actual_selling_price": 2450.0,
                "selling_price_unit": "quintal",
                "buyer_or_market_name": "Lasalgaon APMC",
                "transport_expenses": 500.0,
                "confirmed": True,
            },
        )
        self.assertEqual(sale.status_code, 201, sale.text)

        planners_res = self.client.get("/api/harvest/planners", headers=hdr).json()
        wheat_after = next(p for p in planners_res["planners"] if p["allocation_id"] == ids["wheat"])
        a_sum = wheat_after["actual_summary"]
        self.assertEqual(a_sum["linked_sales_count"], 1)
        self.assertAlmostEqual(a_sum["linked_sales_quintals"], 10.0, places=2)
        self.assertAlmostEqual(a_sum["linked_realized_revenue_inr"], 24500.0, places=2)
        self.assertAlmostEqual(a_sum["total_remaining_quintals"], 20.0, places=2)
        self.assertEqual(a_sum["revenue_status"], "realized")
        self.assertAlmostEqual(planners_res["production_summary"]["total_realized_revenue_inr"], 24500.0, places=2)

    def test_5_session4_crop_change_preserves_records_and_flags_review(self) -> None:
        _, token, ids = _seed_farmer(
            self.client, email="s8_five@example.com", mobile="9876588005", name="Meera Jadhav"
        )
        hdr = {"Authorization": f"Bearer {token}"}

        # Save initial planner config & record Tomato harvest on allocation
        self.client.put(
            f"/api/harvest/planners/{ids['tomato']}",
            headers=hdr,
            json={"sowing_date": "2026-10-05", "confirmed": True},
        )
        self.client.post(
            "/api/harvest/records",
            headers=hdr,
            json={
                "allocation_id": ids["tomato"],
                "harvest_date": "2027-01-14",
                "actual_quantity": 14.0,
                "quantity_unit": "quintals",
                "storage_quantity": 6.0,
                "sold_quantity": 8.0,
                "round_number": 1,
                "confirmed": True,
            },
        )

        # Trigger Session 4 preview + approve crop change Tomato -> Onion on same allocation
        prev = self.client.post(
            "/api/farmer/crop-changes/preview",
            headers=hdr,
            json={
                "allocation_id": ids["tomato"],
                "new_crop": "Onion",
                "proposed_acres": 2.0,
                "proposed_sowing_date": "2027-02-01",
                "proposed_expected_harvest_date": "2027-05-20",
            },
        )
        self.assertEqual(prev.status_code, 200, prev.text)
        prop_id = prev.json()["id"]

        app = self.client.post(
            f"/api/farmer/crop-changes/{prop_id}/approve",
            headers=hdr,
            json={"confirmed": True},
        )
        self.assertEqual(app.status_code, 200, app.text)

        dash = self.client.get("/api/harvest/planners", headers=hdr).json()
        onion_planner = next(p for p in dash["planners"] if p["allocation_id"] == ids["tomato"])
        self.assertEqual(onion_planner["crop_name"], "Onion")
        self.assertTrue(onion_planner["review_required"])
        self.assertEqual(onion_planner["previous_crop_name"], "Tomato")
        # Old Tomato harvest record is NOT silently transferred into Onion's actual rollup
        self.assertEqual(onion_planner["actual_summary"]["record_count"], 0)
        self.assertEqual(onion_planner["actual_summary"]["historical_prior_crop_records_count"], 1)
        # Historical Tomato harvest record remains preserved in history with mismatch flag
        self.assertEqual(len(dash["records"]), 1)
        self.assertEqual(dash["records"][0]["crop_name"], "Tomato")
        self.assertTrue(dash["records"][0].get("historical_crop_mismatch"))
        self.assertGreaterEqual(len(dash["crop_change_notices"]), 1)

        # Farmer acknowledges review by saving Onion expected harvest date -> review_required clears & cropChangeNotices stays intact
        ack = self.client.put(
            f"/api/harvest/planners/{ids['tomato']}",
            headers=hdr,
            json={"expected_harvest_date": "2027-05-25", "confirmed": True},
        )
        self.assertEqual(ack.status_code, 200, ack.text)
        ack_onion = next(p for p in ack.json()["planners"] if p["allocation_id"] == ids["tomato"])
        self.assertFalse(ack_onion["review_required"])
        self.assertGreaterEqual(len(ack.json()["crop_change_notices"]), 1)

    def test_6_daily_use_privacy_cross_farmer_isolation_and_json_fallback(self) -> None:
        _, token_a, ids_a = _seed_farmer(
            self.client, email="s8_isoA@example.com", mobile="9876588006", name="Farmer A"
        )
        _, token_b, _ = _seed_farmer(
            self.client, email="s8_isoB@example.com", mobile="9876588007", name="Farmer B"
        )
        hdr_a = {"Authorization": f"Bearer {token_a}"}
        hdr_b = {"Authorization": f"Bearer {token_b}"}

        # Daily Use mode rejects private harvest endpoints with 403 while permitting general guide
        self.assertEqual(
            self.client.get("/api/harvest/planners", headers={**hdr_a, "X-App-Mode": "daily_use"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/harvest/records", headers={**hdr_a, "X-App-Mode": "daily_use"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/harvest/records",
                headers={**hdr_a, "X-App-Mode": "daily_use"},
                json={
                    "allocation_id": ids_a["wheat"],
                    "harvest_date": "2027-03-20",
                    "actual_quantity": 5.0,
                    "confirmed": True,
                },
            ).status_code,
            403,
        )
        guide = self.client.get("/api/harvest/guide", headers={**hdr_a, "X-App-Mode": "daily_use"})
        self.assertEqual(guide.status_code, 200)
        self.assertTrue(len(guide.json()["tips"]) > 0)

        # Farmer B cannot view or mutate Farmer A's allocation/records
        self.assertEqual(
            self.client.put(
                f"/api/harvest/planners/{ids_a['wheat']}",
                headers=hdr_b,
                json={"expected_harvest_date": "2027-03-25", "confirmed": True},
            ).status_code,
            404,
        )

        # JSON fallback mode parity (DATABASE_URL disabled)
        json_dir = Path(self._tmpdir.name) / "json_s8"
        json_dir.mkdir(parents=True, exist_ok=True)
        farmers_file = json_dir / "farmers.json"
        j_email = "json_harv@example.com"
        farmers_file.write_text(
            json.dumps(
                {
                    j_email: {
                        "id": "farmer_json_s8",
                        "name": "Json Harvest Farmer",
                        "email": j_email,
                        "mobile": "9876588099",
                        "password": farmer_router.hash_password("JsonPass2026!"),
                        "country": "India",
                        "state": "Maharashtra",
                        "district": "Pune",
                        "farmArea": "6 acres",
                        "totalFarmAcres": 6.0,
                        "plots": [{"id": "plot_j1", "plotName": "Canal Plot", "acres": 3.0}],
                        "allocations": [
                            {
                                "id": "alloc_j1",
                                "plotId": "plot_j1",
                                "plotName": "Canal Plot",
                                "cropName": "Wheat",
                                "allocatedAcres": 2.0,
                                "plantingDate": "2026-11-01",
                                "cropStatus": "active",
                            }
                        ],
                    }
                }
            ),
            encoding="utf-8",
        )
        with (
            mock.patch.object(harvest_router, "is_database_configured", return_value=False),
            mock.patch.object(farmer_router, "is_database_configured", return_value=False),
            mock.patch.object(disease_health_service, "is_database_configured", return_value=False),
            mock.patch.object(farmer_router, "DATA_DIR", json_dir),
            mock.patch.object(farmer_router, "FARMERS_FILE", farmers_file),
        ):
            j_token = farmer_router.issue_auth_token(j_email)
            j_hdr = {"Authorization": f"Bearer {j_token}"}

            j_rec = self.client.post(
                "/api/harvest/records",
                headers=j_hdr,
                json={
                    "allocation_id": "alloc_j1",
                    "harvest_date": "2027-03-19",
                    "actual_quantity": 15.5,
                    "quantity_unit": "quintals",
                    "storage_quantity": 10.0,
                    "sold_quantity": 2.5,
                    "round_number": 1,
                    "confirmed": True,
                },
            )
            self.assertEqual(j_rec.status_code, 201, j_rec.text)
            self.assertAlmostEqual(j_rec.json()["record"]["remaining_quantity"], 13.0, places=2)
            self.assertEqual(
                self.client.get("/api/harvest/planners", headers={**j_hdr, "X-App-Mode": "daily_use"}).status_code,
                403,
            )


if __name__ == "__main__":
    unittest.main()
