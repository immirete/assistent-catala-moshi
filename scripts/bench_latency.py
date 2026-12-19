"""Mide latencias por etapa de la cascada (STT, LLM, TTS) con los servicios en marcha."""
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.services import ask_llm, synthesize, transcribe_audio

wav = Path("/tmp/test_user.wav").read_bytes()

# calentamiento (carga de modelos en memoria/GPU)
transcribe_audio(wav, ".wav")
ask_llm([{"role": "user", "content": "Digues hola."}])
asyncio.run(synthesize("Hola."))

t = time.perf_counter()
text, _ = transcribe_audio(wav, ".wav")
print(f"STT whisper medium cuda (audio 5.9s): {time.perf_counter()-t:.2f}s -> {text[:60]}")

t = time.perf_counter()
ans = ask_llm([{"role": "user", "content": "Explica en dues frases que fas si algu no recorda si ha pres la medicacio."}])
print(f"LLM salamandra (respuesta {len(ans.split())} palabras / {len(ans)} chars): {time.perf_counter()-t:.2f}s")

t = time.perf_counter()
audio = asyncio.run(synthesize(ans))
print(f"TTS matxa 20 steps (wav {len(audio)} bytes): {time.perf_counter()-t:.2f}s")

t = time.perf_counter()
asyncio.run(synthesize("Si, molt be."))
print(f"TTS frase corta: {time.perf_counter()-t:.2f}s")
