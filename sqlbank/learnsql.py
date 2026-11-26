"""Curated, non-overlapping SQL learning path built from the immutable corpus."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class LearnModule:
    id: str
    title: str
    subtitle: str
    description: str
    skills: tuple[str, ...]
    question_ids: tuple[str, ...]


MODULES: tuple[LearnModule, ...] = (
    LearnModule(
        "foundations", "1. SQL Foundations", "Read data before you manipulate it",
        "Start with the mental model of a table, SELECT the columns you need, remove duplicates, and build simple result sets.",
        ("SELECT", "columns", "DISTINCT", "result sets"),
        ("sql-0001", "sql-0006", "sql-0031", "sql-0034", "sql-0014", "sql-0023", "sql-0020", "sql-0027"),
    ),
    LearnModule(
        "filtering", "2. Filtering Rows", "Turn a broad table into the exact rows you need",
        "Learn WHERE step by step: comparisons, strings, dates, business conditions, and increasingly specific filters.",
        ("WHERE", "comparisons", "dates", "text filters"),
        ("sql-0002", "sql-0003", "sql-0005", "sql-0008", "sql-0010", "sql-0011", "sql-0012", "sql-0018", "sql-0028", "sql-0030", "sql-0033", "sql-0037"),
    ),
    LearnModule(
        "ordering", "3. Sorting, Ranking the Result Set & LIMIT", "Control what the user sees",
        "Learn ORDER BY and LIMIT well enough to answer top-N questions and reason about result order.",
        ("ORDER BY", "LIMIT", "top-N"),
        ("sql-0036", "sql-0058", "sql-0061", "sql-0063", "sql-0066", "sql-0067", "sql-0069", "sql-0324"),
    ),
    LearnModule(
        "aggregation", "4. Aggregation & GROUP BY", "Turn rows into business metrics",
        "Move from COUNT and SUM into grouped metrics, then add HAVING when the groups themselves need filtering.",
        ("COUNT", "SUM", "AVG", "GROUP BY", "HAVING"),
        ("sql-0004", "sql-0009", "sql-0013", "sql-0015", "sql-0019", "sql-0025", "sql-0029", "sql-0032", "sql-0044", "sql-0052"),
    ),
    LearnModule(
        "joins", "5. JOINs", "Combine related tables without losing control of row counts",
        "Start with straightforward joins, then practice filtering and aggregating across multiple tables and preserving unmatched rows.",
        ("INNER JOIN", "LEFT JOIN", "join keys", "multi-table aggregation"),
        ("sql-0022", "sql-0021", "sql-0038", "sql-0039", "sql-0041", "sql-0075", "sql-0398", "sql-0417", "sql-0404", "sql-0421"),
    ),
    LearnModule(
        "conditional", "6. NULLs, CASE & Conditional Logic", "Make SQL handle messy real-world data",
        "Learn why NULL is not a normal value, then turn business rules into CASE expressions and conditional aggregates.",
        ("NULL", "COALESCE", "CASE", "conditional aggregation"),
        ("sql-0209", "sql-0223", "sql-0224", "sql-0225", "sql-0226", "sql-0227", "sql-0228", "sql-0230", "sql-0273", "sql-0279"),
    ),
    LearnModule(
        "functions", "7. Strings & Dates", "Transform the data before you analyze it",
        "Build practical fluency with text cleanup, date extraction, date arithmetic, and time-based grouping.",
        ("string functions", "LIKE", "date functions", "date arithmetic"),
        ("sql-0203", "sql-0205", "sql-0206", "sql-0207", "sql-0204", "sql-0215", "sql-0216", "sql-0218", "sql-0220", "sql-0292"),
    ),
    LearnModule(
        "subqueries", "8. Subqueries & Set Operations", "Break difficult logic into smaller queries",
        "Learn scalar and correlated subqueries, comparison against aggregates, then combine result sets with UNION and UNION ALL.",
        ("subqueries", "correlated subqueries", "UNION", "UNION ALL"),
        ("sql-0026", "sql-0040", "sql-0042", "sql-0048", "sql-0049", "sql-0053", "sql-0054", "sql-0055", "sql-0265", "sql-0271"),
    ),
    LearnModule(
        "setops", "9. Set Thinking in SQL", "Combine populations deliberately",
        "Practice set-style questions where rows come from multiple sources, keeping duplicates or removing them intentionally.",
        ("UNION", "UNION ALL", "deduplication", "set reasoning"),
        ("sql-0233", "sql-0235", "sql-0236", "sql-0237", "sql-0241", "sql-0289", "sql-0435", "sql-0436"),
    ),
    LearnModule(
        "dataops", "10. Data Operations & Schema", "Understand SQL beyond SELECT",
        "Practice INSERT, UPDATE, DELETE, table changes, views, and indexes. These questions use isolated execution, so your work does not mutate the canonical dataset.",
        ("INSERT", "UPDATE", "DELETE", "DDL", "views", "indexes"),
        ("sql-0253", "sql-0254", "sql-0255", "sql-0257", "sql-0258", "sql-0260", "sql-0263", "sql-0264", "sql-0268", "sql-0270", "sql-0272"),
    ),
    LearnModule(
        "ctes", "11. CTEs & Recursive Thinking", "Make multi-step SQL readable",
        "Build complex logic as named steps, then learn recursion for hierarchies, dependency chains, and graph-like data.",
        ("CTE", "multi-step queries", "recursive CTE", "hierarchies"),
        ("sql-0060", "sql-0062", "sql-0065", "sql-0068", "sql-0070", "sql-0243", "sql-0247", "sql-0249", "sql-0250", "sql-0252"),
    ),
    LearnModule(
        "windows", "12. Window Functions", "Compare rows without collapsing them",
        "Progress from ranking into row numbering, running totals, rolling calculations, and sequence problems.",
        ("ROW_NUMBER", "RANK", "LAG", "running totals", "rolling averages"),
        ("sql-0071", "sql-0200", "sql-0201", "sql-0285", "sql-0296", "sql-0298", "sql-0302", "sql-0303", "sql-0304", "sql-0311"),
    ),
    LearnModule(
        "advanced", "13. Advanced SQL Problem Solving", "Finish by thinking like an analyst",
        "Combine joins, aggregation, subqueries, CTEs and windows to solve the kinds of layered questions that expose whether you truly understand SQL.",
        ("multi-step reasoning", "percentiles", "streaks", "ranking", "advanced analytics"),
        ("sql-0073", "sql-0077", "sql-0083", "sql-0096", "sql-0305", "sql-0306", "sql-0323", "sql-0326", "sql-0327", "sql-0337"),
    ),
)


def validate_course(question_ids: Iterable[str]) -> None:
    ids = list(question_ids)
    if len(ids) != len(set(ids)):
        duplicates = sorted({qid for qid in ids if ids.count(qid) > 1})
        raise ValueError(f"LearnSQL contains duplicate questions: {duplicates}")


def all_question_ids() -> tuple[str, ...]:
    ids = tuple(qid for module in MODULES for qid in module.question_ids)
    validate_course(ids)
    return ids


validate_course(all_question_ids())
