import pytest

from app.config import settings
from app.quantum import SHOTS, CircuitError, run_circuit

HEADER = 'OPENQASM 3.0;\ninclude "stdgates.inc";\n'


def test_deterministic_circuit():
    qasm = HEADER + "qubit[2] q; bit[2] c; x q[0]; c = measure q;"

    assert run_circuit(qasm) == {"01": SHOTS}


def test_bell_circuit():
    qasm = HEADER + "qubit[2] q; bit[2] c; h q[0]; cx q[0], q[1]; c = measure q;"

    counts = run_circuit(qasm)

    assert set(counts) == {"00", "11"}
    assert sum(counts.values()) == SHOTS == 1024


@pytest.mark.parametrize(
    "qasm",
    [
        "hello world",
        "OPENQASM 3.0; qubit[2 q;",
        "OPENQASM 3.0; qubit q; undefined_gate q;",
        'OPENQASM 2.0; include "qelib1.inc"; qreg q[1];',
        'OPENQASM 3.0; include "/etc/passwd";',
        "OPENQASM 3.0; qubit[2] q; bit c; c = measure q[5];",
        HEADER + "qubit q; rx(1/0) q;",
    ],
    ids=[
        "garbage", "syntax", "undefined-gate", "qasm2", "file-include", "bad-index", "zero-division",
    ],
)
def test_invalid_qasm(qasm):
    with pytest.raises(CircuitError, match="^Invalid QASM3: .+"):
        run_circuit(qasm)


def test_syntax_error_reports_its_position():
    with pytest.raises(CircuitError, match="syntax error at line 2, column 9$"):
        run_circuit("OPENQASM 3.0;\nqubit[2 q;")


def test_circuit_without_measurements():
    with pytest.raises(CircuitError, match="no measurements"):
        run_circuit(HEADER + "qubit q; h q;")


def test_input_without_a_value():
    with pytest.raises(CircuitError, match="inputs without a value: theta"):
        run_circuit(HEADER + "input float theta; qubit q; bit c; rx(theta) q; c = measure q;")


def test_too_many_qubits():
    with pytest.raises(CircuitError, match="cannot be simulated"):
        run_circuit(HEADER + "qubit[60] q; bit[60] c; rx(0.1) q; c = measure q;")


def test_memory_cap_is_enforced(monkeypatch):
    monkeypatch.setattr(settings, "simulator_max_memory_mb", 1)
    entangle = "".join(f"rx(0.3) q[{i}]; cx q[{i}], q[{i + 1}];" for i in range(19))

    with pytest.raises(CircuitError, match="cannot be simulated"):
        run_circuit(HEADER + f"qubit[20] q; bit[20] c; {entangle} c = measure q;")
