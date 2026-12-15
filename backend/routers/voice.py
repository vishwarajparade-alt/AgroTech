import io
import threading
import httpx
from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from config import OPENAI_API_KEY, WHISPER_MODEL

try:
    import av
    import numpy as np
    from faster_whisper import WhisperModel
    LOCAL_WHISPER_AVAILABLE = True
except ImportError:
    av = None
    np = None
    WhisperModel = None
    LOCAL_WHISPER_AVAILABLE = False

router = APIRouter(prefix="/api/voice", tags=["voice"])

SUPPORTED_AUDIO_TYPES = {
    "audio/webm", "video/webm", "audio/ogg", "audio/wav", "audio/x-wav",
    "audio/mp4", "audio/x-m4a", "audio/m4a", "audio/mpeg", "audio/aac",
}

LANGUAGE_CODES = {"English": "en", "Hindi": "hi", "Marathi": "mr"}

_local_model = None
_local_model_lock = threading.Lock()


def _get_local_whisper_model():
    global _local_model
    if _local_model is None:
        with _local_model_lock:
            if _local_model is None:
                _local_model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
    return _local_model


def _decode_audio_bytes(audio_bytes: bytes, sampling_rate: int = 16000):
    """Decode uploaded audio bytes to 16 kHz mono float32 PCM using PyAV."""
    resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=sampling_rate)
    raw = io.BytesIO()
    with av.open(io.BytesIO(audio_bytes), mode="r") as container:
        if not container.streams.audio:
            raise ValueError("No audio stream found in recording.")
        for frame in container.decode(audio=0):
            frame.pts = None
            for resampled in resampler.resample(frame):
                raw.write(resampled.to_ndarray())
    for resampled in resampler.resample(None):
        raw.write(resampled.to_ndarray())
    buf = raw.getvalue()
    if not buf:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(buf, dtype=np.int16).astype(np.float32) / 32768.0


def _transcribe_locally(audio_bytes: bytes, language: str) -> str:
    audio_array = _decode_audio_bytes(audio_bytes)
    if audio_array.size == 0:
        return ""
    model = _get_local_whisper_model()
    lang_code = LANGUAGE_CODES.get(language)
    segments, _ = model.transcribe(
        audio_array,
        language=lang_code,
        beam_size=2,
        condition_on_previous_text=False,
    )
    return " ".join(segment.text.strip() for segment in segments).strip()


if not OPENAI_API_KEY and LOCAL_WHISPER_AVAILABLE:
    threading.Thread(target=_get_local_whisper_model, daemon=True).start()


@router.get("/status")
def voice_status():
    """Safe client diagnostic; never exposes any transcription credential."""
    if OPENAI_API_KEY:
        return {"transcription_configured": True, "provider": "openai_whisper"}
    if LOCAL_WHISPER_AVAILABLE:
        return {"transcription_configured": True, "provider": "faster_whisper"}
    return {"transcription_configured": False, "provider": None}


@router.post("/transcribe")
async def transcribe_audio(file: UploadFile = File(...), language: str = Form("auto")):
    if not OPENAI_API_KEY and not LOCAL_WHISPER_AVAILABLE:
        raise HTTPException(status_code=503, detail="Speech-to-text is not configured. Set OPENAI_API_KEY or install faster-whisper in the backend environment.")
    content_type = (file.content_type or "").split(";", 1)[0].lower()
    suffix = Path(file.filename or "").suffix.lower()
    extension_types = {".webm": "audio/webm", ".ogg": "audio/ogg", ".wav": "audio/wav", ".mp4": "audio/mp4", ".m4a": "audio/x-m4a", ".mp3": "audio/mpeg", ".aac": "audio/aac"}
    effective_type = content_type if content_type in SUPPORTED_AUDIO_TYPES else extension_types.get(suffix, content_type)
    if effective_type not in SUPPORTED_AUDIO_TYPES:
        raise HTTPException(status_code=415, detail="Unsupported recording format. Record again using the browser's default audio format.")
    audio = await file.read()
    if not audio:
        raise HTTPException(status_code=400, detail="The recording is empty. Please speak and try again.")
    if len(audio) > 20 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Recording is too large. Keep voice messages under 20 MB.")

    if OPENAI_API_KEY:
        data = {"model": "whisper-1"}
        if language in LANGUAGE_CODES:
            data["language"] = LANGUAGE_CODES[language]
        try:
            async with httpx.AsyncClient(timeout=90) as client:
                response = await client.post("https://api.openai.com/v1/audio/transcriptions", headers={"Authorization": f"Bearer {OPENAI_API_KEY}"}, data=data, files={"file": (file.filename or "recording.webm", audio, effective_type)})
            if response.status_code == 401:
                raise HTTPException(status_code=503, detail="Speech service credentials are invalid. Contact the administrator.")
            response.raise_for_status()
            return {"text": response.json().get("text", ""), "language": language}
        except HTTPException:
            raise
        except httpx.TimeoutException:
            raise HTTPException(status_code=504, detail="Speech transcription timed out. Retry with a shorter recording.")
        except httpx.HTTPError:
            raise HTTPException(status_code=502, detail="Speech transcription service is unavailable. Check your connection and retry.")

    try:
        text = await run_in_threadpool(_transcribe_locally, audio, language)
        return {"text": text, "language": language}
    except (ValueError, av.AVError) as exc:
        raise HTTPException(status_code=400, detail="Could not decode audio recording. Please speak clearly and try again.") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Local speech transcription failed. Please try again.") from exc
