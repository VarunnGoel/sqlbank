# SQLBank Phase 3A application

This ZIP contained the Phase 2.6 corpus plus the Phase 3A read-only loader/normalisation core, but no actual HTTP server, browser UI, execution adapter, or test suite. This application layer is added without modifying the historical dataset.

## Run

From `sql_platform/`:

```bash
python -m uvicorn sqlbank.app:app --app-dir . --reload
```

Open `http://127.0.0.1:8000/`.

SQLite is the development execution engine. PostgreSQL and MySQL have native adapters selected from the workspace engine menu when configured. PostgreSQL uses psycopg, a rolled-back transaction, statement timeouts, and single-statement enforcement. MySQL uses PyMySQL and creates then removes a unique scratch database for every execution, since MySQL DDL cannot be rolled back.

Configure native engines before starting the app:

```sh
export SQLBANK_POSTGRES_DSN='postgresql://learner:password@localhost/sqlbank'
export SQLBANK_MYSQL_DSN='mysql://learner:password@localhost:3306/sqlbank'
```

The MySQL account needs narrowly scoped `CREATE`/`DROP` database privileges for names beginning with `sqlbank_scratch_` (or the configured `SQLBANK_MYSQL_SCRATCH_PREFIX`), plus normal access to those scratch databases. The adapter always drops its generated scratch database, including after an error.

The Phase 2.6 corpus under `sql_extraction/data/` is opened read-only. The browser supports server-side pagination plus difficulty, topic, validation-state, solved, and bookmark filters. Application progress is stored separately under `sql_platform/var/` by default.

## Judging

A question is automatically judged only when:
1. `can_auto_judge` is true;
2. the question's `judge_mode` is machine-comparable; and
3. the reference solution can execute on the same actual engine as the user query.

SQLite may judge a question whose reference dialect is `generic`. SQLite never substitutes for PostgreSQL/MySQL judging.
