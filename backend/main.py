import logging
import uvicorn
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from config import HOST, PORT, HF_TOKEN, GEMINI_API_KEY, CORS_ORIGINS
from database import get_database_health, init_db_schema, is_database_configured
from services.ai_provider_service import get_ollama_health, is_cloudflare_configured
from routers.disease import router as disease_router
from routers.crop import router as crop_router
from routers.market import router as market_router
from routers.chat import router as chat_router
from routers.crop_knowledge import router as crop_knowledge_router
from routers.weather import router as weather_router
from routers.translation import router as translation_router
from routers.farmer import router as farmer_router
from routers.buyers import router as buyers_router
from routers.voice import router as voice_router
from routers.budget import router as budget_router
from routers.harvest import router as harvest_router
from routers.seasonal_planner import router as seasonal_router
from routers.farm_knowledge import router as farm_knowledge_router
from routers.financial_reports import router as financial_router
from routers.proposals import router as proposals_router
from services.otp_service import get_provider_capabilities

app = FastAPI(
    title="AgroTech AI Backend API",
    description="Smart Agricultural Decision Support & AI Diagnostic Engine",
    version="1.0.0"
)
_main_logger = logging.getLogger("agrotech.main")


class _SanitizedServerErrorMiddleware:
    """Pure ASGI inner error catcher so unhandled 500s still flow through CORSMiddleware."""

    def __init__(self, app_inner) -> None:
        self.app = app_inner

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        response_started = False

        async def _guarded_send(message) -> None:
            nonlocal response_started
            if message.get("type") == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, _guarded_send)
        except Exception as exc:
            _main_logger.error(
                "Unhandled server error | method=%s path=%s exc=%s",
                scope.get("method"),
                scope.get("path"),
                type(exc).__name__,
            )
            if not response_started:
                response = JSONResponse(status_code=500, content={"detail": "Internal server error."})
                await response(scope, receive, send)


@app.on_event("startup")
def _startup_initialize_database() -> None:
    if is_database_configured():
        try:
            init_db_schema()
        except Exception as exc:
            # Managed MySQL instances (e.g., Aiven prior to Alembic cutover) or temporarily
            # offline DBs must not crash API startup for chat/Ollama routes.
            print(f"[startup] Skipping automatic schema DDL creation ({type(exc).__name__}). Run alembic upgrade head separately.")

# Enable CORS for Vite local dev, Vercel production domain, Vercel previews, and configured CORS_ORIGINS
_DEFAULT_ALLOWED_ORIGINS = [
    "https://agrotech-xi-blond.vercel.app",
    "https://agrotech.vercel.app",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
    *CORS_ORIGINS,
]
app.add_middleware(_SanitizedServerErrorMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(dict.fromkeys(_DEFAULT_ALLOWED_ORIGINS)),
    allow_origin_regex=r"^https://.*\.vercel\.app$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve locally downloaded crop and disease images
STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_DIR.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Serve standalone plain-HTML Buyer Portal for direct farmer <-> buyer communication
BUYER_PORTAL_DIR = Path(__file__).resolve().parent.parent / "buyer-portal"
BUYER_PORTAL_DIR.mkdir(exist_ok=True)
app.mount("/buyer-portal", StaticFiles(directory=str(BUYER_PORTAL_DIR), html=True), name="buyer-portal")

# Register AI & service routers
app.include_router(disease_router)
app.include_router(crop_router)
app.include_router(market_router)
app.include_router(chat_router)
app.include_router(crop_knowledge_router)
app.include_router(weather_router)
app.include_router(translation_router)
app.include_router(farmer_router)
app.include_router(buyers_router)
app.include_router(voice_router)
app.include_router(budget_router)
app.include_router(seasonal_router)
app.include_router(harvest_router)
app.include_router(farm_knowledge_router)
app.include_router(financial_router)
app.include_router(proposals_router)

@app.get("/")
@app.get("/api/health")
def root():
    return {
        "status": "online",
        "service": "AgroTech AI API",
        "cloudflare_configured": is_cloudflare_configured(),
        "hf_configured": bool(HF_TOKEN),
        "gemini_configured": bool(GEMINI_API_KEY),
        "otp_channels": get_provider_capabilities(),
        "database": get_database_health(),
        "ollama": get_ollama_health(),
        "endpoints": [
            "/api/disease/analyze",
            "/api/crop/recommend",
            "/api/market/trend",
            "/api/market/nearby",
            "/api/market/timing",
            "/api/chat",
            "/api/knowledge/crops",
            "/api/weather?location=Village%2C%20District%2C%20State"
        ]
    }

if __name__ == "__main__":
    uvicorn.run("main:app", host=HOST, port=PORT, reload=True)
