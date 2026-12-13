# Contract and diagram validation

## Shared v1 contracts

The canonical implementation is [packages/contracts](../packages/contracts/README.md). It defines 27 versioned roots for API registration/patch/listing, scan submission/status/cancellation/listing, errors, findings/evidence/verdicts, engine requests/events/acknowledgements/authorization/cancellation, usage reservation/authorization/grants/settlement, completed-only checkpoints, reports, and evaluation imports/pages. The four schemas in `docs/contracts/` remain historical examples and are not an independent authority.

Each canonical root has a generated Draft 2020-12 schema, valid fixture and invalid-extra fixture. Selected cross-field failures have separate semantic-invalid fixtures. The schema exporter derives structural schemas from Pydantic and adds `if`/`then` constraints for confidence downgrades, settlement states, authorization grants and metric definedness.

On 2026-12-13, five shared-contract tests passed using Pydantic 2.14.4 and jsonschema 4.26.0. Tests validate schema syntax, UUID/date-time formats, every shared positive/negative fixture against both validators, generated-schema equality, JSON framing rejection for duplicate keys, floats, nonfinite values, invalid UTF-8, nesting over 32 and oversized frames, and traceparent preservation through a versioned engine-request round trip.

Reproduce the schema/Pydantic parity run from the repository root:

```bash
PYTHONPATH=packages/contracts/src python3 packages/contracts/export_contracts.py
PYTHONPATH=packages/contracts:packages/contracts/src:/tmp/argus-schema-tools.AEviSneT/unpack/usr/lib/python3.14/site-packages \
  PYTHONDONTWRITEBYTECODE=1 python3 -m unittest benchmarks.test_shared_contracts -v
```

The API development lock pins `jsonschema==4.26.0` for clean CI runs. PyPI lists a Trusted Publishing provenance record for this release and its wheel hash matches the updated lock. Its transitive lock entries are `attrs 26.1.0`, `jsonschema-specifications 2025.9.1`, `referencing 0.37.0`, and `rpds-py 2026.9.1`; these are development-time schema-test dependencies only.

JSON Schema and Pydantic agree on the shared structural fixtures and expressible conditional rules. Pydantic additionally rejects credential-bearing source references, non-normalized paths, inverted line ranges, completed counts above totals, and inconsistent evaluation counts. JSON Schema cannot portably express those policies/arithmetic; separate semantic-invalid fixtures assert Pydantic rejection and document which structural schemas still accept the input. Database scope, live filesystem hashes, attempt fencing, provider grants and report transaction behavior remain outside both validators.

The parser accepts 64 KiB messages and up to 256 MiB report/checkpoint artifacts, with nesting capped at 32. Callers must bound streaming reads before constructing artifact byte strings; parsing is not a substitute for filesystem authorization or atomic publication.

**Implemented:** shared value models, schemas, fixture parity and pre-parse framing validation. **Not yet implemented or qualified:** API/worker integration, actual NDJSON pipe behavior, DB authorization/settlement transactions, checkpoint persistence, atomic report publication and evaluation import transactions. Those tests belong with the milestones that create the boundaries; this M0 work does not claim they have passed.

## Mermaid diagrams

Diagrams were statically reviewed for component scope and semantic consistency as recorded in [the architecture freeze](ARCHITECTURE_FREEZE.md), then rendered with `mermaidx 0.11.4` and its embedded Mermaid 12 JavaScript engine through QuickJS. Every rendered SVG was parsed with Python's standard-library XML parser and checked for an SVG root and dimensions. The run covered all 27 Mermaid fences in `docs/`; rendered files were kept under `/tmp/argus-mermaid-rendered` and are not product artifacts.

The temporary Python 3.13 tool profile used `mermaidx 0.11.4`, `novasvg 0.11.6` and `quickjs-ng 0.18.0.2`. Its hash-locked file had SHA-256 `1ef5de59402924f75d4fdee16c2042b51b1107514ec2822b79a234d0d2f6e5df`; all 50 candidate wheel hashes matched the exact PyPI release metadata, and OSV returned zero advisories. Static inspection found no Python subprocess/network invocation in mermaidx. The mermaidx wheel itself has no PyPI publisher provenance attestation and is marked beta upstream; its MIT license and embedded third-party notices were inspected. This is a one-time documentation validator, not a product dependency. The provenance gap is retained as a validation-tool residual risk; no Node.js/npm was installed or used.
