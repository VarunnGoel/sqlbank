"""Vercel serverless entry point for SQLBank (demo mode).

Vercel's filesystem is read-only apart from /tmp, and /tmp is per-instance and
temporary. So on Vercel:
  * the question corpus is read from the bundled copy in ``corpus/``
    (created by ``python scripts/prepare_vercel.py``; never written to), and
  * the progress database lives in /tmp, so it resets whenever an instance
    restarts and is shared by everyone using that instance.
Locally, nothing here is used: run uvicorn against ``sqlbank.app`` as usual.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("SQLBANK_DATASET_ROOT", str(ROOT / "corpus"))
os.environ.setdefault("SQLBANK_VAR_DIR", "/tmp/sqlbank")

from sqlbank.app import app  # noqa: E402  (path and env must be set first)

__all__ = ["app"]
