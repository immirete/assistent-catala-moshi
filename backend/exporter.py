"""Exportació de sessions PTT al format de dataset de moshi-finetune.

Per a cada sessió de ``recordings/<id>`` es genera:
  - un WAV estèreo a 24 kHz (Ch0 = assistent, Ch1 = usuari),
  - un JSON d'alineaments per paraula (SPEAKER_MAIN, Ch0) si hi ha disponibles
    l'anotador de whisper-annotator-ca,
  - una línia al fitxer JSONL d'índex amb la durada.

Format esperat per moshi-finetune (vegeu kyutai-labs/moshi-finetune):
  data/
  ├── train.jsonl              {"path": "data_stereo/x.wav", "duration": 12.3}
  └── data_stereo/
      ├── x.wav                estèreo 24 kHz, Ch0=Moshi, Ch1=usuari
      └── x.json               {"alignments": [[paraula, [t0, t1], "SPEAKER_MAIN"], ...]}
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

TARGET_SR = 24000
USER_GAP_SEC = 0.25
ASSISTANT_GAP_SEC = 0.60


@dataclass
class ExportResult:
    wav_path: Path
    duration: float
    timeline: list[dict]
    annotated: bool


def _decode_mono(path: Path, sr: int = TARGET_SR) -> np.ndarray:
    """Decodifica qualsevol àudio a float32 mono 24 kHz amb FFmpeg."""
    cmd = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
        "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "f32le", "pipe:1",
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg no pot llegir {path}: {result.stderr.decode()[-400:]}")
    audio = np.frombuffer(result.stdout, dtype=np.float32).copy()
    if audio.size == 0:
        raise RuntimeError(f"Àudio buit: {path}")
    return audio


def build_stereo_session(session_dir: Path) -> tuple[np.ndarray, list[dict]]:
    """Munta la timeline d'una sessió: torns usuari→assistent amb pauses fixes.

    Retorna un array (mostres, 2) a 24 kHz i la timeline usada (per debug/auditoria).
    """
    conv_path = session_dir / "transcripts" / "conversation.json"
    if not conv_path.is_file():
        raise FileNotFoundError(f"Falta {conv_path}")
    conv = json.loads(conv_path.read_text(encoding="utf-8"))
    turns = conv.get("turns", [])
    if not turns:
        raise ValueError(f"La sessió {session_dir.name} no té cap torn.")

    ch_assistant: list[np.ndarray] = []
    ch_user: list[np.ndarray] = []
    timeline: list[dict] = []
    cursor = 0.0

    def add_silence(seconds: float) -> None:
        nonlocal cursor
        n = int(round(seconds * TARGET_SR))
        if n <= 0:
            return
        silence = np.zeros(n, dtype=np.float32)
        ch_assistant.append(silence)
        ch_user.append(silence.copy())
        cursor += n / TARGET_SR

    # Salutació inicial de l'assistent (Ch0) sense torn d'usuari previ.
    greeting = conv.get("greeting") or {}
    greeting_rel = greeting.get("audio_wav")
    greeting_path = session_dir / greeting_rel if greeting_rel else None
    if greeting_path is not None and greeting_path.is_file():
        greeting_audio = _decode_mono(greeting_path)
        ch_assistant.append(greeting_audio)
        ch_user.append(np.zeros_like(greeting_audio))
        timeline.append({
            "turn_id": "greeting", "role": "assistant",
            "start": 0.0, "end": round(len(greeting_audio) / TARGET_SR, 3),
            "audio": str(greeting_rel),
        })
        cursor += len(greeting_audio) / TARGET_SR
        add_silence(ASSISTANT_GAP_SEC)

    for turn in turns:
        turn_id = turn.get("turn_id", "?")
        user_rel = turn.get("user", {}).get("audio_wav_16khz_mono") or turn.get("user", {}).get("audio_raw")
        user_path = session_dir / user_rel if user_rel else None
        if user_path is None or not user_path.is_file():
            raise FileNotFoundError(f"Torn {turn_id}: falta l'àudio de l'usuari ({user_rel})")
        user = _decode_mono(user_path)
        ch_user.append(user)
        ch_assistant.append(np.zeros_like(user))
        timeline.append({
            "turn_id": turn_id, "role": "user",
            "start": round(cursor, 3), "end": round(cursor + len(user) / TARGET_SR, 3),
            "audio": str(user_rel),
        })
        cursor += len(user) / TARGET_SR
        add_silence(USER_GAP_SEC)

        assistant_rel = turn.get("assistant", {}).get("audio_wav")
        assistant_path = session_dir / assistant_rel if assistant_rel else None
        if assistant_path is not None and assistant_path.is_file():
            assistant = _decode_mono(assistant_path)
            ch_assistant.append(assistant)
            ch_user.append(np.zeros_like(assistant))
            timeline.append({
                "turn_id": turn_id, "role": "assistant",
                "start": round(cursor, 3), "end": round(cursor + len(assistant) / TARGET_SR, 3),
                "audio": str(assistant_rel),
            })
            cursor += len(assistant) / TARGET_SR
            add_silence(ASSISTANT_GAP_SEC)

    left = np.concatenate(ch_assistant) if ch_assistant else np.zeros(0, dtype=np.float32)
    right = np.concatenate(ch_user) if ch_user else np.zeros(0, dtype=np.float32)
    stereo = np.stack([left, right], axis=1)
    return stereo, timeline


def write_stereo_wav(path: Path, stereo: np.ndarray, sr: int = TARGET_SR) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(stereo, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(pcm.tobytes())


def discover_annotator(explicit: str | Path | None = None) -> tuple[Path, Path] | None:
    """Troba una instal·lació de whisper-annotator-ca (annotate.py + python del venv)."""
    candidates = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    if os.getenv("WHISPER_ANNOTATOR_DIR"):
        candidates.append(Path(os.environ["WHISPER_ANNOTATOR_DIR"]).expanduser())
    candidates += [Path.home() / "annotator", Path.home() / "moshiTraining" / "annotator"]
    for directory in candidates:
        script = directory / "annotate.py"
        if not script.is_file():
            continue
        python = directory / ".venv" / "bin" / "python"
        if not python.is_file():
            python = Path(sys.executable)
        return directory, python
    return None


def annotate_channel0(
    wav_path: Path,
    annotator_dir: Path,
    python: Path,
    whisper_model: str = "large-v3",
    language: str = "ca",
) -> bool:
    """Executa annotate.py (Whisper amb timestamps) sobre el canal 0 del WAV.

    Genera ``<wav_path>.json`` amb alineaments etiquetats SPEAKER_MAIN, que és
    el que moshi-finetune llegeix per al texto de Moshi (keep_main_only=True).
    """
    egs_path = wav_path.with_suffix(".egs.jsonl")
    egs_path.write_text(json.dumps({"path": str(wav_path.resolve())}) + "\n", encoding="utf-8")
    cmd = [
        str(python), "annotate.py", str(egs_path),
        "--local", "--lang", language, "--whisper_model", whisper_model,
    ]
    env = dict(os.environ)
    # En GPU de >=16 GB l'anotador carrega fp32 (~6-9 GB de VRAM). Forcem fp16
    # per defecte per conviure amb Ollama/Matxa a la mateixa targeta.
    env.setdefault("WHISPER_FP16", "1")
    try:
        result = subprocess.run(cmd, cwd=str(annotator_dir), capture_output=True, text=True, env=env)
    finally:
        egs_path.unlink(missing_ok=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"annotate.py ha fallat (codi {result.returncode}): "
            f"{(result.stderr or result.stdout)[-800:]}"
        )
    return wav_path.with_suffix(".json").is_file()


def export_sessions(
    recordings_dir: Path,
    out_dir: Path,
    session_ids: list[str] | None = None,
    annotator: tuple[Path, Path] | None = None,
    whisper_model: str = "large-v3",
    annotate: bool = True,
    val_fraction: float = 0.0,
) -> dict:
    """Exporta totes (o algunes) les sessions al directori de dataset de Moshi."""
    recordings_dir = recordings_dir.resolve()
    out_dir = out_dir.resolve()
    stereo_dir = out_dir / "data_stereo"
    stereo_dir.mkdir(parents=True, exist_ok=True)

    if session_ids:
        sessions = [recordings_dir / sid for sid in session_ids]
    else:
        sessions = sorted(p for p in recordings_dir.iterdir() if p.is_dir() and (p / "transcripts" / "conversation.json").is_file())

    entries: list[dict] = []
    manifest: dict = {"sessions": [], "annotator": None}
    if annotator:
        manifest["annotator"] = {"dir": str(annotator[0]), "whisper_model": whisper_model}

    for session_dir in sessions:
        stereo, timeline = build_stereo_session(session_dir)
        wav_path = stereo_dir / f"{session_dir.name}.wav"
        write_stereo_wav(wav_path, stereo)
        duration = round(stereo.shape[0] / TARGET_SR, 3)
        annotated = False
        annotation_error = None
        if annotate and annotator:
            try:
                annotated = annotate_channel0(wav_path, annotator[0], annotator[1], whisper_model=whisper_model)
            except Exception as exc:  # l'exportació del WAV s'ha de conservar encara que falli l'anotador
                annotation_error = str(exc)
        entries.append({"path": str(wav_path.relative_to(out_dir)), "duration": duration})
        manifest["sessions"].append({
            "session_id": session_dir.name, "wav": str(wav_path.relative_to(out_dir)),
            "duration": duration, "annotated": annotated,
            "annotation_error": annotation_error, "timeline": timeline,
        })

    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    val_entries: list[dict] = []
    train_entries = entries
    if val_fraction > 0 and len(entries) > 1:
        n_val = max(1, int(round(len(entries) * val_fraction)))
        val_entries = entries[:n_val]
        train_entries = entries[n_val:]

    def write_jsonl(path: Path, rows: list[dict]) -> None:
        with path.open("w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    write_jsonl(out_dir / "train.jsonl", train_entries)
    if val_entries:
        write_jsonl(out_dir / "val.jsonl", val_entries)
    return {
        "n_sessions": len(entries), "n_annotated": sum(1 for s in manifest["sessions"] if s["annotated"]),
        "train_jsonl": str(out_dir / "train.jsonl"), "val_jsonl": str(out_dir / "val.jsonl") if val_entries else None,
        "out_dir": str(out_dir),
    }
