"""Shared v1 schema/Pydantic parity; live HTTP and IPC integration is milestone-specific."""

import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator, FormatChecker
from pydantic import ValidationError

from argus_contracts.examples import EXAMPLES, SCHEMA_REJECTS_SEMANTIC_INVALID, SEMANTIC_INVALIDS
from argus_contracts.models import CONTRACTS, parse_contract
from export_contracts import contract_schema


ROOT = Path(__file__).resolve().parents[1] / "packages" / "contracts"
SCHEMA_ROOT = ROOT / "schemas" / "v1"
FIXTURE_ROOT = ROOT / "fixtures" / "v1"


class SharedContractTests(unittest.TestCase):
    def test_complete_family_fixture_parity(self):
        self.assertEqual(set(EXAMPLES), set(CONTRACTS))
        checker = FormatChecker()
        for name, contract in CONTRACTS.items():
            with self.subTest(contract=name):
                schema_path = SCHEMA_ROOT / f"{name}.schema.json"
                current_schema = json.loads(schema_path.read_text(encoding="utf-8"))
                self.assertEqual(current_schema, contract_schema(name))
                Draft202012Validator.check_schema(current_schema)
                validator = Draft202012Validator(current_schema, format_checker=checker)

                valid_path = FIXTURE_ROOT / f"{name}.valid.json"
                valid = json.loads(valid_path.read_text(encoding="utf-8"))
                self.assertFalse(list(validator.iter_errors(valid)))
                parse_contract(name, valid_path.read_bytes())

                invalid_path = FIXTURE_ROOT / f"{name}.invalid-extra.json"
                invalid = json.loads(invalid_path.read_text(encoding="utf-8"))
                self.assertTrue(list(validator.iter_errors(invalid)))
                with self.assertRaises(ValidationError):
                    parse_contract(name, invalid_path.read_bytes())

    def test_semantic_invalid_fixtures_and_schema_boundary(self):
        schema_only_invariants = set(SEMANTIC_INVALIDS) - SCHEMA_REJECTS_SEMANTIC_INVALID
        self.assertEqual(SCHEMA_REJECTS_SEMANTIC_INVALID, {"api.evidence_detail", "api.verdict", "usage.settlement", "engine.authorization_result"})
        for name, invalid in SEMANTIC_INVALIDS.items():
            with self.subTest(contract=name):
                with self.assertRaises(ValidationError):
                    parse_contract(name, json.dumps(invalid).encode())
                schema = json.loads((SCHEMA_ROOT / f"{name}.schema.json").read_text(encoding="utf-8"))
                accepted = Draft202012Validator(schema, format_checker=FormatChecker()).is_valid(invalid)
                self.assertEqual(accepted, name in schema_only_invariants)

    def test_semantic_invariants_are_checked_by_pydantic(self):
        bad_settlement = {
            **EXAMPLES["usage.settlement"],
            "state": "indeterminate",
            "reason": "charge_unknown",
        }
        with self.assertRaises(ValidationError):
            CONTRACTS["usage.settlement"].model_validate(bad_settlement)

        bad_status = {**EXAMPLES["api.scan_status"], "completed_count": 4}
        with self.assertRaises(ValidationError):
            CONTRACTS["api.scan_status"].model_validate(bad_status)

        bad_verdict = EXAMPLES["api.verdict"]["verdict"]
        with self.assertRaises(ValidationError):
            CONTRACTS["api.verdict"].model_validate({"schema_version": "1.0", "verdict": {**bad_verdict, "confidence_reason": None}})

    def test_trace_context_survives_versioned_engine_request_round_trip(self):
        source = EXAMPLES["engine.request"]
        wire = json.dumps(source, sort_keys=True, separators=(",", ":")).encode() + b"\n"
        received = parse_contract("engine.request", wire)
        forwarded = received.model_dump(mode="json")
        reparsed = parse_contract("engine.request", json.dumps(forwarded).encode())
        self.assertEqual(reparsed.traceparent, source["traceparent"])
        self.assertEqual(reparsed.scan_id, source["scan_id"])
        self.assertEqual(reparsed.attempt_id, source["attempt_id"])
        self.assertEqual(reparsed.execution_digest, source["execution_digest"])

    def test_json_framing_limits_precede_model_validation(self):
        raw = b'{"value":1,"value":2}'
        with self.assertRaisesRegex(ValueError, "duplicate"):
            parse_contract("api.repository_page", raw)
        with self.assertRaisesRegex(ValueError, "floats"):
            parse_contract("api.repository_page", b'{"schema_version":"1.0","items":[],"next_cursor":1.0}')
        too_deep = b'{"x":' + b"[" * 33 + b"0" + b"]" * 33 + b"}"
        with self.assertRaisesRegex(ValueError, "nesting"):
            parse_contract("api.repository_page", too_deep)
        with self.assertRaisesRegex(ValueError, "bytes"):
            parse_contract("api.repository_page", b" " * 65537)


if __name__ == "__main__":
    unittest.main()
