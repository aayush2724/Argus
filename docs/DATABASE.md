# Argus application database

PostgreSQL is the durable application store. Only the FastAPI application and its independent worker use these tables. They share service-layer transactions through SQLAlchemy. The standalone engine has no database connection, credentials or migration role. A trusted application command imports evaluation summaries. Use UUIDs for public IDs, UTC timestamptz, constrained statuses, nonnegative counters, finite numeric scores, fixed precision currency estimates and explicit nullable fields for unknown usage. Reject records outside their parent scope using composite foreign keys where redundant IDs are present.

The scoped keys, constraints and indexes below are planned; no migration exists. The runtime fencing mechanism remains open under [ADR-004](ADR-004-execution-contracts.md).

| Table | Primary and foreign keys | Columns and constraints | Indexes | Retention |
|---|---|---|---|---|
| `repositories` | UUID ID | Source type, canonical approved source, display name, archived time, timestamps. Unique type/source. | Created time + ID, active list | Archive by default, restrict deletion with scans. |
| `scan_runs` | UUID ID, repository FK | State, idempotency key and request hash, private per-scan snapshot reference/digest, execution/config identity, deadline, cancellation and final digest. Unique repository/key. | Repository + created time + ID, state + created time + ID | Protect active and recoverable snapshots; controlled manual retention. |
| `scan_jobs` | scan ID as PK/FK, nullable current attempt FK scoped to same scan | Available time, scheduler disposition (ready, leased, cleanup, closed), attempt count, cleanup owner/generation/expiry. Pointer is null before claim, kept through cleanup, cleared on scheduling or terminalization. Public scan state lives in scan_runs. | Partial (available_at, scan ID) for ready jobs, cleanup expiry | Keep with parent scan. |
| `scan_attempts` | UUID ID, job/scan FK | Ordinal, owner, trusted execution handle, heartbeat/lease, start/end, outcome, last event sequence, bounded diagnostic. Unique scan/ordinal and scan/ID. At most one active attempt per job. | Partial lease expiry for active attempts, scan + ordinal | Keep outcomes and timing with scan. Purge workspaces separately. |
| `findings` | UUID ID, scan FK | Stable finding key, scanner, disposition, title, description, CWE array, typed primary location, bounded secondary locations and scanner metadata. Unique scan/key and scan/ID. | Scan + ID, scan + scanner/ID and disposition/ID as needed | Keep with report. |
| `verdicts` | Finding ID as PK/FK | Decision, decision confidence, optional positive score, summary, preconditions, CWE, fix direction, bounded evidence graph. Check scores in [0,1]. | Decision + finding ID | Keep with report. |
| `evidence` | Verdict FK + citation ordinal as PK | Relative path, start/end line, role, validation status, optional redacted excerpt and note. Ordered positive line bounds. Persist citeable locations only for validated evidence. | PK supports ordered reads | Keep with report. Retain minimal excerpts only. |
| `model_usage` | Attempt ID + call ID as PK, scoped scan and optional finding FKs | Stable logical finding key before final publication, provider/model, call ordinal, request digest/ID, price profile, status, reserved bound, reported tokens, actual/estimated cost, currency and timestamps. Call IDs unique per attempt. Reserved/authorized/settled/indeterminate/not_dispatched states. | Scan + timestamp, scan + finding key | Preserve all attempts and indeterminate costs with run. |
| `agent_tool_calls` | Attempt ID + call ID as PK, scoped scan and optional finding FKs | Stable finding key, tool name, outcome, duration, timestamp, bounded redacted diagnostic. | Scan + finding key + timestamp | Purge call details on shorter diagnostic retention, keep counters. |
| `evaluation_runs` | UUID ID | Unique external run key, artifact digest, provider/model/version, dataset/split hashes, evaluator and engine commits, protocol fingerprint, manifest, status and times. | Dataset + finished time + ID, provider/model + finished time + ID | Keep summaries and provenance references. Preserve raw runs in research artifact store. |
| `evaluation_results` | Evaluation FK + metric key + slice kind + slice key + policy key as PK | Nullable value, numerator/denominator when applicable, scoped sample counts, CI bounds/method, units, undefined reason. Overall uses explicit slice key. | Metric + slice kind, evaluation PK for reads | Keep with evaluation run. |
| `failure_events` | UUID ID, scoped scan/attempt and optional finding FKs | Stable event ID unique per attempt, phase, failure code, transient/terminal classification, timestamp and sanitized bounded detail. | Scan + timestamp, code + timestamp | Expire verbose detail before summaries. |

Use typed columns for scheduling, accounting and common filters. JSONB is limited to versioned manifests, secondary scanner-specific locations/metadata, graph presentation data and bounded diagnostics. Foreign keys enforce scan membership for attempts and published findings. Link pre-publication usage, tool and failure events via the stable finding key, then backfill optional finding IDs in the result transaction. Use restricted parent deletion by default and scoped leaf cascades for explicit offline maintenance. Cited excerpts and artifacts have configurable local retention and per-run size limits. When excerpts expire, surface the citation and expiration status. Keep digest, metrics and accounting separately from temporary bytes.

## Transactions and migrations

- Enqueue the scan and job together. Claims, retries, terminal cleanup and publication maintain both records under the service lock order. Use constraints and affected row checks for stale attempts. Enforce graph references, legal transitions, evidence requirements and cross-row run totals in application transactions where row checks cannot express them. [Job protocol](ARCHITECTURE.md#durable-execution-protocol)
- Reconcile usage by immutable attempt/call identity. Reservation, one-time authorization and settlement have guarded separate transitions. Unknown outcomes retain their bounds; post-completion correction machinery is deferred.
- Keep ordered Alembic migrations in `apps/api`, including reviewed SQL for partial indexes and row-lock claims where ORM generation is insufficient. Pin DB image and tooling during M0. Use a separate migration command with a migration lock and a restricted runtime role. Pause the worker for local schema changes. Prefer additive changes, explicit bounded backfills and later constraint enforcement. Back up the local DB before destructive changes and prefer forward fixes or restoring a verified backup.
- Test fresh install, upgrade from the preceding shipped schema, duplicate idempotency keys, scoped FKs, transaction rollback, stale writers and two competing claimers against real PostgreSQL. Reject unsupported DB schema on startup. Preserve final result and evaluator artifact compatibility independently of schema migration.

## Logical relationships

```mermaid
erDiagram
    repositories ||--o{ scan_runs : owns
    scan_runs ||--|| scan_jobs : schedules
    scan_jobs ||--o{ scan_attempts : executes
    scan_jobs o|--o| scan_attempts : current_pointer
    scan_runs ||--o{ findings : publishes
    findings ||--o| verdicts : triaged_as
    verdicts ||--o{ evidence : cites
    scan_attempts ||--o{ model_usage : accounts
    scan_attempts ||--o{ agent_tool_calls : records
    scan_attempts ||--o{ failure_events : records
    findings o|--o{ model_usage : optional_final_link
    findings o|--o{ agent_tool_calls : optional_final_link
    findings o|--o{ failure_events : optional_final_link
    evaluation_runs ||--o{ evaluation_results : summarizes
```

The current pointer is optional; every attempt still belongs to exactly one job. Scans and jobs are created together transactionally, though a foreign key alone cannot require that every scan has its child job. A finding can remain untriaged and thus have no verdict. Evidence belongs to that finding's verdict. Evaluation records do not join to product findings or expose labels.

## Physical column inventory

The following ER view is the proposed complete v1 column inventory, not SQL or an Alembic migration. UUIDs are application-generated; `created_at` defaults to DB `clock_timestamp()`. All fields are NOT NULL unless listed as nullable below. `digest` fields use text with `^sha256:[0-9a-f]{64}$`; timestamps are UTC `timestamptz`; `numeric` money is `(24,12)`, scores `(9,8)`, metrics `(30,12)`. JSONB fields have version/count/byte validation in services. No PostgreSQL extension is required by this design.

```mermaid
erDiagram
    repositories {
        uuid id PK
        text source_type
        text canonical_source UK
        text display_name
        timestamptz archived_at
        timestamptz created_at
        timestamptz updated_at
    }
    scan_runs {
        uuid id PK
        uuid repository_id FK
        text state
        text idempotency_key
        jsonb submitted_intent
        text request_hash
        text resolved_commit
        text snapshot_ref
        text snapshot_digest
        text config_digest
        text execution_digest
        jsonb manifest
        timestamptz deadline_at
        timestamptz cancel_requested_at
        text phase
        integer completed_count
        integer total_count
        text final_digest
        timestamptz started_at
        timestamptz terminal_at
        timestamptz created_at
        timestamptz updated_at
    }
    scan_jobs {
        uuid scan_id PK,FK
        uuid current_attempt_id FK
        text disposition
        timestamptz available_at
        integer attempt_count
        uuid cleanup_owner
        bigint cleanup_generation
        timestamptz cleanup_expires_at
    }
    scan_attempts {
        uuid id PK
        uuid scan_id FK
        integer ordinal
        uuid owner
        jsonb execution_handle
        text outcome
        bigint last_event_seq
        text last_event_digest
        timestamptz heartbeat_at
        timestamptz lease_expires_at
        timestamptz started_at
        timestamptz ended_at
        text diagnostic
    }
    findings {
        uuid id PK
        uuid scan_id FK
        text finding_key
        text scanner
        text disposition
        text title
        text description
        text_array cwes
        text path
        integer start_line
        integer end_line
        jsonb secondary_locations
        jsonb scanner_metadata
    }
    verdicts {
        uuid finding_id PK,FK
        uuid scan_id FK
        text decision
        numeric decision_confidence
        text confidence_reason
        numeric positive_score
        text summary
        jsonb preconditions
        text cwe
        text fix_direction
        jsonb evidence_graph
        jsonb failure_refs
    }
    evidence {
        uuid finding_id PK,FK
        integer citation_ordinal PK
        uuid scan_id FK
        text path
        text file_digest
        integer start_line
        integer end_line
        text role
        text validation_status
        text redacted_excerpt
        text note
    }
    model_usage {
        uuid attempt_id PK,FK
        uuid call_id PK
        uuid scan_id FK
        uuid finding_id FK
        text finding_key
        integer call_ordinal
        text provider
        text model
        text request_digest
        text price_profile_digest
        text provider_request_id
        text status
        bigint reserved_input_tokens
        bigint reserved_output_tokens
        numeric reserved_cost
        bigint reported_input_tokens
        bigint reported_output_tokens
        numeric actual_cost
        numeric estimated_cost
        text currency
        text settlement_digest
        jsonb usage_details
        timestamptz created_at
        timestamptz authorized_at
        timestamptz settled_at
    }
    agent_tool_calls {
        uuid attempt_id PK,FK
        uuid call_id PK
        uuid scan_id FK
        uuid finding_id FK
        text finding_key
        text tool_name
        text outcome
        integer duration_ms
        text diagnostic
        timestamptz created_at
    }
    failure_events {
        uuid id PK
        uuid scan_id FK
        uuid attempt_id FK
        uuid finding_id FK
        uuid event_id
        text finding_key
        text phase
        text code
        text classification
        text detail
        timestamptz created_at
    }
    evaluation_runs {
        uuid id PK
        text external_key UK
        text artifact_digest
        text dataset_digest
        text split_digest
        text protocol_fingerprint
        text provider
        text model
        text model_version
        text evaluator_commit
        text engine_commit
        jsonb manifest
        text status
        timestamptz started_at
        timestamptz finished_at
        timestamptz imported_at
    }
    evaluation_results {
        uuid evaluation_id PK,FK
        text metric_key PK
        text slice_kind PK
        text slice_key PK
        text policy_key PK
        numeric value
        bigint numerator
        bigint denominator
        bigint sample_count
        numeric ci_low
        numeric ci_high
        text ci_method
        text units
        text undefined_reason
    }
    repositories ||--o{ scan_runs : owns
    scan_runs ||--|| scan_jobs : schedules
    scan_jobs ||--o{ scan_attempts : attempts
    scan_jobs o|--o| scan_attempts : current_attempt_pointer
    scan_runs ||--o{ findings : results
    findings ||--o| verdicts : decision
    verdicts ||--o{ evidence : locations
    scan_attempts ||--o{ model_usage : ledger
    scan_attempts ||--o{ agent_tool_calls : tools
    scan_attempts ||--o{ failure_events : failures
    findings o|--o{ model_usage : optional_scoped_finding
    findings o|--o{ agent_tool_calls : optional_scoped_finding
    findings o|--o{ failure_events : optional_scoped_finding
    evaluation_runs ||--o{ evaluation_results : metrics
```

`text_array` means PostgreSQL `text[]`; the diagram uses a Mermaid-safe type label. Composite scope FKs described below are part of the physical design even when drawn as one relationship edge.

Nullable columns: repository `archived_at`; scan `resolved_commit`, `snapshot_ref`, `snapshot_digest`, `execution_digest`, `cancel_requested_at`, `total_count`, `final_digest`, `started_at`, `terminal_at`; job `current_attempt_id`, `cleanup_owner`, `cleanup_expires_at`; attempt `last_event_digest` before first event, `ended_at`, `diagnostic`; finding `description` if unavailable; verdict `decision_confidence`, `confidence_reason`, `positive_score`, `cwe`, `fix_direction`; evidence `redacted_excerpt`, `note`; usage `finding_id`, `provider_request_id`, `reported_*`, `actual_cost`, `estimated_cost`, `settlement_digest`, `authorized_at`, `settled_at`; tool `finding_id`, `diagnostic`; failure `finding_id`, `finding_key`, `detail`; evaluation run `model_version`, `finished_at`; metric `value`, `numerator`, `denominator`, `ci_low`, `ci_high`, `ci_method`, `undefined_reason`. An unavailable value is null, not a fabricated zero. Per-finding usage/tool events require stable `finding_key`; whole-run failures may omit it.

Proposed text limits: display names 128 characters; idempotency keys 1–128; titles 256; summaries 1,024 plus service-enforced 80 words; descriptions 8,192; paths/notes 1,024; diagnostic/detail 2,048; source/storage references 2,048; provider/model/profile-like names 128; codes/enum-like names 64. Add explicit DB `length` checks for these families. Resolved Git commit IDs are 40 or 64 lowercase hex digits. Arrays/JSON counts/depth are additionally schema-validated; CWE entries use the declared `CWE-<digits>` profile.

Enums: repository source local/https; scan states as above; phases queued/ingest/scan/triage/publish/retry_wait/cleanup/terminal; job dispositions ready/leased/cleanup/closed; attempt outcomes active/succeeded/failed/lost/cancelled; finding dispositions untriaged/triaged/filtered/triage_failed; verdict decisions true_positive/false_positive/needs_review; evidence location status valid only in v1 (invalid proposals remain failures/counts, not public citations); usage states in review §7; tool outcomes ok/denied/error/timeout/truncated; failure classification transient/terminal/finding_review; evaluation states complete/partial/failed. Expired excerpts are live retention metadata, not invalid historical locations.

Bounded JSONB: scan/evaluation manifests at most 256 KiB; full per-file snapshot manifest is a private artifact; scanner metadata/secondary locations/usage details at most 16 KiB each; graph/preconditions/failure references at most 64 KiB each. Enforce schema byte/count limits before persistence and conservative storage-size checks as defense in depth; `pg_column_size` is not a substitute for wire-byte validation. `usage_details` preserves normalized billable categories, cache/rounding/unknown reasons, not raw provider response bodies. Full snapshot manifest limit is in CAPACITY_OPERATIONS.

## Constraints and invariant ownership

| Invariant | Database enforcement | Transaction / validation responsibility |
|---|---|---|
| Repository identity | `UNIQUE(source_type,canonical_source)`; bounded text; source enum | Canonicalization and approved-root/host policy; the diagram UK is composite with type |
| One request replay identity | `UNIQUE(repository_id,idempotency_key)` | Compare normalized submitted intent/hash before resolving again; resolved config/source use execution digest |
| Scan/job relationship | Job PK/FK to scan; no orphan job | Atomic insert of both; cap/admission under advisory lock |
| Legal scan shape | State in queued/running/completed/failed/cancelled; completed iff final digest present; completed requires snapshot/execution digests; terminal state iff terminal timestamp present; counts nonnegative and completed ≤ known total | Legal transitions, immutable terminal result and deadlines; guard every mutation |
| Attempt membership | Job FK; `UNIQUE(scan_id,id)` and `(scan_id,ordinal)`; ordinal > 0 | Ordinal increment and pointer change under job lock |
| Current pointer | `(scan_id,current_attempt_id)` → attempt `(scan_id,id)`, deferrable initially deferred | Null before claim/after cleanup; non-null for leased/cleanup; default MATCH SIMPLE; committed disposition checks |
| Single active attempt | Partial unique `(scan_id)` WHERE outcome='active'; outcome enum; active iff ended_at null | Close old attempt before new one; singleton + cleanup proof enforce global slot |
| Cleanup identity | Nonnegative generation; owner/expiry both present iff disposition='cleanup' | Increment generation, compare owner/generation/expiry on every reconciliation write |
| Snapshot association | Scan stores its private snapshot reference and immutable digest | Protect active/recoverable snapshots; controlled manual deletion requires verified references and exclusive coordination. |
| Finding/verdict/evidence scope | Unique finding `(scan_id,finding_key)` and `(scan_id,id)`; verdict `(scan_id,finding_id)` FK to finding; evidence `(scan_id,finding_id)` FK to unique verdict pair | Key recomputation, source bounds and evidence relevance policy |
| Citation shape | Ordinal > 0; lines ≥1 and end ≥ start; validation status enum | Only valid citations are public evidence rows; invalid counts retained in report manifest/failures |
| Confidence meaning | Nullable finite `[0,1]`; null requires bounded reason | D10 requires clearing final confidence after decision override; original proposal assertion remains private, never relabeled calibrated probability |
| Optional finding links | Scoped `(scan_id,finding_id,finding_key)` FK to unique finding triple for usage/tools; scoped pair for failures | Null during investigation; backfill only matching stable key at publication |
| Usage identity | PK attempt/call; scoped `(scan_id,attempt_id)` FK; call ordinal positive/unique per attempt; status enum | One grant; request digest equality on replay; bounded totals under scan lock |
| Settlement | Nonnegative finite amounts/counts; stable call identity | Settle known usage idempotently; retain uncertain bounds conservatively. Post-completion correction machinery is deferred. |
| Failure replay | Unique `(attempt_id,event_id)` | Same event/digest must be equivalent; changing detail is a conflict |
| Evaluation replay | Unique external key; metric composite PK; counts ≥0; finite values; CI low ≤ high | Equal digest no-op; units/denominator/undefined semantics and compatible fingerprint |

Use `numeric(24,12)` exact money, upward rounding for reserved bounds and a recorded decimal rounding rule. Preserve reported raw precision in bounded accounting metadata when necessary; report rounding separately from consumption. Explicitly exclude numeric NaN; finite score bounds include `[0,1]`. Do not use floating-point sums for authorization. A valid money row does not prove run-wide budget compliance: cross-row totals require the locked service transaction.

Required additional unique scope keys: verdict `(scan_id,finding_id)`; finding `(scan_id,id,finding_key)`; usage `(scan_id,attempt_id,call_id)` where needed for scoped usage references. Optional FKs cannot enforce a stable finding key while their ID is null; validation does that until publication. The engine is untrusted input to this persistence boundary even when it shares Python types.

Public finding UUIDs are scoped by scan identity, separate from the content-stable `finding_key`; proposed deterministic mapping is defined in LOW_LEVEL_DESIGN. This prevents repeating a content-identical scan from colliding on the global finding PK. Report reconstruction uses fixed ordering and frozen manifest fields; the engine artifact digest and an HTTP representation ETag are distinct identities, each computed over its own exact bytes.

## Transaction and lock catalog

| Transaction | Locks in order | Commit result |
|---|---|---|
| TX01 register/archive | Canonical source uniqueness / repository row | Register source or block fresh admission; never lock its scans while holding repository row |
| TX02 admission | Installation admission advisory → repository | Replay first; cap/readiness/archive checks; insert scan + job atomically. |
| TX03 claim | Job via ordered SKIP LOCKED → scan → new attempt | Active attempt + pointer/lease or consistent cancelled/expired close |
| TX04 heartbeat/progress | Job → scan → current attempt | Clock/fence/cancel check; monotonic committed seq/counters |
| TX05 reserve/authorize/settle | Job → scan → attempt → call IDs in sorted order | Budget-checked ledger state and one-time grant; no HTTP inside lock |
| TX06 request cancel | Job → scan → attempt if present | Cancel intent or synchronous safe close; publication uses same order |
| TX07 cleanup ownership | Job → scan → old attempt | New owner/generation/expiry; commit BEFORE runtime stop I/O |
| TX08 reconcile/retry | Job → scan → old attempt → call rows | Proof checked under cleanup fence, usage reconciled, retry scheduled or terminal state |
| TX09 final publish | Job → scan → current attempt → call rows | Frozen final rows/manifest, final digest, closed job and completed scan |
| TX10 snapshot attach | Job → scan → attempt | Attach private per-scan snapshot identity under fence; never replace sealed bytes. |
| TX11 manual retention | Exclusive maintenance coordination; inspect scan/attempt references | Refuse deletion of active or recoverable inputs; delete only the selected private per-scan snapshot. |
| TX12 import | Evaluation key uniqueness | Idempotent summary import; late accounting corrections are deferred. |

All DB clock checks happen after lock waits and at the guarded mutation. Use `READ COMMITTED`, short configured statement/lock timeouts and explicit affected-row assertions. Deadlocks/serialization-like operational errors cause a bounded whole-transaction retry only when no external side effect occurred. Never hold a DB transaction across runtime I/O. Cleanup commits ownership before stop/inspection. The late-start fencing mechanism and any lock ordering it needs remain open for M0 qualification.

A dedicated session advisory lock is one candidate for singleton ownership, not an accepted runtime mechanism. On ownership loss, stop new grants and reconcile before another controller claims. See [review §6](PRE_IMPLEMENTATION_REVIEW.md#6-scheduling-launch-and-recovery-protocol) and [races C01–C18](TEST_STRATEGY.md#concurrency-and-crash-races).

## Indexes and expected reads

| Index | Query / justification |
|---|---|
| Partial jobs `(available_at,scan_id)` WHERE ready | Oldest eligible claim without scanning closed jobs |
| Attempts `(lease_expires_at)` WHERE active | Recovery sweep |
| Jobs `(cleanup_expires_at)` WHERE cleanup | Reconciler takeover |
| Scans `(repository_id,created_at,id)`, `(created_at,id)` and `(state,created_at,id)` | Repository/global/state-filtered keyset histories |
| Findings `(scan_id,id)`, `(scan_id,scanner,id)` and verdicts `(scan_id,decision,finding_id)` | Stable findings and scanner/decision filters; verify actual join plan |
| Usage/tools `(scan_id,created_at,attempt_id,call_id)`; failures `(scan_id,created_at,id)` | Exact stable ordering for attempt/finding drill-down and accounting |
| Evaluation `(dataset_digest,finished_at,id)` and metric PK | Compatible comparisons and bounded metric reads |
| Child FK-side indexes not already covered | Bounded parent maintenance and joins; unique constraints already create indexes |

No giant index for every possible filter. Profile representative inert datasets, inspect query plans and cap page/report sizes before adding indexes. Indexes do not replace transaction guards.

## Migration, backup and retention

Select/pin a supported PostgreSQL image in M0; no version was installed by this review. M4 implements reviewed Alembic migrations, fresh/previous-shipped upgrade tests, migration advisory lock and explicit schema compatibility check. A separate migration role owns DDL; runtime has only required DML. Pause admission and worker before local incompatible changes. Prefer additive fields, bounded backfill, then constraints. No automatic destructive downgrade.

Take a DB backup plus consistent referenced-artifact inventory/checksums; restore into a separate database/path and verify digests, keys and historical accounting. Treat restored active/authorized records as requiring reconciliation, never authorization to resend. Retention, reference pinning, grace periods and restore sequencing are specified once in [CAPACITY_OPERATIONS](CAPACITY_OPERATIONS.md#retention-backup-and-restore). DB durability is not achieved by a VM overlay alone. Tests are T-30/T-31 and C17/C18.
