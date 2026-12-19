from pathlib import Path
import asyncio
import json

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .recording import append_event, append_turn, create_session, session_folder, utc_now
from .services import ask_llm, synthesize, transcribe_audio, tts_mode

ROOT = Path(__file__).resolve().parents[1]
app = FastAPI(title="Assistent de veu en català", version="0.1.0")
app.mount("/static", StaticFiles(directory=ROOT / "frontend"), name="static")
# In-memory context is deliberately simple for this first single-user prototype.
SESSIONS: dict[str, list[dict[str, str]]] = {}


class SessionEvent(BaseModel):
    event_type: str
    turn_id: str
    timestamp: str
    audio_position_seconds: float | None = None


@app.get("/")
async def index():
    return FileResponse(ROOT / "frontend" / "index.html")


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "ollama_model_configured": bool(settings.ollama_model),
        "ollama_model": settings.ollama_model,
        "matxa_url": settings.matxa_api_url,
        "tts_mode": tts_mode(),
        "whisper_model": settings.whisper_model,
        "whisper_device": settings.whisper_device,
    }


@app.post("/api/sessions")
async def new_session():
    data = create_session()
    SESSIONS[data["session_id"]] = []
    return {"session_id": data["session_id"], "created_at": data["created_at"]}


@app.post("/api/turn")
async def new_turn(
    session_id: str = Form(...),
    audio: UploadFile = File(...),
    recording_started_at: str = Form(...),
    recording_ended_at: str = Form(...),
):
    try:
        folder = session_folder(session_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    raw_audio = await audio.read()
    if len(raw_audio) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="L'àudio supera el límit de 25 MB.")
    suffix = Path(audio.filename or "recording.webm").suffix.lower()
    if suffix not in {".webm", ".ogg", ".wav", ".mp4", ".m4a"}:
        suffix = ".webm"

    turn_id = f"{len(SESSIONS.get(session_id, [])) + 1:04d}"
    started_at = recording_started_at
    try:
        transcript, user_wav = await asyncio.to_thread(transcribe_audio, raw_audio, suffix)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Error de transcripció: {exc}") from exc

    history = SESSIONS.setdefault(session_id, [])
    history.append({"role": "user", "content": transcript})
    try:
        answer = await asyncio.to_thread(ask_llm, history)
    except Exception as exc:
        history.pop()
        raise HTTPException(status_code=502, detail=f"Error de Salamandra/Ollama: {exc}") from exc
    history.append({"role": "assistant", "content": answer})

    audio_dir = folder / "audio"
    user_raw_path = audio_dir / f"user_{turn_id}{suffix}"
    user_wav_path = audio_dir / f"user_{turn_id}.wav"
    user_raw_path.write_bytes(raw_audio)
    user_wav_path.write_bytes(user_wav)

    assistant_audio_url = None
    tts_error = None
    try:
        assistant_wav = await synthesize(answer)
        (audio_dir / f"assistant_{turn_id}.wav").write_bytes(assistant_wav)
        assistant_audio_url = f"/api/audio/{session_id}/assistant_{turn_id}.wav"
    except Exception as exc:
        tts_error = str(exc)

    turn = {
        "turn_id": turn_id,
        "started_at": started_at,
        "completed_at": utc_now(),
        "speaker_order": ["user", "assistant"],
        "user": {
            "transcript": transcript,
            "recording_started_at": recording_started_at,
            "recording_ended_at": recording_ended_at,
            "audio_raw": f"audio/user_{turn_id}{suffix}",
            "audio_wav_16khz_mono": f"audio/user_{turn_id}.wav",
        },
        "assistant": {
            "text": answer,
            "audio_wav": f"audio/assistant_{turn_id}.wav" if assistant_audio_url else None,
            "tts_error": tts_error,
        },
        "interaction_mode": "push_to_talk",
    }
    append_turn(session_id, turn)
    return {
        "turn_id": turn_id,
        "transcript": transcript,
        "answer": answer,
        "audio_url": assistant_audio_url,
        "tts_error": tts_error,
    }


@app.post("/api/sessions/{session_id}/events")
async def log_session_event(session_id: str, event: SessionEvent):
    try:
        session_folder(session_id)
        append_event(session_id, event.model_dump())
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"status": "recorded"}


@app.get("/api/audio/{session_id}/{filename}")
async def get_audio(session_id: str, filename: str):
    try:
        folder = session_folder(session_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not filename.startswith("assistant_") or not filename.endswith(".wav") or "/" in filename:
        raise HTTPException(status_code=400, detail="Nom de fitxer no vàlid.")
    path = folder / "audio" / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="No s'ha trobat l'àudio.")
    return FileResponse(path, media_type="audio/wav", filename=filename)


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str):
    try:
        folder = session_folder(session_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    path = folder / "transcripts" / "conversation.json"
    return json.loads(path.read_text(encoding="utf-8"))
