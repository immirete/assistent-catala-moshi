#!/usr/bin/env bash
# autoconfigurador.sh — instal·lació i diagnòstic de l'Assistent de veu en català.
#
#   ./autoconfigurador.sh                 instal·la/repara dependències i .env
#   ./autoconfigurador.sh --check         només estat dels serveis i eines
#   ./autoconfigurador.sh --test          executa la suite de tests
#   ./autoconfigurador.sh --with-cuda     instal·la també les llibreries CUDA al venv (~1,3 GB)
#   ./autoconfigurador.sh --pull-model [NOM]  baixa un model a Ollama (per defecte Salamandra 7B)
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
MODE="${1:---install}"
UV=""
DEFAULT_OLLAMA_MODEL="hdnh2006/salamandra-7b-instruct"
PULL_MODEL=""
WITH_CUDA=0

ok(){ printf '\033[32m[OK]\033[0m %s\n' "$*"; }
warn(){ printf '\033[33m[AVÍS]\033[0m %s\n' "$*"; }
fail(){ printf '\033[31m[ERROR]\033[0m %s\n' "$*" >&2; exit 1; }
step(){ printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }

find_uv(){
  if command -v uv >/dev/null 2>&1; then UV="$(command -v uv)"; return 0; fi
  for x in "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do [[ -x "$x" ]] && { UV="$x"; return 0; }; done
  return 1
}
env_get(){ [[ -f .env ]] && sed -n "s/^$1=//p" .env | tail -1 | tr -d '\r' || true; }
env_set(){
  local key="$1" value="$2"
  [[ -f .env ]] || cp .env.example .env
  if grep -q "^${key}=" .env; then
    sed -i "s|^${key}=.*|${key}=${value}|" .env
  else
    printf '%s=%s\n' "$key" "$value" >> .env
  fi
}
http_ok(){ curl -fsS -o /dev/null --max-time 2 "$1" 2>/dev/null; }
probe_matxa(){
  # Retorna la primera URL de TTS coneguda que respongui (mode matxa-web o tts-api)
  local http_ok_codes
  if curl -s -o /dev/null --max-time 2 -w '%{http_code}' "http://127.0.0.1:5001/" 2>/dev/null | grep -qE '^(200|30[0-9])$'; then
    echo "http://127.0.0.1:5001/synthesize"; return 0
  fi
  if curl -s -o /dev/null --max-time 2 -w '%{http_code}' "http://127.0.0.1:8001/api/tts" 2>/dev/null | grep -qE '^(200|400|405|422)$'; then
    echo "http://127.0.0.1:8001/api/tts"; return 0
  fi
  return 1
}
check(){
  step "Eines de sistema"
  for x in ffmpeg curl git; do command -v "$x" >/dev/null 2>&1 && ok "$x" || warn "Falta $x"; done
  find_uv && ok "$("$UV" --version)" || warn "Falta uv"
  command -v ollama >/dev/null 2>&1 && ok "ollama: $(command -v ollama)" || warn "Falta ollama"
  [[ -x .venv/bin/python ]] && ok "Entorn .venv existent" || warn "Falta .venv"
  if [[ -x .venv/bin/python ]]; then
    .venv/bin/python - <<'PY'
import importlib.util
for mod in ("fastapi", "uvicorn", "faster_whisper", "ollama", "httpx"):
    print(("[OK] " if importlib.util.find_spec(mod) else "[FALTA] ") + mod)
PY
  fi
  if [[ -f .env ]]; then
    MODEL="$(env_get OLLAMA_MODEL)"
    [[ -n "$MODEL" ]] && ok "OLLAMA_MODEL=$MODEL" || warn "Configura OLLAMA_MODEL al fitxer .env (o executa --pull-model)"
    ok "WHISPER_MODEL=$(env_get WHISPER_MODEL) (device=$(env_get WHISPER_DEVICE))"
  else warn "Encara no existeix .env"; fi
  if curl -fsS --max-time 2 http://127.0.0.1:11434/api/tags -o /tmp/assistant-ollama.json 2>/dev/null; then
    ok "Ollama respon al port 11434"
    .venv/bin/python - <<'PY' 2>/dev/null || true
import json
try:
    data = json.load(open('/tmp/assistant-ollama.json'))
    names = [m.get('name', '') for m in data.get('models', [])]
    print("     models:", ", ".join(names) if names else "(cap)")
except Exception:
    pass
PY
  else warn "Ollama no respon al port 11434 (executa: ollama serve)"; fi
  MATXA_URL="$(env_get MATXA_API_URL)"
  if [[ -n "$MATXA_URL" ]] && probe_matxa_ok "$MATXA_URL"; then
    ok "TTS accessible: $MATXA_URL"
  else
    CAND="$(probe_matxa || true)"
    if [[ -n "$CAND" ]]; then warn "El .env apunta a $MATXA_URL però hi ha TTS a $CAND (executa ./autoconfigurador.sh per actualitzar-ho)"
    else warn "TTS no accessible a $MATXA_URL. Arrenca Matxa (tts-api o matxa-web) abans de parlar."; fi
  fi
}
probe_matxa_ok(){
  local url="$1" base mode
  if [[ "$url" == */synthesize ]]; then
    base="${url%/synthesize}"
    curl -s -o /dev/null --max-time 2 -w '%{http_code}' "$base/" 2>/dev/null | grep -qE '^(200|30[0-9])$'
  else
    curl -s -o /dev/null --max-time 2 -w '%{http_code}' "$url" 2>/dev/null | grep -qE '^(200|400|405|422)$'
  fi
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check) MODE="--check"; shift ;;
    --test) MODE="--test"; shift ;;
    --with-cuda) WITH_CUDA=1; shift ;;
    --pull-model) MODE="--pull-model"; PULL_MODEL="${2:-$DEFAULT_OLLAMA_MODEL}"; [[ $# -ge 2 ]] && shift 2 || shift ;;
    --install|"") MODE="--install"; shift ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) fail "Ús: $0 [--install|--check|--test|--with-cuda|--pull-model [NOM]]" ;;
  esac
done

case "$MODE" in
  --check) check; exit 0 ;;
  --test)
    [[ -x .venv/bin/pytest ]] || fail "Falta .venv. Executa ./autoconfigurador.sh"
    exec .venv/bin/pytest -q ;;
  --pull-model)
    command -v ollama >/dev/null 2>&1 || fail "Ollama no està instal·lat."
    curl -fsS --max-time 2 http://127.0.0.1:11434/api/tags >/dev/null 2>&1 || fail "Ollama no respon. Arrenca'l amb: ollama serve"
    step "Descarregant model $PULL_MODEL"
    ollama pull "$PULL_MODEL"
    env_set OLLAMA_MODEL "$PULL_MODEL"
    ok "OLLAMA_MODEL actualitzat a $PULL_MODEL"
    exit 0 ;;
esac

step "Comprovant el sistema"
[[ "$(uname -s)" == Linux ]] || warn "Aquest instal·lador està pensat per Linux; continuaré igualment."
if [[ -f /etc/os-release ]]; then . /etc/os-release; warn "Distribució detectada: ${PRETTY_NAME:-desconeguda}"; fi
HAS_SUDO=0
if command -v sudo >/dev/null 2>&1; then HAS_SUDO=1; fi

step "Instal·lant només les eines APT que falten"
NEED=()
for p in ffmpeg curl git; do dpkg -s "$p" >/dev/null 2>&1 || NEED+=("$p"); done
if ((${#NEED[@]})); then
  if ((HAS_SUDO)); then sudo apt-get update && sudo apt-get install -y "${NEED[@]}"
  else warn "Falten eines (${NEED[*]}) i no hi ha sudo; instal·la-les manualment."; fi
else ok "FFmpeg, curl i git ja estan instal·lats"; fi

step "Comprovant uv"
if ! find_uv; then curl -LsSf https://astral.sh/uv/install.sh | sh; find_uv || fail "No s'ha pogut instal·lar uv"; fi
ok "$("$UV" --version)"

step "Creant o actualitzant el .venv del projecte"
"$UV" python install 3.12
"$UV" sync --python 3.12 --group dev
ok "Dependències instal·lades a $ROOT/.venv"

step "Creant .env si encara no existeix"
[[ -f .env ]] || cp .env.example .env
ok ".env llest"

# CUDA per a faster-whisper: calen les rodes nvidia-cublas-cu12 i nvidia-cudnn-cu12
if [[ "$WITH_CUDA" == 1 || "$(env_get WHISPER_DEVICE)" == "cuda" ]]; then
  if command -v nvidia-smi >/dev/null 2>&1; then
    step "Instal·lant llibreries CUDA al venv (extra 'cuda', ~1,3 GB)"
    "$UV" sync --python 3.12 --group dev --extra cuda
    ok "Llibreries CUDA instal·lades (les trobarà start.sh automàticament)"
  else
    warn "WHISPER_DEVICE=cuda però no s'ha detectat cap GPU NVIDIA; no s'instal·la l'extra cuda."
  fi
fi

step "Comprovant Ollama"
if ! command -v ollama >/dev/null 2>&1; then
  if ((HAS_SUDO)); then
    curl -fsSL https://ollama.com/install.sh | sh
  else
    step "Instal·lant Ollama en espai d'usuari (~/.local)"
    TARBALL="$HOME/Descargas/ollama-linux-amd64.tar.zst"
    mkdir -p "$HOME/Descargas" "$HOME/.local"
    curl -fL --retry 3 -o "$TARBALL" https://github.com/ollama/ollama/releases/latest/download/ollama-linux-amd64.tar.zst
    tar --zstd -xf "$TARBALL" -C "$HOME/.local"
    rm -f "$TARBALL"
    export PATH="$HOME/.local/bin:$PATH"
  fi
fi
command -v ollama >/dev/null 2>&1 && ok "ollama: $(command -v ollama)" || warn "Ollama no s'ha pogut instal·lar; fes-ho manualment."

if curl -fsS --max-time 3 http://127.0.0.1:11434/api/tags -o /tmp/assistant-ollama.json; then
  step "Detectant model català a Ollama"
  DETECTED="$(.venv/bin/python - <<'PY'
import json
try:
    data = json.load(open('/tmp/assistant-ollama.json'))
    names = [m.get('name', '') for m in data.get('models', [])]
    print(next((n for n in names if 'salamandra' in n.lower()), ''))
except Exception:
    print('')
PY
)"
  CURRENT="$(env_get OLLAMA_MODEL)"
  if [[ -z "$CURRENT" && -n "$DETECTED" ]]; then
    env_set OLLAMA_MODEL "$DETECTED"
    ok "Model Salamandra detectat: $DETECTED"
  elif [[ -n "$CURRENT" ]]; then ok "Es conserva OLLAMA_MODEL=$CURRENT"
  else
    warn "No he trobat cap model amb 'salamandra'. Mira ollama list i executa:"
    warn "  ./autoconfigurador.sh --pull-model   # baixa $DEFAULT_OLLAMA_MODEL"
    warn "  o edita OLLAMA_MODEL al .env"
  fi
else
  warn "Ollama no està en marxa. Arrenca'l amb 'ollama serve' i torna a executar ./autoconfigurador.sh --check"
fi

step "Descarregant el model Whisper si encara no està a la cache"
export HF_HOME="$ROOT/models/huggingface"
mkdir -p "$HF_HOME"
WHISPER_MODEL="$(env_get WHISPER_MODEL)"
WHISPER_MODEL="${WHISPER_MODEL:-base}"
.venv/bin/python - "$WHISPER_MODEL" <<'PY'
import sys
from faster_whisper import WhisperModel
name = sys.argv[1]
print(f"Carregant Whisper {name}; si no existeix a la cache es descarregarà ara...")
WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=2, num_workers=1)
print("[OK] Whisper carregat")
PY

step "Descarregant assets del VAD (Silero al navegador)"
if [[ -f "$ROOT/scripts/fetch_vad_assets.sh" ]]; then
  bash "$ROOT/scripts/fetch_vad_assets.sh" || warn "No s'han pogut baixar els assets VAD (el mode mans lliures quedarà desactivat)."
else
  warn "Falta scripts/fetch_vad_assets.sh"
fi

step "Detectant el servidor TTS"
MATXA_URL="$(env_get MATXA_API_URL)"
if [[ -n "$MATXA_URL" ]] && probe_matxa_ok "$MATXA_URL"; then
  ok "TTS accessible a $MATXA_URL"
else
  CAND="$(probe_matxa || true)"
  if [[ -n "$CAND" ]]; then
    env_set MATXA_API_URL "$CAND"
    ok "TTS detectat i configurat al .env: $CAND"
  else
    warn "TTS no accessible. L'assistent funcionarà en mode text fins que arrenquis un servidor TTS."
    warn "Opcions: projecte-aina/tts-api a http://127.0.0.1:8001/api/tts o matxa-web a http://127.0.0.1:5001/synthesize"
    warn "Ajusta MATXA_API_URL al .env quan el tinguis en marxa."
  fi
fi

step "Final"
check
printf '\nInstal·lació completada. Configura .env i executa ./start.sh\n'
