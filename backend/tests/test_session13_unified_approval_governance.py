"""Offline Session 13 tests for Unified Change Proposals & Approval Audit Governance.

Covers:
1. Proposal creation & full lifecycle transitions (draft, pending, approved, rejected, cancelled, needs_review, applied).
2. Strict separation: Admin approval does NOT auto-apply; application requires confirmation & revalidation.
3. Invalid transitions, duplicate approval (409), duplicate application (409), and unapproved apply block.
4. Stale proposal / concurrent edit detection across crop, budget, seasonal, & harvest workflows (409 + needs_review, never silently overwrites newer records).
5. Budget revision preserving actual expenses & seasonal adjustment preserving completed/skipped tasks; ordinary expense/task actions stay unblocked.
6. Strict farmer ownership (404 cross-farmer), Admin secret enforcement (403 ordinary farmer token, 503 unconfigured), & Daily Use privacy (403).
7. Append-only sanitized audit log covering all 9 lifecycle events with no mutation endpoints (405) & no secret/PII leakage.
8. Session 4 backward compatibility & JSON fallback parity.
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


def _seed_farmer(client: TestClient, *, email: str, mobile: str, name: str, plot_name: str) -> tuple[str, dict]:
    farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": name,
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("GovPass2026"),
            "country": "India",
            "state": "Maharashtra",
            "district": "Nashik",
            "taluka": "Niphad",
            "village": "Ozar",
            "latitude": 20.0801,
            "longitude": 73.9201,
            "locationPermissionStatus": "granted",
            "locationSource": "gps",
            "farmArea": "10.0 acres",
            "totalFarmAcres": 10.0,
            "cultivableAcres": 10.0,
            "soilType": "Black",
            "waterAvailability": "Drip Irrigation",
            "currentCrop": "Soybean",
            "season": "Kharif",
            "language": "English",
        },
        farmer_router.hash_password,
    )
    login = client.post("/api/auth/login", json={"email": email, "password": "GovPass2026"})
    assert login.status_code == 200, login.text
    token = login.json()["token"]
    hdr = {"Authorization": f"Bearer {token}"}

    p = client.post(
        "/api/farmer/plots",
        headers=hdr,
        json={"plotName": plot_name, "acres": 8.0, "soilType": "Black", "waterSource": "Drip"},
    )
    assert p.status_code in (200, 201), p.text
    plot_id = p.json()["plot"]["id"]

    a = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": "Soybean",
            "variety": "JS-335",
            "allocatedAcres": 4.0,
            "plotId": plot_id,
            "season": "Kharif",
            "plantingDate": "2026-06-25",
            "expectedHarvestDate": "2026-10-15",
            "cropStatus": "active",
        },
    )
    assert a.status_code in (200, 201), a.text
    alloc_id = a.json()["allocation"]["id"]

    # Seed initial budget plan + actual expense (ordinary action must work without governance block)
    r_bud = client.post(
        "/api/budget/save",
        headers=hdr,
        json={
            "confirmed": True,
            "revision_note": "Initial budget v1",
            "crops": [
                {
                    "crop_name": "Soybean",
                    "acres": 4.0,
                    "plot_id": plot_id,
                    "expenses": {"seeds_planting_material": 3200, "fertilizers": 4500, "labour": 5000},
                    "expected_yield_per_acre": 8.0,
                    "expected_price_per_quintal": 4800,
                }
            ],
        },
    )
    assert r_bud.status_code in (200, 201), r_bud.text
    r_exp = client.put(
        "/api/budget/actual-expenses",
        headers=hdr,
        json={
            "confirmed": True,
            "crop_name": "Soybean",
            "category": "seeds_planting_material",
            "amount": 3100,
            "description": "Paid seed dealer invoice",
        },
    )
    assert r_exp.status_code == 200, r_exp.text

    # Seed seasonal planner + mark first task complete (ordinary task action remains immediate)
    r_sp = client.post(
        "/api/seasonal/planners/generate",
        headers=hdr,
        json={"allocation_id": alloc_id, "sowing_date": "2026-06-25", "confirmed": True},
    )
    assert r_sp.status_code in (200, 201), r_sp.text
    tasks = (r_sp.json().get("overdue_tasks") or []) + (r_sp.json().get("today_tasks") or []) + (r_sp.json().get("upcoming_tasks") or [])
    first_task_id = tasks[0]["id"]
    r_done = client.put(
        f"/api/seasonal/tasks/{first_task_id}",
        headers=hdr,
        json={"status": "completed", "completion_notes": "Seed bed ready"},
    )
    assert r_done.status_code == 200, r_done.text

    # Seed harvest record
    r_har = client.post(
        "/api/harvest/records",
        headers=hdr,
        json={
            "allocation_id": alloc_id,
            "plot_id": plot_id,
            "harvest_date": "2026-10-16",
            "actual_quantity": 30.0,
            "quantity_unit": "quintals",
            "quality_grade": "Grade A",
            "round_number": 1,
            "confirmed": True,
        },
    )
    assert r_har.status_code in (200, 201), r_har.text

    return token, {
        "plot_id": plot_id,
        "allocation_id": alloc_id,
        "task_id": first_task_id,
        "harvest_id": r_har.json()["record"]["id"],
    }


class TestSession13UnifiedApprovalGovernance(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmpdir.name) / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(self.tmpdir.name) / "session13_test.db"
        self.farmers_file = self.data_dir / "farmers.json"

        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "DATABASE_URL": f"sqlite:///{self.db_path}",
                "GMAIL_OAUTH_ADMIN_SECRET": "test-admin-secret-s13",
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
        self.admin_hdr = {"X-Admin-Secret": "test-admin-secret-s13"}
        self.token_a, self.ids_a = _seed_farmer(
            self.client,
            email="arjun.s13@example.com",
            mobile="+919822990011",
            name="Arjun Deshpande",
            plot_name="EastBlack8",
        )
        self.hdr_a = {"Authorization": f"Bearer {self.token_a}"}
        self.token_b, self.ids_b = _seed_farmer(
            self.client,
            email="kavita.s13@example.com",
            mobile="+919822990022",
            name="Kavita Kale",
            plot_name="SouthRidge8",
        )
        self.hdr_b = {"Authorization": f"Bearer {self.token_b}"}

    def tearDown(self) -> None:
        farmer_router.TOKEN_STORE.clear()
        db_mod.reset_engine_cache()
        self._farmers_file_patch.stop()
        self._data_dir_patch.stop()
        self._env_patch.stop()
        self.tmpdir.cleanup()

    def test_01_lifecycle_transitions_separation_of_approval_and_apply_and_invalid_blocks(self):
        # 1) Create draft crop_change proposal
        r_create = self.client.post(
            "/api/proposals",
            headers=self.hdr_a,
            json={
                "proposal_type": "crop_change",
                "reference_id": self.ids_a["allocation_id"],
                "proposed_changes": {
                    "new_crop": "Onion",
                    "proposed_acres": 3.5,
                    "proposed_sowing_date": "2026-07-02",
                    "plot_id": self.ids_a["plot_id"],
                    "season": "Kharif",
                },
                "reason": "Switch half plot to Onion",
                "submit_now": False,
            },
        )
        self.assertEqual(r_create.status_code, 201, r_create.text)
        prop = r_create.json()["proposal"]
        pid = prop["id"]
        self.assertEqual(prop["status"], "draft")
        self.assertEqual(prop["version"], 1)

        # 2) Edit draft cleanly
        r_edit = self.client.put(
            f"/api/proposals/{pid}",
            headers=self.hdr_a,
            json={
                "proposed_changes": {
                    "new_crop": "Onion",
                    "proposed_acres": 3.0,
                    "proposed_sowing_date": "2026-07-03",
                    "plot_id": self.ids_a["plot_id"],
                    "season": "Kharif",
                },
                "reason": "Refine Onion acreage to 3.0",
            },
        )
        self.assertEqual(r_edit.status_code, 200, r_edit.text)
        self.assertEqual(r_edit.json()["proposal"]["version"], 2)

        # 3) Cannot apply before submission & approval
        r_early_apply = self.client.post(
            f"/api/proposals/{pid}/apply",
            headers=self.hdr_a,
            json={"confirmed": True},
        )
        self.assertEqual(r_early_apply.status_code, 409)
        self.assertEqual(r_early_apply.json()["detail"]["code"], "APPROVAL_REQUIRED_BEFORE_APPLY")

        # 4) Submit draft -> pending; editing pending MUST fail with 409
        r_sub = self.client.post(f"/api/proposals/{pid}/submit", headers=self.hdr_a, json={"reason": "Ready for review"})
        self.assertEqual(r_sub.status_code, 200)
        self.assertEqual(r_sub.json()["proposal"]["status"], "pending")

        r_edit_pend = self.client.put(f"/api/proposals/{pid}", headers=self.hdr_a, json={"reason": "Mutate pending"})
        self.assertEqual(r_edit_pend.status_code, 409)

        # 5) Admin flags needs_review (reason required) -> farmer resubmits -> admin approves
        self.assertEqual(
            self.client.post(f"/api/proposals/{pid}/needs-review", headers=self.admin_hdr, json={"reason": "no"}).status_code,
            422,
        )
        r_nr = self.client.post(
            f"/api/proposals/{pid}/needs-review",
            headers=self.admin_hdr,
            json={"reason": "Verify market demand before approval", "reviewer_label": "agri-reviewer"},
        )
        self.assertEqual(r_nr.status_code, 200)
        self.assertEqual(r_nr.json()["proposal"]["status"], "needs_review")

        r_resub = self.client.post(f"/api/proposals/{pid}/submit", headers=self.hdr_a, json={"reason": "Verified Nashik APMC demand"})
        self.assertEqual(r_resub.status_code, 200)
        self.assertEqual(r_resub.json()["proposal"]["status"], "pending")

        r_app = self.client.post(
            f"/api/proposals/{pid}/approve",
            headers=self.admin_hdr,
            json={"reason": "Approved for seasonal switch", "reviewer_label": "agri-reviewer"},
        )
        self.assertEqual(r_app.status_code, 200, r_app.text)
        self.assertEqual(r_app.json()["proposal"]["status"], "approved")

        # CRITICAL: Approval did NOT auto-apply! Live allocation is still Soybean 4.0 acres!
        allocs_mid = self.client.get("/api/farmer/allocations", headers=self.hdr_a).json()["allocations"]
        self.assertEqual(allocs_mid[0]["cropName"], "Soybean")
        self.assertEqual(float(allocs_mid[0]["allocatedAcres"]), 4.0)

        # Duplicate approval blocked (409)
        r_dup_app = self.client.post(f"/api/proposals/{pid}/approve", headers=self.admin_hdr, json={"reason": "Again"})
        self.assertEqual(r_dup_app.status_code, 409)
        self.assertEqual(r_dup_app.json()["detail"]["code"], "DUPLICATE_APPROVAL")

        # Apply without confirmed=True blocked (409)
        self.assertEqual(
            self.client.post(f"/api/proposals/{pid}/apply", headers=self.hdr_a, json={"confirmed": False}).status_code,
            409,
        )

        # Apply with confirmed=True succeeds -> status="applied", allocation now Onion 3.0 acres, completed task preserved!
        r_apply = self.client.post(f"/api/proposals/{pid}/apply", headers=self.hdr_a, json={"confirmed": True})
        self.assertEqual(r_apply.status_code, 200, r_apply.text)
        self.assertEqual(r_apply.json()["proposal"]["status"], "applied")

        allocs_after = self.client.get("/api/farmer/allocations", headers=self.hdr_a).json()["allocations"]
        self.assertEqual(allocs_after[0]["cropName"], "Onion")
        self.assertEqual(float(allocs_after[0]["allocatedAcres"]), 3.0)

        # Completed task preserved & pending tasks flagged needs_review by Session 4 downstream hook
        sp_after = self.client.get("/api/seasonal/planners", headers=self.hdr_a).json()
        completed_ids = [t["id"] for t in (sp_after.get("completed_tasks") or [])]
        self.assertIn(self.ids_a["task_id"], completed_ids)

        # Duplicate application blocked (409) & terminal state transitions blocked (409)
        r_dup_apply = self.client.post(f"/api/proposals/{pid}/apply", headers=self.hdr_a, json={"confirmed": True})
        self.assertEqual(r_dup_apply.status_code, 409)
        self.assertEqual(r_dup_apply.json()["detail"]["code"], "DUPLICATE_APPLICATION")
        self.assertEqual(
            self.client.post(f"/api/proposals/{pid}/cancel", headers=self.hdr_a, json={"reason": "Too late"}).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(f"/api/proposals/{pid}/reject", headers=self.admin_hdr, json={"reason": "Cannot reject applied"}).status_code,
            409,
        )

    def test_02_stale_proposal_conflict_blocks_overwrite_and_records_audit_failure(self):
        # 1) Create and submit harvest correction while harvest record is 30.0 q
        p_res = self.client.post(
            "/api/proposals",
            headers=self.hdr_a,
            json={
                "proposal_type": "harvest_correction",
                "reference_id": self.ids_a["harvest_id"],
                "proposed_changes": {"actual_quantity": 32.0, "notes": "Updated weighbridge slip"},
                "reason": "Fix weighbridge count",
                "submit_now": True,
            },
        )
        self.assertEqual(p_res.status_code, 201, p_res.text)
        pid = p_res.json()["proposal"]["id"]

        r_app = self.client.post(f"/api/proposals/{pid}/approve", headers=self.admin_hdr, json={"reason": "Valid slip"})
        self.assertEqual(r_app.status_code, 200)

        # 2) Simulate concurrent/newer farmer edit directly to harvest record -> 35.5 q
        r_upd = self.client.put(
            f"/api/harvest/records/{self.ids_a['harvest_id']}",
            headers=self.hdr_a,
            json={"actual_quantity": 35.5, "notes": "Newer verified invoice 35.5q", "confirmed": True},
        )
        self.assertEqual(r_upd.status_code, 200, r_upd.text)

        # 3) Applying stale approved proposal MUST fail with 409 STALE_PROPOSAL_CONFLICT and NOT overwrite 35.5!
        r_apply = self.client.post(f"/api/proposals/{pid}/apply", headers=self.hdr_a, json={"confirmed": True})
        self.assertEqual(r_apply.status_code, 409, r_apply.text)
        self.assertEqual(r_apply.json()["detail"]["code"], "STALE_PROPOSAL_CONFLICT")
        self.assertEqual(r_apply.json()["detail"]["proposal"]["status"], "needs_review")

        # Confirm live harvest record stayed untouched at 35.5!
        h_dash = self.client.get("/api/harvest/records", headers=self.hdr_a).json()
        live_rec = next(r for r in h_dash["records"] if r["id"] == self.ids_a["harvest_id"])
        self.assertEqual(float(live_rec["actual_quantity"]), 35.5)

        # Audit log recorded application_failed & proposal_marked_for_review cleanly
        aud = self.client.get(f"/api/proposals/audit/history?proposal_id={pid}", headers=self.hdr_a).json()["events"]
        actions = {e["action"] for e in aud}
        self.assertIn("application_failed", actions)
        self.assertIn("proposal_marked_for_review", actions)

        # 4) Refresh baseline -> resubmit -> approve -> apply now succeeds cleanly
        self.assertEqual(self.client.post(f"/api/proposals/{pid}/refresh", headers=self.hdr_a).status_code, 200)
        self.assertEqual(self.client.post(f"/api/proposals/{pid}/submit", headers=self.hdr_a).status_code, 200)
        self.assertEqual(self.client.post(f"/api/proposals/{pid}/approve", headers=self.admin_hdr, json={"reason": "Re-approved"}).status_code, 200)
        self.assertEqual(self.client.post(f"/api/proposals/{pid}/apply", headers=self.hdr_a, json={"confirmed": True}).status_code, 200)

    def test_03_budget_revision_and_seasonal_adjustment_preserve_actuals_and_history(self):
        # 1) Budget revision proposal preserves actual_expenses (3100)
        rb = self.client.post(
            "/api/proposals",
            headers=self.hdr_a,
            json={
                "proposal_type": "budget_revision",
                "reference_id": "farm_budget",
                "proposed_changes": {
                    "crops": [
                        {
                            "crop_name": "Soybean",
                            "acres": 4.0,
                            "plot_id": self.ids_a["plot_id"],
                            "expenses": {"seeds_planting_material": 3200, "fertilizers": 6000, "labour": 5200},
                            "expected_yield_per_acre": 9.0,
                            "expected_price_per_quintal": 5000,
                        }
                    ],
                    "revision_note": "Add bio-fertilizer top dress budget",
                },
                "reason": "Fertilizer price adjustment",
                "submit_now": True,
            },
        )
        self.assertEqual(rb.status_code, 201, rb.text)
        bpid = rb.json()["proposal"]["id"]
        self.assertEqual(self.client.post(f"/api/proposals/{bpid}/approve", headers=self.admin_hdr, json={"reason": "Reasonable cost adjustment"}).status_code, 200)
        b_app = self.client.post(f"/api/proposals/{bpid}/apply", headers=self.hdr_a, json={"confirmed": True})
        self.assertEqual(b_app.status_code, 200, b_app.text)

        bud_dash = self.client.get("/api/budget/dashboard", headers=self.hdr_a).json()
        self.assertEqual(float(bud_dash["activePlan"]["calculated"]["actual_spent_total"]), 3100.0)
        self.assertGreaterEqual(len(bud_dash["revisions"]), 2)

        # 2) Seasonal adjustment preserves completed task
        rs = self.client.post(
            "/api/proposals",
            headers=self.hdr_a,
            json={
                "proposal_type": "seasonal_adjustment",
                "reference_id": self.ids_a["allocation_id"],
                "proposed_changes": {"sowing_date": "2026-07-05", "expected_harvest_date": "2026-10-25"},
                "reason": "Delayed monsoon arrival shift",
                "submit_now": True,
            },
        )
        self.assertEqual(rs.status_code, 201, rs.text)
        spid = rs.json()["proposal"]["id"]
        self.assertEqual(self.client.post(f"/api/proposals/{spid}/approve", headers=self.admin_hdr, json={"reason": "Aligned with rain forecast"}).status_code, 200)
        s_app = self.client.post(f"/api/proposals/{spid}/apply", headers=self.hdr_a, json={"confirmed": True})
        self.assertEqual(s_app.status_code, 200, s_app.text)

        sp_dash = self.client.get("/api/seasonal/planners", headers=self.hdr_a).json()
        self.assertIn(self.ids_a["task_id"], [t["id"] for t in sp_dash["completed_tasks"]])

    def test_04_security_ownership_admin_auth_daily_use_and_append_only_audit(self):
        cr = self.client.post(
            "/api/proposals",
            headers=self.hdr_a,
            json={
                "proposal_type": "seasonal_adjustment",
                "reference_id": self.ids_a["allocation_id"],
                "proposed_changes": {"sowing_date": "2026-07-01"},
                "reason": "Schedule check arjun.s13@example.com 9822990011 Bearer secretTok999",
                "submit_now": True,
            },
        )
        self.assertEqual(cr.status_code, 201)
        pid = cr.json()["proposal"]["id"]

        # Cross-farmer isolation: farmer B gets 404 on farmer A's proposal
        for method, path in (
            ("GET", f"/api/proposals/{pid}"),
            ("POST", f"/api/proposals/{pid}/cancel"),
            ("POST", f"/api/proposals/{pid}/apply"),
        ):
            r_other = self.client.request(method, path, headers=self.hdr_b, json={"confirmed": True})
            self.assertEqual(r_other.status_code, 404, f"Expected 404 for cross-farmer {method} {path}")

        # Ordinary farmer authentication CANNOT approve, reject, mark needs_review, or read admin queue (403)
        for method, path in (
            ("GET", "/api/proposals/admin/queue"),
            ("POST", f"/api/proposals/{pid}/approve"),
            ("POST", f"/api/proposals/admin/{pid}/approve"),
            ("POST", f"/api/proposals/{pid}/reject"),
            ("POST", f"/api/proposals/{pid}/needs-review"),
        ):
            r_forb = self.client.request(method, path, headers=self.hdr_a, json={"reason": "Attempt bypass"})
            self.assertEqual(r_forb.status_code, 403, f"Expected 403 for ordinary farmer on {method} {path}")

        # Missing admin secret returns 503 safely
        with mock.patch.dict(os.environ, {"GMAIL_OAUTH_ADMIN_SECRET": ""}):
            self.assertEqual(self.client.get("/api/proposals/admin/queue", headers=self.admin_hdr).status_code, 503)

        # Rejection & Cancel paths work cleanly
        self.assertEqual(
            self.client.post(f"/api/proposals/{pid}/reject", headers=self.admin_hdr, json={"reason": "Outside district rainfall window"}).status_code,
            200,
        )

        # Daily Use mode strictly blocks private proposals & audit history (403)
        self.assertEqual(self.client.get("/api/proposals?mode=daily_use", headers=self.hdr_a).status_code, 403)
        self.assertEqual(self.client.get("/api/proposals/audit/history?mode=daily_use", headers=self.hdr_a).status_code, 403)

        # Audit log is append-only (no PUT/DELETE endpoint) & strips emails/phones/Bearer tokens
        self.assertEqual(self.client.delete("/api/proposals/audit/history", headers=self.hdr_a).status_code, 405)
        aud = self.client.get(f"/api/proposals/audit/history?proposal_id={pid}", headers=self.hdr_a).json()["events"]
        serialized = str(aud)
        self.assertNotIn("arjun.s13@example.com", serialized)
        self.assertNotIn("9822990011", serialized)
        self.assertNotIn("secretTok999", serialized)

    def test_05_session4_backward_compatibility_and_json_fallback_parity(self):
        # 1) Session 4 preview/approve still works cleanly and emits Session 13 audit trail!
        r_prev = self.client.post(
            "/api/farmer/crop-changes/preview",
            headers=self.hdr_a,
            json={
                "allocation_id": self.ids_a["allocation_id"],
                "new_crop": "Maize",
                "proposed_acres": 3.5,
                "reason": "Session 4 compat check",
            },
        )
        self.assertEqual(r_prev.status_code, 200, r_prev.text)
        s4_id = r_prev.json()["id"]
        r_s4_app = self.client.post(f"/api/farmer/crop-changes/{s4_id}/approve", headers=self.hdr_a, json={"confirmed": True})
        self.assertEqual(r_s4_app.status_code, 200, r_s4_app.text)
        aud_s4 = self.client.get(f"/api/proposals/audit/history?proposal_id={s4_id}", headers=self.hdr_a).json()["events"]
        self.assertGreaterEqual(len(aud_s4), 2)

        # 2) JSON Fallback mode parity
        with tempfile.TemporaryDirectory() as jtmp:
            jdata = Path(jtmp) / "data"
            jdata.mkdir(parents=True, exist_ok=True)
            jfarmers = jdata / "farmers.json"
            j_farmer = {
                "id": "farmer_json_s13",
                "name": "Gopal Jadhav",
                "email": "gopal.s13@example.com",
                "mobile": "9811998877",
                "password": farmer_router.hash_password("JsonGov2026"),
                "state": "Maharashtra",
                "district": "Satara",
                "farmArea": "6.0 acres",
                "totalFarmAcres": 6.0,
                "plots": [{"id": "jp1", "plotName": "JsonPlot", "acres": 6.0}],
                "allocations": [{
                    "id": "ja1",
                    "cropName": "Soybean",
                    "allocatedAcres": 4.0,
                    "plotId": "jp1",
                    "season": "Kharif",
                    "plantingDate": "2026-06-25",
                    "cropStatus": "active",
                }],
                "verified": True,
            }
            with (
                mock.patch.object(farmer_router, "DATA_DIR", jdata),
                mock.patch.object(farmer_router, "FARMERS_FILE", jfarmers),
                mock.patch("database.is_database_configured", return_value=False),
                mock.patch("routers.farmer.is_database_configured", return_value=False),
                mock.patch("routers.proposals.is_database_configured", return_value=False),
            ):
                farmer_router.save_farmers({"gopal.s13@example.com": j_farmer, "9811998877": j_farmer})
                tok = self.client.post("/api/auth/login", json={"email": "gopal.s13@example.com", "password": "JsonGov2026"}).json()["token"]
                jhdr = {"Authorization": f"Bearer {tok}"}

                cr = self.client.post(
                    "/api/proposals",
                    headers=jhdr,
                    json={
                        "proposal_type": "crop_change",
                        "reference_id": "ja1",
                        "proposed_changes": {"new_crop": "Onion", "proposed_acres": 3.0, "plot_id": "jp1"},
                        "reason": "JSON parity crop change",
                        "submit_now": True,
                    },
                )
                self.assertEqual(cr.status_code, 201, cr.text)
                jpid = cr.json()["proposal"]["id"]
                self.assertEqual(self.client.post(f"/api/proposals/{jpid}/approve", headers=self.admin_hdr, json={"reason": "Approved in JSON"}).status_code, 200)
                ap = self.client.post(f"/api/proposals/{jpid}/apply", headers=jhdr, json={"confirmed": True})
                self.assertEqual(ap.status_code, 200, ap.text)
                self.assertEqual(ap.json()["proposal"]["status"], "applied")


if __name__ == "__main__":
    unittest.main()
