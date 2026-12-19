#!/usr/bin/env python3
"""Exporta sessions de recordings/ al format de dataset de moshi-finetune.

Ús:
  .venv/bin/python scripts/export_moshi.py --out ../moshiTraining/data/ptt_dataset
  .venv/bin/python scripts/export_moshi.py --out ... --session 20261219T112212Z_794dbe2e
  .venv/bin/python scripts/export_moshi.py --out ... --annotator-dir ~/annotator --whisper-model large-v3
  .venv/bin/python scripts/export_moshi.py --out ... --no-annotate
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.exporter import discover_annotator, export_sessions  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--recordings-dir", type=Path, default=ROOT / "recordings")
    parser.add_argument("--out", type=Path, required=True, help="Directori de sortida del dataset")
    parser.add_argument("--session", action="append", default=None, help="ID de sessió (repetible). Per defecte: totes")
    parser.add_argument("--annotator-dir", type=Path, default=None, help="Directori de whisper-annotator-ca")
    parser.add_argument("--whisper-model", default="large-v3", help="Model Whisper per a l'anotador (large-v3, etc.)")
    parser.add_argument("--no-annotate", action="store_true", help="No executar Whisper; només WAV estèreo + JSONL")
    parser.add_argument("--val-fraction", type=float, default=0.0, help="Fracció per a val.jsonl (ex. 0.1)")
    args = parser.parse_args()

    annotator = None if args.no_annotate else discover_annotator(args.annotator_dir)
    if not args.no_annotate and annotator is None:
        print("[AVÍS] No s'ha trobat whisper-annotator-ca (annotate.py). "
              "Es generaran els WAV i el JSONL sense JSON d'alineaments.\n"
              "       Passa --annotator-dir o clona https://github.com/immirete/whisper-annotator-ca", file=sys.stderr)
    elif annotator:
        print(f"[info] Anotador: {annotator[0]} ({annotator[1]}), model Whisper: {args.whisper_model}")

    result = export_sessions(
        recordings_dir=args.recordings_dir,
        out_dir=args.out,
        session_ids=args.session,
        annotator=annotator,
        whisper_model=args.whisper_model,
        annotate=not args.no_annotate,
        val_fraction=args.val_fraction,
    )
    print(f"[OK] Sessió exportades: {result['n_sessions']} · anotades: {result['n_annotated']}")
    print(f"     dataset: {result['out_dir']}")
    print(f"     train:   {result['train_jsonl']}")
    if result["val_jsonl"]:
        print(f"     val:     {result['val_jsonl']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
