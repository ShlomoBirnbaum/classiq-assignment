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
- [ ] DB model and task repository
- [ ] POST /tasks and GET /tasks/<id>
- [ ] Celery worker and quantum execution
- [ ] Retry/requeue task-integrity logic
- [ ] Tests: API, quantum, integration
- [ ] README and final clean run
- [ ] Submit

## Tests run

- Stage 1: health tests; stack started from clean; `/health` checked with Redis and Postgres stopped

## Next step

- Stage 2
