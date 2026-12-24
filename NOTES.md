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
- [x] Retry/requeue task-integrity logic (sweeper)
- [x] Tests: API, quantum, integration
- [x] README and final clean run
- [ ] Submit

## Tests run

- Stage 1: health tests; stack started from clean; `/health` checked with Redis and Postgres stopped
- Stage 2: repository tests on real Postgres; migration run by Compose
- Stage 3: API tests; real submissions with Redis stopped are saved and return 202
- Stage 4: quantum and worker tests; in the real container: Bell, invalid QASM, memory cap, time limit, recovery after a killed process
- Stage 5: sweeper tests; crash drills on the real stack with shortened timeouts, no task lost: submit while Redis is down, queue wiped, worker killed mid-circuit, Postgres killed mid-circuit, Postgres down when the time limit is reached
- Stage 6: 6 integration tests on the running stack with normal settings, including a submission while Redis is down (about 70 s); 69 tests in total
- Stage 7: fresh GitLab clone, image built without cache, empty database: README commands work and `pytest -q` gives 69 passed, none skipped
- Independent review by a fresh agent, then fixes: image build conflict on a clean machine, vague errors for some bad circuits, late timeout of a frozen worker, hanging when Redis or Postgres is frozen, worker memory limit, lease checked against the time limit
- After the fixes: 5 of 5 clean builds with the images deleted first; frozen Redis, Postgres and worker tested on real containers

Test files can run in parallel if each run gets its own `TEST_DATABASE_URL` (name ending in `_test`).

## Known issues

- With Redis stopped or frozen, POST takes 2-4 s

## Next step

- Choose how to submit (GitLab link or ZIP) and send it
