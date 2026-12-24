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

## Stages

- [x] Skeleton: FastAPI, config, health, Docker Compose
- [x] DB model and task repository
- [x] POST /tasks and GET /tasks/<id>
- [ ] Celery worker and quantum execution (code and tests done; still to check in the real container)
- [ ] Retry/requeue task-integrity logic
- [ ] Tests: API, quantum, integration
- [ ] README and final clean run
- [ ] Submit

## Tests run

- Stage 1: health tests; stack started from clean; `/health` checked with Redis and Postgres stopped
- Stage 2: repository tests on real Postgres; migration run by Compose
- Stage 3: API tests; real submissions with Redis stopped are saved and return 202
- Stage 4: quantum and worker tests; worker container not run yet

Test files can run in parallel if each run gets its own `TEST_DATABASE_URL` (name ending in `_test`).

## Known issues

- With Redis stopped, POST takes 2-4 s because of the DNS lookup of the stopped container
- Until the sweeper exists, a task whose message is lost stays pending
- Dev VM disk is low (1.4 GB free on 24 Dec)

## Next step

- Start the worker container and check forked processes, memory cap and time limits, then build the sweeper
