"""Trustworthy result judging."""
from __future__ import annotations

from .execution import ExecutionResult
from .normalize import AUTO_MODES, diff_summary, results_equal


class JudgeUnavailable(RuntimeError):
    pass


def can_native_autojudge(question, engine: str) -> bool:
    """Only judge when the reference solution belongs to this actual engine.

    Generic SQL can be executed by SQLite in development because no native target
    dialect is being claimed. PostgreSQL/MySQL references require their native engine.
    """
    if not question.can_auto_judge or question.judge_mode not in AUTO_MODES:
        return False
    ref = question.solution.reference_dialect
    if engine == "sqlite":
        return ref == "generic"
    return ref == engine


def judge(question, user_result: ExecutionResult, reference_result: ExecutionResult, engine: str) -> dict:
    if not can_native_autojudge(question, engine):
        raise JudgeUnavailable("Automatic judging unavailable for this runtime/dialect.")
    if user_result.truncated or reference_result.truncated:
        raise JudgeUnavailable("Automatic judging unavailable because a result exceeded the row limit.")
    accepted = results_equal(
        reference_result.columns,
        reference_result.rows,
        user_result.columns,
        user_result.rows,
        question.judge_mode,
    )
    payload = {
        "verdict": "Accepted" if accepted else "Wrong Answer",
        "judge_mode": question.judge_mode,
        "engine": engine,
        "comparison": None,
    }
    if not accepted:
        payload["comparison"] = diff_summary(
            reference_result.columns,
            reference_result.rows,
            user_result.columns,
            user_result.rows,
            question.judge_mode,
        )
    return payload
