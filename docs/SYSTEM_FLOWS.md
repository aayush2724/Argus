# End-to-end flows and state machines

Status: proposed interactions for review, not evidence of working endpoints. Names refer to [LLD interfaces](LOW_LEVEL_DESIGN.md), [TX01–TX12](DATABASE.md#transaction-and-lock-catalog) and [wire contracts](API_PROTOCOL.md). All I/O shown between transactions occurs outside DB locks. DB means trusted application persistence; standalone mode substitutes its exclusive-run journal for accounting, not for evaluator scoring.

## 1. Repository registration

```mermaid
sequenceDiagram
    actor User
    participant API
    participant Policy
    participant DB
    User->>API: POST approved source reference and display name
    API->>Policy: Validate origin, strict body, root/host policy
    Policy-->>API: Canonical source identity or rejection
    API->>DB: TX01 insert with unique source type/source
    DB-->>API: Committed repository ID
    API-->>User: 201 and Location
    Note over Policy,DB: Registration never executes repository code
```

## 2. Scan submission

```mermaid
sequenceDiagram
    actor User
    participant API
    participant Source as Trusted preparation
    participant DB
    User->>API: POST scan, Idempotency-Key and submitted intent
    API->>DB: Lookup committed key
    alt Same submitted intent already committed
        DB-->>API: Original ID and identities
    else New key
        API->>Source: Validate immutable committed revision
        Source-->>API: Prepared immutable source identity
        API->>DB: TX02 lock admission/repository, then recheck key/cap/readiness
        DB->>DB: Insert scan and job for immutable commit
        DB-->>API: Commit
    end
    API-->>User: 202 with original status URL
    Note over API,DB: Changed intent conflicts, and replay never recaptures a source
```

## 3. Job claim and execution

```mermaid
sequenceDiagram
    participant Worker
    participant DB
    participant Runtime
    participant Engine
    Worker->>DB: Acquire singleton, reconcile old executions
    Worker->>DB: TX03 ordered ready job SKIP LOCKED, scan checks
    DB-->>Worker: Committed attempt fence and execution identity
    Worker->>Runtime: Prepare/register unique bounded runtime
    Worker->>Runtime: Qualified runtime fencing and start
    Runtime->>Engine: Validated request in restricted topology
    loop Responsive supervision
        Engine-->>Worker: Bounded protocol events
        Worker->>DB: TX04 fenced heartbeat/progress
    end
    Engine-->>Worker: Exit plus final artifact reference
    Worker->>Runtime: Verify completion/absence
    Note over Worker,Engine: Lost fence stops grants, runtime watchdog bounds orphan lifetime
```

## 4. Snapshot acquisition and sealing

```mermaid
sequenceDiagram
    participant Worker
    participant Ingest
    participant Store
    participant DB
    Worker->>Ingest: Pinned immutable commit
    Ingest->>Ingest: Safe object export, reject unsafe types/paths, bound bytes
    Ingest->>Store: Write content hashes and manifest to private temp root
    Store->>Store: fsync files, atomic publish, fsync directory
    Store-->>Worker: Digest and immutable manifest
    Worker->>DB: TX10 record private per-scan snapshot identity under attempt fence
    DB-->>Worker: Frozen identity
    Worker->>Ingest: Expose read-only manifest-constrained reader
    Note over Ingest,Store: Retry opens same bytes, missing/corrupt sealed input fails
```

## 5. Deterministic scanning

```mermaid
sequenceDiagram
    participant Coordinator
    participant Runtime
    participant Scanner
    participant Snapshot
    Coordinator->>Runtime: Launch pinned scanner with fixed local rules/limits
    Runtime->>Scanner: No-network, unprivileged, bounded scratch/output
    Scanner->>Snapshot: Read exported files only
    Snapshot-->>Scanner: Immutable bytes
    Scanner-->>Coordinator: Raw bounded output plus parse/skip/timeout metadata
    Runtime-->>Coordinator: Exit/resource/cleanup result
    Note over Scanner,Snapshot: No target build, package install or custom plugin execution
```

## 6. Finding normalization and deduplication

```mermaid
sequenceDiagram
    participant Scanner
    participant Normalizer
    participant Manifest
    participant Report
    Scanner->>Normalizer: Bounded raw scan artifact
    Normalizer->>Manifest: Check canonical locations, file membership and ranges
    Manifest-->>Normalizer: Valid locations and coverage restrictions
    Normalizer->>Normalizer: Hash stable identity, group duplicates, sort deterministically
    Normalizer->>Report: Normalized findings, occurrences, coverage and failures
    Note over Normalizer,Report: Scanner-only findings remain untriaged
```

## 7. Single-shot triage

```mermaid
sequenceDiagram
    participant Engine
    participant Context
    participant Budget
    participant Provider
    participant Evidence
    Engine->>Context: Fixed finding/span/window policy, redact, reserve output space
    Context-->>Engine: Bounded admissible context
    Engine->>Budget: Reserve and obtain one committed grant
    Budget-->>Provider: Bound call/request-specific grant
    Provider->>Provider: Record consumption then transmit once
    Provider-->>Engine: Bounded structured reply and usage
    Engine->>Budget: Settle known usage or preserve indeterminate bound
    Engine->>Evidence: Validate verdict, citations and support policy
    Evidence-->>Engine: Supported verdict or review/failure
    Note over Engine,Provider: Repair/retry needs another grant within total cap, no tools in single-shot
```

## 8. Agentic investigation

```mermaid
sequenceDiagram
    participant Engine
    participant Provider
    participant Budget
    participant Tools
    loop Until verdict or independent limit
        Engine->>Budget: Reserve/authorize bounded request
        Engine->>Provider: Sanitized context and one-time grant
        Provider-->>Engine: Structured verdict or tool request, usage
        Engine->>Budget: Settle or retain unknown bound
        alt Allowed tool request and capacity remains
            Engine->>Tools: Strict name/arguments/path/turn validation
            Tools-->>Engine: Jailed bounded redacted result or typed denial
            Engine->>Engine: Deterministic context truncation
        else Verdict or stopping condition
            Engine->>Engine: Independent evidence validation or review
        end
    end
    Note over Engine,Tools: Model output cannot change limits, credentials or tool authorization
```

## 9. Evidence validation

```mermaid
sequenceDiagram
    participant Model
    participant Validator
    participant Reader
    participant Checkpoint
    Model->>Validator: Proposed decision and citation IDs/locations
    Validator->>Reader: Manifest membership, content hash, actual line bounds
    Reader-->>Validator: Trusted locations and redacted excerpts
    Validator->>Validator: Remove invalid references, check graph scope and support policy
    alt Inadequate, contradictory or missing support
        Validator->>Validator: Downgrade to needs_review, record invalid/missing counts
    else Support meets policy
        Validator->>Validator: Keep validated decision
    end
    Validator->>Checkpoint: Completed outcome and contributing call IDs
    Note over Reader,Checkpoint: Location validity is distinct from relevance and correctness
```

## 10. Usage authorization and settlement

```mermaid
sequenceDiagram
    participant Engine
    participant Worker
    participant DB
    participant Dispatcher
    Engine->>Worker: reserve(call ID, request digest, worst-case bounds)
    Worker->>DB: TX05 check fence/caps, insert reserved
    DB-->>Worker: Commit reservation
    Worker-->>Engine: Reserved status
    Engine->>Worker: authorize(call ID)
    Worker->>DB: TX05 check current fence/cancel, one-time authorized transition
    DB-->>Worker: Commit
    Worker-->>Dispatcher: One grant (never reissued on replay)
    Dispatcher->>Dispatcher: Durably consume grant before one transmission
    Dispatcher-->>Engine: Reply/usage, or ambiguous timeout
    Engine->>Worker: settle or report ambiguity
    Worker->>DB: TX05 settle idempotently or retain indeterminate reservation
    Note over Engine,DB: Lost ACK may waste a grant, but never grants a second unbudgeted send
```

## 11. Checkpoint recovery

```mermaid
sequenceDiagram
    participant Worker
    participant Runtime
    participant Journal
    participant Checkpoint
    participant Engine
    Worker->>Runtime: Prevent late start, stop exact identity, prove absence
    Worker->>Journal: Reconcile all prior authorized calls
    Journal-->>Worker: Known settlements and retained unknown bounds
    Worker->>Checkpoint: Check completed flag and all pinned identities/digests
    Checkpoint-->>Engine: Compatible completed outcomes only
    Engine->>Engine: Revalidate citations, restart incomplete finding from initial context
    Note over Journal,Checkpoint: Usage is not reset when work is reused or repeated
```

## 12. Worker crash and lease expiry

```mermaid
sequenceDiagram
    participant Old as Old worker/runtime
    participant DB
    participant New as Replacement controller
    participant Runtime
    Old->>DB: Last valid heartbeat/authorization
    Note over Old: Controller dies or loses DB ownership
    New->>DB: Acquire singleton, detect expired lease/current attempt
    New->>DB: TX07 claim fenced cleanup generation
    DB-->>New: Commit cleanup ownership
    New->>Runtime: Prevent late start, bounded stop, inspect exact identities
    Runtime-->>New: Cleanup proof or uncertainty
    alt Absence proven
        New->>DB: TX08 reconcile calls, mark lost, schedule eligible retry
    else Uncertain cleanup
        New->>DB: Retain quarantine, admission unready
    end
    Old-->>DB: Late write rejected by fence
```

## 13. Cancellation versus publication

```mermaid
sequenceDiagram
    participant User
    participant API
    participant DB
    participant Worker
    User->>API: Cancel scan
    API->>DB: TX06 lock job then scan/attempt
    Worker->>DB: TX09 publication uses same locks
    alt Cancel transaction wins
        DB-->>API: Durable cancel intent
        API-->>User: 202 pending cleanup
        DB-->>Worker: Publication forbidden
        Worker->>Worker: Stop new grants, cleanup and reconcile
        Worker->>DB: Finalize cancelled under cleanup fence
    else Publish transaction wins
        DB-->>Worker: Completed report committed
        DB-->>API: Already completed
        API-->>User: 409 completed
    end
```

## 14. Report generation and retrieval

```mermaid
sequenceDiagram
    participant Engine
    participant Files
    participant Worker
    participant DB
    participant API
    Engine->>Files: Assemble/freeze report, durable atomic write
    Engine-->>Worker: Successful exit and final reference
    Worker->>Files: Single constrained bounded read
    Worker->>Worker: Hash/validate same bytes and completion proof
    Worker->>DB: TX09 atomic final rows/manifest/digest
    DB-->>Worker: Commit completed
    API->>DB: Query frozen report document
    DB-->>API: Immutable validated data
    API->>API: JSON/Markdown/SARIF render, ETag actual bytes
    Note over DB,API: Unknown accounting remains visible, manual retention status is separate
```

## 15. Official SastBench execution

```mermaid
sequenceDiagram
    participant Scorer as Official evaluator/scorer
    participant Adapter
    participant Engine
    participant Tools
    Scorer->>Scorer: Group by repository/commit, hold labels outside analyzer
    Scorer->>Adapter: Health then preprocess once per group
    Adapter->>Tools: Qualify exported history-free snapshot/tool boundary
    loop Official admissible to_analyzer payload per finding
        Scorer->>Adapter: Analyze allowed payload only
        Adapter->>Engine: Same core with standalone budget journal
        Engine->>Tools: Authorized bounded reads, no scorer files
        Engine-->>Adapter: Validated verdict or explicit error
        Adapter-->>Scorer: Official prediction mapping and response
    end
    Scorer->>Scorer: Official metrics plus preserved error coverage audit
    Note over Scorer,Tools: No API/UI/PostgreSQL dependency, original bundled smoke follows M6 topology qualification
```

## 16. Evaluation summary import

```mermaid
sequenceDiagram
    actor Operator
    participant Importer
    participant Validator
    participant DB
    participant UI
    Operator->>Importer: Trusted local manifest and bounded summary files
    Importer->>Validator: Schema/digest/count/metric/fingerprint validation
    Validator-->>Importer: Valid summary or rejection
    Importer->>DB: TX12 external key/digest replay and atomic summary insert
    DB-->>Importer: New ID or identical no-op, different digest conflicts
    UI->>DB: Read imported summaries and declared comparison factors
    DB-->>UI: Metrics, undefined reasons and compatibility
    Note over Importer,UI: No arbitrary archive extraction, URL fetch, pickle or inference
```

## State machines

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running: first eligible claim
    queued --> failed: deadline/nonretryable error
    queued --> cancelled: cancellation committed
    running --> running: active / cleanup / bounded retry wait
    running --> completed: atomic validated publication
    running --> failed: cleanup confirmed and terminal error
    running --> cancelled: cancel wins and cleanup confirmed
    completed --> [*]
    failed --> [*]
    cancelled --> [*]
```

```mermaid
stateDiagram-v2
    [*] --> ready
    ready --> leased: active attempt committed
    leased --> cleanup: loss / cancel / failure requires teardown
    leased --> closed: success and completion proof
    cleanup --> cleanup: fenced owner takeover or quarantine
    cleanup --> ready: absence proven and transient retry eligible
    cleanup --> closed: absence proven and terminal outcome
    ready --> closed: queued cancellation / expiry
    closed --> [*]
```

```mermaid
stateDiagram-v2
    [*] --> reserved
    reserved --> authorized: one durable grant
    reserved --> not_dispatched: no grant ever issued and absence proven
    authorized --> settled: validated usage
    authorized --> indeterminate: ambiguous dispatch/result
    indeterminate --> indeterminate: retained bound, retain unresolved bound
    settled --> settled: no new grant
    not_dispatched --> [*]
```

Unknown calls retain their reserved bounds; sophisticated post-completion corrections are deferred. No transition grants another send.

```mermaid
stateDiagram-v2
    [*] --> context_ready
    context_ready --> awaiting_provider: reserved and authorized
    awaiting_provider --> tool_validation: structured tool request
    tool_validation --> bounded_tool_execution: allowed and within limits
    bounded_tool_execution --> context_ready: redacted result and deterministic truncation
    awaiting_provider --> verdict_validation: structured verdict
    verdict_validation --> checkpoint: supported verdict or explicit review
    tool_validation --> review: denied / exhausted
    awaiting_provider --> review: refusal / unrepaired schema / limits
    context_ready --> review: remaining context/budget insufficient
    review --> checkpoint: completed outcome with failure references
    checkpoint --> [*]
```
