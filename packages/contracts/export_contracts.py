"""Regenerate checked-in JSON Schemas and synthetic parity fixtures."""

import json
from pathlib import Path

from pydantic import TypeAdapter

from argus_contracts.examples import EXAMPLES, SEMANTIC_INVALIDS
from argus_contracts.models import CONTRACTS


ROOT = Path(__file__).resolve().parent
SCHEMAS = ROOT / "schemas" / "v1"
FIXTURES = ROOT / "fixtures" / "v1"


def contract_schema(name: str) -> dict[str, object]:
    contract = CONTRACTS[name]
    schema = contract.json_schema() if isinstance(contract, TypeAdapter) else contract.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = f"urn:argus:contract:{name}:1.0"
    definitions = schema.get("$defs", {})
    for definition in definitions.values():
        if not isinstance(definition, dict):
            continue
        if definition.get("title") == "Verdict":
            definition["allOf"] = [{
                "if": {"properties": {"decision_confidence": {"type": "null"}}, "required": ["decision_confidence"]},
                "then": {"properties": {"confidence_reason": {"type": "string", "minLength": 1}}},
            }]
        elif definition.get("title") == "UsageSettlement":
            definition["allOf"] = [
                {"if": {"properties": {"state": {"const": "settled"}}, "required": ["state"]},
                 "then": {"properties": {"usage": {"type": "object"}, "reason": {"type": "null"}}}},
                {"if": {"properties": {"state": {"enum": ["indeterminate", "not_dispatched"]}}, "required": ["state"]},
                 "then": {"properties": {"usage": {"type": "null"}, "reason": {"type": "string", "minLength": 1}}}},
            ]
        elif definition.get("title") == "AuthorizationResult":
            definition["allOf"] = [
                {"if": {"properties": {"granted": {"const": True}}, "required": ["granted"]},
                 "then": {"properties": {"grant": {"type": "object"}}}},
                {"if": {"properties": {"granted": {"const": False}}, "required": ["granted"]},
                 "then": {"properties": {"grant": {"type": "null"}}}},
            ]
        elif definition.get("title") == "Metric":
            definition["allOf"] = [
                {"if": {"properties": {"value": {"type": "null"}}, "required": ["value"]},
                 "then": {"properties": {"undefined_reason": {"type": "string", "minLength": 1}}}},
                {"if": {"properties": {"value": {"type": "string"}}, "required": ["value"]},
                 "then": {"properties": {"undefined_reason": {"type": "null"}}}},
            ]
    if name == "usage.settlement":
        schema["allOf"] = [
            {"if": {"properties": {"state": {"const": "settled"}}, "required": ["state"]},
             "then": {"properties": {"usage": {"type": "object"}, "reason": {"type": "null"}}}},
            {"if": {"properties": {"state": {"enum": ["indeterminate", "not_dispatched"]}}, "required": ["state"]},
             "then": {"properties": {"usage": {"type": "null"}, "reason": {"type": "string", "minLength": 1}}}},
        ]
    elif name == "engine.authorization_result":
        schema["allOf"] = [
            {"if": {"properties": {"granted": {"const": True}}, "required": ["granted"]},
             "then": {"properties": {"grant": {"type": "object"}}}},
            {"if": {"properties": {"granted": {"const": False}}, "required": ["granted"]},
             "then": {"properties": {"grant": {"type": "null"}}}},
        ]
    return schema


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    for name, example in EXAMPLES.items():
        write_json(SCHEMAS / f"{name}.schema.json", contract_schema(name))
        write_json(FIXTURES / f"{name}.valid.json", example)
        invalid = {**example, "__unsupported_contract_field__": True}
        write_json(FIXTURES / f"{name}.invalid-extra.json", invalid)
        if name in SEMANTIC_INVALIDS:
            write_json(FIXTURES / f"{name}.semantic-invalid.json", SEMANTIC_INVALIDS[name])


if __name__ == "__main__":
    main()
