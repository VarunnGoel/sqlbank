"""Result normalisation, fingerprinting and judge comparison.

The value/column/row normalisation and the multiset semantics here are carried over
deliberately unchanged from ``sql_extraction/phase2_6_runtime.py`` so that a hash produced
by the Phase 2.6 validator and a hash produced by this platform are directly comparable.
Changing anything in this module silently invalidates every stored ``result_hash``.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal

JUDGE_MODES = ("exact_result", "unordered_rows", "multiset_rows", "dynamic_result", "manual")
#: modes a machine may decide.  ``dynamic_result``/``manual`` are human-only by definition.
AUTO_MODES = ("exact_result", "unordered_rows", "multiset_rows")


def norm_value(v):
    """Canonical JSON-able form of a single cell."""
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, Decimal):
        f = float(v)
        return int(f) if f == int(f) else round(f, 10)
    if isinstance(v, float):
        return int(v) if v == int(v) else round(v, 10)
    if isinstance(v, int):
        return v
    if isinstance(v, (datetime, date, time)):
        return v.isoformat()
    if isinstance(v, timedelta):
        return v.total_seconds()
    if isinstance(v, (bytes, bytearray)):
        try:
            return v.decode("utf-8", "replace")
        except Exception:
            return v.hex()
    s = str(v).strip()
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        f = float(s)
        return int(f) if f == int(f) else round(f, 10)
    return s


def norm_columns(cols):
    return [str(c).strip().lower() for c in (cols or [])]


def norm_rows(rows):
    return [[norm_value(c) for c in (r or [])] for r in (rows or [])]


def _row_key(row):
    return json.dumps(row, sort_keys=True, default=str)


def result_hash(columns, rows, order_matters: bool):
    """Stable fingerprint.  Unordered results are sorted as a MULTISET (duplicates kept)."""
    if columns is None and rows is None:
        return None
    c = norm_columns(columns)
    r = norm_rows(rows)
    if not order_matters:
        r = sorted(r, key=_row_key)
    payload = json.dumps({"columns": c, "rows": r, "ordered": bool(order_matters)},
                         sort_keys=True, default=str)
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def results_equal(exp_cols, exp_rows, got_cols, got_rows, mode: str) -> bool:
    """Judge comparator.

    ``multiset_rows``/``unordered_rows`` ignore row order but NOT duplicate multiplicity,
    so ``[A, A, B]`` is not equal to ``[A, B]``.  ``manual`` and ``dynamic_result`` never
    compare equal — a machine must not decide them at all.
    """
    if mode in ("manual", "dynamic_result"):
        return False
    if norm_columns(exp_cols) != norm_columns(got_cols):
        return False
    e, g = norm_rows(exp_rows), norm_rows(got_rows)
    if mode == "exact_result":
        return e == g
    if mode in ("multiset_rows", "unordered_rows"):
        return sorted(e, key=_row_key) == sorted(g, key=_row_key)
    return False


def diff_summary(exp_cols, exp_rows, got_cols, got_rows, mode: str) -> dict:
    """Comparison metadata safe to hand to the browser.

    Deliberately carries no expected *values*: only shapes, counts and which check failed.
    """
    ec, gc = norm_columns(exp_cols), norm_columns(got_cols)
    e, g = norm_rows(exp_rows), norm_rows(got_rows)
    out = {
        "judge_mode": mode,
        "expected_column_count": len(ec),
        "your_column_count": len(gc),
        "expected_row_count": len(e),
        "your_row_count": len(g),
        "columns_match": ec == gc,
        "row_count_match": len(e) == len(g),
    }
    if ec != gc:
        out["reason"] = "column list differs (names are compared case-insensitively)"
    elif len(e) != len(g):
        out["reason"] = "row count differs"
    elif mode == "exact_result" and sorted(e, key=_row_key) == sorted(g, key=_row_key):
        out["reason"] = "same rows in a different order, and this question is order-sensitive"
    else:
        multi_e = sorted(e, key=_row_key)
        multi_g = sorted(g, key=_row_key)
        if multi_e != multi_g:
            set_e = {_row_key(r) for r in e}
            set_g = {_row_key(r) for r in g}
            if set_e == set_g:
                out["reason"] = "same distinct rows but different duplicate multiplicity"
            else:
                out["reason"] = "row values differ"
        else:
            out["reason"] = "results differ"
    return out


ORDERBY_RE = re.compile(r"(?i)\bORDER\s+BY\b")


def order_matters(query) -> bool:
    return bool(isinstance(query, str) and ORDERBY_RE.search(query))
