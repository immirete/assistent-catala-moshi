from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from .config import settings


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_session(role: dict | None = None, voice: dict | None = None) -> dict:
    settings.recordings_dir.mkdir(parents=True, exist_ok=True)
    session_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ_") + uuid4().hex[:8]
    folder = settings.recordings_dir / session_id
    (folder / "audio").mkdir(parents=True)
    (folder / "transcripts").mkdir()
    data = {
        "session_id": session_id,
        "created_at": utc_now(),
        "language": "ca",
        "role": role,
        "voice": voice,
        "greeting": None,
        "speakers": {"user": "user", "assistant": "assistant"},
        "turns": [],
        "events": [],
    }
    save_json(folder / "metadata.json", {k: v for k, v in data.items() if k != "turns"})
    save_json(folder / "transcripts" / "conversation.json", data)
    return data


def set_greeting(session_id: str, greeting: dict) -> None:
    """Desa la salutació inicial de la sessió (text i, si s'ha pogut, àudio)."""
    folder = session_folder(session_id)
    path = folder / "transcripts" / "conversation.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["greeting"] = greeting
    save_json(path, data)


def session_folder(session_id: str) -> Path:
    # Reject path traversal and only allow the generated session-id character set.
    if not session_id or any(c not in "0123456789T_Zabcdefghijklmnopqrstuvwxyz" for c in session_id):
        raise ValueError("Identificador de sessió no vàlid.")
    folder = settings.recordings_dir / session_id
    if not folder.is_dir():
        raise FileNotFoundError("No existeix aquesta sessió.")
    return folder


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def append_turn(session_id: str, turn: dict) -> None:
    folder = session_folder(session_id)
    path = folder / "transcripts" / "conversation.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["turns"].append(turn)
    save_json(path, data)


def append_event(session_id: str, event: dict) -> None:
    folder = session_folder(session_id)
    path = folder / "transcripts" / "conversation.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("events", []).append(event)
    save_json(path, data)
