import os
import tempfile
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["SQLBANK_VAR_DIR"] = os.path.join(tempfile.gettempdir(), "sqlbank-test-var")

from sqlbank.app import app, service
from sqlbank.normalize import result_hash


client = TestClient(app)


def test_corpus_integrity():
    d = service.corpus.diagnostics
    assert d["records_read"] == 1060
    assert d["questions_loaded"] == 1060
    assert d["duplicate_ids"] == 0
    assert d["auto_judgeable"] == 608
    assert d["hidden_test_cases"] == 0


def test_historical_phase26_counts():
    historical = 0
    computed = 0
    for f in service.corpus.source_files:
        import json
        data = json.load(open(service.corpus.questions_dir / f, encoding="utf-8"))
        historical += sum(
            1 for rec in data
            if (rec.get("historical_validation") or {}).get("postgresql", {}).get("success") is True
        )
        computed += sum(1 for rec in data if rec.get("computed_expected_output"))
    assert historical == 621
    assert computed == 608


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["historical_validation_immutable"] is True


def test_question_detail_has_no_expected_output():
    r = client.get("/api/questions/sql-0001")
    assert r.status_code == 200
    body = r.json()
    assert "expected_output" not in body
    assert "sql" not in body.get("solution", {})


def test_sqlite_run():
    r = client.post("/api/questions/sql-0001/run", json={
        "engine": "sqlite",
        "sql": "SELECT * FROM students ORDER BY student_id;"
    })
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert data["execution"]["row_count"] == 5


def test_generic_question_can_be_autojudged_on_sqlite():
    q = service.corpus.get("sql-0001")
    assert q.solution.reference_dialect == "generic"
    r = client.post("/api/questions/sql-0001/submit", json={
        "engine": "sqlite",
        "sql": "SELECT * FROM students;"
    })
    data = r.json()
    assert data["verdict"] == "Accepted"


def test_postgresql_reference_is_not_falsely_judged_by_sqlite():
    target = next(q for q in service.corpus.questions.values()
                  if q.can_auto_judge and q.solution.reference_dialect == "postgresql")
    r = client.post(f"/api/questions/{target.id}/submit", json={
        "engine": "sqlite",
        "sql": "SELECT 1;"
    })
    data = r.json()
    assert data["verdict"] == "Judging unavailable"
    assert "not" in data["message"].lower() or "unavailable" in data["message"].lower()


def test_multiple_user_statements_rejected():
    r = client.post("/api/questions/sql-0001/run", json={
        "engine": "sqlite",
        "sql": "SELECT 1; SELECT 2;"
    })
    assert r.status_code == 200
    assert r.json()["ok"] is False


def test_result_hash_compatibility_known_phase26_hash():
    q = service.corpus.get("sql-0001")
    exp = q.expected_output
    assert exp is not None
    h = result_hash(exp["columns"], exp["rows"], q.result_order_matters)
    assert h == q.historical_result_hash


def test_sqlite_sandbox_blocks_file_attachment():
    r = client.post("/api/questions/sql-0001/run", json={
        "engine": "sqlite",
        "sql": "ATTACH DATABASE '/tmp/escape.db' AS escape;"
    })
    assert r.json()["ok"] is False


def test_postgresql_adapter_reports_unavailable_without_native_runtime():
    from sqlbank.execution import PostgreSQLAdapter, ExecutionUnavailable
    adapter = PostgreSQLAdapter()
    if not adapter.available():
        with pytest.raises(ExecutionUnavailable):
            adapter.execute("CREATE TABLE t(x integer);", "INSERT INTO t VALUES (1);", "SELECT * FROM t;")

def test_postgresql_multiple_statements_rejected_before_connection():
    from sqlbank.execution import PostgreSQLAdapter, QueryRejected
    adapter = PostgreSQLAdapter()
    import sqlbank.execution as execution
    assert execution._has_multiple_sql_statements("SELECT ';' AS x;") is False
    assert execution._has_multiple_sql_statements("SELECT 1; SELECT 2;") is True
    if adapter.available():
        with pytest.raises(QueryRejected):
            adapter.execute("CREATE TABLE t(x integer);", "INSERT INTO t VALUES (1);", "SELECT 1; SELECT 2;")


def test_mysql_adapter_executes_in_an_ephemeral_database(monkeypatch):
    """Exercise MySQL wiring without requiring a server or PyMySQL install."""
    from sqlbank.execution import MySQLAdapter
    import sqlbank.config as config

    calls = []

    class Cursor:
        def __init__(self, connection):
            self.connection = connection
            self.description = None
            self.rowcount = 0
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def execute(self, sql, params=None):
            calls.append((self.connection.database, sql, params))
            if sql.startswith("SELECT"):
                self.description = [("answer",)]
                self.rowcount = 1
        def fetchmany(self, count): return [(42,)]

    class Connection:
        def __init__(self, database): self.database = database
        def cursor(self): return Cursor(self)
        def close(self): calls.append((self.database, "CLOSE", None))

    class Driver:
        class MySQLError(Exception): pass
        @staticmethod
        def connect(**options):
            calls.append((options.get("database"), "CONNECT", options))
            return Connection(options.get("database"))

    monkeypatch.setattr(config, "MYSQL_DSN", "mysql://learner:secret@db.local:3307/source?charset=utf8mb4")
    monkeypatch.setattr(config, "MYSQL_SCRATCH_PREFIX", "sqlbank_test_")
    adapter = MySQLAdapter()
    adapter._driver = Driver
    result = adapter.execute("CREATE TABLE t (x INT);", "INSERT INTO t VALUES (42);", "SELECT x AS answer FROM t;")

    assert result.engine == "mysql"
    assert result.columns == ["answer"]
    assert result.rows == [[42]]
    assert calls[0][0] is None
    scratch = next(database for database, operation, _ in calls if operation == "CONNECT" and database)
    assert scratch.startswith("sqlbank_test_")
    assert any(database is None and sql.startswith("DROP DATABASE IF EXISTS") for database, sql, _ in calls)


def test_catalog_supports_complete_browse_filters():
    r = client.get("/api/catalog")
    assert r.status_code == 200
    data = r.json()
    assert data["counts"]["questions"] == 1060
    assert "Easy" in data["difficulties"]
    assert data["topics"]
    assert data["validation_statuses"]


def test_detail_exposes_actual_sample_data_but_not_answer_key():
    body = client.get("/api/questions/sql-0001").json()
    assert body["sample_data"]["students"][0]["student_id"] == 1
    assert "expected_output" not in body
    assert "rows" not in body["test_cases"][0]


def test_extended_filters_and_neighbors():
    r = client.get("/api/questions", params={"dialect": "postgresql", "auto_judge": "true", "limit": 1})
    assert r.status_code == 200 and r.json()["total"] == 468
    assert r.json()["items"][0]["can_auto_judge"] is True
    r = client.get("/api/questions", params={"has_dataset": "false", "limit": 1})
    assert r.status_code == 200 and r.json()["total"] == 164
    r = client.get("/api/questions/sql-0001/neighbors", params={"difficulty": "Easy"})
    assert r.status_code == 200 and r.json()["next"] == "sql-0002" and r.json()["position"] == 1


def test_practice_mode_is_explicit():
    data = client.post("/api/questions/sql-0064/submit", json={
        "engine": "sqlite", "sql": "SELECT 1;"
    }).json()
    assert data["verdict"] == "Practice Mode"


def test_progress_submission_count_increments_once():
    before = service.progress.summary()["submissions"]
    data = client.post("/api/questions/sql-0001/submit", json={
        "engine": "sqlite", "sql": "SELECT * FROM students;"
    }).json()
    assert data["verdict"] == "Accepted"
    after = service.progress.summary()
    assert after["submissions"] == before + 1
    assert after["accepted"] >= 1


def test_manual_completion_is_persistent_and_keeps_automatic_solves_intact(tmp_path):
    from sqlbank.progress import ProgressStore

    store = ProgressStore(tmp_path / "progress.db")
    store.set_completed("manual-q", True)
    assert store.get("manual-q")["manually_completed"] is True
    assert store.get("manual-q")["solved"] is True
    assert store.summary()["manually_completed"] == 1

    store.set_completed("manual-q", False)
    assert store.get("manual-q")["solved"] is False

    store.record_attempt("manual-q", "Accepted")
    store.set_completed("manual-q", False)
    assert store.get("manual-q")["solved"] is True


def test_question_can_be_marked_done_via_api():
    qid = "sql-0128"
    previous = service.progress.get(qid)["manually_completed"]
    try:
        r = client.post(f"/api/questions/{qid}/complete", json={"completed": True})
        assert r.status_code == 200
        assert r.json()["manually_completed"] is True
        assert r.json()["solved"] is True
        assert client.get(f"/api/questions/{qid}").json()["progress"]["manually_completed"] is True
    finally:
        service.progress.set_completed(qid, previous)


def test_postgres_backed_submission_never_uses_sqlite_answer_key():
    data = client.post("/api/questions/sql-0041/submit", json={
        "engine": "sqlite", "sql": "SELECT 1;"
    }).json()
    assert data["verdict"] == "Judging unavailable"


def test_postgres_runtime_is_reported_as_unavailable_not_sqlite():
    data = client.post("/api/questions/sql-0041/submit", json={
        "engine": "postgresql", "sql": "SELECT 1;"
    }).json()
    assert data["verdict"] == "Execution Unavailable"


def test_no_dataset_question_cannot_execute():
    data = client.post("/api/questions/sql-0128/run", json={
        "engine": "sqlite", "sql": "SELECT 1;"
    }).json()
    assert data["ok"] is False
    assert "dataset" in data["error"].lower()


def test_question_without_solution_is_explicit():
    data = client.get("/api/questions/sql-0128/solution").json()
    assert data["solution_available"] is False
    assert data["sql"] is None


def test_missing_titles_use_complete_question_text_without_ui_truncation():
    q = service.corpus.get("sql-0055")
    assert q.title == "Find all companies that generate more than 10% of the total revenue of their respective industry"
    assert not q.title.endswith("...")


def test_learnsql_curriculum_is_real_unique_and_progressive():
    from sqlbank.learnsql import MODULES, all_question_ids
    corpus = service.corpus
    ids = all_question_ids()
    assert len(ids) == len(set(ids))
    assert len(MODULES) == 13
    assert len(ids) >= 100
    assert all(corpus.get(qid) is not None for qid in ids)
    assert all(corpus.get(qid).dataset_id is not None for qid in ids)


def test_learnsql_api_has_real_question_order():
    data = client.get('/api/learnsql').json()
    assert data['name'] == 'LearnSQL'
    assert data['question_count'] >= 100
    flat = [q['id'] for module in data['modules'] for q in module['questions']]
    assert len(flat) == len(set(flat))
    assert flat[0] == 'sql-0001'
    assert data['modules'][0]['title'].startswith('1.')
    assert data['modules'][-1]['title'].startswith('13.')


def test_learnsql_neighbors_follow_the_curated_course_order():
    data = client.get('/api/questions/sql-0001/neighbors', params={'learnsql': 'true'}).json()
    assert data == {'previous': None, 'next': 'sql-0006', 'position': 1, 'total': 127}


def test_sql_track_page_and_legacy_redirect():
    page = client.get('/sql-track')
    assert page.status_code == 200
    assert 'SQL Track' in page.text
    legacy = client.get('/learnsql', follow_redirects=False)
    assert legacy.status_code == 301
    assert legacy.headers['location'] == '/sql-track'
