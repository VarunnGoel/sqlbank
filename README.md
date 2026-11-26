# SQLBank

A SQL practice workspace and structured learning path built on a real, judged question corpus: 1,060 problems, 749 executable datasets, honest automatic judging, and a three-pane SQL IDE in the browser.

![SQL workspace](docs/screenshots/workspace-desktop.png)

| Problems explorer | SQL Track |
| --- | --- |
| ![Problems](docs/screenshots/problems-desktop.png) | ![SQL Track](docs/screenshots/sql-track-desktop.png) |

![Progress dashboard](docs/screenshots/progress-desktop.png)

## Product

- **Problems** (`/problems`): server-side paginated question bank with search (ID, title, statement, topics, companies), segmented difficulty and status filters, and advanced topic / dialect / dataset / judging filters. Active filters appear as removable chips, and all filter and page state lives in the URL, so back/forward and shared links work. Press `/` to search.
- **SQL Track** (`/sql-track`, formerly LearnSQL; `/learnsql` redirects here): 13 ordered modules and 127 real questions laid out as a roadmap. It shows completed and in-progress modules, the next question, per-module progress, and a one-click "Continue learning".
- **Workspace** (`/problems/{id}`): two columns.
  - **Left panel** with three tabs. *Description* shows the statement with its ASCII tables rendered as real tables, plus hints and data & judging details. *Database* is a schema explorer with columns, types, primary keys and sample-data previews; click a column or the + next to a table to insert its name into the editor. *Editorial* stays hidden until you reveal it.
  - **Right column:** the CodeMirror editor at full height, with a docked console that stays a slim bar until you run or submit. It then expands to show the result grid (sticky headers, NULL styling), verdict cards, or the per-question history.
  - The column divider and the console height can be resized by drag or keyboard; double-click a divider to reset it. Below 900px the workspace switches to Problem / Editor / Results tabs.
- **Progress** (`/progress`): solved / attempted / accepted / submission / bookmark totals, solved-by-difficulty, SQL Track module progress and bookmarks. All of it is computed from the progress database and existing API endpoints; nothing is estimated.

Keyboard: `Ctrl/⌘ + Enter` runs, `Ctrl/⌘ + Shift + Enter` submits, `/` focuses search, and arrow keys move between segmented controls, tabs and splitters.

## Design system

"Ink & Signal": dark-first graphite surfaces with a single cyan signal accent, plus a separately tuned light theme. IBM Plex Sans is used for the interface and JetBrains Mono (ligatures off) for SQL and data. Lucide icons are inlined as an SVG sprite. All colours, type sizes, spacing, radii, motion and z-layers are CSS custom properties at the top of `web/style.css`. The CodeMirror theme reads the same tokens, so the editor follows the app theme. `prefers-reduced-motion` is respected.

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

The Phase 2.6 corpus under `sql_extraction/data/` is opened read-only. Application progress is stored separately under `sql_platform/var/` by default (override with `SQLBANK_VAR_DIR`).

## Deploy (Vercel, demo mode)

Live at **https://sqlbank.vercel.app**.

```bash
python scripts/prepare_vercel.py   # copies the read-only corpus into corpus/ (gitignored)
npx vercel deploy --prod
```

`api/index.py` is the serverless entry point. It reads the bundled `corpus/` and keeps the progress database in `/tmp`. Vercel's filesystem is read-only apart from `/tmp`, which is temporary and per-instance, so hosted progress resets when an instance restarts and is shared by all visitors. Browsing, running and judging work normally. For persistent progress, move the progress store to a hosted database or deploy to a host with a persistent disk.

## Frontend

The frontend is dependency-free HTML, CSS and vanilla JavaScript in `web/` (the source of truth); CodeMirror 5 and fonts load from CDNs, and a plain textarea fallback keeps the editor usable without CodeMirror. Regenerate the static build after editing:

```bash
python scripts/build.py
```

The build checks that the required UI roots exist and refuses to build if the frontend references answer-key fields (`expected_output`, `historical_result_hash`). Saved SQL is stored per question in `localStorage` (older `sessionStorage` drafts are still read). Theme and panel sizes are also kept in `localStorage`.

## Judging

A question is automatically judged only when:
1. `can_auto_judge` is true;
2. the question's `judge_mode` is machine-comparable; and
3. the reference solution can execute on the same actual engine as the user query.

SQLite may judge a question whose reference dialect is `generic`. SQLite never substitutes for PostgreSQL/MySQL judging. The workspace says so when it happens: a "Judging unavailable" verdict names the reference dialect that would be needed. Wrong Answer shows only column and row counts and which check failed; expected cell values never reach the browser.

## Tests

```bash
node --check web/app.js
python scripts/build.py
pytest -q
```
