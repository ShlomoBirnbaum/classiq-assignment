# Classiq Home Assignment

## Goal

Build a production-like asynchronous quantum-circuit execution API.
Optimize for correctness, task integrity, clear architecture, tests, and a clean submission.
Do not over-engineer.

## Stack

- Python 3.11
- FastAPI
- PostgreSQL as source of truth
- Redis as Celery broker
- Celery worker
- Qiskit + Qiskit Aer
- pytest
- Docker Compose

## Commands

- Run everything: `docker compose up --build`
- Stop: `docker compose down`
- API docs: `http://localhost:8000/docs`
- Health: `curl http://localhost:8000/health`
- Unit/API tests: `pytest -q`
- Integration tests: `pytest -q tests/test_integration.py`

Update commands if the implementation changes.

## Architecture rules

- PostgreSQL stores task state and results.
- Redis/Celery only dispatch work; they are not the source of truth.
- API inserts task as `pending`, then enqueues worker job.
- Worker claims task atomically: `pending -> running`.
- Worker writes `completed` with counts or `failed` with error.
- Requeue stale `pending` tasks to avoid lost work after enqueue/worker failures.
- Retry transient failures with backoff. Do not retry invalid QASM forever.
- Use UUID task IDs.
- Log with task ID where relevant.
- Never commit secrets. Use `.env.example` for sample config.

## API contract

POST /tasks with {"qc": "<QASM3>"} returns task_id and success message.
GET /tasks/<id> returns completed result, pending message, or not-found error.
Unknown ID returns HTTP 404 with the required error JSON.
Malformed request returns HTTP 422.
Invalid QASM behavior must be explicit and documented.

## Working rules

- Read ASSIGNMENT.md before planning.
- Work in small steps. One task at a time.
- Before coding a stage, explain the plan in at most 5 bullets.
- Do not refactor unrelated code.
- Prefer simple, readable code.
- Add or update tests for behavior changes.
- Run targeted tests first, full tests before finishing a stage.
- If requirements are ambiguous, ask before guessing.
- Do not read generated files, dependency folders, coverage, or large logs unless needed.
- Summarize diffs briefly: files changed, behavior changed, tests run.
- After each stage, update NOTES.md.

## Token-saving rules

- Read only files needed for the current task.
- Prefer specific paths over scanning the whole project.
- Keep answers concise unless asked otherwise.
- Do not paste large files or long logs back.
- Use Sonnet for routine coding, Opus only for architecture or hard debugging.

## Compact instructions

When compacting, keep requirements, architecture decisions, files changed, tests run, failures, open tasks, and next step.
Drop long logs and dead ends.

## Submission checklist

- [ ] docker compose up --build works from clean state
- [ ] POST /tasks works with sample QASM3
- [ ] GET /tasks/<id> returns pending then completed
- [ ] Unknown ID returns required error JSON
- [ ] Invalid input is handled and documented
- [ ] Integration tests pass
- [ ] README explains setup, API, architecture, task integrity, trade-offs
- [ ] No secrets committed
- [ ] GitLab repo or ZIP ready