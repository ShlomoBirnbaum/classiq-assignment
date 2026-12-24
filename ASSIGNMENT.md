# Classiq Home Assignment

Build a production-like asynchronous API for executing quantum circuits.

## API

POST /tasks
Input JSON: {"qc": "<QASM3 string>"}
Output JSON: {"task_id": "12345", "message": "Task submitted successfully."}

GET /tasks/<id>
Completed: {"status": "completed", "result": {"0": 512, "1": 512}}
Pending: {"status": "pending", "message": "Task is still in progress."}
Not found: {"status": "error", "message": "Task not found."}

## Requirements

- Asynchronous processing.
- Task integrity: no submitted tasks are lost.
- Docker Compose orchestration for all components.
- Error handling and logging.
- Python 3.9+ with Flask or FastAPI.
- README with setup, architecture decisions, and usage.
- Integration tests covering submission, processing, and result retrieval.
- Submission by Git repository link, for example GitHub or GitLab, or ZIP.
- Solution should run with a straightforward command such as docker compose up.

## Quantum execution

Use qiskit.qasm3 to deserialize QASM3 into a QuantumCircuit.
Use qiskit_aer.AerSimulator, transpile, run 1024 shots, return counts.