import os
from pathlib import Path
from dotenv import dotenv_values, load_dotenv

# Exact backend/.env path regardless of current working directory
ENV_PATH = Path(__file__).resolve().parent / ".env"


def sync_backend_env() -> Path:
    """Load backend/.env and fill any missing or empty os.environ keys without overwriting non-empty host vars."""
    if ENV_PATH.exists():
        load_dotenv(dotenv_path=ENV_PATH, override=False)
        for key, value in dotenv_values(ENV_PATH).items():
            if value is not None and value.strip() and not os.getenv(key, "").strip():
                os.environ[key] = value.strip()
    return ENV_PATH


sync_backend_env()

HF_TOKEN = os.getenv("HF_TOKEN", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"

CLOUDFLARE_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
CLOUDFLARE_API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
CLOUDFLARE_MODEL = (
    os.getenv("CLOUDFLARE_MODEL", "@cf/meta/llama-3.2-3b-instruct").strip()
    or "@cf/meta/llama-3.2-3b-instruct"
)

GEMINI_MODEL = (
    os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    or "gemini-3.5-flash-lite"
)

HF_MODEL = os.getenv("HF_MODEL", "Qwen/Qwen2.5-7B-Instruct").strip() or "Qwen/Qwen2.5-7B-Instruct"

# Local / Dedicated Ollama Multi-Model Configuration (disabled by default in cloud Render unless explicitly enabled)
# Remote serverless deployments only advertise explicitly configured non-blank env values (no auto-fallbacks).
OLLAMA_ENABLED = os.getenv("OLLAMA_ENABLED", "false").strip().lower() in ("1", "true", "yes", "on")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip().rstrip("/") or "http://127.0.0.1:11434"
OLLAMA_API_KEY = os.getenv("OLLAMA_API_KEY", "").strip()
OLLAMA_EXPLICIT_MODEL = os.getenv("OLLAMA_MODEL", "").strip()
OLLAMA_EXPLICIT_REASONING_MODEL = os.getenv("OLLAMA_REASONING_MODEL", "").strip()
OLLAMA_EXPLICIT_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "").strip()
OLLAMA_EXPLICIT_CUSTOM_MODEL = os.getenv("OLLAMA_CUSTOM_MODEL", "").strip()
OLLAMA_MODEL = OLLAMA_EXPLICIT_MODEL or "llama3.2:3b"
OLLAMA_REASONING_MODEL = OLLAMA_EXPLICIT_REASONING_MODEL or "llama3.1:8b"
OLLAMA_VISION_MODEL = OLLAMA_EXPLICIT_VISION_MODEL or "llava:7b"
OLLAMA_CUSTOM_MODEL = OLLAMA_EXPLICIT_CUSTOM_MODEL or "agrotech-farmer"
OLLAMA_ALLOWED_MODELS = [
    m.strip()
    for m in os.getenv("OLLAMA_ALLOWED_MODELS", "").split(",")
    if m.strip()
]

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base").strip()
OPEN_METEO_API_KEY = os.getenv("OPEN_METEO_API_KEY", "").strip()
DATA_GOV_IN_API_KEY = os.getenv("DATA_GOV_IN_API_KEY", "").strip()
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "").strip()
UNSPLASH_ACCESS_KEY = os.getenv("UNSPLASH_ACCESS_KEY", "").strip()
PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "").strip()
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))
CORS_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.getenv("CORS_ORIGINS", "").split(",")
    if origin.strip()
]

def get_hf_headers():
    if HF_TOKEN:
        return {"Authorization": f"Bearer {HF_TOKEN}"}
    return {}
