from dataclasses import dataclass
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
os.environ.setdefault("HF_HOME", str(ROOT / "models" / "huggingface"))


@dataclass(frozen=True)
class Settings:
    ollama_host: str = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "")
    # Manté el model carregat a Ollama entre torns (evita recàrregues en fred)
    ollama_keep_alive: str = os.getenv("OLLAMA_KEEP_ALIVE", "30m")
    # Fitxer de rols (prompt de sistema + veu + salutacions inicials)
    roles_file: Path = ROOT / os.getenv("ROLES_FILE", "roles.json")
    # Catàleg de veus i motors TTS
    voices_file: Path = ROOT / os.getenv("VOICES_FILE", "voices.json")
    matxa_api_url: str = os.getenv("MATXA_API_URL", "http://127.0.0.1:8001/api/tts")
    # auto: es dedueix de la URL; tts-api: POST JSON -> WAV; matxa-web: Flask /synthesize
    matxa_api_mode: str = os.getenv("MATXA_API_MODE", "auto")
    matxa_language: str = os.getenv("MATXA_LANGUAGE", "ca-es")
    matxa_voice: str = os.getenv("MATXA_VOICE", "elia")
    matxa_speaker_id: int = int(os.getenv("MATXA_SPEAKER_ID", "3"))
    matxa_n_timesteps: int = int(os.getenv("MATXA_N_TIMESTEPS", "30"))
    matxa_temperature: float = float(os.getenv("MATXA_TEMPERATURE", "0.7"))
    matxa_length_scale: float = float(os.getenv("MATXA_LENGTH_SCALE", "1.0"))
    matxa_timeout: float = float(os.getenv("MATXA_TIMEOUT", "120"))
    whisper_model: str = os.getenv("WHISPER_MODEL", "base")
    whisper_device: str = os.getenv("WHISPER_DEVICE", "cpu")
    whisper_compute_type: str = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
    stt_language: str = os.getenv("STT_LANGUAGE", "ca")
    host: str = os.getenv("HOST", "127.0.0.1")
    port: int = int(os.getenv("PORT", "8000"))
    recordings_dir: Path = ROOT / os.getenv("RECORDINGS_DIR", "recordings")
    system_prompt: str = os.getenv(
        "SYSTEM_PROMPT",
        "Respon sempre en català natural, de manera clara i conversacional.",
    )


settings = Settings()
