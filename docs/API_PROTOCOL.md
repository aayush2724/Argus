# API, process and artifact protocols

Status: v1 protocol specification. The canonical structural schemas and Pydantic models are in [packages/contracts](../packages/contracts/README.md). API route implementations remain milestone work; no endpoint below is implied implemented unless [PROGRESS](../PROGRESS.md) says so. [Module interfaces](LOW_LEVEL_DESIGN.md) · [Physical data model](DATABASE.md) · [Contract validation status](CONTRACT_VALIDATION.md).

## HTTP rules and endpoints

Use `/api`, strict JSON objects and response `schema_version: "1.0"` for planned product envelopes. The existing health reply remains its scaffold shape until a deliberate compatibility decision. UUID path IDs are typed; body limit applies while streaming before JSON parsing. Browser mutation Origin must exactly match configured scheme/host/port; nonbrowser JSON clients may omit Origin. No permissive CORS, inherited proxy trust or GET mutation. HTML forms use separate CSRF-protected same-origin routes calling the same services.

| Method / path | Request / filters | Success / response | Important failures |
|---|---|---|---|
| POST `/api/repositories` | source type, approved root/source reference, display name; not arbitrary transport options | 201 repository `{id,source_type,display_name,archived_at}` + Location | 400 invalid, 403 policy/origin, 409 duplicate canonical source |
| GET `/api/repositories` | active/archive filter, cursor, limit | 200 page | 400 cursor/filter |
| PATCH `/api/repositories/{id}` | display name and/or archived boolean | 200 repository | 404 missing, 400 invalid; archive serializes fresh admission |
| POST `/api/repositories/{id}/scans` | `Idempotency-Key`; source selector, profile ID, mode, optional lower limits | 202 `{id,state,status_url,request_hash,config_digest,snapshot_digest,execution_digest}` + Location | 409 changed submitted intent; 429 cap; 503 unready; 404/400 source |
| GET `/api/scans` | repository/state, cursor, limit | 200 page | 400 unsupported filter |
| GET `/api/scans/{id}` | none | 200 persisted state, phase, completed/total, next eligible time, accounting coverage | 404 missing; no model calls |
| POST `/api/scans/{id}/cancel` | empty JSON object | 202 cleanup pending; 200 cancelled/already cancelled | 409 completed/failed, 404 missing |
| GET `/api/scans/{id}/findings` | decision/disposition/scanner, cursor, limit | 200 committed finding page | 409 before completed, 404 missing |
| GET `/api/scans/{id}/report` | format=json/markdown/sarif; default JSON | 200 frozen bytes; ETag from these bytes | 409 report unavailable with scan state; 400 unsupported format |
| GET `/api/findings/{id}` | none | 200 normalized finding + optional verdict + coverage | 404 missing |
| GET `/api/findings/{id}/evidence` | optional citation ID from this finding only | 200 citations, bounded redacted excerpts and live retention status | 404 missing; never accepts arbitrary path |
| GET `/api/evaluations` | dataset/provider/model, cursor, limit | 200 imported summary page | 400 invalid filters |
| GET `/api/evaluations/{id}` | none | 200 manifest/metrics/compatibility factors | 404 missing |
| GET `/api/health` | existing | 200 process liveness; existing body `{status:"ok"}` | Not a DB/worker health guarantee |
| GET `/api/ready` | proposed M4 addition | 200 compatible DB/controller/no quarantine | 503 admission unready; reads/history may still work |

HTTP errors: 400 validation/cursor; 403 origin/source policy; 404 absent; 409 state/key/digest conflict; 413 body; 415 media; 429 bounded admission with Retry-After; 503 DB/controller/schema readiness. A provider error inside a completed report is not an HTTP 500 on report retrieval. Normalize FastAPI's default validation shape/status to the public contract. Unexpected server errors are 500 with a safe code/request ID, never exception text. Timeouts with ambiguous submission commit instruct replay with the same key.

### Examples

Registration uses an operator-approved reference, not executable Git options or a credential-bearing URL:

```json
{"schema_version":"1.0","source_type":"local","source_ref":"local:fixture-repository","display_name":"Inert demo repository"}
```

```json
{"schema_version":"1.0","id":"00000000-0000-4000-8000-000000000001","source_type":"local","display_name":"Inert demo repository","archived_at":null}
```

```http
POST /api/repositories/00000000-0000-4000-8000-000000000001/scans
Content-Type: application/json
Idempotency-Key: experiment-17

{"schema_version":"1.0","source":{"mode":"commit","revision":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},"profile_id":"local-dev-v1","mode":"single_shot"}
```

```json
{"schema_version":"1.0","id":"00000000-0000-4000-8000-000000000002","state":"queued","status_url":"/api/scans/00000000-0000-4000-8000-000000000002","request_hash":"sha256:0000000000000000000000000000000000000000000000000000000000000000","config_digest":"sha256:1111111111111111111111111111111111111111111111111111111111111111","snapshot_digest":null,"execution_digest":null}
```

Example digests are syntactically illustrative, not hashes calculated from these examples. Committed sources may export after admission; full execution digest freezes before analysis. Working-tree scanning is deferred; v1 accepts a full immutable commit ID. Every digest must be recomputed from actual normalized inputs in M0 fixtures.

An illustrative status read separates durable completion from recovery and known cost from unknown total:

```json
{"schema_version":"1.0","id":"00000000-0000-4000-8000-000000000002","state":"running","phase":"cleanup","completed_count":2,"total_count":5,"cancel_requested":true,"next_eligible_at":null,"accounting":{"revision":0,"known_subtotal_usd":"0.000000000000","actual_total_usd":null,"unknown_calls":1,"retained_bound_usd":"0.000000000000","coverage":"partial"}}
```

The zero bound in this example is a local/no-charge profile; the unresolved call still consumes request/token bounds. A paid profile would require a defensible nonzero bound and explicit budget approval outside the default workflow.

```json
{"schema_version":"1.0","code":"idempotency_conflict","message":"This key already identifies a different submitted request.","request_id":"00000000-0000-4000-8000-000000000003","fields":["profile_id"]}
```

```json
{"schema_version":"1.0","items":[],"next_cursor":null}
```

Illustrative validated finding detail after an evidence-policy downgrade (D10), with no fabricated confidence:

```json
{"schema_version":"1.0","id":"00000000-0000-4000-8000-000000000005","disposition":"triaged","verdict":{"decision":"needs_review","decision_confidence":null,"confidence_reason":"policy_overrode_proposal","positive_score":null,"summary":"The required precondition was not established.","evidence":[]},"coverage":{"symbol_resolution":"unavailable","investigation_complete":true}}
```

The complete outcome can be review; completion does not imply vulnerability correctness or full repository coverage. Full finding/report schemas remain an M0 contract deliverable.

## Idempotency, filtering and cancellation

The bounded key is repository-scoped. `request_hash` covers normalized submitted intent, not transient trace/request IDs. Store the submitted intent too; same hash with different canonical bytes is a conflict. Compare before expensive preparation and again inside TX02. A matching existing key returns the original ID/current state as 202, even when the repository was later archived or the worker is unready. Never re-resolve a profile during that replay. A new intent uses a new key. DB uniqueness remains authoritative when responses are lost.

Default page 25/max 100, exact values owned by [capacity profile](CAPACITY_OPERATIONS.md). History order `(created_at,id)`; per-scan findings order `(id)`. Cursors encode version, endpoint/filter scope hash and last ordering values in bounded base64url JSON. Validate values/types/scope; SQL is parameterized. Do not treat cursors as authorization or allow them to supply table/column expressions. Concurrent insertion does not duplicate prior pages under keyset ordering; a full historical snapshot across pages is not promised.

Automatic retry is an internal bounded attempt with the same source/config/deadline/cap. No manual retry mutation reopens terminal scans: submit a new key. Cancel is idempotent but not instantaneous; 202 means cleanup is unfinished. Publication and cancel lock the same rows. An already granted provider request may still be charged. Frozen report accounting records unknown calls and retained bounds; post-completion corrections are deferred.

## Engine request and IPC

The private execution request contains schema revision, scan/attempt/controller IDs, attempt ordinal, approved snapshot/artifact references, frozen nonsecret configuration/digests, finite deadlines/limits, protocol revision and bounded trace context. Job identity equals scan identity in v1's one-job-per-scan model; if `job_id` is encoded, it must equal `scan_id`. It contains no DB DSN, Docker endpoint, inherited environment, label or arbitrary executable.

Stdout carries NDJSON frames, stderr bounded sanitized diagnostics, stdin committed replies/control. Each event has `schema_version`, enum `type`, scan/attempt UUIDs, positive `seq`, UTC `emitted_at`, typed `payload`. Authorization replies include correlation event key and committed ledger state; grants bind call/request digest. Types include progress, tool outcome, failure, reserve, authorize, settle, checkpoint and final artifact reference. The coordinator—not raw model output—encodes frames. Frame byte/depth/queue caps are enforced before parsing.

Critical control events use stop-and-wait acknowledgement and a single writer: do not interleave later progress/control events until the committed reply is resolved. Retrying the immediately previous `(seq,digest)` gets a no-op/state response; the same sequence with different digest fails. Older sequences are rejected/reconciled through stable call/checkpoint identities, not blindly reapplied. A gap is failure, except an explicitly declared coalesced progress range; durable accounting/control events are never coalesced. The DB needs only last accepted stream seq/digest plus stable ledger/event identities. This is not an event-sourcing platform.

A dedicated reader drains both pipes independently of DB/provider waiting. Queue saturation applies bounded backpressure, then controlled shutdown; it does not drop authorization or usage. EOF mid-frame, unknown type, oversized line, identity mismatch or broken control pipe stops new dispatch and invokes reconciliation. Data-plane tool/provider messages are separate typed local channels, never a model-accessible worker-control socket.

## Canonical bytes, fixtures and compatibility

`argus-canonical-json-v1` accepts strict-schema objects with string keys, Unicode scalar strings, bounded integers, booleans, null, arrays and objects. Serialize with Python `json.dumps(sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)`, UTF-8 encode, no final newline. Sort schema-defined sets first; preserve semantic array order and source Unicode without silent normalization. Hash `domain + NUL + version + NUL + bytes` with SHA-256. Serialized digests use `sha256:` plus 64 lowercase hex digits. Money/scores/metrics are schema-constrained decimal strings in hashed documents, mapped to exact numeric types in DB; normalize raw scanner floats before inclusion. Reject duplicate JSON keys and nonfinite values before this serialization. Semantic hashes exclude volatile timestamps/request/trace IDs as defined above. This is an Argus-specific profile, not RFC 8785 conformance.

D10 requires final confidence nullable when policy validation changes a model's proposed decision, with a recorded reason. Original confidence remains attributed to the original proposal privately. A refusal or unparseable reply need not create a synthetic verdict. The illustrative verdict schema includes null but does not implement downgrade semantics. M0/M2 must qualify official response behavior for abstention/missing confidence without fabricating ranking scores; [EVALUATION](EVALUATION.md) still governs positive/negative abstention mapping.

Artifacts use a fixed private relative path policy, bounded temporary write, file fsync, atomic same-filesystem rename and parent-directory fsync. Hash/parse the same bounded bytes after producer completion, not two opens of a mutable pathname. The final report includes schema/run/snapshot/config/execution identities, immutable findings/verdicts/citations, failures/coverage, cost/usage snapshot and manifest. Live status and excerpt expiration are separate from frozen report bytes; late accounting corrections are deferred.

The [canonical contract package](../packages/contracts/README.md) now includes API request/response families, engine IPC, checkpoints, reports, reservations/authorizations/settlements, and evaluation summary imports. M0 fixture tests validate generated Draft 2020-12 schemas and Pydantic against shared positive/negative files and exercise canonical framing limits. Application, worker, database, artifact-publication and evaluator-import integration tests remain assigned to the milestone that implements each boundary. JSON Schema cannot enforce source policy, FK scope, filesystem authorization, cross-field arithmetic or dispatch authorization; those remain Pydantic semantic or transaction/runtime invariants.

Initial v1 accepts its exact known schema revision; major or unknown revision fails before execution/import. Additive minor compatibility is not assumed: add fixtures and readable-version declarations first. API schema, DB migration version, runtime profile and artifact version are independent. Old report bytes remain immutable; an explicit conversion creates a new derived artifact referencing the original digest. Never silently upgrade a checkpoint into compatibility or restore dispatch grants from an old journal/backup.
