import json
from pathlib import Path

from backend.recording import append_turn, create_session, session_folder


def test_session_and_append_turn(tmp_path, monkeypatch):
    from backend import recording
    from dataclasses import replace
    monkeypatch.setattr(recording, "settings", replace(recording.settings, recordings_dir=tmp_path))
    session = create_session()
    folder = session_folder(session["session_id"])
    assert (folder / "metadata.json").exists()
    append_turn(session["session_id"], {"turn_id": "0001", "user": {"transcript": "Bon dia"}})
    data = json.loads((folder / "transcripts" / "conversation.json").read_text())
    assert data["turns"][0]["user"]["transcript"] == "Bon dia"


def test_session_path_traversal_rejected():
    import pytest
    with pytest.raises(ValueError):
        session_folder("../etc")


def test_event_is_persisted(tmp_path, monkeypatch):
    import json
    from dataclasses import replace
    from backend import recording
    monkeypatch.setattr(recording, "settings", replace(recording.settings, recordings_dir=tmp_path))
    session = recording.create_session()
    recording.append_event(session["session_id"], {"event_type": "assistant_interrupted", "turn_id": "0001"})
    data = json.loads((recording.session_folder(session["session_id"]) / "transcripts" / "conversation.json").read_text())
    assert data["events"][0]["event_type"] == "assistant_interrupted"
