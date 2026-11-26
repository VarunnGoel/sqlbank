"""Copy the read-only question corpus into ``corpus/`` for a Vercel deploy.

The source corpus (``../sql_extraction/data`` by default, or SQLBANK_DATASET_ROOT)
is only read, never modified. Only the files the loader actually opens are
copied: ``questions/questions-*.json`` and ``datasets/*.json``.
Run before ``vercel deploy``:  python scripts/prepare_vercel.py
"""
from pathlib import Path
import os
import shutil

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get("SQLBANK_DATASET_ROOT", ROOT.parent / "sql_extraction" / "data")).resolve()
TARGET = ROOT / "corpus"

if SOURCE == TARGET.resolve():
    raise SystemExit("source and target are the same directory")

questions = sorted((SOURCE / "questions").glob("questions-*.json"))
datasets = sorted((SOURCE / "datasets").glob("*.json"))
if not questions or not datasets:
    raise SystemExit(f"corpus not found under {SOURCE}")

if TARGET.exists():
    shutil.rmtree(TARGET)
for sub, files in (("questions", questions), ("datasets", datasets)):
    (TARGET / sub).mkdir(parents=True)
    for f in files:
        shutil.copy2(f, TARGET / sub / f.name)

size = sum(p.stat().st_size for p in TARGET.rglob("*") if p.is_file())
print(f"copied {len(questions)} question files and {len(datasets)} datasets "
      f"({size / 1e6:.1f} MB) from {SOURCE} to {TARGET}")
