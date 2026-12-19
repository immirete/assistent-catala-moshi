#!/usr/bin/env bash
# Descarrega els assets del VAD Silero per al navegador cap a frontend/vendor/vad/.
# Es fan servir versions fixades perquè l'app sigui reproduïble i 100 % local.
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="$ROOT/frontend/vendor/vad"
ORT_VER="1.31.1"
VAD_VER="0.0.31"
mkdir -p "$DEST"
fetch() {
  local url="$1" out="$2"
  if [[ -s "$DEST/$out" ]]; then echo "[ok] $out ja existeix"; return 0; fi
  echo "[get] $out"
  curl -fsSL --retry 3 -o "$DEST/$out.tmp" "$url"
  mv "$DEST/$out.tmp" "$DEST/$out"
}
fetch "https://unpkg.com/onnxruntime-web@${ORT_VER}/dist/ort.min.js" "ort.min.js"
fetch "https://unpkg.com/onnxruntime-web@${ORT_VER}/dist/ort-wasm-simd-threaded.mjs" "ort-wasm-simd-threaded.mjs"
fetch "https://unpkg.com/onnxruntime-web@${ORT_VER}/dist/ort-wasm-simd-threaded.wasm" "ort-wasm-simd-threaded.wasm"
fetch "https://unpkg.com/@ricky0123/vad-web@${VAD_VER}/dist/bundle.min.js" "bundle.min.js"
fetch "https://unpkg.com/@ricky0123/vad-web@${VAD_VER}/dist/vad.worklet.bundle.min.js" "vad.worklet.bundle.min.js"
fetch "https://unpkg.com/@ricky0123/vad-web@${VAD_VER}/dist/silero_vad_v5.onnx" "silero_vad_v5.onnx"
echo "[OK] Assets VAD a $DEST"
