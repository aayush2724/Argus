"""Strict wire models. Semantic authorization and database scope remain separate."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import json
import re
from typing import Annotated, Literal, TypeAlias
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, WithJsonSchema, model_validator


def _uuid(value: str) -> str:
    if len(value) != 36 or str(UUID(value)) != value.lower():
        raise ValueError("invalid canonical UUID")
    return value


def _timestamp(value: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})", value):
        raise ValueError("invalid RFC3339 timestamp")
    datetime.fromisoformat(value.upper())
    return value


def _relative_path(value: str) -> str:
    if value.startswith("/") or "\\" in value or any(part in {"", ".", ".."} for part in value.split("/")):
        raise ValueError("path must be normalized and relative")
    return value


UUIDText = Annotated[
    str,
    AfterValidator(_uuid),
    StringConstraints(pattern=r"^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"),
    WithJsonSchema({"type": "string", "format": "uuid", "pattern": r"^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}),
]
Timestamp = Annotated[
    str,
    AfterValidator(_timestamp),
    StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})$"),
    WithJsonSchema({"type": "string", "format": "date-time"}),
]
Digest = Annotated[str, StringConstraints(pattern=r"^sha256:[0-9a-f]{64}$")]
GitRevision = Annotated[str, StringConstraints(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")]
Money = Annotated[str, StringConstraints(pattern=r"^(?:0|[1-9][0-9]{0,11})\.[0-9]{12}$")]
Score = Annotated[str, StringConstraints(pattern=r"^(?:0\.[0-9]{8}|1\.00000000)$")]
MetricDecimal = Annotated[str, StringConstraints(pattern=r"^-?(?:0|[1-9][0-9]{0,11})\.[0-9]{12}$")]
ProfileId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
RelativePath = Annotated[
    str,
    StringConstraints(min_length=1, max_length=1024),
    AfterValidator(_relative_path),
    WithJsonSchema({"type": "string", "minLength": 1, "maxLength": 1024, "pattern": r"^(?!/)(?!.*(?:^|/)\.?(?:/|$))(?!.*(?:^|/)\.\.(?:/|$))(?!.*\\)[^\r\n]+$"}),
]
Nonnegative = Annotated[int, Field(ge=0)]
Positive = Annotated[int, Field(ge=1)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal["1.0"]


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


# Public API
class Source(Fields):
    mode: Literal["commit"]
    revision: GitRevision


class RepositoryRegistration(Contract):
    source_type: Literal["local", "git"]
    source_ref: Annotated[str, StringConstraints(min_length=1, max_length=4096)]
    display_name: Annotated[str, StringConstraints(min_length=1, max_length=160)]

    @model_validator(mode="after")
    def source_has_no_embedded_credentials(self):
        parsed = urlsplit(self.source_ref)
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("source reference must not contain credentials")
        return self


class RepositoryPatch(Contract):
    display_name: Annotated[str, StringConstraints(min_length=1, max_length=160)] | None = None
    archived: bool | None = None

    @model_validator(mode="after")
    def require_a_change(self):
        if self.display_name is None and self.archived is None:
            raise ValueError("patch must change display_name or archived")
        return self


class RepositoryView(Contract):
    id: UUIDText
    source_type: Literal["local", "git"]
    display_name: Annotated[str, StringConstraints(min_length=1, max_length=160)]
    archived_at: Timestamp | None


class RepositoryPage(Contract):
    items: Annotated[list[RepositoryView], Field(max_length=100)]
    next_cursor: Annotated[str, StringConstraints(max_length=2048)] | None


class CancelRequest(Fields):
    pass


class ScanSubmission(Contract):
    source: Source
    profile_id: ProfileId
    mode: Literal["scan", "single_shot", "agentic"]


class ScanAccepted(Contract):
    id: UUIDText
    state: Literal["queued"]
    status_url: Annotated[str, StringConstraints(pattern=r"^/api/scans/[0-9a-fA-F-]{36}$")]
    request_hash: Digest
    config_digest: Digest
    snapshot_digest: Digest | None
    execution_digest: Digest | None


class AccountingSnapshot(Fields):
    revision: Nonnegative
    known_subtotal_usd: Money
    actual_total_usd: Money | None
    unknown_calls: Nonnegative
    retained_bound_usd: Money
    coverage: Literal["complete", "partial", "unknown"]


class ScanStatus(Contract):
    id: UUIDText
    state: Literal["queued", "running", "retry_wait", "cleanup", "completed", "failed", "cancelled"]
    phase: Annotated[str, StringConstraints(max_length=64)]
    completed_count: Nonnegative
    total_count: Nonnegative | None
    cancel_requested: bool
    next_eligible_at: Timestamp | None
    accounting: AccountingSnapshot

    @model_validator(mode="after")
    def counts_consistent(self):
        if self.total_count is not None and self.completed_count > self.total_count:
            raise ValueError("completed_count exceeds total_count")
        return self


class ScanPage(Contract):
    items: Annotated[list[ScanStatus], Field(max_length=100)]
    next_cursor: Annotated[str, StringConstraints(max_length=2048)] | None


class CancelResponse(Contract):
    id: UUIDText
    state: Literal["cancelling", "cancelled", "already_cancelled"]


class ApiError(Contract):
    code: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    message: Annotated[str, StringConstraints(max_length=256)]
    request_id: UUIDText
    fields: Annotated[list[Annotated[str, StringConstraints(max_length=64)]], Field(max_length=32)]


class EvidenceCitation(Fields):
    id: Positive
    path: RelativePath
    file_digest: Digest
    start_line: Positive
    end_line: Positive
    role: Literal["source", "propagation", "validation", "sink", "precondition"]

    @model_validator(mode="after")
    def ordered_lines(self):
        if self.end_line < self.start_line:
            raise ValueError("end_line precedes start_line")
        return self


class EvidenceDetail(Contract):
    finding_id: UUIDText
    citation: EvidenceCitation
    excerpt: Annotated[str, StringConstraints(max_length=8192)]
    retention: Literal["available", "expired", "deleted"]


class Verdict(Fields):
    decision: Literal["true_positive", "false_positive", "needs_review"]
    decision_confidence: Score | None
    positive_score: Score | None
    summary: Annotated[str, StringConstraints(max_length=1024)]
    evidence: Annotated[list[EvidenceCitation], Field(max_length=32)]
    confidence_reason: Annotated[str, StringConstraints(min_length=1, max_length=128)] | None

    @model_validator(mode="after")
    def explain_missing_confidence(self):
        if self.decision_confidence is None and not self.confidence_reason:
            raise ValueError("null decision confidence requires a reason")
        return self


class VerdictEnvelope(Contract):
    verdict: Verdict


class Coverage(Fields):
    symbol_resolution: Literal["exact", "heuristic", "ambiguous", "unavailable"]
    investigation_complete: bool
    omissions: Annotated[list[Annotated[str, StringConstraints(max_length=256)]], Field(max_length=128)]


class Finding(Fields):
    id: UUIDText
    finding_key: Digest
    rule_id: Annotated[str, StringConstraints(min_length=1, max_length=256)]
    path: RelativePath
    file_digest: Digest
    start_line: Positive
    end_line: Positive
    severity: Literal["critical", "high", "medium", "low", "info", "unknown"]
    disposition: Literal["untriaged", "triaged", "needs_review", "filtered"]
    verdict: Verdict | None
    coverage: Coverage

    @model_validator(mode="after")
    def ordered_lines(self):
        if self.end_line < self.start_line:
            raise ValueError("end_line precedes start_line")
        return self


class FindingPage(Contract):
    items: Annotated[list[Finding], Field(max_length=100)]
    next_cursor: Annotated[str, StringConstraints(max_length=2048)] | None


class ScanReport(Contract):
    scan_id: UUIDText
    state: Literal["completed", "failed", "cancelled"]
    request_hash: Digest
    config_digest: Digest
    snapshot_digest: Digest
    execution_digest: Digest
    findings: Annotated[list[Finding], Field(max_length=100000)]
    accounting: AccountingSnapshot
    manifest_digest: Digest


# Usage ledger. An authorization is distinct from a reservation and settlement.
class UsageReservation(Fields):
    call_id: UUIDText
    finding_key: Digest
    request_digest: Digest
    price_profile_digest: Digest
    input_token_limit: Nonnegative
    output_token_limit: Nonnegative
    reserved_usd: Money


class UsageAuthorization(Fields):
    call_id: UUIDText
    attempt_id: UUIDText
    request_digest: Digest
    grant_id: UUIDText


class UsageGrant(Fields):
    call_id: UUIDText
    attempt_id: UUIDText
    request_digest: Digest
    grant_id: UUIDText
    authorization_event_seq: Positive


class ObservedUsage(Fields):
    input_tokens: Nonnegative
    output_tokens: Nonnegative
    cost_usd: Money
    provider_request_id: Annotated[str, StringConstraints(max_length=256)] | None


class UsageSettlement(Fields):
    call_id: UUIDText
    grant_id: UUIDText
    request_digest: Digest
    state: Literal["settled", "indeterminate", "not_dispatched"]
    usage: ObservedUsage | None
    reason: Annotated[str, StringConstraints(min_length=1, max_length=256)] | None

    @model_validator(mode="after")
    def state_matches_usage(self):
        if (self.state == "settled") != (self.usage is not None):
            raise ValueError("only settled calls carry observed usage")
        if self.state != "settled" and not self.reason:
            raise ValueError("unsettled calls require a reason")
        if self.state == "settled" and self.reason is not None:
            raise ValueError("settled calls cannot carry an unsettled reason")
        return self


# Engine request / stream / control protocol.
class ResourceLimits(Fields):
    wall_time_seconds: Annotated[int, Field(ge=1, le=86400)]
    memory_bytes: Annotated[int, Field(ge=16777216, le=17179869184)]
    cpu_millis: Annotated[int, Field(ge=1, le=64000)]
    process_count: Annotated[int, Field(ge=1, le=4096)]
    output_bytes: Annotated[int, Field(ge=1024, le=268435456)]


class SnapshotReference(Fields):
    snapshot_digest: Digest
    manifest_digest: Digest
    file_count: Nonnegative
    total_bytes: Nonnegative


class EngineRequest(Contract):
    protocol_version: Literal["1.0"]
    scan_id: UUIDText
    attempt_id: UUIDText
    controller_id: UUIDText
    attempt_ordinal: Positive
    snapshot: SnapshotReference
    config_digest: Digest
    execution_digest: Digest
    deadline_at: Timestamp
    limits: ResourceLimits
    traceparent: Annotated[str, StringConstraints(pattern=r"^[\da-f]{2}-[\da-f]{32}-[\da-f]{16}-[\da-f]{2}$")]


class ProgressPayload(Fields):
    stage: Literal["ingest", "scan", "triage", "publish"]
    completed: Nonnegative
    total: Nonnegative | None


class FailurePayload(Fields):
    code: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    retryable: bool
    message: Annotated[str, StringConstraints(max_length=256)]


class ToolOutcome(Fields):
    call_id: UUIDText
    tool: Literal["read_lines", "search_literal", "find_symbol", "find_callers"]
    status: Literal["ok", "rejected", "failed"]
    result_digest: Digest | None
    result_bytes: Annotated[int, Field(ge=0, le=1048576)]


class CheckpointReference(Fields):
    checkpoint_digest: Digest
    completed_findings: Nonnegative


class ArtifactReference(Fields):
    artifact_digest: Digest
    byte_length: Annotated[int, Field(ge=1, le=268435456)]
    media_type: Literal["application/vnd.argus.report+json;version=1"]


class StreamEvent(Fields):
    schema_version: Literal["1.0"]
    scan_id: UUIDText
    attempt_id: UUIDText
    seq: Positive
    emitted_at: Timestamp


class ProgressEvent(StreamEvent):
    type: Literal["progress"]
    payload: ProgressPayload


class FailureEvent(StreamEvent):
    type: Literal["failure"]
    payload: FailurePayload


class ReservationEvent(StreamEvent):
    type: Literal["usage.reserve"]
    payload: UsageReservation


class AuthorizationEvent(StreamEvent):
    type: Literal["usage.authorize"]
    payload: UsageAuthorization


class SettlementEvent(StreamEvent):
    type: Literal["usage.settle"]
    payload: UsageSettlement


class ToolEvent(StreamEvent):
    type: Literal["tool.outcome"]
    payload: ToolOutcome


class CheckpointEvent(StreamEvent):
    type: Literal["checkpoint"]
    payload: CheckpointReference


class FinalEvent(StreamEvent):
    type: Literal["final"]
    payload: ArtifactReference


EngineEvent: TypeAlias = Annotated[
    ProgressEvent | FailureEvent | ReservationEvent | AuthorizationEvent | SettlementEvent | ToolEvent | CheckpointEvent | FinalEvent,
    Field(discriminator="type"),
]


class EventAcknowledgement(Fields):
    schema_version: Literal["1.0"]
    accepted_seq: Positive
    accepted_digest: Digest
    state: Literal["accepted", "replay", "stale", "conflict"]


class CancelControl(Fields):
    schema_version: Literal["1.0"]
    type: Literal["cancel"]
    scan_id: UUIDText
    attempt_id: UUIDText
    reason: Literal["user", "deadline", "lease_lost", "shutdown"]


class AuthorizationResult(Fields):
    schema_version: Literal["1.0"]
    type: Literal["authorization.result"]
    call_id: UUIDText
    granted: bool
    grant: UsageGrant | None

    @model_validator(mode="after")
    def grant_matches_flag(self):
        if self.granted != (self.grant is not None):
            raise ValueError("grant presence must match granted")
        return self


# Durable completed-only checkpoint; it carries no resumable dispatch grants.
class CompletedFindingCheckpoint(Fields):
    finding_key: Digest
    outcome_digest: Digest
    contributing_call_ids: Annotated[list[UUIDText], Field(max_length=256)]


class Checkpoint(Contract):
    scan_id: UUIDText
    attempt_id: UUIDText
    snapshot_digest: Digest
    config_digest: Digest
    execution_digest: Digest
    engine_contract_version: Literal["1.0"]
    completed: Annotated[list[CompletedFindingCheckpoint], Field(max_length=100000)]
    checkpoint_digest: Digest


# Evaluation summary import. Raw labels and finding payloads are intentionally absent.
class Metric(Fields):
    name: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    unit: Literal["mcc", "fraction", "usd", "seconds", "count"]
    value: MetricDecimal | None
    numerator: Nonnegative | None
    denominator: Nonnegative | None
    lower_bound: MetricDecimal | None
    upper_bound: MetricDecimal | None
    confidence_level: Score | None
    resample_count: Nonnegative | None
    undefined_reason: Annotated[str, StringConstraints(min_length=1, max_length=128)] | None

    @model_validator(mode="after")
    def undefined_state(self):
        if self.value is None and not self.undefined_reason:
            raise ValueError("undefined metric requires a reason")
        if self.value is not None and self.undefined_reason is not None:
            raise ValueError("defined metric cannot carry undefined reason")
        if self.value is None and any(value is not None for value in (self.lower_bound, self.upper_bound, self.confidence_level, self.resample_count)):
            raise ValueError("undefined metric cannot carry an interval")
        if (self.numerator is None) != (self.denominator is None):
            raise ValueError("metric numerator and denominator must appear together")
        interval = (self.lower_bound, self.upper_bound, self.confidence_level, self.resample_count)
        if any(value is not None for value in interval) and any(value is None for value in interval):
            raise ValueError("metric interval requires bounds, confidence level and resample count")
        if self.lower_bound is not None and self.upper_bound is not None and self.value is not None:
            if not Decimal(self.lower_bound) <= Decimal(self.value) <= Decimal(self.upper_bound):
                raise ValueError("metric value lies outside its interval")
        if self.unit in {"fraction", "usd", "seconds", "count"} and self.value is not None and Decimal(self.value) < 0:
            raise ValueError("non-score metric cannot be negative")
        if self.unit == "fraction" and self.value is not None and Decimal(self.value) > 1:
            raise ValueError("fraction metric exceeds one")
        if self.unit == "mcc" and self.value is not None and abs(Decimal(self.value)) > 1:
            raise ValueError("MCC metric is outside [-1, 1]")
        if self.denominator == 0 and self.value is not None:
            raise ValueError("zero-denominator metric must be undefined")
        if self.unit in {"mcc", "fraction"}:
            bound = Decimal("1")
            for candidate in (self.lower_bound, self.upper_bound):
                if candidate is not None and abs(Decimal(candidate)) > bound:
                    raise ValueError("score interval is outside its unit range")
            if self.unit == "fraction" and any(
                candidate is not None and Decimal(candidate) < 0
                for candidate in (self.lower_bound, self.upper_bound)
            ):
                raise ValueError("fraction interval cannot be negative")
        return self


class CompatibilityFactor(Fields):
    name: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    value: Annotated[str, StringConstraints(max_length=256)] | None
    status: Literal["matched", "mismatched", "unknown", "not_applicable"]


class EvaluationImport(Contract):
    evaluation_id: UUIDText
    dataset_digest: Digest
    evaluator_digest: Digest
    engine_digest: Digest
    config_digest: Digest
    provider: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    model: Annotated[str, StringConstraints(min_length=1, max_length=256)]
    sample_count: Nonnegative
    included_count: Nonnegative
    error_count: Nonnegative
    abstention_count: Nonnegative
    positive_count: Nonnegative
    negative_count: Nonnegative
    seed: Nonnegative | None
    metrics: Annotated[list[Metric], Field(max_length=128)]
    compatibility_factors: Annotated[list[CompatibilityFactor], Field(max_length=128)]
    artifact_digest: Digest
    imported_at: Timestamp

    @model_validator(mode="after")
    def counts_consistent(self):
        if self.included_count + self.error_count > self.sample_count:
            raise ValueError("evaluation counts exceed sample count")
        if self.abstention_count > self.included_count:
            raise ValueError("abstentions exceed included count")
        if self.positive_count + self.negative_count > self.sample_count:
            raise ValueError("class counts exceed sample count")
        return self


class EvaluationPage(Contract):
    items: Annotated[list[EvaluationImport], Field(max_length=100)]
    next_cursor: Annotated[str, StringConstraints(max_length=2048)] | None


CONTRACTS: dict[str, type[BaseModel] | TypeAdapter] = {
    "api.repository_registration": RepositoryRegistration,
    "api.repository_patch": RepositoryPatch,
    "api.repository_view": RepositoryView,
    "api.repository_page": RepositoryPage,
    "api.cancel_request": CancelRequest,
    "api.scan_submission": ScanSubmission,
    "api.scan_accepted": ScanAccepted,
    "api.scan_status": ScanStatus,
    "api.scan_page": ScanPage,
    "api.cancel_response": CancelResponse,
    "api.error": ApiError,
    "api.evidence_detail": EvidenceDetail,
    "api.verdict": VerdictEnvelope,
    "api.finding_page": FindingPage,
    "report": ScanReport,
    "usage.reservation": UsageReservation,
    "usage.authorization": UsageAuthorization,
    "usage.grant": UsageGrant,
    "usage.settlement": UsageSettlement,
    "engine.request": EngineRequest,
    "engine.event": TypeAdapter(EngineEvent),
    "engine.authorization_result": AuthorizationResult,
    "engine.acknowledgement": EventAcknowledgement,
    "engine.cancel": CancelControl,
    "checkpoint": Checkpoint,
    "evaluation_import": EvaluationImport,
    "api.evaluation_page": EvaluationPage,
}


def _pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    value: dict[str, object] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate JSON key")
        value[key] = item
    return value


def _number(value: str) -> object:
    raise ValueError("JSON floats are forbidden; use decimal strings")


def parse_contract(name: str, raw: bytes) -> BaseModel | object:
    maximum = 268435456 if name in {"report", "checkpoint"} else 65536
    if len(raw) > maximum:
        raise ValueError(f"contract exceeds {maximum} bytes")
    text = raw.decode("utf-8", errors="strict")
    depth = 0
    quoted = escaped = False
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "{[":
            depth += 1
            if depth > 32:
                raise ValueError("contract exceeds nesting limit")
        elif char in "}]":
            depth -= 1
    value = json.loads(text, object_pairs_hook=_pairs, parse_float=_number, parse_constant=_number)
    if not isinstance(value, dict):
        raise ValueError("contract root must be an object")
    # Reject isolated surrogate code points before canonical UTF-8 serialization.
    json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8", errors="strict")
    model = CONTRACTS[name]
    if isinstance(model, TypeAdapter):
        return model.validate_python(value)
    return model.model_validate(value)
