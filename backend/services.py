from functools import lru_cache
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import urlparse

import httpx
from faster_whisper import WhisperModel
from ollama import Client

from .config import Settings, settings


@lru_cache(maxsize=1)
def whisper_model() -> WhisperModel:
    return WhisperModel(
        settings.whisper_model,
        device=settings.whisper_device,
        compute_type=settings.whisper_compute_type,
        cpu_threads=2,
        num_workers=1,
    )


@lru_cache(maxsize=1)
def ollama_client() -> Client:
    return Client(host=settings.ollama_host)


def transcribe_audio(audio: bytes, suffix: str = ".webm") -> tuple[str, bytes]:
    """Decode browser audio to canonical 16 kHz mono PCM WAV and transcribe it."""
    if not audio or len(audio) < 500:
        raise ValueError(f"Àudio buit o massa curt ({len(audio) if audio else 0} bytes).")

    with tempfile.TemporaryDirectory(prefix="assistent-audio-") as tmp:
        source = Path(tmp) / f"input{suffix}"
        wav_path = Path(tmp) / "input_16k.wav"
        source.write_bytes(audio)
        result = subprocess.run(
            [
                "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(source), "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
                str(wav_path),
            ],
            capture_output=True,
            text=True,
            timeout=45,
        )
        if result.returncode or not wav_path.exists() or wav_path.stat().st_size < 1000:
            detail = (result.stderr or "WAV buit o invàlid")[-1200:]
            raise ValueError(f"No s'ha pogut descodificar l'àudio amb FFmpeg: {detail}")

        wav_bytes = wav_path.read_bytes()
        segments, _ = whisper_model().transcribe(
            str(wav_path),
            language=settings.stt_language,
            beam_size=5,
            best_of=5,
            temperature=0.0,
            condition_on_previous_text=False,
            vad_filter=True,
            no_speech_threshold=0.6,
            log_prob_threshold=-0.8,
            compression_ratio_threshold=2.0,
        )
        transcript = " ".join(segment.text.strip() for segment in segments).strip()
        if transcript:
            # faster-whisper amb VAD pot perdre la majúscula inicial del primer segment
            transcript = transcript[0].upper() + transcript[1:]
        if not transcript:
            raise ValueError("Whisper no ha detectat cap frase. Torna-ho a provar parlant una mica més.")
        return transcript, wav_bytes


def ask_llm(history: list[dict[str, str]], system_prompt: str | None = None) -> str:
    if not settings.ollama_model:
        raise RuntimeError("Falta OLLAMA_MODEL al fitxer .env. Executa ollama list i configura'l.")
    prompt = system_prompt or settings.system_prompt
    response = ollama_client().chat(
        model=settings.ollama_model,
        messages=[{"role": "system", "content": prompt}, *history[-16:]],
        options={"temperature": 0.7},
        keep_alive=settings.ollama_keep_alive,
    )
    answer = response["message"]["content"].strip()
    if not answer:
        raise RuntimeError("El model ha retornat una resposta buida.")
    return answer


def warm_ollama() -> float:
    """Carrega el model a Ollama amb una petició mínima; retorna els segons."""
    import time

    if not settings.ollama_model:
        return 0.0
    started = time.perf_counter()
    ollama_client().chat(
        model=settings.ollama_model,
        messages=[{"role": "user", "content": "Hola"}],
        options={"num_predict": 1},
        keep_alive=settings.ollama_keep_alive,
    )
    return time.perf_counter() - started


def tts_mode(cfg: Settings | None = None) -> str:
    """Resol el protocol del servidor TTS.

    - ``tts-api``: contracte de projecte-aina/tts-api (POST JSON -> WAV directe).
    - ``matxa-web``: Flask local de Matxa (POST /synthesize -> JSON + GET /audio/<fitxer>).
    """
    cfg = cfg or settings
    mode = (cfg.matxa_api_mode or "auto").strip().lower()
    if mode in {"tts-api", "matxa-web"}:
        return mode
    path = urlparse(cfg.matxa_api_url).path.rstrip("/").lower()
    if path.endswith("/synthesize"):
        return "matxa-web"
    return "tts-api"


def _check_wav(content: bytes, source: str) -> bytes:
    if not content.startswith(b"RIFF") or b"WAVE" not in content[:16]:
        raise RuntimeError(f"{source} no ha retornat un WAV vàlid (iniciat amb {content[:40]!r}).")
    return content


async def _synthesize_tts_api(text: str, cfg: Settings, url: str | None = None) -> bytes:
    payload = {
        "language": cfg.matxa_language,
        "voice": cfg.matxa_voice,
        "type": "text",
        "text": text,
    }
    headers = {"Accept": "audio/wav, application/octet-stream, */*"}
    target = url or cfg.matxa_api_url
    async with httpx.AsyncClient(timeout=cfg.matxa_timeout) as client:
        response = await client.post(target, json=payload, headers=headers)
        if response.is_error:
            raise RuntimeError(f"Matxa HTTP {response.status_code}: {response.text[:1200]}")
        content = response.content
        if not (content.startswith(b"RIFF") and b"WAVE" in content[:16]):
            content_type = response.headers.get("content-type", "desconegut")
            raise RuntimeError(
                f"Matxa no ha retornat un WAV (Content-Type: {content_type}). "
                f"Resposta: {content[:300]!r}"
            )
        return content


async def _synthesize_matxa_web(
    text: str,
    cfg: Settings,
    speaker_id: int | None = None,
    length_scale: float | None = None,
    url: str | None = None,
) -> bytes:
    payload = {
        "text": text,
        "speaker_id": str(speaker_id if speaker_id is not None else cfg.matxa_speaker_id),
        "n_timesteps": str(cfg.matxa_n_timesteps),
        "temperature": str(cfg.matxa_temperature),
        "length_scale": str(length_scale if length_scale is not None else cfg.matxa_length_scale),
    }
    target = url or cfg.matxa_api_url
    base = urlparse(target)
    audio_base = f"{base.scheme}://{base.netloc}"
    async with httpx.AsyncClient(timeout=cfg.matxa_timeout) as client:
        response = await client.post(target, data=payload)
        if response.is_error:
            raise RuntimeError(f"Matxa HTTP {response.status_code}: {response.text[:1200]}")
        try:
            data = response.json()
        except ValueError as exc:
            raise RuntimeError(f"Matxa no ha retornat JSON: {response.text[:300]!r}") from exc
        if data.get("error"):
            raise RuntimeError(f"Matxa: {data['error']}")
        filename = data.get("filename")
        if not filename:
            raise RuntimeError(f"Matxa no ha indicat cap fitxer: {data!r}")
        audio = await client.get(f"{audio_base}/audio/{filename}")
        if audio.is_error:
            raise RuntimeError(f"Matxa HTTP {audio.status_code} en baixar {filename}")
        return _check_wav(audio.content, "Matxa")


async def synthesize(
    text: str,
    speaker_id: int | None = None,
    length_scale: float | None = None,
    engine: dict | None = None,
) -> bytes:
    """Sintetitza text amb la veu/motor indicats (o els valors del .env)."""
    engine = engine or {}
    mode = engine.get("mode") or tts_mode()
    url = engine.get("url")
    if mode == "matxa-web":
        return await _synthesize_matxa_web(
            text, settings, speaker_id=speaker_id, length_scale=length_scale, url=url
        )
    return await _synthesize_tts_api(text, settings, url=url)
