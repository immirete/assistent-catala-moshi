#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
[[ -x .venv/bin/uvicorn ]] || { echo "Executa primer ./autoconfigurador.sh"; exit 1; }
[[ -f .env ]] || { echo "Falta .env. Executa ./autoconfigurador.sh"; exit 1; }
export HF_HOME="$ROOT/models/huggingface"
# CTranslate2 (faster-whisper) en GPU necessita libcublas/libcudnn. Si estan
# instal·lades com a rodes de pip dins del venv (grup extra "cuda"), afegim els
# seus directoris a LD_LIBRARY_PATH automàticament.
for d in "$ROOT"/.venv/lib/python*/site-packages/nvidia/*/lib; do
  [[ -d "$d" ]] && export LD_LIBRARY_PATH="${d}${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
done
[[ -n "${EXTRA_LD_LIBRARY_PATH:-}" ]] && export LD_LIBRARY_PATH="${EXTRA_LD_LIBRARY_PATH}${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec .venv/bin/uvicorn backend.main:app --host "$(sed -n 's/^HOST=//p' .env | tail -1 | tr -d '\r' | grep -v '^$' || echo 127.0.0.1)" --port "$(sed -n 's/^PORT=//p' .env | tail -1 | tr -d '\r' | grep -v '^$' || echo 8000)"
