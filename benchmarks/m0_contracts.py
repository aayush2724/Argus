"""Pydantic v1 boundary fixtures shared by the M0 parity checks."""

from datetime import datetime
import json
import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator


class StrictWire(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal["1.0"]


def uuid_string(value: str) -> str:
    if len(value) != 36 or str(UUID(value)) != value.lower():
        raise ValueError("invalid UUID")
    return value


def timestamp(value: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})", value):
        raise ValueError("invalid timestamp")
    datetime.fromisoformat(value.upper())
    return value


UuidText = Annotated[str, AfterValidator(uuid_string)]
Digest = Annotated[str, StringConstraints(pattern=r"^sha256:[0-9a-f]{64}\z")]
Revision = Annotated[str, StringConstraints(pattern=r"^([0-9a-f]{40}|[0-9a-f]{64})\z")]
Score = Annotated[str, StringConstraints(pattern=r"^(0\.[0-9]{8}|1\.00000000)\z")]
Money = Annotated[str, StringConstraints(pattern=r"^(0|[1-9][0-9]{0,11})\.[0-9]{12}\z")]
Nonnegative = Annotated[int, Field(ge=0)]
Positive = Annotated[int, Field(ge=1)]


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CommitSource(Fields):
    mode: Literal["commit"]
    revision: Revision


class Submission(StrictWire):
    source: CommitSource
    profile_id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}\z")]
    mode: Literal["scan", "single_shot", "agentic"]


class ErrorResponse(StrictWire):
    code: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}\z")]
    message: Annotated[str, StringConstraints(max_length=256)]
    request_id: UuidText
    fields: Annotated[list[Annotated[str, StringConstraints(max_length=64)]], Field(max_length=32)] = Field(default_factory=list)


class Progress(Fields):
    stage: Literal["ingest", "scan", "triage", "publish"]
    completed: Nonnegative
    total: Nonnegative | None


class Reservation(Fields):
    call_id: UuidText
    finding_key: Digest
    request_digest: Digest
    price_profile_digest: Digest
    input_tokens: Nonnegative
    output_tokens: Nonnegative
    reserved_usd: Money


class Event(StrictWire):
    scan_id: UuidText
    attempt_id: UuidText
    seq: Positive
    emitted_at: Annotated[str, AfterValidator(timestamp)]


class ProgressEvent(Event):
    type: Literal["progress"]
    payload: Progress


class ReservationEvent(Event):
    type: Literal["usage.reserve"]
    payload: Reservation


class Citation(Fields):
    id: Positive
    path: Annotated[str, StringConstraints(min_length=1, max_length=1024)]
    file_digest: Digest
    start_line: Positive
    end_line: Positive
    role: Literal["source", "propagation", "validation", "sink", "precondition"]


class Verdict(StrictWire):
    decision: Literal["true_positive", "false_positive", "needs_review"]
    decision_confidence: Score | None
    positive_score: Score | None
    summary: Annotated[str, StringConstraints(max_length=1024)]
    evidence: Annotated[list[Citation], Field(max_length=32)]
    confidence_reason: Annotated[str, StringConstraints(min_length=1, max_length=128)] | None = None

    @model_validator(mode="after")
    def reason_for_missing_confidence(self):
        if self.confidence_reason is None and (
            self.decision_confidence is None or "confidence_reason" in self.model_fields_set
        ):
            raise ValueError("missing confidence reason")
        return self


WIRE_MODELS = {
    "submit": Submission,
    "error": ErrorResponse,
    "event": Annotated[ProgressEvent | ReservationEvent, Field(discriminator="type")],
    "verdict": Verdict,
}


def parse_wire(raw: bytes):
    if len(raw) > 65536:
        raise ValueError("oversize wire object")
    text = raw.decode("utf-8")
    depth = 0
    in_string = escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "{[":
            depth += 1
            if depth > 32:
                raise ValueError("wire object too deep")
        elif char in "]}":
            depth -= 1

    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate wire key")
            result[key] = value
        return result

    def reject_number(_):
        raise ValueError("raw float or nonfinite wire number")

    value = json.loads(text, object_pairs_hook=unique_pairs, parse_float=reject_number,
                       parse_constant=reject_number)
    if not isinstance(value, dict):
        raise ValueError("wire payload must be an object")
    json.dumps(value, ensure_ascii=False).encode("utf-8")
    return value
