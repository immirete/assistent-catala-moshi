from pathlib import Path
import asyncio
import json
import threading
import time

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .recording import (
    append_event,
    append_turn,
    create_session,
    session_folder,
    set_greeting,
    utc_now,
)
from .roles import RoleError, default_role_id, get_role, list_roles, pick_greeting
from .services import ask_llm, synthesize, transcribe_audio, tts_mode, warm_ollama
from .voices import VoiceError, list_engines, list_voices, resolve_voice

ROOT = Path(__file__).resolve().parents[1]
app = FastAPI(title="Assistent de veu en català", version="0.2.0")
app.mount("/static", StaticFiles(directory=ROOT / "frontend"), name="static")
# In-memory context is deliberately simple for this first single-user prototype.
SESSIONS: dict[str, list[dict[str, str]]] = {}
SESSION_SYSTEM: dict[str, str] = {}
SESSION_TTS: dict[str, dict] = {}

# Estat del terme d'escalfament (Whisper + Ollama): només corre un cop per procés.
_warm_lock = threading.Lock()
_warm_state = {"done": False, "running": False}


class SessionEvent(BaseModel):
    event_type: str
    turn_id: str
    timestamp: str
    audio_position_seconds: float | None = None


class NewSessionRequest(BaseModel):
    role_id: str | None = None
    voice_id: str | None = None
    engine_id: str | None = None


class VoiceRequest(BaseModel):
    voice_id: str


def _warmup_worker(session_id: str, greeting_wav: bytes | None) -> None:
    """Escalfa Whisper (transcrivint la salutació) i Ollama en segon pla.

    Així el primer torn de l'usuari no paga la càrrega freda dels models.
    """
    detail: dict = {"stt_ok": False, "stt_transcript": None, "stt_seconds": None, "llm_seconds": None}
    try:
        if greeting_wav:
            started = time.perf_counter()
            try:
                text, _ = transcribe_audio(greeting_wav, ".wav")
                detail["stt_ok"] = bool(text)
                detail["stt_transcript"] = text
            except Exception as exc:
                detail["stt_error"] = str(exc)[:200]
            detail["stt_seconds"] = round(time.perf_counter() - started, 3)
        try:
            detail["llm_seconds"] = round(warm_ollama(), 3)
        except Exception as exc:
            detail["llm_error"] = str(exc)[:200]
        try:
            append_event(session_id, {"event_type": "warmup", "turn_id": "greeting", "timestamp": utc_now(), **detail})
        except Exception:
            pass
    finally:
        with _warm_lock:
            _warm_state["running"] = False
            _warm_state["done"] = True


def _launch_warmup(session_id: str, greeting_wav: bytes | None) -> None:
    with _warm_lock:
        if _warm_state["done"] or _warm_state["running"]:
            return
        _warm_state["running"] = True
    threading.Thread(target=_warmup_worker, args=(session_id, greeting_wav), daemon=True).start()


@app.middleware("http")
async def no_cache_frontend(request, call_next):
    """Evita que el navegador servisca JS/CSS vells després d'actualitzar."""
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/static"):
        response.headers["Cache-Control"] = "no-store"
    return response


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


@app.get("/api/roles")
async def roles_catalog():
    try:
        return {"default": default_role_id(), "roles": list_roles()}
    except RoleError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/voices")
async def voices_catalog(gender: str | None = None):
    try:
        return {"engines": list_engines(), "voices": list_voices(gender=gender)}
    except VoiceError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/sessions")
async def new_session(request: NewSessionRequest | None = None):
    try:
        role = get_role(request.role_id if request else None)
        voice, engine = resolve_voice(
            request.voice_id if request else None,
            role,
            request.engine_id if request else None,
        )
    except (RoleError, VoiceError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    length_scale = role.get("length_scale")
    data = create_session(
        role={"id": role["id"], "label": role["label"]},
        voice={"id": voice["id"], "label": voice["label"], "speaker_id": voice["speaker_id"], "engine": engine["id"]},
    )
    session_id = data["session_id"]
    SESSIONS[session_id] = []
    SESSION_SYSTEM[session_id] = role["system_prompt"]
    SESSION_TTS[session_id] = {
        "voice": voice, "engine": engine, "length_scale": length_scale,
    }

    # L'assistent obre la conversa amb una salutació (àudio si el TTS respon).
    greeting_text = pick_greeting(role)
    greeting_info: dict = {
        "text": greeting_text, "created_at": utc_now(),
        "voice_id": voice["id"], "engine_id": engine["id"],
    }
    greeting_audio_url = None
    greeting_error = None
    greeting_wav = None
    try:
        greeting_wav = await synthesize(
            greeting_text,
            speaker_id=voice["speaker_id"],
            length_scale=length_scale,
            engine=engine,
        )
        (session_folder(session_id) / "audio" / "assistant_greeting.wav").write_bytes(greeting_wav)
        greeting_audio_url = f"/api/audio/{session_id}/assistant_greeting.wav"
        greeting_info["audio_wav"] = "audio/assistant_greeting.wav"
    except Exception as exc:
        greeting_error = str(exc)
        greeting_info["tts_error"] = greeting_error
    set_greeting(session_id, greeting_info)
    SESSIONS[session_id].append({"role": "assistant", "content": greeting_text})
    _launch_warmup(session_id, greeting_wav)

    return {
        "session_id": session_id,
        "created_at": data["created_at"],
        "role": {"id": role["id"], "label": role["label"]},
        "voice": {"id": voice["id"], "label": voice["label"], "speaker_id": voice["speaker_id"]},
        "engine": {"id": engine["id"], "label": engine["label"]},
        "greeting_text": greeting_text,
        "greeting_audio_url": greeting_audio_url,
        "greeting_tts_error": greeting_error,
    }


@app.post("/api/sessions/{session_id}/voice")
async def change_voice(session_id: str, request: VoiceRequest):
    try:
        folder = session_folder(session_id)
        voice = resolve_voice(request.voice_id, None, None)[0]
    except (ValueError, FileNotFoundError, VoiceError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    current = SESSION_TTS.get(session_id, {"length_scale": None, "engine": None})
    engine = current.get("engine") or resolve_voice(voice["id"], None, None)[1]
    SESSION_TTS[session_id] = {
        "voice": voice, "engine": engine, "length_scale": current.get("length_scale"),
    }
    import json as _json  # persistència a la sessió
    conv_path = folder / "transcripts" / "conversation.json"
    if conv_path.is_file():
        data = _json.loads(conv_path.read_text(encoding="utf-8"))
        data["voice"] = {"id": voice["id"], "label": voice["label"], "speaker_id": voice["speaker_id"], "engine": engine["id"]}
        conv_path.write_text(_json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"session_id": session_id, "voice": {"id": voice["id"], "label": voice["label"], "speaker_id": voice["speaker_id"]}}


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
        answer = await asyncio.to_thread(
            ask_llm, history, SESSION_SYSTEM.get(session_id, settings.system_prompt)
        )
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
        tts = SESSION_TTS.get(session_id, {})
        voice = tts.get("voice") or {}
        assistant_wav = await synthesize(
            answer,
            speaker_id=voice.get("speaker_id"),
            length_scale=tts.get("length_scale"),
            engine=tts.get("engine"),
        )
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
