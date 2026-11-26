"""Read-only loader: Phase 2.6 JSON -> normalised :mod:`sqlbank.models` objects.

Hard rules enforced here:

* the corpus is opened ``"r"`` and never written, moved or reformatted;
* ``can_auto_judge`` and ``judge_mode`` are taken verbatim from the dataset — this loader
  never promotes a question to auto-judgeable;
* ``expected_output`` is tagged with the engine that produced it (PostgreSQL) and kept
  server-side;
* no hidden test case is invented.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Optional

from . import config
from .models import Dataset, Question, SolutionMetadata, TestCase
from .normalize import AUTO_MODES, result_hash

SQL_START_RE = re.compile(
    r"^\s*(WITH|SELECT|INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|EXPLAIN|VALUES|TABLE)\b", re.I)


def _title_from(text: str, qid: str) -> str:
    """Derive a complete display title from the question text.

    Some source records have no explicit ``title`` field.  In that case we use the
    first complete sentence as the display title without applying a hard character
    truncation.  The UI is responsible for wrapping long titles; truncating here
    loses real question text and can make distinct questions look incomplete.
    """
    if not text:
        return qid
    t = " ".join(str(text).split())
    m = re.split(r"(?<=[.?!])\s", t, maxsplit=1)
    t = m[0] if m else t
    t = t.rstrip(".").strip()
    return t or qid


def _extract_sql(text: Optional[str]) -> Optional[str]:
    """Pull the executable statement out of a stored solution blob.

    Solution text in the corpus is ``SQL;`` followed by prose commentary.  Everything from
    the final ``;`` onward is dropped.  Returns ``None`` when the blob does not start with a
    SQL keyword — guessing is worse than having no reference.
    """
    if not isinstance(text, str) or not text.strip():
        return None
    if not SQL_START_RE.match(text):
        return None
    idx = text.rfind(";")
    sql = text[:idx + 1] if idx != -1 else text
    # a trailing prose paragraph after the last ';' is already gone; drop blank-line prose
    # that appears *before* any ';' only when there is no ';' at all
    if idx == -1:
        sql = sql.split("\n\n")[0]
    sql = sql.strip()
    return sql or None


def _dataset_key(schema_sql: Optional[str], data_sql: Optional[str]) -> Optional[str]:
    if not schema_sql:
        return None
    payload = json.dumps({"s": " ".join(schema_sql.split()),
                          "d": " ".join((data_sql or "").split())}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:12]


class Corpus:
    """The loaded question bank: questions, datasets and load-time diagnostics."""

    def __init__(self, questions_dir: Path = None, datasets_dir: Path = None):
        self.questions_dir = Path(questions_dir or config.QUESTIONS_DIR)
        self.datasets_dir = Path(datasets_dir or config.DATASETS_DIR)
        self.questions: dict[str, Question] = {}
        self.datasets: dict[str, Dataset] = {}
        self.order: list[str] = []
        self.diagnostics: dict = {}
        self.source_files: list[str] = []

    # ---- loading --------------------------------------------------------- #
    def load(self) -> "Corpus":
        files = sorted(self.questions_dir.glob("questions-*.json"))
        if not files:
            raise FileNotFoundError(f"no questions-*.json under {self.questions_dir}")
        dataset_files = self._load_dataset_files()
        raw_count = 0
        for f in files:
            self.source_files.append(f.name)
            with f.open("r", encoding="utf-8") as fh:
                records = json.load(fh)
            for rec in records:
                raw_count += 1
                self._ingest(rec, dataset_files)
        self._diagnose(raw_count)
        return self

    def _load_dataset_files(self) -> dict:
        out = {}
        if not self.datasets_dir.is_dir():
            return out
        for f in sorted(self.datasets_dir.glob("*.json")):
            try:
                with f.open("r", encoding="utf-8") as fh:
                    d = json.load(fh)
            except Exception:
                continue
            did = d.get("dataset_id") or f.stem
            out[did] = d
        return out

    def _dataset_for(self, rec: dict, dataset_files: dict) -> Optional[Dataset]:
        schema = rec.get("normalized_schema_sql") or rec.get("schema_sql")
        data = rec.get("normalized_sample_data_sql") or rec.get("sample_data_sql")
        did = rec.get("dataset_id")
        source = "dataset_file" if did and did in dataset_files else "derived"
        if not did:
            key = _dataset_key(schema, data)
            if key is None:
                return None
            did = f"ds-{key}"
        if did in self.datasets:
            ds = self.datasets[did]
            ds.used_by.append(rec["id"])
            return ds
        f = dataset_files.get(did, {})
        ds = Dataset(
            dataset_id=did,
            schema_sql=schema or f.get("schema_sql"),
            sample_data_sql=data if data is not None else f.get("sample_data_sql"),
            tables=rec.get("tables") or f.get("tables") or [],
            sample_data=rec.get("sample_data") or f.get("sample_data") or {},
            source=source,
            used_by=[rec["id"]],
        )
        self.datasets[did] = ds
        return ds

    def _solution_for(self, rec: dict) -> SolutionMetadata:
        sols = rec.get("solutions") or {}
        dialects = [d for d in ("postgresql", "mysql", "generic")
                    if (sols.get(d) or {}).get("source")]
        raw = {d: (sols.get(d) or {}).get("source") for d in dialects}
        ref_sql = rec.get("executed_query")
        ref_dialect = rec.get("executed_from")
        origin = "executed_query" if ref_sql else None
        if not ref_sql:
            for d in ("postgresql", "generic", "mysql"):
                cand = _extract_sql(raw.get(d))
                if cand:
                    ref_sql, ref_dialect, origin = cand, d, f"solutions.{d}"
                    break
        val = rec.get("validation") or {}
        validated = [d for d in ("postgresql", "mysql")
                     if (val.get(d) or {}).get("success") is True]
        return SolutionMetadata(
            solution_available=bool(dialects),
            dialects=dialects,
            reference_dialect=ref_dialect,
            reference_sql=ref_sql,
            reference_origin=origin,
            validated_dialects=validated,
            raw=raw,
        )

    def _ingest(self, rec: dict, dataset_files: dict) -> None:
        qid = rec.get("id")
        if not qid:
            return
        ds = self._dataset_for(rec, dataset_files)
        topics_obj = rec.get("topics") or {}
        topics = list(dict.fromkeys(
            (topics_obj.get("primary") or []) + (topics_obj.get("secondary") or [])
            or (rec.get("topics_phase1_inferred") or [])))
        exp = rec.get("expected_output") or {}
        canonical = exp.get("canonical_dialect")
        expected = exp.get(canonical) if canonical else None
        if expected is None:
            expected = rec.get("computed_expected_output")
            canonical = "postgresql" if expected else None
        order = bool(rec.get("result_order_matters"))
        q = Question(
            id=qid,
            title=_title_from(rec.get("question") or "", qid),
            problem_statement=rec.get("question") or "",
            difficulty=rec.get("difficulty") or "Unknown",
            topics=topics,
            question_type=rec.get("question_type") or "unknown",
            dataset_id=ds.dataset_id if ds else None,
            dialect_support=list(rec.get("database_dialects") or []),
            validation_status=rec.get("validation_status") or "UNKNOWN",
            revalidation_status=rec.get("revalidation_status"),
            can_auto_judge=bool(rec.get("can_auto_judge")),
            judge_mode=rec.get("judge_mode") or rec.get("comparison_strategy") or "manual",
            solution=self._solution_for(rec),
            expected_output=expected,
            expected_output_engine=canonical,
            expected_columns=list(rec.get("expected_columns") or []),
            expected_row_count=rec.get("expected_row_count"),
            historical_result_hash=rec.get("historical_result_hash"),
            explanation=rec.get("explanation"),
            learnings=list(rec.get("learnings") or []),
            hints=list(rec.get("hints") or []),
            deterministic=bool(rec.get("deterministic")),
            result_order_matters=order,
            validation_status_reason=rec.get("validation_status_reason"),
            validation_notes=list(rec.get("validation_notes") or []),
            section=rec.get("section"),
            source_question_number=rec.get("source_question_number"),
            source_pages=list(rec.get("source_pages") or []),
            quality_flags=list(rec.get("quality_flags") or []),
            companies=list(rec.get("companies") or []),
            follow_ups=list(rec.get("follow_ups") or []),
        )
        # Exactly one visible test case per question: the dataset the user can see.
        # No hidden case is created -- no hidden expected output exists in this corpus.
        q.test_cases = [TestCase(
            type="visible",
            dataset_id=q.dataset_id,
            schema_sql=ds.schema_sql if ds else None,
            sample_data_sql=ds.sample_data_sql if ds else None,
            expected_output=expected,
            expected_output_engine=canonical,
            expected_result_hash=(
                result_hash(expected.get("columns"), expected.get("rows"), order)
                if isinstance(expected, dict) else None),
            order_matters=order,
        )]
        self.questions[qid] = q
        self.order.append(qid)

    # ---- diagnostics ----------------------------------------------------- #
    def _diagnose(self, raw_count: int) -> None:
        qs = list(self.questions.values())
        auto = [q for q in qs if q.can_auto_judge]
        d = {
            "records_read": raw_count,
            "questions_loaded": len(qs),
            "duplicate_ids": raw_count - len(qs),
            "datasets": len(self.datasets),
            "datasets_from_dataset_files": sum(
                1 for x in self.datasets.values() if x.source == "dataset_file"),
            "questions_without_dataset": sum(1 for q in qs if q.dataset_id is None),
            "auto_judgeable": len(auto),
            "auto_judge_without_expected_output": sum(
                1 for q in auto if not q.expected_output),
            "auto_judge_without_reference_sql": sum(
                1 for q in auto if not q.solution.reference_sql),
            "auto_judge_with_non_auto_mode": sum(
                1 for q in auto if q.judge_mode not in AUTO_MODES),
            "hidden_test_cases": sum(
                1 for q in qs for tc in q.test_cases if tc.type == "hidden"),
        }
        self.diagnostics = d

    # ---- access ---------------------------------------------------------- #
    def get(self, qid: str) -> Optional[Question]:
        return self.questions.get(qid)

    def dataset(self, did: Optional[str]) -> Optional[Dataset]:
        return self.datasets.get(did) if did else None

    def dataset_for_question(self, q: Question) -> Optional[Dataset]:
        return self.dataset(q.dataset_id)


_CORPUS: Optional[Corpus] = None


def get_corpus(reload: bool = False) -> Corpus:
    global _CORPUS
    if _CORPUS is None or reload:
        _CORPUS = Corpus().load()
    return _CORPUS
