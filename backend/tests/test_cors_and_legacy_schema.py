"""Regression tests for FastAPI CORS headers and 0001-schema DB compatibility."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import get_engine, session_scope
from db_models import FarmerProfileModel, UserModel
from main import app
from routers.farmer import hash_password, issue_auth_token
from services.farmer_db import db_find_farmer, db_get_dashboard_summary


class TestCorsAndLegacySchema(unittest.TestCase):
    def test_cors_preflight_and_actual_requests_for_dev_origins(self) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
            for path, method in (
                ("/api/health", "GET"),
                ("/api/chat/status", "GET"),
                ("/api/farm-knowledge?include_excluded=true", "GET"),
                ("/api/farmer/dashboard-summary", "GET"),
                ("/api/auth/session", "GET"),
                ("/api/disease/history?limit=10", "GET"),
                ("/api/chat/stream", "POST"),
            ):
                opt = client.options(
                    path,
                    headers={
                        "Origin": origin,
                        "Access-Control-Request-Method": method,
                        "Access-Control-Request-Headers": "authorization,content-type,x-chat-client-id",
                    },
                )
                self.assertEqual(opt.status_code, 200)
                self.assertEqual(opt.headers.get("access-control-allow-origin"), origin)
                self.assertEqual(opt.headers.get("access-control-allow-credentials"), "true")

        # Auth error (401) must also include CORS headers
        unauth = client.get("/api/auth/session", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(unauth.status_code, 401)
        self.assertEqual(unauth.headers.get("access-control-allow-origin"), "http://localhost:5173")

    def test_unhandled_exception_preserves_cors_headers(self) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        with patch("routers.farmer.resolve_auth_token", side_effect=RuntimeError("boom")):
            resp = client.get(
                "/api/auth/session",
                headers={"Origin": "http://localhost:5173", "Authorization": "Bearer any-token"},
            )
        self.assertEqual(resp.status_code, 500)
        self.assertEqual(resp.headers.get("access-control-allow-origin"), "http://localhost:5173")
        self.assertEqual(resp.headers.get("access-control-allow-credentials"), "true")

    def test_0001_schema_db_reads_without_0002_0003_tables_or_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "legacy_0001.db"
            db_url = f"sqlite:///{db_path}"
            eng = create_engine(db_url, future=True)
            with eng.begin() as conn:
                conn.execute(text(
                    "CREATE TABLE users ("
                    "id VARCHAR(64) PRIMARY KEY, email VARCHAR(254) UNIQUE NOT NULL, "
                    "mobile VARCHAR(20), password_hash VARCHAR(255) NOT NULL, "
                    "verified BOOLEAN NOT NULL DEFAULT 1, verified_via VARCHAR(20), "
                    "registered_at VARCHAR(32), created_at DATETIME, updated_at DATETIME)"
                ))
                conn.execute(text(
                    "CREATE TABLE farmer_profiles ("
                    "id INTEGER PRIMARY KEY AUTOINCREMENT, user_id VARCHAR(64) UNIQUE NOT NULL, "
                    "farmer_code VARCHAR(64), name VARCHAR(160) NOT NULL, phone VARCHAR(32), "
                    "state VARCHAR(80), district VARCHAR(80), taluka VARCHAR(80), village VARCHAR(120), "
                    "farm_area VARCHAR(64), soil_type VARCHAR(80), water_availability VARCHAR(120), "
                    "current_crop VARCHAR(80), current_crop_id VARCHAR(64), season VARCHAR(64), "
                    "language VARCHAR(32) NOT NULL DEFAULT 'English', weather_location VARCHAR(120), "
                    "total_budget FLOAT, budget_plan_json JSON, budget_revisions_json JSON, "
                    "seasonal_plan_json JSON, selected_crop_requirements_json JSON, "
                    "crop_recommendation_inputs_json JSON, active_crop_recommendation_json JSON, updated_at DATETIME)"
                ))
                conn.execute(text(
                    "CREATE TABLE user_preferences ("
                    "id INTEGER PRIMARY KEY AUTOINCREMENT, user_id VARCHAR(64) UNIQUE NOT NULL, "
                    "preferred_language VARCHAR(32) NOT NULL DEFAULT 'English', weather_location VARCHAR(120), "
                    "preferred_chat_model VARCHAR(120), theme VARCHAR(20) NOT NULL DEFAULT 'light', "
                    "extra_json JSON, updated_at DATETIME)"
                ))
                conn.execute(text(
                    "CREATE TABLE crop_recommendations ("
                    "id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, farmer_code VARCHAR(64), "
                    "budget FLOAT NOT NULL DEFAULT 0, farm_details_json JSON, farmer_selected_crops_json JSON, "
                    "ai_alternatives_json JSON, final_plan_json JSON, financial_summary_json JSON, created_at VARCHAR(64))"
                ))
                conn.execute(text(
                    "CREATE TABLE farming_records ("
                    "id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, season VARCHAR(80) NOT NULL, "
                    "crop VARCHAR(80) NOT NULL, yield_text VARCHAR(80) NOT NULL, revenue VARCHAR(64) NOT NULL, "
                    "profit VARCHAR(64) NOT NULL, risk VARCHAR(32) NOT NULL, score INTEGER NOT NULL DEFAULT 0, logged_at VARCHAR(64))"
                ))
                conn.execute(text(
                    "CREATE TABLE farm_reports ("
                    "id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, title VARCHAR(160) NOT NULL, "
                    "report_format VARCHAR(32) NOT NULL DEFAULT 'JSON/PDF', source VARCHAR(64) NOT NULL DEFAULT 'AgroTech AI', "
                    "summary_json JSON, generated_at VARCHAR(64))"
                ))
                conn.execute(text(
                    "CREATE TABLE disease_detection_records ("
                    "id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64), input_mode VARCHAR(32) NOT NULL, "
                    "crop VARCHAR(80), disease VARCHAR(160), confidence FLOAT, status VARCHAR(32) NOT NULL, "
                    "detected_via VARCHAR(120), result_json JSON, created_at DATETIME)"
                ))
                conn.execute(text(
                    "INSERT INTO users (id, email, password_hash, verified) "
                    "VALUES ('u1', 'legacy@agrotech.in', :pw, 1)"
                ), {"pw": hash_password("Test12345")})
                conn.execute(text(
                    "INSERT INTO farmer_profiles (user_id, name, state, district, farm_area, language) "
                    "VALUES ('u1', 'Legacy Farmer', 'Maharashtra', 'Pune', '4 acres', 'English')"
                ))
            eng.dispose()

            with patch.dict(os.environ, {"DATABASE_URL": db_url}, clear=False):
                get_engine(force_refresh=True)
                try:
                    email, farmer = db_find_farmer("legacy@agrotech.in", include_children=True)
                    self.assertEqual(email, "legacy@agrotech.in")
                    self.assertIsNotNone(farmer)
                    self.assertEqual(farmer["totalFarmAcres"], 4.0)
                    summary = db_get_dashboard_summary("legacy@agrotech.in")
                    self.assertEqual(summary["totalAcres"], 4.0)

                    token = issue_auth_token("legacy@agrotech.in")
                    client = TestClient(app, raise_server_exceptions=False)
                    headers = {"Origin": "http://localhost:5173", "Authorization": f"Bearer {token}"}
                    for ep in (
                        "/api/auth/session",
                        "/api/farmer/dashboard-summary",
                        "/api/farm-knowledge?include_excluded=true",
                        "/api/disease/history?limit=10",
                    ):
                        r = client.get(ep, headers=headers)
                        self.assertEqual(r.status_code, 200, (ep, r.text))
                        self.assertEqual(r.headers.get("access-control-allow-origin"), "http://localhost:5173")
                finally:
                    os.environ.pop("DATABASE_URL", None)
                    get_engine(force_refresh=True)


if __name__ == "__main__":
    unittest.main()
