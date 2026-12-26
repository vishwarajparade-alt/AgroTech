# AgroTech AI — Local & Production Ollama Multi-Model Guide

AgroTech AI supports local/dedicated **Ollama** multi-model inference alongside existing cloud providers (`Gemini`, `OpenAI`, `Hugging Face`) without changing auth, OTP, MySQL persistence, or Disease Detection.

---

## 1. Local Multi-Model Roles

Configure in `backend/.env` (local only; never commit `backend/.env`):

```env
OLLAMA_ENABLED=true
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=llama3.2:3b
OLLAMA_REASONING_MODEL=llama3.1:8b
OLLAMA_VISION_MODEL=llava:7b
OLLAMA_CUSTOM_MODEL=agrotech-farmer
```

- **`llama3.2:3b`** (`OLLAMA_MODEL`): Fast local default for everyday farming questions in English, Hindi & Marathi.
- **`llama3.1:8b`** (`OLLAMA_REASONING_MODEL`): Detailed agronomic reasoning, comparisons, and multi-step planning.
- **`llava:7b`** (`OLLAMA_VISION_MODEL`): Crop, leaf, soil, and image attachment Q&A (also auto-selected when a photo is attached to chat).
- **`agrotech-farmer`** (`OLLAMA_CUSTOM_MODEL`): Reserved slot for your future custom-trained AgroTech Indian agriculture model. When installed via `ollama create agrotech-farmer -f Modelfile`, it becomes active automatically without code changes.

> **Safety rule:** AgroTech AI never runs `ollama pull` automatically. Models must already be installed locally in Ollama.

---

## 2. Health & Provider Status Checks

- `GET /api/health` includes `"ollama": { "enabled", "reachable", "available_models", "roles" }`.
- `GET /api/chat/status` includes `providers.ollama`, `ollama_models`, and real `available: true/false` entries per model.
- When Ollama is offline or a selected model is unavailable, the backend returns structured `OLLAMA_OFFLINE` or `MODEL_UNAVAILABLE` errors (`HTTP 503`) rather than silent fake responses.

---

## 3. Production Architecture (Why Render Needs Separate Ollama Hosting)

- **Render cannot access `http://127.0.0.1:11434` on your Mac.** Localhost works strictly for local development on your machine.
- **Render web dynos cannot run 3B–8B GGUF LLMs in-process** due to RAM limits (`512 MB–2 GB` on starter web instances) and lack of GPU acceleration.
- Therefore, in [render.yaml](file:///Users/vishwaraj/AgroTech%20Ai/render.yaml), `OLLAMA_ENABLED` stays `"false"` by default so Render stays safe and relies on configured cloud APIs until you deploy dedicated inference hosting.

### What You Need for Production Ollama / Custom Model Hosting
1. Provision a **dedicated GPU server or managed GPU endpoint** (for example: Modal GPU container, RunPod GPU Pod/Serverless, AWS EC2 `g5.xlarge` / DigitalOcean GPU Droplet, or Hugging Face Dedicated Endpoint) running `ollama serve` or `vLLM`.
2. Protect the inference host privately (reverse proxy / bearer token / IP allowlist) so Ollama is **never** exposed unauthenticated on the public internet.
3. Load your models (including `agrotech-farmer`) onto that GPU server.
4. Configure Render environment variables:
   - `OLLAMA_ENABLED=true`
   - `OLLAMA_BASE_URL=https://your-secured-inference-host`
   - `OLLAMA_MODEL=agrotech-farmer` (or `llama3.2:3b`)
