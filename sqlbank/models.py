"""Normalised internal representation of the question bank.

Nothing here is written back to the Phase 2.6 dataset; these objects are built in memory
from a read-only load.  Large schema/sample-data text lives once per :class:`Dataset` and
questions reference it by ``dataset_id``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Dataset:
    """A reusable schema + sample-data pair, shared by every question that uses it."""
    dataset_id: str
    schema_sql: Optional[str]
    sample_data_sql: Optional[str]
    tables: list = field(default_factory=list)
    sample_data: dict = field(default_factory=dict)
    source: str = "derived"          # "dataset_file" | "derived"
    used_by: list = field(default_factory=list)

    def public(self) -> dict:
        return {
            "dataset_id": self.dataset_id,
            "schema_sql": self.schema_sql,
            "sample_data_sql": self.sample_data_sql,
            "tables": self.tables,
            "sample_data": self.sample_data,
            "source": self.source,
            "used_by_count": len(self.used_by),
        }


@dataclass
class TestCase:
    """``visible`` cases come from the dataset's own sample data.

    ``hidden`` cases are supported by the model but the Phase 3A loader creates none:
    no hidden expected output exists in the corpus and inventing one is forbidden.
    """
    type: str                        # "visible" | "hidden"
    dataset_id: Optional[str]
    schema_sql: Optional[str]
    sample_data_sql: Optional[str]
    expected_output: Optional[dict] = None   # server-side only
    expected_output_engine: Optional[str] = None
    expected_result_hash: Optional[str] = None
    order_matters: bool = False

    def public(self) -> dict:
        """Answer-key-free view.  ``expected_output`` is never included."""
        return {
            "type": self.type,
            "dataset_id": self.dataset_id,
            "has_expected_output": self.expected_output is not None,
            "expected_output_engine": self.expected_output_engine,
        }


@dataclass
class SolutionMetadata:
    solution_available: bool = False
    dialects: list = field(default_factory=list)     # dialects with a stored solution
    reference_dialect: Optional[str] = None          # dialect of reference_sql
    reference_sql: Optional[str] = None              # cleaned executable SQL (server-side)
    reference_origin: Optional[str] = None           # "executed_query" | "solutions.<d>"
    validated_dialects: list = field(default_factory=list)  # actually executed by an engine
    raw: dict = field(default_factory=dict)          # per-dialect source text (server-side)

    def public(self) -> dict:
        return {
            "solution_available": self.solution_available,
            "dialects": self.dialects,
            "reference_dialect": self.reference_dialect,
            "validated_dialects": self.validated_dialects,
        }


@dataclass
class Question:
    id: str
    title: str
    problem_statement: str
    difficulty: str
    topics: list
    question_type: str
    dataset_id: Optional[str]
    dialect_support: list
    validation_status: str
    revalidation_status: Optional[str]
    can_auto_judge: bool
    judge_mode: str
    solution: SolutionMetadata
    test_cases: list = field(default_factory=list)
    expected_output: Optional[dict] = None       # SERVER-SIDE ONLY, PostgreSQL provenance
    expected_output_engine: Optional[str] = None
    expected_columns: list = field(default_factory=list)
    expected_row_count: Optional[int] = None
    historical_result_hash: Optional[str] = None
    explanation: Optional[str] = None
    learnings: list = field(default_factory=list)
    hints: list = field(default_factory=list)
    deterministic: bool = True
    result_order_matters: bool = False
    validation_status_reason: Optional[str] = None
    validation_notes: list = field(default_factory=list)
    section: Optional[str] = None
    source_question_number: Optional[str] = None
    source_pages: list = field(default_factory=list)
    quality_flags: list = field(default_factory=list)
    companies: list = field(default_factory=list)
    follow_ups: list = field(default_factory=list)

    # ---- projections ---------------------------------------------------- #
    def summary(self) -> dict:
        """List-view payload."""
        return {
            "id": self.id,
            "title": self.title,
            "difficulty": self.difficulty,
            "topics": self.topics,
            "question_type": self.question_type,
            "dialect_support": self.dialect_support,
            "can_auto_judge": self.can_auto_judge,
            "judge_mode": self.judge_mode,
            "validation_status": self.validation_status,
            "solution_available": self.solution.solution_available,
            "has_dataset": self.dataset_id is not None,
            "section": self.section,
        }

    def detail(self, dataset: Optional[Dataset] = None) -> dict:
        """Solve-view payload.  Carries no expected output and no solution text."""
        d = self.summary()
        d.update({
            "problem_statement": self.problem_statement,
            "revalidation_status": self.revalidation_status,
            "validation_status_reason": self.validation_status_reason,
            "dataset_id": self.dataset_id,
            "schema_sql": dataset.schema_sql if dataset else None,
            "sample_data_sql": dataset.sample_data_sql if dataset else None,
            "sample_data": dataset.sample_data if dataset else {},
            "tables": dataset.tables if dataset else [],
            "test_cases": [tc.public() for tc in self.test_cases],
            "hints": self.hints,
            "learnings": self.learnings,
            "deterministic": self.deterministic,
            "result_order_matters": self.result_order_matters,
            "expected_column_count": len(self.expected_columns or []),
            "source_question_number": self.source_question_number,
            "source_pages": self.source_pages,
            "companies": self.companies,
            "follow_ups": self.follow_ups,
            "quality_flags": self.quality_flags,
            "solution": self.solution.public(),
        })
        return d
