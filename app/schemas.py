from pydantic import BaseModel, Field, field_validator

MAX_QASM_LENGTH = 100_000


class TaskRequest(BaseModel):
    qc: str = Field(
        max_length=MAX_QASM_LENGTH,
        description="OpenQASM 3 source. It is parsed by the worker, not on submission.",
        examples=[
            'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[2] q;\nbit[2] c;\n'
            "h q[0];\ncx q[0], q[1];\nc = measure q;\n"
        ],
    )

    @field_validator("qc")
    @classmethod
    def check_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        if "\x00" in value:
            raise ValueError("must not contain NUL characters")  # Postgres can't store them
        return value


class TaskSubmitted(BaseModel):
    task_id: str
    message: str
