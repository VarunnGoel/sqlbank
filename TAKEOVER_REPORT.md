# SQLBank takeover report

## Project state

- Framework: FastAPI 0.128.2
- Backend: Python FastAPI application in `sql_platform/sqlbank/`
- Frontend: single-page HTML/CSS/vanilla JavaScript UI in `sql_platform/web/`
- Persistent application database: SQLite progress database, separate from the immutable Phase 2.6 corpus
- Practice execution engine: SQLite in-memory per execution
- Native PostgreSQL adapter: implemented with psycopg, DSN configuration, transaction rollback, statement timeout, and single-statement enforcement; unavailable only because this runtime has no psycopg/DSN configured
- Native MySQL adapter: explicit adapter present but unavailable because this runtime has no driver/DSN configured
- Current page: one SQL practice SPA with question list, search/filter, problem/schema, editor, run/submit, result table, bookmark, progress, and solution panel
- API: `/api/health`, `/api/questions`, `/api/questions/{id}`, `/api/questions/{id}/run`, `/api/questions/{id}/submit`, `/api/questions/{id}/bookmark`, `/api/questions/{id}/solution`, `/api/progress`
- Question count: 1,060 unique records verified directly from the current dataset
- Auto-judgeable count: 608 verified directly from the current dataset
- Historical PostgreSQL successful validations: 621 verified directly from the current records
- Computed expected outputs: 608 verified directly from the current records
- Hidden test cases: 0

## Implemented

- Preserved the existing Phase 2.6 loader and normalisation core.
- Kept the Phase 2.6 dataset read-only.
- Added dialect-aware execution abstraction with SQLite, PostgreSQL, and MySQL adapters.
- Added per-execution SQLite isolation using a fresh in-memory database.
- Added execution time and VM-step limits plus SQLite authorizer protections for ATTACH/DETACH/PRAGMA.
- Added trustworthy judge logic using the same engine for user and reference execution.
- SQLite does not judge PostgreSQL/MySQL references; it returns `Judging unavailable`.
- Generic-reference questions can be auto-judged on SQLite.
- Kept expected output off the question-detail API and exposed it nowhere in the UI.
- Added local solved/attempted/bookmarked/attempt counters in a separate progress DB.
- Added question browsing, search, difficulty/bookmark/solved filters, result rendering, and solution viewing.
- Added 13 regression/integration tests.
- Added complete catalog metadata endpoint plus client-side pagination and topic/validation-state filters.

## Incomplete

- A production PostgreSQL runtime has not been configured in this environment, so PostgreSQL-native execution/judging is not available yet.
- A production MySQL runtime has not been configured.
- User accounts/authentication are not implemented.
- The current progress store is local single-user state, not a multi-user database.
- The existing corpus has no hidden test cases, so submissions are judged against the available visible dataset/reference where the corpus explicitly permits auto-judging.

## Broken / discovered during takeover

- There was no actual Phase 3 web server/frontend/execution service in the supplied ZIP despite the Phase 3A core package being present.
- The first application implementation had an N+1 progress lookup in the 1,060-question listing path; this was found by an HTTP smoke test and replaced with a single progress query.
- Native PostgreSQL/MySQL execution is currently unavailable because the required runtimes/drivers/DSNs are absent. The application reports this explicitly rather than pretending SQLite is native validation.

## Next step

Provision an isolated PostgreSQL scratch database/container and set `SQLBANK_POSTGRES_DSN`. The native adapter is now ready; the environment is the remaining blocker for native execution and judging of the 468 PostgreSQL-referenced auto-judgeable questions.
