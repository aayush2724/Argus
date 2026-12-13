# Shared v1 contracts

This source package is the canonical structural contract for the API, worker/engine IPC, durable checkpoints, frozen reports, usage ledger messages and evaluation-summary import. It adds no product endpoint, worker, database table or evaluator execution.

## Families

| Family | Models |
|---|---|
| API | repository registration/patch/view/page, scan submission/acceptance/status/cancellation/page, safe error, verdict, finding/evidence page, evaluation page |
| Engine IPC | bounded engine request, versioned sequenced events, acknowledgement, authorization result and cancellation control |
| Usage | reservation, authorization, one-use grant, observed usage and conservative settlement state |
| Checkpoint/report | completed-only checkpoint manifest and immutable scan report |
| Evaluation import | dataset/evaluator/engine/config identities, sample/error/abstention counts and explicit metrics |

The family map is `src/argus_contracts/models.py`. Every API envelope and IPC control/event includes `schema_version: "1.0"`; usage payload objects inherit the version of their containing IPC event. Unknown major versions and surplus fields fail closed. The package does not accept database credentials, host paths, executable names, grants in checkpoints, raw evaluation labels, or model-generated confidence probabilities.

## Regenerate and validate

From the repository root:

```bash
PYTHONPATH=packages/contracts/src python3 packages/contracts/export_contracts.py
PYTHONPATH=packages/contracts:packages/contracts/src python3 -m unittest discover -s benchmarks -p test_shared_contracts.py -v
```

The exporter deterministically generates Draft 2020-12 schemas and shared JSON fixtures under `schemas/v1/` and `fixtures/v1/`. CI uses the locked JSON Schema validator with UUID/date-time format checking and validates every valid/invalid fixture against both the schema and Pydantic model. It also verifies generated schema files match the models.

Structural parity is exact for the shared fixture corpus. Pydantic adds semantic checks JSON Schema cannot portably express, such as credential-bearing source references, ordered line ranges, completed/total counts and evaluation count arithmetic. Those cases are separate `.semantic-invalid.json` fixtures; where a cross-field condition is expressible, the exported schema also rejects it. The test explicitly documents the remaining schema-only acceptance for arithmetic and policy invariants. Filesystem authorization, current-attempt fencing, database scope, actual file hashes and provider authorization remain transaction/runtime checks.

The framing parser caps ordinary messages at 64 KiB and reports/checkpoints at 256 MiB, rejects duplicate keys, raw floats/nonfinite values, invalid UTF-8 and nesting deeper than 32 before model validation. Callers must still perform bounded streaming reads before constructing large byte strings.

## Integration status

These models and schemas are implemented and fixture-validated. API route adapters, worker control replies, engine NDJSON readers/writers, checkpoint persistence, report publication, usage-ledger transactions and evaluation import transactions do not yet exist. Their integration, authorization, locking and recovery tests remain assigned to their implementation milestones; fixture parity is not evidence that those boundaries work.
