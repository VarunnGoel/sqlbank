from __future__ import annotations

from pathlib import Path
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, Field

from .service import PlatformService
from .execution import ExecutionUnavailable, QueryRejected, QueryTimedOut
from .learnsql import all_question_ids


app = FastAPI(title="SQLBank", version="3A.1")
service = PlatformService()
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class SQLRequest(BaseModel):
    sql: str = Field(min_length=1, max_length=20000)
    engine: str = "sqlite"


class BookmarkRequest(BaseModel):
    bookmarked: bool


class CompletionRequest(BaseModel):
    completed: bool


@app.get("/", include_in_schema=False)
def root():
    return FileResponse(WEB_DIR / "index.html")


@app.get("/learnsql", include_in_schema=False)
def learnsql_redirect():
    # The course was renamed "SQL Track"; keep old links and bookmarks working.
    return RedirectResponse("/sql-track", status_code=301)


@app.get("/sql-track", include_in_schema=False)
@app.get("/problems", include_in_schema=False)
@app.get("/problems/{qid}", include_in_schema=False)
@app.get("/progress", include_in_schema=False)
def frontend_routes(qid: str | None = None):
    return FileResponse(WEB_DIR / "index.html")


@app.get("/static/{filename}", include_in_schema=False)
def static_file(filename: str):
    allowed = {"app.js", "style.css"}
    if filename not in allowed:
        raise HTTPException(404)
    return FileResponse(WEB_DIR / filename)


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "version": app.version,
        "corpus": service.corpus.diagnostics,
        "runtime": service.runtime(),
        "historical_validation_immutable": True,
    }


@app.get("/api/questions")
def questions(
    q: str = "",
    difficulty: str | None = None,
    topic: str | None = None,
    status: str | None = None,
    bookmarked: bool | None = None,
    solved: bool | None = None,
    dialect: str | None = None,
    has_dataset: bool | None = None,
    auto_judge: bool | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return service.list_questions(
        query=q, difficulty=difficulty, topic=topic, status=status,
        bookmarked=bookmarked, solved=solved, dialect=dialect, has_dataset=has_dataset,
        auto_judge=auto_judge, limit=limit, offset=offset
    )


@app.get("/api/catalog")
def catalog():
    return service.catalog()

@app.get("/api/learnsql")
def learnsql():
    return service.learnsql()


@app.get("/api/questions/{qid}/neighbors")
def neighbors(
    qid: str,
    q: str = "",
    difficulty: str | None = None,
    topic: str | None = None,
    status: str | None = None,
    bookmarked: bool | None = None,
    solved: bool | None = None,
    dialect: str | None = None,
    has_dataset: bool | None = None,
    auto_judge: bool | None = None,
    learnsql: bool = False,
):
    if not service.question(qid):
        raise HTTPException(404, "Question not found")
    return service.neighbors(
        qid, query=q, difficulty=difficulty, topic=topic, status=status,
        bookmarked=bookmarked, solved=solved, dialect=dialect,
        has_dataset=has_dataset, auto_judge=auto_judge, learnsql=learnsql,
    )


@app.get("/api/questions/{qid}")
def question(qid: str):
    q = service.question(qid)
    if not q:
        raise HTTPException(404, "Question not found")
    payload = q.detail(service.corpus.dataset_for_question(q))
    payload["sample_data"] = service.sample_preview(q)
    payload["progress"] = service.progress.get(qid)
    return payload


@app.get("/api/questions/{qid}/solution")
def solution(qid: str):
    result = service.solution(qid)
    if result is None:
        raise HTTPException(404, "Question not found")
    if not result["solution_available"]:
        result["sql"] = None
    return result


@app.post("/api/questions/{qid}/run")
def run(qid: str, body: SQLRequest):
    try:
        result = service.run(qid, body.sql, body.engine)
        return {"ok": True, "execution": result.public()}
    except KeyError:
        raise HTTPException(404, "Question not found")
    except (ExecutionUnavailable, QueryRejected, QueryTimedOut) as exc:
        return {"ok": False, "error": str(exc), "engine": body.engine}


@app.post("/api/questions/{qid}/submit")
def submit(qid: str, body: SQLRequest):
    try:
        return service.submit(qid, body.sql, body.engine)
    except KeyError:
        raise HTTPException(404, "Question not found")
    except ExecutionUnavailable as exc:
        return {"verdict": "Execution Unavailable", "message": str(exc), "engine": body.engine}
    except QueryTimedOut as exc:
        return {"verdict": "Time Limit Exceeded", "message": str(exc), "engine": body.engine}
    except QueryRejected as exc:
        return {"verdict": "Runtime Error", "message": str(exc), "engine": body.engine}


@app.post("/api/questions/{qid}/bookmark")
def bookmark(qid: str, body: BookmarkRequest):
    if not service.question(qid):
        raise HTTPException(404, "Question not found")
    service.progress.set_bookmarked(qid, body.bookmarked)
    return service.progress.get(qid)


@app.post("/api/questions/{qid}/complete")
def complete(qid: str, body: CompletionRequest):
    if not service.question(qid):
        raise HTTPException(404, "Question not found")
    service.progress.set_completed(qid, body.completed)
    return service.progress.get(qid)


@app.get("/api/progress")
def progress():
    return service.progress.summary()
