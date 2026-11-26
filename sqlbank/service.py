"""Application service layer around the immutable corpus."""
from __future__ import annotations

from .execution import build_adapters, ExecutionUnavailable
from .judge import judge, JudgeUnavailable, can_native_autojudge
from .loader import get_corpus
from .progress import ProgressStore
from . import config
from .learnsql import MODULES, all_question_ids


class PlatformService:
    def __init__(self):
        self.corpus = get_corpus()
        self.adapters = build_adapters()
        self.progress = ProgressStore()

    def question(self, qid: str):
        q = self.corpus.get(qid)
        if not q:
            return None
        return q

    def list_questions(self, *, query="", difficulty=None, topic=None, status=None,
                       bookmarked=None, solved=None, dialect=None, has_dataset=None,
                       auto_judge=None, limit=50, offset=0):
        query = (query or "").strip().lower()
        qs = list(self.corpus.questions.values())
        progress = self.progress.all()
        filtered = []
        for q in qs:
            p = progress.get(q.id, {
                "solved": False, "attempted": False, "bookmarked": False, "attempts": 0
            })
            haystack = " ".join([q.id, q.title, q.problem_statement, " ".join(q.topics), " ".join(q.companies)]).lower()
            if query and query not in haystack:
                continue
            if difficulty and q.difficulty.lower() != difficulty.lower():
                continue
            if topic and topic.lower() not in {t.lower() for t in q.topics}:
                continue
            if status and q.validation_status != status:
                continue
            if dialect and dialect.lower() not in {d.lower() for d in q.dialect_support}:
                continue
            if has_dataset is not None and (q.dataset_id is not None) != has_dataset:
                continue
            if auto_judge is not None and bool(q.can_auto_judge) != auto_judge:
                continue
            if bookmarked is not None and p["bookmarked"] != bookmarked:
                continue
            if solved is not None and p["solved"] != solved:
                continue
            item = q.summary()
            item.update({"solved": p["solved"], "attempted": p["attempted"],
                         "bookmarked": p["bookmarked"], "manually_completed": p.get("manually_completed", False), "attempts": p["attempts"],
                         "accepted_count": p.get("accepted_count", 0), "last_verdict": p.get("last_verdict")})
            filtered.append(item)
        total = len(filtered)
        return {"items": filtered[offset:offset+limit], "total": total, "limit": limit, "offset": offset}

    def catalog(self):
        from collections import Counter
        qs = list(self.corpus.questions.values())
        return {
            "difficulties": sorted({q.difficulty for q in qs if q.difficulty}),
            "topics": sorted({t for q in qs for t in q.topics if t}),
            "validation_statuses": sorted({q.validation_status for q in qs if q.validation_status}),
            "dialects": sorted({d for q in qs for d in q.dialect_support if d}),
            "counts": {
                "questions": len(qs),
                "auto_judgeable": sum(q.can_auto_judge for q in qs),
                "solutions": sum(q.solution.solution_available for q in qs),
                "datasets": len(self.corpus.datasets),
            },
        }

    def filtered_ids(self, *, query="", difficulty=None, topic=None, status=None,
                     bookmarked=None, solved=None, dialect=None, has_dataset=None, auto_judge=None):
        result = self.list_questions(query=query, difficulty=difficulty, topic=topic, status=status,
                                     bookmarked=bookmarked, solved=solved, dialect=dialect,
                                     has_dataset=has_dataset, auto_judge=auto_judge,
                                     limit=len(self.corpus.questions), offset=0)
        return [item["id"] for item in result["items"]]

    def neighbors(self, qid: str, *, learnsql: bool = False, **filters):
        """Return adjacent questions in either the browse or LearnSQL sequence."""
        if learnsql:
            # The curriculum order is deliberately non-numeric: it moves by SQL
            # concept, so it must never fall back to the corpus's ID order.
            ids = [course_qid for course_qid in all_question_ids() if self.question(course_qid)]
        else:
            ids = self.filtered_ids(**filters)
        if qid not in ids:
            return {"previous": None, "next": None, "position": None, "total": len(ids)}
        i = ids.index(qid)
        return {"previous": ids[i - 1] if i else None, "next": ids[i + 1] if i + 1 < len(ids) else None,
                "position": i + 1, "total": len(ids)}

    def learnsql(self):
        """Return the curated, ordered LearnSQL curriculum with real progress state."""
        progress = self.progress.all()
        modules = []
        total = 0
        solved = 0
        for module in MODULES:
            items = []
            module_solved = 0
            for index, qid in enumerate(module.question_ids, start=1):
                q = self.question(qid)
                if q is None:
                    continue
                p = progress.get(qid, {"solved": False, "attempted": False, "bookmarked": False, "attempts": 0, "accepted_count": 0, "last_verdict": None})
                item = q.summary()
                item.update({
                    "sequence": index,
                    "solved": p["solved"],
                    "attempted": p["attempted"],
                    "bookmarked": p["bookmarked"],
                    "manually_completed": p.get("manually_completed", False),
                    "attempts": p["attempts"],
                    "accepted_count": p.get("accepted_count", 0),
                    "last_verdict": p.get("last_verdict"),
                })
                items.append(item)
                total += 1
                if p["solved"]:
                    solved += 1
                    module_solved += 1
            modules.append({
                "id": module.id,
                "title": module.title,
                "subtitle": module.subtitle,
                "description": module.description,
                "skills": list(module.skills),
                "question_count": len(items),
                "solved": module_solved,
                "questions": items,
            })
        next_question = None
        for module in modules:
            for item in module["questions"]:
                if not item["solved"]:
                    next_question = item["id"]
                    break
            if next_question:
                break
        return {
            "name": "LearnSQL",
            "description": "A curated path through the real SQLBank question corpus, ordered from absolute basics to advanced SQL problem solving.",
            "question_count": total,
            "module_count": len(modules),
            "solved": solved,
            "progress_percent": round((solved / total) * 100, 1) if total else 0,
            "next_question": next_question,
            "modules": modules,
        }

    def runtime(self):
        return {
            name: {
                "available": adapter.available(),
                "native": adapter.is_native,
                "development_fallback": name == config.DEV_FALLBACK_ENGINE and config.ALLOW_DEV_FALLBACK,
            }
            for name, adapter in self.adapters.items()
        }

    def run(self, qid: str, sql: str, engine: str = "sqlite"):
        q = self.question(qid)
        if not q:
            raise KeyError(qid)
        adapter = self.adapters.get(engine)
        if not adapter:
            raise ExecutionUnavailable(f"Unsupported execution engine: {engine}")
        if not adapter.available():
            raise ExecutionUnavailable(f"{engine} runtime is unavailable.")
        ds = self.corpus.dataset_for_question(q)
        if not ds or not ds.schema_sql:
            raise ExecutionUnavailable("This question has no executable schema/sample dataset.")
        result = adapter.execute(ds.schema_sql, ds.sample_data_sql, sql)
        return result

    def submit(self, qid: str, sql: str, engine: str = "sqlite"):
        q = self.question(qid)
        if not q:
            raise KeyError(qid)
        user = self.run(qid, sql, engine)

        # Never compare a non-native result to stored historical PostgreSQL output.
        if not can_native_autojudge(q, engine):
            if not q.can_auto_judge:
                verdict = "Practice Mode"
                message = "Automatic judging is unavailable for this question."
            else:
                verdict = "Judging unavailable"
                message = "Automatic judging unavailable for this runtime/dialect."
            self.progress.record_attempt(qid, verdict)
            return {
                "verdict": verdict,
                "message": message,
                "execution": user.public(),
                "judge_mode": q.judge_mode,
                "engine": engine,
            }

        ds = self.corpus.dataset_for_question(q)
        adapter = self.adapters[engine]
        ref_sql = q.solution.reference_sql
        if not ref_sql:
            self.progress.record_attempt(qid, "Judging unavailable")
            return {
                "verdict": "Judging unavailable",
                "message": "No executable reference solution is available.",
                "execution": user.public(),
                "judge_mode": q.judge_mode,
                "engine": engine,
            }
        reference = adapter.execute_reference(ds.schema_sql, ds.sample_data_sql, ref_sql)
        verdict = judge(q, user, reference, engine)
        self.progress.record_attempt(qid, verdict["verdict"])
        verdict["execution"] = user.public()
        return verdict

    def sample_preview(self, q):
        ds = self.corpus.dataset_for_question(q)
        if not ds or not ds.schema_sql:
            return {}
        if ds.sample_data:
            return ds.sample_data
        adapter = self.adapters.get("sqlite")
        if not adapter or not adapter.available() or not ds.sample_data_sql:
            return {}
        out = {}
        try:
            for table in ds.tables:
                name = table.get("table_name") if isinstance(table, dict) else None
                if not name:
                    continue
                result = adapter.execute(ds.schema_sql, ds.sample_data_sql, f'SELECT * FROM "{name.replace(chr(34), chr(34)*2)}";')
                out[name] = [dict(zip(result.columns, row)) for row in result.rows]
            return out
        except Exception:
            return {}

    def solution(self, qid: str):
        q = self.question(qid)
        if not q:
            return None
        return {
            "question_id": q.id,
            "solution_available": q.solution.solution_available,
            "dialects": q.solution.dialects,
            "reference_dialect": q.solution.reference_dialect,
            "sql": q.solution.reference_sql,
            "learnings": q.learnings,
            "explanation": q.explanation,
        }
