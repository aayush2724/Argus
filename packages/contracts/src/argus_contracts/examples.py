"""Small, synthetic shared fixture values for every public contract family."""

from .models import CONTRACTS

U1 = "00000000-0000-4000-8000-000000000001"
U2 = "00000000-0000-4000-8000-000000000002"
D1 = "sha256:" + "1" * 64
D2 = "sha256:" + "2" * 64
D3 = "sha256:" + "3" * 64
TIME = "2026-12-13T12:00:00Z"

EXAMPLES: dict[str, dict[str, object]] = {
    "api.repository_registration": {"schema_version": "1.0", "source_type": "local", "source_ref": "local:fixture", "display_name": "Fixture"},
    "api.repository_patch": {"schema_version": "1.0", "archived": True},
    "api.repository_view": {"schema_version": "1.0", "id": U1, "source_type": "local", "display_name": "Fixture", "archived_at": None},
    "api.repository_page": {"schema_version": "1.0", "items": [], "next_cursor": None},
    "api.cancel_request": {},
    "api.scan_submission": {"schema_version": "1.0", "source": {"mode": "commit", "revision": "a" * 40}, "profile_id": "local-dev-v1", "mode": "single_shot"},
    "api.scan_accepted": {"schema_version": "1.0", "id": U1, "state": "queued", "status_url": f"/api/scans/{U1}", "request_hash": D1, "config_digest": D2, "snapshot_digest": None, "execution_digest": None},
    "api.scan_status": {"schema_version": "1.0", "id": U1, "state": "running", "phase": "scan", "completed_count": 1, "total_count": 2, "cancel_requested": False, "next_eligible_at": None, "accounting": {"revision": 0, "known_subtotal_usd": "0.000000000000", "actual_total_usd": None, "unknown_calls": 0, "retained_bound_usd": "0.000000000000", "coverage": "complete"}},
    "api.scan_page": {"schema_version": "1.0", "items": [], "next_cursor": None},
    "api.cancel_response": {"schema_version": "1.0", "id": U1, "state": "cancelling"},
    "api.error": {"schema_version": "1.0", "code": "invalid_request", "message": "Request could not be accepted.", "request_id": U1, "fields": []},
    "api.evidence_detail": {"schema_version": "1.0", "finding_id": U1, "citation": {"id": 1, "path": "src/main.py", "file_digest": D1, "start_line": 3, "end_line": 5, "role": "source"}, "excerpt": "safe, redacted excerpt", "retention": "available"},
    "api.verdict": {"schema_version": "1.0", "verdict": {"decision": "needs_review", "decision_confidence": None, "positive_score": None, "summary": "The required precondition was not established.", "evidence": [], "confidence_reason": "policy_overrode_proposal"}},
    "api.finding_page": {"schema_version": "1.0", "items": [], "next_cursor": None},
    "report": {"schema_version": "1.0", "scan_id": U1, "state": "completed", "request_hash": D1, "config_digest": D1, "snapshot_digest": D1, "execution_digest": D1, "findings": [], "accounting": {"revision": 0, "known_subtotal_usd": "0.000000000000", "actual_total_usd": "0.000000000000", "unknown_calls": 0, "retained_bound_usd": "0.000000000000", "coverage": "complete"}, "manifest_digest": D2},
    "usage.reservation": {"call_id": U1, "finding_key": D1, "request_digest": D2, "price_profile_digest": D3, "input_token_limit": 1000, "output_token_limit": 500, "reserved_usd": "0.010000000000"},
    "usage.authorization": {"call_id": U1, "attempt_id": U2, "request_digest": D1, "grant_id": U2},
    "usage.grant": {"call_id": U1, "attempt_id": U2, "request_digest": D1, "grant_id": U2, "authorization_event_seq": 4},
    "usage.settlement": {"call_id": U1, "grant_id": U2, "request_digest": D1, "state": "settled", "usage": {"input_tokens": 100, "output_tokens": 50, "cost_usd": "0.001000000000", "provider_request_id": "fixture-1"}, "reason": None},
    "engine.request": {"schema_version": "1.0", "protocol_version": "1.0", "scan_id": U1, "attempt_id": U2, "controller_id": "00000000-0000-4000-8000-000000000003", "attempt_ordinal": 1, "snapshot": {"snapshot_digest": D1, "manifest_digest": D2, "file_count": 3, "total_bytes": 4096}, "config_digest": D2, "execution_digest": D3, "deadline_at": TIME, "limits": {"wall_time_seconds": 300, "memory_bytes": 536870912, "cpu_millis": 1000, "process_count": 32, "output_bytes": 1048576}, "traceparent": "00-0123456789abcdef0123456789abcdef-0123456789abcdef-01"},
    "engine.event": {"schema_version": "1.0", "scan_id": U1, "attempt_id": U2, "seq": 1, "emitted_at": TIME, "type": "progress", "payload": {"stage": "scan", "completed": 1, "total": 3}},
    "engine.authorization_result": {"schema_version": "1.0", "type": "authorization.result", "call_id": U1, "granted": True, "grant": {"call_id": U1, "attempt_id": U2, "request_digest": D1, "grant_id": U2, "authorization_event_seq": 4}},
    "engine.acknowledgement": {"schema_version": "1.0", "accepted_seq": 1, "accepted_digest": D1, "state": "accepted"},
    "engine.cancel": {"schema_version": "1.0", "type": "cancel", "scan_id": U1, "attempt_id": U2, "reason": "user"},
    "checkpoint": {"schema_version": "1.0", "scan_id": U1, "attempt_id": U2, "snapshot_digest": D1, "config_digest": D2, "execution_digest": D3, "engine_contract_version": "1.0", "completed": [{"finding_key": D1, "outcome_digest": D2, "contributing_call_ids": [U2]}], "checkpoint_digest": D3},
    "evaluation_import": {"schema_version": "1.0", "evaluation_id": U1, "dataset_digest": D1, "evaluator_digest": D2, "engine_digest": D3, "config_digest": D1, "provider": "fixture", "model": "inert-v1", "sample_count": 10, "included_count": 9, "error_count": 1, "abstention_count": 2, "positive_count": 4, "negative_count": 6, "seed": 42, "metrics": [{"name": "mcc", "unit": "mcc", "value": "-0.500000000000", "numerator": None, "denominator": None, "lower_bound": "-0.750000000000", "upper_bound": "-0.250000000000", "confidence_level": "0.95000000", "resample_count": 2000, "undefined_reason": None}], "compatibility_factors": [{"name": "evaluator_version", "value": "1.0", "status": "matched"}], "artifact_digest": D2, "imported_at": TIME},
    "api.evaluation_page": {"schema_version": "1.0", "items": [], "next_cursor": None},
}

SEMANTIC_INVALIDS: dict[str, dict[str, object]] = {
    "api.repository_registration": {**EXAMPLES["api.repository_registration"], "source_ref": "https://user:secret@example.invalid/repo.git"},
    "api.scan_status": {**EXAMPLES["api.scan_status"], "completed_count": 3},
    "api.verdict": {"schema_version": "1.0", "verdict": {**EXAMPLES["api.verdict"]["verdict"], "confidence_reason": None}},
    "api.evidence_detail": {**EXAMPLES["api.evidence_detail"], "citation": {**EXAMPLES["api.evidence_detail"]["citation"], "path": "../private.py"}},
    "usage.settlement": {**EXAMPLES["usage.settlement"], "state": "indeterminate", "reason": "charge_unknown"},
    "engine.authorization_result": {**EXAMPLES["engine.authorization_result"], "granted": False},
    "evaluation_import": {**EXAMPLES["evaluation_import"], "included_count": 10, "error_count": 1},
}

SCHEMA_REJECTS_SEMANTIC_INVALID = {
    "api.evidence_detail",
    "api.verdict",
    "usage.settlement",
    "engine.authorization_result",
}

assert EXAMPLES.keys() == CONTRACTS.keys()
