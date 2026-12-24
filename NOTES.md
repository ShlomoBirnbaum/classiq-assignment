# Classiq Assignment Notes

Deadline: Sunday morning, 27 December 2026.
Work windows: Thursday evening, Friday before Shabbat, Saturday evening after Shabbat.

## Architecture decision

FastAPI + PostgreSQL + Redis + Celery + Qiskit Aer + Docker Compose.
PostgreSQL is source of truth. Redis/Celery dispatch only.
A small sweeper process requeues stale `pending` tasks and `running` tasks with an expired lease.

## Decisions to confirm

- [x] Invalid QASM: accepted with 202, then async `failed` status
- [x] Shots: fixed at 1024
- [ ] Submission: private GitLab, public GitLab, or ZIP?
- Time limit: one hard limit only. Aer's compiled code blocks Celery's soft-limit signal, so the process is killed and the task fails once

## Stages

- [x] Skeleton: FastAPI, config, health, Docker Compose
- [x] DB model and task repository
- [x] POST /tasks and GET /tasks/<id>
- [x] Celery worker and quantum execution
- [ ] Retry/requeue task-integrity logic
- [ ] Tests: API, quantum, integration
- [ ] README and final clean run
- [ ] Submit

## Tests run

- Stage 1: health tests; stack started from clean; `/health` checked with Redis and Postgres stopped
- Stage 2: repository tests on real Postgres; migration run by Compose
- Stage 3: API tests; real submissions with Redis stopped are saved and return 202
- Stage 4: quantum and worker tests; in the real container: Bell, invalid QASM, memory cap, time limit, recovery after a killed process

Test files can run in parallel if each run gets its own `TEST_DATABASE_URL` (name ending in `_test`).

## Known issues

- With Redis stopped, POST takes 2-4 s because of the DNS lookup of the stopped container
- Until the sweeper exists, a task whose message is lost stays pending

## Next step

- Stage 5: build the sweeper
