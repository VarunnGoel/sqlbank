# PHASE 3B — LeetCode-Style SQL Practice UI

## Completion status

Implemented and QA-tested at the HTTP/application level from the supplied Phase 3B project state.

The immutable Phase 2.6 question corpus was not edited. The execution architecture remains the Phase 3A implementation; Phase 3B adds the user-facing product layer and a small, backward-compatible progress-state migration.

Browser automation could not be completed in this environment because Chromium is blocked from navigating to the local HTTP server by the container's browser/network policy. Direct HTTP application tests, static asset checks, JavaScript syntax validation, Python compilation, and the full automated test suite all passed.

## Pages and routes

- `/problems` — full 1,060-question browser
- `/problems/:id` — three-pane SQL practice workspace
- `/progress` — progress dialog route rendered by the same application shell
- `/` — entry point to the application

## Components

- Problem browser with server-side pagination
- Search across question ID, title, statement, topics, and companies
- Difficulty/status preset filters
- Topic filter
- Dialect filter
- Dataset availability filter
- Auto-judge availability filter
- Problem panel
- SQL editor using CodeMirror 5 when the CDN is available, with a functional textarea fallback
- Database/schema panel with actual table metadata and sample rows
- Collapsible tables
- Result console with sticky table headers, NULL rendering, truncation messaging, row counts, engine and execution time
- Submission console/history
- Solution/editorial panel that only displays stored solution material
- Bookmark control
- Previous/Next navigation constrained to the active filter set
- Random problem selection constrained to the active filter set
- Session-persisted query text per question
- Persisted pane sizes
- Persisted light/dark theme
- Progress overview using the stored progress database
- Keyboard shortcuts for Run and Submit
- Responsive single-column layout on smaller screens
- Accessible labels, semantic controls, focus states, reduced-motion support

## Actual question count

- Questions: **1,060**
- Historical PostgreSQL validations: **621**
- Expected outputs: **608**
- Auto-judgeable: **608**
- Reusable datasets: **749**
- Questions without dataset: **164**
- Hidden test cases: **0**

These values were read from the supplied corpus and verified again during Phase 3B QA.

## Run behavior

Run always executes the user's SQL against the explicitly selected execution engine.

- SQLite is the local development fallback.
- PostgreSQL uses the existing native adapter when a PostgreSQL DSN/runtime is configured.
- MySQL remains explicitly unavailable until its native runtime is configured.
- SQLite is never represented as PostgreSQL or MySQL.
- Expected outputs are never returned by Run.
- Result metadata includes columns, rows, row count, elapsed time, engine, affected rows where relevant, and truncation status.
- Runtime errors, timeouts, execution-unavailable cases, and rejected multi-statement queries are surfaced without stack traces.

## Submit behavior

Automatic judging remains server-side and uses the same engine for both the user query and the reference solution.

Possible user-facing outcomes include:

- **Accepted**
- **Wrong Answer**
- **Runtime Error**
- **Time Limit Exceeded**
- **Execution Unavailable**
- **Practice Mode**
- **Judging unavailable** when the reference dialect cannot legitimately be evaluated under the selected runtime

A PostgreSQL-backed question submitted through SQLite is **not** compared to the stored PostgreSQL expected output. The server returns `Judging unavailable` instead.

When a Wrong Answer comparison is available, the frontend shows safe comparison metadata such as column/row counts and the reason for mismatch. Hidden expected cell values are not sent to the browser.

## Progress

The writable application state remains separate from the immutable corpus.

Tracked fields:

- attempted
- solved
- bookmarked
- submission count
- accepted count
- last verdict
- last update time

The progress schema was extended with `accepted_count` through a non-destructive migration.

A previous Phase 3A double-counting issue was also corrected so one submission increments the submission counter exactly once.

## Search and filtering

Server-side pagination keeps the browser from downloading the full corpus unnecessarily.

Supported filters:

- All
- Easy
- Medium
- Hard
- Solved
- Unsolved
- Bookmarked
- Topic
- Dialect
- Dataset available / unavailable
- Auto-judge / Practice Mode

Search matches question ID, title, problem statement, topics, and company metadata.

Previous/Next navigation uses the same active filter set as the browser.

## Dialect behavior

The UI exposes the actual execution engine state reported by the backend.

In the supplied environment:

- SQLite: available
- PostgreSQL: unavailable because no native runtime/DSN is configured
- MySQL: unavailable because no native runtime is configured

The UI does not silently translate SQL between dialects.

## Required QA scenarios

### Generic / SQLite-judgeable question

`sql-0001`

- Opened successfully
- Schema and actual sample rows loaded
- SQLite Run returned 5 rows
- SQLite Submit returned `Accepted`
- Progress updated

### PostgreSQL-backed question

`sql-0041`

- SQLite Submit returned `Judging unavailable`
- PostgreSQL Submit returned `Execution Unavailable` because the native runtime is not configured
- No SQLite-vs-PostgreSQL answer-key comparison occurred

### Non-auto-judgeable question

`sql-0064`

- SQLite execution is possible
- Submit returns `Practice Mode`
- No fake verdict is generated

### Question without dataset

`sql-0128`

- Dataset badge reports no dataset
- Run returns an execution-unavailable error
- Solution endpoint reports editorial unavailable

## Test results

### Automated tests

**21 passed**

Coverage includes:

- corpus integrity
- 1,060-question count
- 621 historical PostgreSQL validations
- 608 computed expected outputs
- hidden-test absence
- answer-key non-disclosure
- real SQLite execution
- generic SQLite judging
- PostgreSQL-backed non-false-judging
- PostgreSQL runtime unavailable behavior
- no-dataset execution behavior
- no-solution behavior
- expanded search/filter behavior
- filtered previous/next navigation
- progress accounting
- bookmark persistence
- sandbox and multi-statement protections

### Syntax / compile checks

- Python `compileall`: **PASS**
- JavaScript `node --check`: **PASS**

### Static production build

`python scripts/build.py`: **PASS**

The repository uses a static browser asset model rather than a Node bundler. The build validates the required UI roots and answer-key non-disclosure in frontend code, then emits:

- `dist/index.html`
- `dist/style.css`
- `dist/app.js`
- `dist/BUILD_MANIFEST.txt`

### Isolated HTTP end-to-end QA

**11 application checks passed** against a clean temporary progress database, including:

1. corpus/runtime health
2. problem/schema/sample-data loading
3. SQL Run
4. Accepted Submit
5. bookmark persistence
6. filter + filtered navigation
7. Practice Mode
8. PostgreSQL-backed behavior
9. no-dataset + no-editorial behavior
10. progress persistence
11. application routes/static assets

## Known limitations

1. The supplied environment has no PostgreSQL server/DSN and no usable MySQL runtime, so native PostgreSQL/MySQL execution cannot be exercised here.
2. Chromium browser automation is blocked by the execution environment when navigating to the local HTTP server. The application was therefore validated through the real HTTP stack and static asset checks rather than a rendered browser test.
3. The problem corpus contains no hidden test cases, so the platform does not invent hidden tests.
4. Some source questions have incomplete or ambiguous source material. Those questions remain Practice Mode rather than receiving fabricated automatic verdicts.
5. CodeMirror is loaded from a CDN when available; a local textarea editor fallback is included for offline/network-restricted environments.

## Files added or materially changed

- `web/index.html`
- `web/style.css`
- `web/app.js`
- `sqlbank/app.py`
- `sqlbank/service.py`
- `sqlbank/progress.py`
- `sqlbank/models.py`
- `sqlbank/loader.py`
- `tests/test_platform.py`
- `scripts/build.py`
- `dist/*`

No Phase 2.6 question JSON files were modified.
