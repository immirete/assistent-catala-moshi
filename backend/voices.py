"""Catàleg de veus i motors TTS (``voices.json``).

Permet triar la veu (speaker_id dins d'un motor) des de la UI, mostrar les
dades de gènere/accent i, en el futur, declarar més d'un motor TTS.
"""

from __future__ import annotations

import json
from functools import lru_cache

from .config import settings


class VoiceError(ValueError):
    """Veu o motor inexistent o catàleg mal format."""


@lru_cache(maxsize=1)
def _load() -> dict:
    path = settings.voices_file
    if not path.is_file():
        raise VoiceError(f"No existeix el fitxer de veus: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise VoiceError(f"JSON de veus invàlid ({path}): {exc}") from exc
    engines = data.get("engines")
    voices = data.get("voices")
    if not isinstance(engines, list) or not engines:
        raise VoiceError(f"El fitxer de veus ha de tenir una llista 'engines' no buida: {path}")
    if not isinstance(voices, list) or not voices:
        raise VoiceError(f"El fitxer de veus ha de tenir una llista 'voices' no buida: {path}")
    engine_ids = {e.get("id") for e in engines if isinstance(e, dict)}
    if None in engine_ids:
        raise VoiceError("Cada motor ha de tenir 'id'.")
    seen: set[str] = set()
    for voice in voices:
        if not isinstance(voice, dict):
            raise VoiceError("Cada veu ha de ser un objecte.")
        for key in ("id", "label", "speaker_id", "engine"):
            if key not in voice:
                raise VoiceError(f"Veu sense '{key}': {voice}")
        if voice["id"] in seen:
            raise VoiceError(f"Veu duplicada: {voice['id']}")
        seen.add(voice["id"])
        if voice["engine"] not in engine_ids:
            raise VoiceError(f"La veu '{voice['id']}' apunta a un motor desconegut: {voice['engine']}")
        try:
            int(voice["speaker_id"])
        except (TypeError, ValueError) as exc:
            raise VoiceError(f"speaker_id no vàlid a la veu '{voice['id']}'") from exc
    return data


def list_engines() -> list[dict]:
    return [dict(engine) for engine in _load()["engines"]]


def get_engine(engine_id: str | None = None) -> dict:
    engines = _load()["engines"]
    if engine_id is None:
        return dict(engines[0])
    for engine in engines:
        if engine.get("id") == engine_id:
            return dict(engine)
    raise VoiceError(f"No existeix el motor '{engine_id}'. Disponibles: {', '.join(e['id'] for e in engines)}")


def list_voices(gender: str | None = None, engine_id: str | None = None) -> list[dict]:
    voices = _load()["voices"]
    out = []
    for voice in voices:
        if gender and voice.get("gender", "").upper() != gender.upper():
            continue
        if engine_id and voice.get("engine") != engine_id:
            continue
        out.append(dict(voice))
    return out


def get_voice(voice_id: str | None = None) -> dict:
    voices = _load()["voices"]
    if voice_id is None:
        return dict(voices[0])
    for voice in voices:
        if voice.get("id") == voice_id:
            return dict(voice)
    raise VoiceError(f"No existeix la veu '{voice_id}'. Disponibles: {', '.join(v['id'] for v in voices)}")


def resolve_voice(
    voice_id: str | None = None,
    role: dict | None = None,
    engine_id: str | None = None,
) -> tuple[dict, dict]:
    """Retorna (veu, motor) efectius: voice_id explícit > voice_id del rol > primer."""
    role = role or {}
    if voice_id:
        voice = get_voice(voice_id)
    elif role.get("voice_id"):
        voice = get_voice(role["voice_id"])
    else:
        voice = get_voice(None)
    chosen_engine = engine_id or voice.get("engine")
    engine = get_engine(chosen_engine)
    return voice, engine
