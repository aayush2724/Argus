# Illustrative contract fixtures — review only

These Draft 2020-12 JSON Schemas and inert JSON fixtures illustrate the proposed [API/process profile](../API_PROTOCOL.md). They live under `docs`, are not imported by any application/engine code, and do not replace M0's complete shared Pydantic/schema package. No dependency was added to produce them.

| Schema | Positive fixture | Negative fixture / expected rejection |
|---|---|---|
| [submit.schema.json](submit.schema.json) | [submit.valid.json](submit.valid.json) | [submit.invalid-extra.json](submit.invalid-extra.json): unsupported command; [submit.invalid-symbolic.json](submit.invalid-symbolic.json): symbolic revision |
| [error.schema.json](error.schema.json) | [error.valid.json](error.valid.json) | M0 adds missing ID, secret-bearing detail and oversized field fixtures |
| [event.schema.json](event.schema.json) | [event.valid.json](event.valid.json) | [event.invalid-sequence.json](event.invalid-sequence.json): sequence zero |
| [verdict.schema.json](verdict.schema.json) | [verdict.valid.json](verdict.valid.json), [verdict.valid-null.json](verdict.valid-null.json) | [verdict.invalid-score.json](verdict.invalid-score.json): invalid score; [verdict.invalid-null.json](verdict.invalid-null.json): missing null-confidence reason |

The submission subset demonstrates committed input only; working-tree request shape is deferred by D02. Event subset contains progress and reservation only. Verdict subset illustrates decision/score/citation shape, not the full precondition/CWE/failure/graph contract. A valid JSON shape does not establish allowed paths, actual line ranges, end ≥ start, evidence relevance, support, exact 80-word summary, model calibration, completed-count ≤ total, privacy permission, correct hashes or ledger authorization. These need semantic tests.

UUID/date-time `format` assertions require an explicitly configured validator, not an assumption that every JSON Schema implementation enforces formats. Duplicate keys and byte/depth limits require checks before ordinary JSON/schema validation. Example identifiers/digests are illustrative. M0 must produce computed canonical golden vectors and cover all public/process/checkpoint/report/accounting/import schemas with strict Pydantic parity and rejected unknown versions/fields.

See [validation procedure and current blocker](../CONTRACT_VALIDATION.md). The validator must also test the complete positive and negative fixture inventory, not only examples in this table.
