from openqasm3.parser import QASM3ParsingError
from qiskit import qasm3, transpile
from qiskit.exceptions import QiskitError
from qiskit_aer import AerSimulator

from app.config import settings

SHOTS = 1024


class CircuitError(Exception):
    """The circuit itself is the problem, so running it again can't help."""


def run_circuit(qasm: str) -> dict[str, int]:
    """Simulate an OpenQASM 3 program and return its measurement counts."""
    try:
        circuit = qasm3.loads(qasm)
    except QASM3ParsingError as exc:
        raise CircuitError(f"Invalid QASM3: {_syntax_error(exc)}") from exc
    except Exception as exc:  # The importer lets errors such as IndexError through
        raise CircuitError(f"Invalid QASM3: {_message(exc)}") from exc
    if circuit.parameters:
        names = ", ".join(parameter.name for parameter in circuit.parameters)
        raise CircuitError(f"Circuit has inputs without a value: {names}")

    # Without a cap, one large circuit could use up the machine's memory.
    simulator = AerSimulator(max_memory_mb=settings.simulator_max_memory_mb)
    try:
        compiled = transpile(circuit, simulator)
        result = simulator.run(compiled, shots=SHOTS).result()
    except QiskitError as exc:
        raise CircuitError(f"Circuit cannot be simulated: {_message(exc)}") from exc
    if not result.success:
        raise CircuitError(f"Circuit cannot be simulated: {result.status}")
    try:
        return result.get_counts()
    except QiskitError as exc:
        raise CircuitError("Circuit has no measurements, so there are no counts.") from exc


def _syntax_error(exc: QASM3ParsingError) -> str:
    """The parser often says only "parse failed"; its cause knows which token was wrong."""
    cause = exc.__cause__
    token = getattr(cause.args[0], "offendingToken", None) if cause and cause.args else None
    if token is None:
        return str(exc)
    return f"syntax error at line {token.line}, column {token.column + 1}"


def _message(exc: Exception) -> str:
    # str() of a QiskitError adds quotes around the message.
    return exc.message if isinstance(exc, QiskitError) else str(exc)
