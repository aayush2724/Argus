"""Verify the illustrative wire fixtures with an independently supplied validator."""

import hashlib
import json
from pathlib import Path
import unittest


FIXTURES = Path(__file__).resolve().parents[1] / "docs" / "contracts"


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def reject_nonfinite(_value):
    raise ValueError("nonfinite number")


def reject_decimal_number(_value):
    raise ValueError("non-integer number")


def read_fixture(path):
    with path.open("rb") as stream:
        data = stream.read(65537)
    if len(data) > 65536:
        raise ValueError(f"oversized fixture: {path}")
    return json.loads(data.decode("utf-8"), object_pairs_hook=no_duplicate_keys, parse_constant=reject_nonfinite)


class ContractFixtureTests(unittest.TestCase):
    def test_pydantic_parity(self):
        from pydantic import TypeAdapter, ValidationError
        from m0_contracts import WIRE_MODELS, parse_wire

        files = sorted(FIXTURES.glob("*.valid*.json")) + sorted(FIXTURES.glob("*.invalid-*.json"))
        for path in files:
            with self.subTest(fixture=path.name):
                adapter = TypeAdapter(WIRE_MODELS[path.name.split(".")[0]])
                value = parse_wire(path.read_bytes())
                if ".invalid-" in path.name:
                    with self.assertRaises(ValidationError):
                        adapter.validate_python(value)
                else:
                    parsed = adapter.validate_python(value)
                    self.assertEqual(parsed.model_dump(exclude_unset=True), value)
        for raw in (b'{"nested":{"x":1,"x":2}}', b'{"number":NaN}', b'{"number":1.0}',
                    b'{"nested":' + b'[' * 33 + b'0' + b']' * 33 + b'}',
                    b'{"oversized":"' + b'x' * 65536 + b'"}'):
            with self.subTest(prefix=raw[:24]):
                with self.assertRaises(ValueError):
                    parse_wire(raw)

    def test_canonical_vectors(self):
        vectors = read_fixture(FIXTURES / "canonical.vectors.json")
        prefix = f"{vectors['domain']}\0{vectors['version']}\0".encode()
        for vector in vectors["valid"]:
            with self.subTest(digest=vector["digest"]):
                value = json.loads(vector["input"], object_pairs_hook=no_duplicate_keys,
                                   parse_constant=reject_nonfinite, parse_float=reject_decimal_number)
                canonical = json.dumps(value, sort_keys=True, ensure_ascii=False,
                                       separators=(",", ":"), allow_nan=False).encode()
                self.assertEqual(canonical, vector["canonical"].encode())
                self.assertEqual("sha256:" + hashlib.sha256(prefix + canonical).hexdigest(), vector["digest"])
        for vector in vectors["invalid"]:
            with self.subTest(reason=vector["reason"]):
                with self.assertRaisesRegex(ValueError, vector["reason"]):
                    json.loads(vector["input"], object_pairs_hook=no_duplicate_keys,
                               parse_constant=reject_nonfinite, parse_float=reject_decimal_number)

    def test_illustrative_json_schemas(self):
        try:
            from jsonschema import Draft202012Validator, FormatChecker
        except ModuleNotFoundError as error:
            if error.name != "jsonschema":
                raise
            self.skipTest("reviewed Draft 2020-12 validator unavailable")

        formats = FormatChecker()
        self.assertFalse(formats.conforms("bad-uuid", "uuid"))
        self.assertFalse(formats.conforms("2026-02-30T00:00:00Z", "date-time"))
        validators = {}
        for schema_path in sorted(FIXTURES.glob("*.schema.json")):
            schema = read_fixture(schema_path)
            Draft202012Validator.check_schema(schema)
            validators[schema_path.name.split(".")[0]] = Draft202012Validator(schema, format_checker=formats)
        files = sorted(FIXTURES.glob("*.valid*.json")) + sorted(FIXTURES.glob("*.invalid-*.json"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(fixture=path.name):
                validator = validators[path.name.split(".")[0]]
                errors = list(validator.iter_errors(read_fixture(path)))
                if ".invalid-" in path.name:
                    self.assertTrue(errors, "invalid fixture was accepted")
                else:
                    self.assertFalse(errors, errors)
        event = read_fixture(FIXTURES / "event.valid.json")
        for key, value in (("scan_id", "bad-uuid"), ("emitted_at", "2026-02-30T00:00:00Z"),
                           ("type", "unsupported.event")):
            with self.subTest(invalid_event_field=key):
                self.assertFalse(validators["event"].is_valid({**event, key: value}))
