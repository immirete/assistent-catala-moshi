#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[[ -x .venv/bin/python ]] || { echo "Executa ./autoconfigurador.sh primer"; exit 1; }
export HF_HOME="$ROOT/models/huggingface"
for d in "$ROOT"/.venv/lib/python*/site-packages/nvidia/*/lib; do
  [[ -d "$d" ]] && export LD_LIBRARY_PATH="${d}${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
done
[[ -n "${EXTRA_LD_LIBRARY_PATH:-}" ]] && export LD_LIBRARY_PATH="${EXTRA_LD_LIBRARY_PATH}${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
.venv/bin/pytest -q
.venv/bin/python - <<'PY'
import asyncio
import httpx
from backend.config import settings
from backend.services import ask_llm, synthesize, transcribe_audio
model = settings.ollama_model.strip()
if not model:
    raise SystemExit("Configura OLLAMA_MODEL a .env abans de les proves funcionals")
print("[TEST] Connexió Ollama i resposta de model...")
answer=ask_llm([{"role":"user", "content":"Respon només: prova correcta."}])
if not answer:
    raise SystemExit("Ollama no ha generat cap resposta")
print(f"[OK] Ollama ({model}): {answer[:120]}")
print("[TEST] Matxa TTS: generant una frase de prova...")
async def run_tts():
    wav=await synthesize("Bon dia! Aquesta és una prova de veu en català.")
    print(f"[OK] Matxa ha generat un WAV de {len(wav)} bytes")
    return wav
wav=asyncio.run(run_tts())
print("[TEST] Faster-Whisper: transcrivint l'àudio de Matxa...")
text, _ = transcribe_audio(wav, ".wav")
if not text:
    raise SystemExit("Whisper no ha detectat text a l'àudio de prova")
print(f"[OK] Whisper: {text}")
PY
