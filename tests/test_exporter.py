"""Tests de l'exportador de sessions PTT al format de moshi-finetune."""
import json
import wave
from pathlib import Path

import numpy as np

from backend.exporter import TARGET_SR, export_sessions


def _write_wav(path: Path, seconds: float, sr: int, channels: int = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(seconds * sr)
    pcm = (np.sin(np.arange(n) / 20.0) * 5000).astype("<i2")
    data = np.repeat(pcm[:, None], channels, axis=1) if channels > 1 else pcm
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(data.tobytes())


def _make_session(base: Path, session_id: str, n_turns: int = 2) -> Path:
    folder = base / session_id
    turns = []
    for i in range(1, n_turns + 1):
        tid = f"{i:04d}"
        _write_wav(folder / "audio" / f"user_{tid}.wav", 1.0, 16000)
        _write_wav(folder / "audio" / f"assistant_{tid}.wav", 1.5, 22050)
        turns.append({
            "turn_id": tid,
            "speaker_order": ["user", "assistant"],
            "user": {"transcript": "Hola", "audio_wav_16khz_mono": f"audio/user_{tid}.wav"},
            "assistant": {"text": "Bon dia", "audio_wav": f"audio/assistant_{tid}.wav"},
        })
    (folder / "transcripts").mkdir(parents=True, exist_ok=True)
    (folder / "transcripts" / "conversation.json").write_text(
        json.dumps({"session_id": session_id, "turns": turns}), encoding="utf-8"
    )
    return folder


def test_export_builds_stereo_24k_and_jsonl(tmp_path):
    recordings = tmp_path / "recordings"
    _make_session(recordings, "sess_a", n_turns=2)
    out = tmp_path / "dataset"

    result = export_sessions(recordings, out, annotate=False)

    assert result["n_sessions"] == 1
    wav_path = out / "data_stereo" / "sess_a.wav"
    assert wav_path.is_file()
    with wave.open(str(wav_path), "rb") as handle:
        assert handle.getnchannels() == 2
        assert handle.getframerate() == TARGET_SR
        assert handle.getsampwidth() == 2
        # 2 torns: (1.0 + 0.25 + 1.5 + 0.60) * 2 = 6.7 s
        duration = handle.getnframes() / handle.getframerate()
        assert abs(duration - 6.7) < 0.05

    lines = (out / "train.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row["path"] == "data_stereo/sess_a.wav"
    assert abs(row["duration"] - 6.7) < 0.05

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    roles = [item["role"] for item in manifest["sessions"][0]["timeline"]]
    assert roles == ["user", "assistant", "user", "assistant"]


def test_export_tolerates_missing_assistant_audio(tmp_path):
    recordings = tmp_path / "recordings"
    folder = _make_session(recordings, "sess_b", n_turns=1)
    (folder / "audio" / "assistant_0001.wav").unlink()
    out = tmp_path / "dataset"

    result = export_sessions(recordings, out, annotate=False)

    assert result["n_sessions"] == 1
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    roles = [item["role"] for item in manifest["sessions"][0]["timeline"]]
    assert roles == ["user"]


def test_export_includes_greeting_in_ch0(tmp_path):
    recordings = tmp_path / "recordings"
    folder = _make_session(recordings, "sess_g", n_turns=1)
    _write_wav(folder / "audio" / "assistant_greeting.wav", 2.0, 22050)
    conv_path = folder / "transcripts" / "conversation.json"
    conv = json.loads(conv_path.read_text(encoding="utf-8"))
    conv["greeting"] = {"text": "Bon dia!", "audio_wav": "audio/assistant_greeting.wav"}
    conv_path.write_text(json.dumps(conv), encoding="utf-8")
    out = tmp_path / "dataset"

    export_sessions(recordings, out, annotate=False)

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    timeline = manifest["sessions"][0]["timeline"]
    assert timeline[0]["turn_id"] == "greeting"
    assert timeline[0]["role"] == "assistant"
    assert timeline[0]["start"] == 0.0
    assert abs(timeline[0]["end"] - 2.0) < 0.05
    # El torn d'usuari comença després del saludo i de la pausa fixa (0.60 s)
    assert abs(timeline[1]["start"] - 2.6) < 0.05


def test_export_splits_validation(tmp_path):
    recordings = tmp_path / "recordings"
    for name in ("s1", "s2", "s3", "s4"):
        _make_session(recordings, name, n_turns=1)
    out = tmp_path / "dataset"

    result = export_sessions(recordings, out, annotate=False, val_fraction=0.25)

    assert (out / "val.jsonl").is_file()
    assert len((out / "train.jsonl").read_text().strip().splitlines()) == 3
    assert len((out / "val.jsonl").read_text().strip().splitlines()) == 1
    assert result["val_jsonl"] == str(out / "val.jsonl")
