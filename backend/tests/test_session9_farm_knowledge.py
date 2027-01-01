"""Offline Session 9 regression tests for Farm AI & Persistent Knowledge.

Covers:
1. Farmer knowledge retrieval across profile, plots, allocations, budgets, tasks, health, harvests, & watchlists.
2. Strict farmer isolation across knowledge CRUD, context preview, conversations, & actions.
3. Selective relevant context filtering (`allocation_id`, `plot_id`, & question-targeted retrieval).
4. Missing/unavailable farm data reporting without inventing values + zero PII/GPS coordinate leakage.
5. Clear provenance separation (`farmer_input`, `verified_reference`, `estimate`, `memory`, `missing`).
6. Persistent knowledge creation, edits, AI context exclusion toggle (`include_in_ai_context`), & deletion.
7. Selective conversation context retrieval separated from confirmed farming knowledge.
8. Strict prevention of unconfirmed AI suggestions becoming persistent farming knowledge (`409 CONFIRMATION_REQUIRED`).
9. `/api/chat` and `/api/chat/stream` SSE integration with mocked AI providers & fallback preservation.
10. Confirmation-gated AI action execution (`save_knowledge`, `complete_seasonal_task`, `add_budget_expense`).
11. SQLite persistence across simulated backend restart & full JSON fallback parity.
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
from services import farmer_db  # noqa: E402


def _seed_session9_farmer(
    client: TestClient,
    *,
    email: str,
    mobile: str,
    name: str,
    district: str = "Nashik",
    crop: str = "Soybean",
    with_full_plans: bool = True,
) -> tuple[str, dict]:
    farmer_db.db_create_farmer(
        {
            "id": f"farmer_{email.split('@')[0]}",
            "name": name,
            "email": email,
            "mobile": mobile,
            "phone": mobile,
            "password": farmer_router.hash_password("FarmAiPass2026"),
            "country": "India",
            "state": "Maharashtra",
            "district": district,
            "taluka": "Niphad",
            "village": "Ozar",
            "latitude": 20.0059,
            "longitude": 73.7910,
            "locationPermissionStatus": "granted",
            "locationSource": "gps",
            "farmArea": "10 acres",
            "totalFarmAcres": 10.0,
            "soilType": "Black Cotton Soil",
            "waterAvailability": "Good",
            "waterSource": "Borewell",
            "irrigationFacilities": "Drip Irrigation",
            "season": "Kharif",
            "language": "English",
            "verified": True,
            "verifiedVia": "email",
        },
        farmer_router.hash_password,
    )
    token = farmer_router.issue_auth_token(email)
    hdr = {"Authorization": f"Bearer {token}"}

    p1 = client.post(
        "/api/farmer/plots", headers=hdr, json={"plotName": "North Block", "acres": 6.0, "soilType": "Black"}
    ).json()["plot"]["id"]
    p2 = client.post(
        "/api/farmer/plots", headers=hdr, json={"plotName": "River Plot", "acres": 4.0, "soilType": "Loam"}
    ).json()["plot"]["id"]

    a1 = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": crop,
            "variety": "JS-335" if crop == "Soybean" else "N-53",
            "allocatedAcres": 5.0,
            "plotId": p1,
            "season": "Kharif",
            "plantingDate": "2026-06-25",
            "currentGrowthStage": "Flowering",
            "cropStatus": "active",
        },
    ).json()["allocation"]["id"]

    a2 = client.post(
        "/api/farmer/allocations",
        headers=hdr,
        json={
            "cropName": "Wheat",
            "variety": "HD-2967",
            "allocatedAcres": 3.0,
            "plotId": p2,
            "season": "Rabi",
            "plantingDate": "2026-11-10",
            "currentGrowthStage": "Vegetative",
            "cropStatus": "planned",
        },
    ).json()["allocation"]["id"]

    ids = {"p1": p1, "p2": p2, "a1": a1, "a2": a2}

    if with_full_plans:
        # Budget v1 then v2 + actual expense
        for note, seed_cost in [("Initial budget v1", 3000), ("Revised budget v2", 3500)]:
            client.post(
                "/api/budget/save",
                headers=hdr,
                json={
                    "confirmed": True,
                    "revision_note": note,
                    "crops": [
                        {
                            "crop_name": crop,
                            "acres": 5.0,
                            "plot_id": p1,
                            "expenses": {"seeds_planting_material": seed_cost, "fertilizers": 4000, "labour": 5000},
                            "expected_yield_per_acre": 8.0,
                            "expected_price_per_quintal": 4800,
                        }
                    ],
                },
            )
        r_act = client.put(
            "/api/budget/actual-expenses",
            headers=hdr,
            json={
                "confirmed": True,
                "crop_name": crop,
                "category": "seeds_planting_material",
                "amount": 3600,
                "description": "Paid seed receipt",
            },
        )
        assert r_act.status_code == 200, r_act.text

        # Seasonal planner + tasks
        sp = client.post(
            "/api/seasonal/planners/generate",
            headers=hdr,
            json={"allocation_id": a1, "sowing_date": "2026-06-25", "confirmed": True},
        )
        sp_data = sp.json()
        tasks = (sp_data.get("overdue_tasks") or []) + (sp_data.get("today_tasks") or []) + (sp_data.get("upcoming_tasks") or [])
        ids["task_id"] = tasks[0]["id"] if tasks else None

        # Harvest record
        hrec = client.post(
            "/api/harvest/records",
            headers=hdr,
            json={
                "allocation_id": a1,
                "plot_id": p1,
                "harvest_date": "2026-10-20",
                "actual_quantity": 28.5,
                "quantity_unit": "quintals",
                "quality_grade": "Grade A",
                "round_number": 1,
                "confirmed": True,
            },
        )
        ids["harvest_id"] = hrec.json()["record"]["id"]

        # Market watchlist
        w = client.post(
            "/api/market/watchlist",
            headers=hdr,
            json={"commodity": crop, "district": district, "target_price": 5100, "unit": "quintal"},
        )
        ids["watch_id"] = w.json()["item"]["id"]

    return token, ids


class TestSession9FarmKnowledgeAndChat(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_session9.db"
        self.db_url = f"sqlite:///{self.db_path}"
        self.data_dir = Path(self._tmpdir.name) / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.farmers_file = self.data_dir / "farmers.json"
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "DATABASE_URL": self.db_url,
                "OLLAMA_ENABLED": "false",
                "GEMINI_API_KEY": "test-gemini-key",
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

    def test_1_knowledge_crud_ai_suggestion_block_and_exclusion(self) -> None:
        token_a, ids_a = _seed_session9_farmer(
            self.client, email="s9a@example.com", mobile="9876599001", name="Manoj Kale"
        )
        hdr_a = {"Authorization": f"Bearer {token_a}"}

        # Auth required
        self.assertEqual(self.client.get("/api/farm-knowledge").status_code, 401)

        # Unconfirmed AI suggestion MUST be rejected (409)
        r_ai_block = self.client.post(
            "/api/farm-knowledge",
            headers=hdr_a,
            json={
                "category": "preferred_crop",
                "title": "Unconfirmed AI Crop Idea",
                "value": "Switch everything to Saffron",
                "confirmed": False,
                "origin": "ai_suggestion",
            },
        )
        self.assertEqual(r_ai_block.status_code, 409)
        self.assertEqual(self.client.get("/api/farm-knowledge", headers=hdr_a).json()["count"], 0)

        # Confirmed entry saves cleanly
        r_save = self.client.post(
            "/api/farm-knowledge",
            headers=hdr_a,
            json={
                "category": "irrigation",
                "title": "Drip Lateral Pressure",
                "value": "4 LPH drippers run every 3 days",
                "crop_name": "Soybean",
                "plot_id": ids_a["p1"],
                "confirmed": True,
                "origin": "farmer_entered",
            },
        )
        self.assertEqual(r_save.status_code, 201)
        entry_id = r_save.json()["entry"]["id"]
        self.assertEqual(r_save.json()["entry"]["plot_name"], "North Block")

        # Included in context preview initially
        ctx1 = self.client.get(
            "/api/farm-knowledge/context?query=How is my irrigation setup for Soybean?",
            headers=hdr_a,
        ).json()
        self.assertEqual(ctx1["used_knowledge_count"], 1)
        self.assertIn("4 LPH drippers run every 3 days", ctx1["context_text"])

        # Update & exclude from future AI context
        r_upd = self.client.put(
            f"/api/farm-knowledge/{entry_id}",
            headers=hdr_a,
            json={
                "value": "6 LPH drippers run every 4 days",
                "include_in_ai_context": False,
                "confirmed": True,
            },
        )
        self.assertEqual(r_upd.status_code, 200)
        self.assertFalse(r_upd.json()["entry"]["include_in_ai_context"])

        ctx2 = self.client.get(
            "/api/farm-knowledge/context?query=irrigation", headers=hdr_a
        ).json()
        self.assertEqual(ctx2["used_knowledge_count"], 0)
        self.assertNotIn("6 LPH drippers", ctx2["context_text"])

        # Delete entry
        r_del = self.client.delete(f"/api/farm-knowledge/{entry_id}", headers=hdr_a)
        self.assertEqual(r_del.status_code, 200)
        self.assertEqual(r_del.json()["count"], 0)

    def test_2_context_retrieval_provenance_missing_data_and_no_pii_leak(self) -> None:
        token_a, ids_a = _seed_session9_farmer(
            self.client, email="secret_email_a@example.com", mobile="9876599002", name="Vijay Deshmukh", with_full_plans=True
        )
        token_b, _ = _seed_session9_farmer(
            self.client, email="farmer_b@example.com", mobile="9876599003", name="Anita Pawar", with_full_plans=False, crop="Sugarcane"
        )

        # Farmer A comprehensive context query (plans, expenses, harvests, market)
        ctx_a = self.client.get(
            "/api/farm-knowledge/context",
            params={
                "query": "Compare my previous crop plan, expenses, actual harvest, pending tasks, and mandi watchlist",
                "allocation_id": ids_a["a1"],
            },
            headers={"Authorization": f"Bearer {token_a}"},
        ).json()

        txt = ctx_a["context_text"]
        self.assertIn("[FARMER-ENTERED PROFILE & CONFIRMED RECORDS]", txt)
        self.assertIn("[VERIFIED SYSTEM / CATALOG / AGMARKNET REFERENCES]", txt)
        self.assertIn("[ESTIMATES & SCREENINGS — NOT GUARANTEED FACTS]", txt)
        self.assertIn("28.5 quintals", txt)
        self.assertIn("3,600", txt)
        self.assertIn("Current v3 vs Previous v2", txt)
        self.assertIn("Revised budget v2", txt)
        # Strict PII/GPS non-leakage check
        self.assertNotIn("secret_email_a@example.com", txt)
        self.assertNotIn("9876599002", txt)
        self.assertNotIn("20.0059", txt)
        self.assertNotIn("73.791", txt)
        self.assertNotIn("Sugarcane", txt)  # Farmer B's crop never leaks into Farmer A

        # Farmer B has missing plans -> clearly marked missing, zero fabrication
        ctx_b = self.client.get(
            "/api/farm-knowledge/context?query=What expenses, tasks, or harvests have I recorded?",
            headers={"Authorization": f"Bearer {token_b}"},
        ).json()
        self.assertIn("Sugarcane", ctx_b["context_text"])
        self.assertIn("[UNAVAILABLE / MISSING FARM INFORMATION", ctx_b["context_text"])
        self.assertNotIn("Soybean", ctx_b["context_text"])
        self.assertGreaterEqual(len(ctx_b["missing_items"]), 2)
        self.assertTrue(any("budget" in m.lower() for m in ctx_b["missing_items"]))

        # Cross-farmer knowledge isolation check
        self.client.post(
            "/api/farm-knowledge",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"category": "preferred_crop", "title": "Private Pref", "value": "A-Only Seed", "confirmed": True},
        )
        b_list = self.client.get("/api/farm-knowledge", headers={"Authorization": f"Bearer {token_b}"}).json()
        self.assertEqual(b_list["count"], 0)
        a_id = self.client.get("/api/farm-knowledge", headers={"Authorization": f"Bearer {token_a}"}).json()["entries"][0]["id"]
        self.assertEqual(
            self.client.delete(f"/api/farm-knowledge/{a_id}", headers={"Authorization": f"Bearer {token_b}"}).status_code,
            404,
        )

    def test_3_chat_and_stream_integration_with_conversation_memory_and_fallback(self) -> None:
        token_a, ids_a = _seed_session9_farmer(
            self.client, email="s9chatA@example.com", mobile="9876599004", name="Raju Shinde"
        )
        token_b, _ = _seed_session9_farmer(
            self.client, email="s9chatB@example.com", mobile="9876599005", name="Other Farmer", crop="Tomato"
        )
        hdr_a = {"Authorization": f"Bearer {token_a}"}

        captured_prompts = []

        async def _fake_generate(*, system_prompt, user_prompt, history, requested_model, image_attachments):
            captured_prompts.append(system_prompt)
            return {
                "content": "You currently grow Soybean (5.0 ac, recorded harvest 28.5 quintals).",
                "source": "gemini",
                "model": "Gemini Flash",
                "model_id": "gemini-3.5-flash-lite",
            }

        async def _fake_stream(*, system_prompt, user_prompt, history, requested_model, image_attachments):
            captured_prompts.append(system_prompt)
            yield {
                "delta": "Your Soybean allocation is 5.0 acres ",
                "provider": "gemini",
                "model": "Gemini Flash",
                "model_id": "gemini-3.5-flash-lite",
            }
            yield {
                "delta": "on North Block.",
                "provider": "gemini",
                "model": "Gemini Flash",
                "model_id": "gemini-3.5-flash-lite",
            }

        with mock.patch("routers.chat.generate_ai_completion", side_effect=_fake_generate), \
             mock.patch("routers.chat.stream_ai_completion", side_effect=_fake_stream):
            # Conversation 1 (sync /api/chat)
            c1 = self.client.post(
                "/api/chat",
                headers=hdr_a,
                json={"message": "Which crop am I currently growing and what harvest did I record?"},
            )
            self.assertEqual(c1.status_code, 200)
            c1_body = c1.json()
            conv1_id = c1_body["conversation_id"]
            self.assertTrue(c1_body["farm_context"]["authenticated"])
            self.assertIn("Soybean", captured_prompts[-1])
            self.assertIn("28.5 quintals", captured_prompts[-1])

            # Ensure unconfirmed AI chat reply did NOT auto-save to persistent farmKnowledge
            self.assertEqual(self.client.get("/api/farm-knowledge", headers=hdr_a).json()["count"], 0)

            # Conversation 2 (streaming /api/chat/stream) should selectively pull memory from Conversation 1
            c2_stream = self.client.post(
                "/api/chat/stream",
                headers=hdr_a,
                json={
                    "message": "Based on what we discussed earlier about Soybean harvest, check my land acreage",
                    "allocation_id": ids_a["a1"],
                },
            )
            self.assertEqual(c2_stream.status_code, 200)
            raw_sse = c2_stream.text
            self.assertIn("Your Soybean allocation is 5.0 acres", raw_sse)
            self.assertIn("[RELEVANT PAST CONVERSATION MEMORY", captured_prompts[-1])

            # Parse done payload
            done_lines = [ln[5:].strip() for ln in raw_sse.splitlines() if ln.startswith("data:") and '"done": true' in ln]
            self.assertEqual(len(done_lines), 1)
            done_payload = json.loads(done_lines[0])["payload"]
            self.assertEqual(done_payload["farm_context"]["memory_snippets_count"], 1)

            # Conversation listing is isolated to Farmer A
            convs_a = self.client.get("/api/farm-knowledge/conversations", headers=hdr_a).json()["conversations"]
            convs_b = self.client.get(
                "/api/farm-knowledge/conversations",
                headers={"Authorization": f"Bearer {token_b}"},
            ).json()["conversations"]
            self.assertGreaterEqual(len(convs_a), 2)
            self.assertEqual(len(convs_b), 0)
            self.assertEqual(
                self.client.get(
                    f"/api/chat/conversations/{conv1_id}",
                    headers={"Authorization": f"Bearer {token_b}"},
                ).status_code,
                404,
            )

    def test_4_action_safety_confirmation_and_persistence_across_restart(self) -> None:
        token_a, ids_a = _seed_session9_farmer(
            self.client, email="s9act@example.com", mobile="9876599006", name="Kishor Bhosale"
        )
        token_b, _ = _seed_session9_farmer(
            self.client, email="s9actB@example.com", mobile="9876599007", name="Meena Raut", crop="Tomato"
        )
        hdr_a = {"Authorization": f"Bearer {token_a}"}

        # 1. Chat proposal never auto-executes
        async def _fake_gen(**kwargs):
            return {"content": "Please confirm saving this note.", "source": "gemini", "model": "Gemini Flash", "model_id": "gemini-3.5-flash-lite"}

        with mock.patch("routers.chat.generate_ai_completion", side_effect=_fake_gen):
            prop = self.client.post(
                "/api/chat",
                headers=hdr_a,
                json={"message": "Save my preference that I prefer organic mulch on Soybean"},
            ).json()
        pa = prop["farm_context"]["proposed_action"]
        self.assertIsNotNone(pa)
        self.assertEqual(pa["action_type"], "save_knowledge")
        self.assertTrue(pa["requires_confirmation"])
        self.assertEqual(self.client.get("/api/farm-knowledge", headers=hdr_a).json()["count"], 0)

        # 2. Unconfirmed execution -> 409 CONFIRMATION_REQUIRED
        r_unconf = self.client.post(
            "/api/farm-knowledge/actions/execute",
            headers=hdr_a,
            json={"action_type": "save_knowledge", "confirmed": False, "payload": pa["payload"]},
        )
        self.assertEqual(r_unconf.status_code, 409)
        self.assertEqual(self.client.get("/api/farm-knowledge", headers=hdr_a).json()["count"], 0)

        # 3. Confirmed execution saves knowledge + completes seasonal task + logs budget expense
        r_ok = self.client.post(
            "/api/farm-knowledge/actions/execute",
            headers=hdr_a,
            json={"action_type": "save_knowledge", "confirmed": True, "payload": pa["payload"]},
        )
        self.assertEqual(r_ok.status_code, 200)

        if ids_a.get("task_id"):
            # Cross-farmer task completion blocked (404)
            self.assertEqual(
                self.client.post(
                    "/api/farm-knowledge/actions/execute",
                    headers={"Authorization": f"Bearer {token_b}"},
                    json={"action_type": "complete_seasonal_task", "confirmed": True, "payload": {"task_id": ids_a["task_id"]}},
                ).status_code,
                404,
            )
            r_task = self.client.post(
                "/api/farm-knowledge/actions/execute",
                headers=hdr_a,
                json={"action_type": "complete_seasonal_task", "confirmed": True, "payload": {"task_id": ids_a["task_id"]}},
            )
            self.assertEqual(r_task.status_code, 200)
            self.assertEqual(r_task.json()["result"]["status"], "completed")

        r_exp = self.client.post(
            "/api/farm-knowledge/actions/execute",
            headers=hdr_a,
            json={
                "action_type": "add_budget_expense",
                "confirmed": True,
                "payload": {"crop_name": "Soybean", "category": "fertilizers", "amount": 1200, "description": "Urea bag"},
            },
        )
        self.assertEqual(r_exp.status_code, 200)

        # 4. Simulated backend restart verifies DB persistence
        db_mod.reset_engine_cache()
        restarted_client = TestClient(app_main.app)
        fk_after = restarted_client.get("/api/farm-knowledge", headers=hdr_a).json()
        self.assertEqual(fk_after["count"], 1)
        self.assertIn("organic mulch", fk_after["entries"][0]["value"])

    def test_5_json_fallback_parity(self) -> None:
        with mock.patch("database.is_database_configured", return_value=False), \
             mock.patch("routers.farmer.is_database_configured", return_value=False), \
             mock.patch("routers.farm_knowledge.is_database_configured", return_value=False), \
             mock.patch("services.chat_store.is_database_configured", return_value=False), \
             mock.patch("services.disease_health_service.is_database_configured", return_value=False):
            email = "s9json@example.com"
            farmer_router.save_farmers({
                email: {
                    "id": "farmer_json_9",
                    "name": "Nitin Joshi",
                    "email": email,
                    "mobile": "9876599099",
                    "password": farmer_router.hash_password("JsonPass2026"),
                    "state": "Maharashtra",
                    "district": "Satara",
                    "farmArea": "6 acres",
                    "totalFarmAcres": 6.0,
                    "plots": [{"id": "plot_j9", "plotName": "West Plot", "acres": 6.0}],
                    "allocations": [{
                        "id": "alloc_j9",
                        "cropName": "Onion",
                        "allocatedAcres": 4.0,
                        "plotId": "plot_j9",
                        "cropStatus": "active",
                    }],
                    "seasonalPlan": {
                        "planners": {},
                        "tasks": [{"id": "task_j9", "crop_name": "Onion", "title": "Check drip lines", "status": "pending", "recommended_date": "2026-12-30"}],
                    },
                }
            })
            token = farmer_router.issue_auth_token(email)
            hdr = {"Authorization": f"Bearer {token}"}

            r_add = self.client.post(
                "/api/farm-knowledge",
                headers=hdr,
                json={"category": "preferred_crop", "title": "Onion Variety", "value": "Bhima Shakti", "confirmed": True},
            )
            self.assertEqual(r_add.status_code, 201)
            kid = r_add.json()["entry"]["id"]

            r_task = self.client.post(
                "/api/farm-knowledge/actions/execute",
                headers=hdr,
                json={"action_type": "complete_seasonal_task", "confirmed": True, "payload": {"task_id": "task_j9"}},
            )
            self.assertEqual(r_task.status_code, 200)
            self.assertEqual(r_task.json()["result"]["status"], "completed")

            ctx = self.client.get("/api/farm-knowledge/context?query=Onion", headers=hdr).json()
            self.assertIn("Bhima Shakti", ctx["context_text"])
            self.assertEqual(self.client.delete(f"/api/farm-knowledge/{kid}", headers=hdr).json()["count"], 0)


if __name__ == "__main__":
    unittest.main()
