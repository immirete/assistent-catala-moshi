"""Tests del catàleg de veus i motors TTS."""
import pytest

from backend import voices


def test_catalog_lists_engines_and_voices():
    engines = voices.list_engines()
    assert engines and {"id", "label", "mode", "url"} <= set(engines[0])
    all_voices = voices.list_voices()
    assert len(all_voices) >= 16
    assert all({"id", "label", "speaker_id", "engine"} <= set(v) for v in all_voices)


def test_female_filter():
    female = voices.list_voices(gender="F")
    assert female
    assert all(v["gender"] == "F" for v in female)
    ids = {v["id"] for v in female}
    assert {"elia", "olga", "emma", "gina", "berta", "laura"} <= ids


def test_resolve_voice_prefers_explicit_over_role():
    role = {"voice_id": "elia"}
    voice, engine = voices.resolve_voice("olga", role)
    assert voice["id"] == "olga"
    assert engine["id"] == voice["engine"]
    voice2, _ = voices.resolve_voice(None, role)
    assert voice2["id"] == "elia"


def test_unknown_voice_raises():
    with pytest.raises(voices.VoiceError):
        voices.get_voice("no_existeix")


def test_unknown_engine_raises():
    with pytest.raises(voices.VoiceError):
        voices.resolve_voice("elia", None, "motor-inventat")
