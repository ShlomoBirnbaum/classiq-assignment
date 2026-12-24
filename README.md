# Quantum Circuit Execution API

An asynchronous API that runs OpenQASM 3 circuits. You submit a circuit and get a task ID; a background worker simulates it with Qiskit Aer (1024 shots), and you fetch the measurement counts when it is done.

Built with FastAPI, PostgreSQL, Redis, Celery, Qiskit Aer and Docker Compose.

## Quick start

You need Docker with the Compose plugin, about 3 GB of free disk space, and free ports 8000 and 5432.

```bash
docker compose up --build
```

The API is ready when `curl http://localhost:8000/health` returns `"status":"ok"`. Interactive docs are at http://localhost:8000/docs.

No configuration is needed. To change ports or credentials, copy `.env.example` to `.env` and edit it.

Stop with `docker compose down`. Add `-v` to delete the stored tasks as well.

## Using the API

Submit a circuit:

```bash
curl -X POST http://localhost:8000/tasks \
  -H 'Content-Type: application/json' \
  -d '{"qc": "OPENQASM 3.0;\ninclude \"stdgates.inc\";\nqubit[2] q;\nbit[2] c;\nh q[0];\ncx q[0], q[1];\nc = measure q;"}'
```

```json
{"task_id": "5b0c8a52-6f0e-4d52-9a53-0d8f4f0c7c11", "message": "Task submitted successfully."}
```

Fetch the result, using the `task_id` you received:

```bash
curl http://localhost:8000/tasks/<task_id>
```

```json
{"status": "completed", "result": {"00": 509, "11": 515}}
```

### Responses

| Request | Case | HTTP | Body |
|---|---|---|---|
| `POST /tasks` | Accepted | 202 | `{"task_id": "...", "message": "Task submitted successfully."}` |
| `POST /tasks` | Malformed: not JSON, or `qc` missing, not a string, blank, over 100,000 characters, or containing NUL | 422 | `{"detail": [...]}` |
| `GET /tasks/<id>` | Waiting or running | 200 | `{"status": "pending", "message": "Task is still in progress."}` |
| `GET /tasks/<id>` | Completed | 200 | `{"status": "completed", "result": {"0": 512, "1": 512}}` |
| `GET /tasks/<id>` | Failed | 200 | `{"status": "failed", "message": "<reason>"}` |
| `GET /tasks/<id>` | Unknown ID | 404 | `{"status": "error", "message": "Task not found."}` |
| Either | Database unavailable | 503 | `{"status": "error", "message": "Service temporarily unavailable."}` |

**Invalid QASM is accepted with 202 and then becomes a `failed` task**, for example with the message `Invalid QASM3: syntax error at line 2, column 9`. Only the worker parses circuits, which keeps the API fast and gives circuit errors a single path.

A circuit also fails if it has no measurements, has `input` parameters without a value, needs more than 1 GB of simulator memory, or runs longer than 2 minutes.

## Architecture

```
client ──> api ──1. save task──────────> postgres <── sweeper
            │                               ^            │
            └──2. send task ID──> redis     │            │ resend lost tasks
                                   │  ^     │            │
                                   │  └─────│────────────┘
                                   v        │
                                 worker ────┘ claim task, simulate, save result
```

| Service | Role |
|---|---|
| `api` | Validates requests, saves tasks, returns results |
| `worker` | Celery worker with two processes that run the circuits |
| `sweeper` | Every 5 seconds, finds tasks that lost their message or their worker |
| `postgres` | The only source of truth for task state and results |
| `redis` | Carries task IDs to the worker; losing its data loses no tasks |
| `migrate` | Creates the database schema with Alembic, then exits |

All the application services are built from the same `Dockerfile`. The code is in `app/`:

| File | Contents |
|---|---|
| `main.py`, `schemas.py` | API endpoints and request validation |
| `repository.py` | Every read and write of task state |
| `worker.py`, `quantum.py` | Task execution and the Qiskit simulation |
| `sweeper.py` | Recovery loop |
| `celery_app.py`, `config.py`, `db.py`, `models.py` | Setup and the table definition |

## How tasks are kept safe

A task moves `pending -> running -> completed` or `failed`. Every step is a transaction in Postgres.

- **Saved before it is queued.** The API returns a task ID only after the task is committed. If Redis is down, the task is still accepted and the sweeper queues it later.
- **Claimed by one worker.** Claiming is a single conditional `UPDATE`, so a duplicate message does nothing.
- **Recovered after a crash.** A running task has a 3-minute lease. If its worker dies, the lease expires and the sweeper requeues the task.
- **Protected from late results.** A worker can save a result or report a timeout only for the attempt it owns, so a worker that froze and woke up late can't affect a newer attempt.
- **Limited to 3 attempts.** Unexpected errors are retried with backoff. Errors caused by the circuit itself are not retried.

| Failure | Outcome |
|---|---|
| Redis down or its data lost | Tasks are queued again within about 65 seconds |
| Worker killed mid-circuit | The task runs again after about 3 minutes |
| Postgres down | The API returns 503. Stored tasks survive, and a result that couldn't be saved is computed again |
| API or sweeper restarted | Nothing is lost; neither keeps state in memory |

A circuit may therefore run more than once, but only one result is recorded. Losing the Postgres volume itself would lose tasks; production would need backups or replication.

## Tests

The tests need Python 3.11 or newer and the running stack:

```bash
docker compose up --build -d --wait
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest -q
```

- The unit and API tests use a separate `quantum_test` database, which they create themselves.
- `tests/test_integration.py` covers submission, processing and results on the running stack. One test stops Redis and another kills the worker, to prove that nothing is lost; both are started again afterwards. This takes about a minute and a half.
- If the API isn't reachable, the integration tests are skipped. Add `-rs` to see why.

## Trade-offs

- **A sweeper instead of Celery's own retries.** Recovery depends only on Postgres, so there is one mechanism for every kind of failure. The cost is that recovery takes seconds to minutes. The timings are in `app/config.py`.
- **Polling instead of push.** It is simple and matches the required API, but clients learn about a bad circuit only when they poll.
- **Duplicate messages are allowed.** In a long backlog, waiting tasks are queued again every minute. Claiming makes the duplicates harmless.
- **Slow submissions while Redis is down or frozen.** `POST /tasks` then takes 2-4 seconds, because the attempt to reach Redis has to time out.
- **A new database connection for every transaction.** It adds about 20 ms, but a frozen Postgres leads to a 503 in 3 seconds instead of a request that hangs. Under heavy load, I would add PgBouncer.
- **No idempotency key.** A client that loses the response and submits again creates a second task.

Not included, but needed for real production use: authentication, rate limiting, task cancellation, deletion of old results, and metrics.
