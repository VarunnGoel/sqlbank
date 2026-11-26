# LearnSQL — Feature Complete

## Curriculum

LearnSQL is a curated learning route built entirely from the immutable 1,060-question corpus.

- 13 ordered modules
- 127 unique questions
- 0 duplicate question IDs across modules
- 0 fabricated questions
- 0 questions missing from the corpus
- All 127 selected questions have real datasets
- Ordered from absolute SQL basics to advanced analytical problem solving

## Learning sequence

1. SQL Foundations
2. Filtering Rows
3. Sorting, Ranking the Result Set & LIMIT
4. Aggregation & GROUP BY
5. JOINs
6. NULLs, CASE & Conditional Logic
7. Strings & Dates
8. Subqueries & Set Operations
9. Set Thinking in SQL
10. Data Operations & Schema
11. CTEs & Recursive Thinking
12. Window Functions
13. Advanced SQL Problem Solving

## UX

- Added `LearnSQL` to the primary navigation.
- Added `/learnsql` route and `/api/learnsql` endpoint.
- Shows real solved progress from the existing progress store.
- Shows module-level progress and an overall course progress bar.
- `Continue learning` opens the first unsolved question in curriculum order.
- Every question is clickable and opens the existing SQL workspace.
- Solved questions are visibly marked.
- Each module explains what the learner is expected to learn and shows its core skills.

## Data integrity

The historical Phase 2.6 corpus was not rewritten. LearnSQL stores only a curated list of existing question IDs and derives all question content/progress from the existing application services.

## QA

- Python compilation: PASS
- LearnSQL uniqueness validation: PASS
- API tests: PASS
- Total test suite: 25 passed
- JavaScript syntax check: PASS
- Production static build: PASS
- `/learnsql`: 200
- `/api/learnsql`: 200
- Course payload: 127 questions / 13 modules
