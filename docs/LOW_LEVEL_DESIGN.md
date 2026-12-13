# Low-level design

Status: proposed interfaces and pseudocode for review, not implemented classes. Prefer functions and small concrete adapters; use a `Protocol` only where a real provider/scanner/runtime boundary needs substitution. [Accepted scope](../PLAN.md) · [Wire contracts](API_PROTOCOL.md) · [Transactions](DATABASE.md).

## Directory and import direction

```text
apps/api/argus_app/
  web.py, routes/             HTTP and HTML adapters
  services/                  admission, cancellation, publication, queries
  persistence/               SQLAlchemy models and concrete transaction queries
  worker.py                  independent worker entry point
  execution/                 controller and trusted runtime supervision
  templates/, static/        existing Jinja2/CSS; pinned HTMX later
apps/api/alembic/             M4 migrations, no engine imports
engine/argus/
  __main__.py                Typer CLI adapter
  config.py, failures.py     validated profiles and typed failures
  snapshot/                  safe ingestion/export and immutable manifests
  scanner/                   Semgrep adapter and normalizer
  tools/                     jail, file tools and symbol index
  providers/                 capability models and provider transports
  triage/                    context builder and bounded investigator
  evidence/                  independent location/provenance checks
  artifacts/                 journals, checkpoints and report serialization
  adapters/                  official evaluator; future M7 MCP transport
packages/contracts/          versioned API/IPC/report/checkpoint/usage/evaluation models, schemas, fixtures
benchmarks/                  trusted harness/provenance helpers, private runs excluded
fixtures/                    inert source/adversarial fixtures
infrastructure/              M0 product Compose and reviewed runtime definitions
```

Directories are a map for later milestones; do not create empty frameworks now. Routes → services → concrete persistence queries; worker → services/runtime; engine adapters → core; core → contracts/standard library and qualified adapters. Contracts cannot import application, engine runtime, providers or DB. Engine cannot import `argus_app`. Scorer code/labels cannot be imported into analyzer code. Scanner/parser packages load only in the restricted process, provider SDKs only in the provider process. Persistence models never become public API responses implicitly.

## Typed interfaces and responsibilities

Names below document responsibility, not a demand that every name become a class. `UUID`, `Path`, `Decimal` and immutable typed records have their normal Python meanings. Public cross-process values serialize through contracts, never Python object pickling.

| Owner | Important signature / output | Responsibility |
|---|---|---|
| Routes | `submit_scan(repo_id: UUID, body: SubmitScan, key: str) -> ScanAccepted` | Header/media/origin validation; service call; commit-aware response |
| Admission service | `admit(repo_id, intent, key, prepared: PreparedSource) -> ScanRef` | Request replay, cap, archive/readiness, scan/job insert in one transaction |
| Query service | `list_findings(scan_id, filters, cursor, limit) -> FindingPage` | Typed filters, indexed keyset queries, committed results only |
| Cancellation service | `request_cancel(scan_id: UUID) -> CancelStatus` | Same lock order as publication, durable intent, no process I/O in transaction |
| Concrete job queries | `claim_one(owner: UUID, lease_s: int) -> AttemptFence | None` | Lock eligible job, check deadline/state, insert attempt and pointer |
| Worker controller | `run_slot(stop: StopSignal) -> None` | Singleton ownership, responsive supervision, retries and recovery |
| Runtime adapter | `prepare(handle); start(handle); inspect(handle) -> RuntimeState; stop_and_wait(handle, deadline) -> CleanupProof` | Trusted definitions, runtime identity, late-start prevention and bounded complete cleanup; mechanism open |
| Ingestion | `prepare_source(source: ApprovedSource, limits: IngestLimits) -> PreparedSource` | Clean Git/fetch policy and immutable committed input |
| Snapshot manager | `seal(prepared, policy) -> SnapshotManifest; open_reader(ref) -> SnapshotReader` | Safe export, hash manifest, durable publication, constrained immutable reads |
| Scanner adapter | `scan(snapshot: SnapshotRef, profile: ScannerProfile) -> RawScanArtifact` | Fixed local rules, offline bounded scanner; output is still untrusted |
| Normalizer | `normalize(raw, snapshot, scanner_identity) -> NormalizedScan` | Validate paths/ranges, stable keys, deduplication, omissions/errors |
| Symbol index | `find_symbol(query, language) -> SymbolMatches; callers(symbol_id) -> CallerMatches` | Bounded syntax-level results with resolution quality and grammar identity |
| Tool dispatcher | `dispatch(call: ToolCall, context: ToolContext) -> ToolResult` | Name/schema/path/turn validation, one restricted operation, redacted bounded result |
| Provider adapter | `capabilities(profile) -> Capabilities; generate(request: ModelRequest, grant: DispatchGrant) -> ModelReply` | Qualified transport, no automatic retries, bounded reply/usage/error normalization |
| Context builder | `initial(finding, reader, retrieval, budget) -> ModelContext` | Flagged span/function window, deterministic ordering, redaction/truncation |
| Investigator | `investigate(finding, context, tools, provider, budget) -> FindingOutcome` | Single-shot or finite tool loop; strict stopping conditions |
| Budget manager | `reserve(call) -> Reservation; authorize(ref) -> DispatchGrant; settle(usage) -> Settlement` | Durable caps and one-time grants; DB or single-writer journal implementation |
| Evidence validator | `validate(verdict, reader, policy) -> ValidatedVerdict` | Actual path/hash/lines, references and support-policy checks; abstention |
| Checkpoints | `load_compatible(key, identity) -> CompletedFinding | None; save(completed) -> Digest` | Completed-only reuse, contributing calls and durable file writes |
| Report builder | `assemble(manifest, outcomes, accounting) -> FinalReport` | Unique finding/evidence IDs, totals, coverage and accounting snapshot |
| Publication service | `publish(fence, validated_bytes, cleanup_proof) -> ReportRef` | Fenced atomic inserts/close; identical digest no-op |
| Export renderer | `render(report: FinalReport, format: ReportFormat) -> bytes` | JSON/Markdown/SARIF from frozen validated document |
| Evaluation importer | `import_summary(manifest, metrics) -> EvaluationRef` | External key/digest replay, metric semantics and no inference |

`AttemptFence` includes scan/attempt/controller IDs, ordinal and lease identity; expiry is rechecked in DB, not trusted from the object. `RuntimeHandle` includes attempt UUID, runtime identity and boot/incarnation data. `SnapshotRef` includes private per-scan snapshot reference, content digest and manifest version, not an arbitrary model-selected path. `DispatchGrant` binds attempt/call/request digest and cannot be reused. `ToolContext` holds an already-open constrained reader and remaining budgets, never operator credentials.

The trusted budget/dispatcher pair computes bounds from the approved price/model profile rather than accepting an engine-supplied dollar claim. Before sending, the provider process encodes the request once, verifies its exact sanitized request digest/model/profile against the grant, enforces input/output/context maxima including tool/message overhead, and durably consumes the grant. A different body, price profile, model or endpoint fails without transmission. A digest-bound grant cannot authorize an arbitrary larger request. Keep body content out of the ledger; store only identity/bounds and redacted metadata.

## Dependency injection without a framework

Construct concrete services in one application factory and one worker/CLI composition function. Pass session factory, clock, runtime adapter, provider transport, snapshot reader and journal/accounting port explicitly. Do not use service locators, global mutable current-run state, repository-defined plugins or dynamic class imports. Fake clocks/providers/runtimes replace only their boundary in tests; real PostgreSQL/runtime tests still qualify actual guarantees. The engine's CLI/evaluator adapters create the same core with a local journal; they do not construct application repositories.

The two justified patterns are adapter boundaries (provider/scanner/runtime transports differ) and explicit finite state machines (jobs, calls and investigations have meaningful guarded transitions). SQLAlchemy's transaction context supplies the unit of work; no generic repository framework or second ORM layer is required. Use a few concrete query functions. Do not catch every exception and retry indiscriminately.

## Configuration and failures

Validate a frozen profile before work: source allowlist, snapshot policy, runtime identity, scanner/rules/grammar hashes, provider endpoint/model/capabilities, privacy permission, generation parameters, every applicable resource/cost limit, deadlines, contract revisions and artifact location policy. Unknown fields, absent bounds, nonfinite numbers, source roots outside policy and unsupported combinations fail validation. Secrets are resolved by trusted composition and passed only to the provider process; they are excluded from serialized configuration/digests. Record a nonsecret credential/profile reference if attribution is needed.

Configuration precedence is explicit command/request selection of an operator-defined profile over its defaults; repository files and model text have no configuration authority. Environment is a fresh allowlist, not `os.environ.copy()`. Freeze effective values into the run manifest. Live config reload does not change existing run identity; revoked privacy permission blocks subsequent dispatch. Runtime schema compatibility is checked at startup and at each artifact boundary.

| Failure family | Examples | Policy |
|---|---|---|
| `InputRejected` | Bad source/path/schema/config | Terminal before execution; safe field/code only |
| `UnsupportedProfile` | Missing sandbox, provider capability or contract | Terminal and explicit unsupported status |
| `ContainmentFailure` | Unexpected mount/access/child | Stop, quarantine, preserve bounded evidence; never retry unrestricted |
| `BudgetExceeded` | Calls/tokens/spend/time/bytes | Stop applicable finding/run; unknown usage remains reserved |
| `ProviderFailure` | Transient 429/5xx/transport versus permanent auth/refusal | Bounded metered retry only for qualified transient cases; refusal may be review |
| `EvidenceFailure` | Invalid/missing/unsupported citations | Exclude invalid references, count them, downgrade unsupported decision |
| `ProtocolFailure` | Frame/gap/digest/identity mismatch | Stop child, reconcile, do not publish |
| `LeaseLost` / `Cancelled` | Stale fence or cancellation | Stop new grants, bounded cleanup, no stale writes |
| `OperationalFailure` | DB unavailable, disk full, runtime outage | Persist what is safely possible; recovery eligibility uses explicit code/deadline/caps |

Use stable machine codes inside these families, not raw exception text as API/log messages. Capture bounded redacted diagnostics privately. Exception taxonomy determines retry policy; it does not bypass the job fence.

## Critical algorithms (pseudocode)

### Admission and claiming

```text
submit(repo, key, submitted_intent):
  validate headers, origin, size, strict intent
  if committed key exists: compare intent hash; return original or conflict
  prepare bounded resolved source outside DB transaction
  begin transaction:
    lock admission advisory key; lock repository
    recheck existing key FIRST (concurrent preparation may have raced)
    reject archive/unready/full for a genuinely new request
    insert scan + one ready job; commit
  return 202 with original source/config identities and status URL

claim_one():
  require singleton controller and reconciled empty runtime slot
  begin transaction:
    select oldest ready job LIMIT 1 FOR UPDATE SKIP LOCKED
    lock scan; read current DB clock after lock waits
    if cancelled/expired: close consistently; commit; do not spawn
    verify attempts/caps/cleanup; insert active attempt + runtime identity
    set current pointer and lease; commit
  register runtime identity; recheck fence through the qualified runtime mechanism
  start bounded execution; supervise pipes/control/heartbeat independently
```

M1 accepts committed revisions only. Full idempotent HTTP admission and durable transactions are M4; working-tree input and registry are deferred.

### Snapshot, scanner and normalization

```text
seal(source):
  enumerate allowed objects/entries in isolated ingestion
  reject unsafe types/paths; enforce byte/count/time limits incrementally
  copy regular bytes with no-follow/constrained opens into private temp root
  record exclusions and content hashes
  fsync contents + manifest; atomically publish; expose read-only reader

normalize(raw):
  bounded parse; validate every location against manifest and line policy
  stable identity = hash(snapshot + scanner/rules/config + canonical locations + rule)
  group identical identity; retain bounded occurrence metadata
  sort deterministically; return findings + coverage/failures, not a clean flag alone
```

Stable finding keys identify content across equivalent scans; public finding UUIDs identify rows within a scan. Proposed `published_finding_id(scan_id, finding_key)` uses `uuid5(scan_id, "finding:v1:" + finding_key)`, so retry keeps the ID but a separate scan gets a different ID. UUID is an identifier, not an authorization/integrity token; SHA-256 finding keys and DB uniqueness still validate content/scope. Never use a content-only UUID as the global finding PK across scans. Add this distinction to T-04/T-16 fixtures.

### Investigation and accounting

```text
investigate(finding):
  if compatible completed checkpoint exists: revalidate and reuse
  context = deterministic redacted flagged span + bounded enclosing window
  while main turns, time, tokens and run budget remain:
    reserve worst defensible request bound durably
    obtain one committed grant; consume it durably before one transmission
    receive bounded structured reply; settle known usage, retain unknown bound
    if verdict: validate schema + citations + support policy; save checkpoint; return
    if tools unsupported or single-shot: bounded repair or review; stop
    validate one allowed tool request; execute jailed operation; append bounded result
    truncate by fixed policy with output reserve; never discard safety instructions
  return explicit review/failure outcome; no hidden extra final model call
```

Truncation order: fixed instructions and finding identity first; primary span next; then deterministic context windows; later tool results sorted by declared retrieval/chronological policy within their reserved slice. Keep source line metadata when slicing. Mark every truncation. If even the mandatory finding/span cannot fit safely, return `context_limit` rather than sending a mangled prompt. Do not truncate a JSON frame into syntactically valid-looking but different tool arguments.

### Publication and recovery

```text
publish():
  require stopped/finished producer and runtime completion proof
  read bounded final artifact once; hash and validate the SAME bytes outside locks
  begin transaction: lock job -> scan -> attempt
    if already completed: identical digest => no-op; else conflict
    recheck current fence, DB clock, cancel and all report scope/totals
    insert final rows + frozen manifest/accounting; close job + scan; commit

recover():
  acquire singleton; enumerate DB jobs AND trusted runtime inventory
  claim cleanup generation under job lock; commit
  prevent late start using the qualified mechanism; stop exact execution identity; verify absence
  reconcile durable usage and complete checkpoints under cleanup fence
  if cleanup uncertain: quarantine slot; do not claim another job
  else mark lost; retry only eligible transient error within original limits
```

No transaction encloses model I/O, process waiting or file copying. Exactly-once publication means one durable final result per scan, enforced by scope keys and terminal fencing; execution/provider requests remain at least once across attempts. See [failure analysis](FAILURE_ANALYSIS.md) for ambiguous commits, DB loss and interrupted recovery.
