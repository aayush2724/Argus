# Argus pre-implementation architecture review

Date: 2026-12-11. Baseline: Revision 5, Git `0755df5476affeb4b3b7be3db2cf153ac60963a0`, plus the existing uncommitted SFTP declaration, VM repair instructions and progress entry. This is a design review, not a runtime security certification. No M1 or further product implementation was performed for this review.

## 1. Assessment and evidence

**Retain the architecture; do not start M1 yet.** Python-first services, a portable engine, PostgreSQL coordination, one execution slot, polling and official evaluation are proportionate to the project. A broker, microservices, a graph database, a JavaScript build system and distributed scheduling would add cost without resolving the current risks. M0's containment, dependency, protocol and evaluation gates remain open.

Reviewed [PLAN](../PLAN.md), [TODO](../TODO.md), all of [PROGRESS](../PROGRESS.md), ADRs [001](ADR-001-hybrid-architecture.md), [002](ADR-002-production-architecture.md), [003](ADR-003-python-first-architecture.md), [ARCHITECTURE](ARCHITECTURE.md), [DATABASE](DATABASE.md), [THREAT_MODEL](THREAT_MODEL.md), [EVALUATION](EVALUATION.md), [DEPENDENCIES](DEPENDENCIES.md), both project manifests/readmes, API/worker/engine entry points, scaffold tests, benchmark helpers, and the VM scripts/runbook. Historical Fedora evidence and current CachyOS/Ubuntu evidence were kept separate. The long [smoke runbook](../benchmarks/SMOKE.md) contains historical procedures; it is not an implemented Ubuntu isolation harness.

| Area | Actual checkpoint | Consequence |
|---|---|---|
| API | Health, static CSS and a Jinja2 page; trusted-host middleware and page CSP | No submission, persistence, origin enforcement for mutations, CSRF or durable readiness implementation exists. Their absence is a future requirement, not evidence of an exploitable current mutation endpoint. |
| Worker / engine | Worker `--check`; Typer `status` | No scheduling, scanner, provider, checkpoint or report implementation. |
| Dependencies / DB / CI | Two manifests; no reviewed `uv.lock`, migrations, Compose definition or CI workflow in the tracked tree | Dependency-backed behavior and PostgreSQL invariants remain unverified. |
| Benchmark | Fixture analyzer, protocol probe, coverage audit and cleanup patch | Mocks demonstrate selected protocol behavior; they do not establish official CLI scoring, live cleanup or isolation. |
| VM | Provisioning marker and host-key pin recorded; first live SFTP attempt failed; repository declaration corrected | Guest repair, successful SFTP, sealing and overlay acceptance remain pending. The original guest checksum was preserved on that attempt. |
| Evaluation | Pinned source/dataset inspection, protocol design and inert evaluator rehearsal | The frozen family split passed (see [PROGRESS](../PROGRESS.md)); the November generator slice remains blocked and is deferred to M8 and no Argus accuracy results exist. The original bundled-analyzer topology qualification and official smoke remain deferred to M6 by the owner-approved D07 amendment (see [ADR-004](ADR-004-execution-contracts.md)). |

ADR-004 records owner-approved decisions; this review is reconciled to that scope. Runtime mechanisms remain unqualified. Tests below are required, not passed unless PROGRESS records evidence.

### Contradictions and ambiguities resolved in the review copy

| Tension in existing summaries or early review details | Proposed resolution / authority |
|---|---|
| A replayable request hash versus resolving a moving branch again | Submitted intent identity is separate from frozen execution identity; same-key replay reads the original first. D01; API_PROTOCOL. |
| “One slot” versus row locks that allow two different jobs to be claimed | Explicit installation ownership plus reconciled runtime slot; DB row locking still tests per-job correctness. D03; DATABASE/LLD. |
| Immutable reports versus late verified charges/excerpt expiration | Frozen historical document plus separately versioned accounting/retention overlays. D04; API_PROTOCOL/FAILURE_ANALYSIS. |
| Sequence replay promises versus only a last-sequence/digest DB field | Stop-and-wait critical controls, immediate replay only, older messages reconcile by stable identity. API_PROTOCOL; no new event-sourcing table. |
| Reserving before authorization versus a formula adding the same bound twice | New reservation adds the bound; later authorization validates the already-counted reservation. Review §7. |
| Model confidence in an original proposal versus a policy-downgraded decision | Proposed null final confidence/reason, original assertion retained privately; adapter qualification remains open. D10. |
| Structural SSH config checks versus the actual first live SFTP failure | Guest still needs the recorded fix and bounded live verification. R15/G01; PROGRESS owns the observed result. |
| Smoke runbook's Fedora “rootless first candidate” / older metadata-prerequisite text versus current VM/provenance progress | Treat historical blocks as environment-scoped evidence, not current CachyOS commands. Prior BusyBox manifest/config verification is metadata only; archive checksum and actual container gate remain absent. PROGRESS owns current status. |
| Valid cited lines versus semantic support or true vulnerability | Deterministic location/structure checks are separate from sampled relevance review and official verdict correctness. EVALUATION. |

### Recommendation discipline

Keep the small stack. Working-tree input, automated retention and sophisticated late accounting corrections are deferred. Qualify runtime invariants before M1.

## 2. Findings and disposition

P0 blocks the named milestone or live operation; P1 is required before the dependent feature ships. References identify the existing design section or code where the gap is visible. A specification below resolves ambiguity; only implementation and test evidence close a finding.

| ID | Priority / gate | Evidence and failure scenario | Required resolution |
|---|---|---|---|
| R01 | P0, M0→M1 | THREAT_MODEL, “Actors and trust zones”; VM verifier: a boot and SSH pin do not prove scanner/tool isolation or evaluator compatibility | Separate credentialed orchestration from no-network data workers; prove mounts, resource limits, no egress and cleanup in both supported topologies (§3, §5, §13). |
| R02 | P0, M1; admission in M4 | Source identity must remain stable across attempts | Accept immutable committed revisions in M1; separate request/execution identities; never recapture missing sealed input. |
| R03 | P0, M4; feasibility in M0 | Launch/cleanup handshake is unproven | Prove single-controller ownership, late-start prevention and cleanup fencing without choosing a mechanism prematurely. |
| R04 | P0, M4 | ARCHITECTURE claim: row locks prevent duplicate claims of one job, not concurrent execution of different jobs | Enforce one controller per installation and quarantine its single slot until all old execution is reconciled (§6). |
| R05 | P0, M2/M4 | ARCHITECTURE accounting; DATABASE usage: acknowledgement loss, automatic SDK retries or repeated reserve messages can cause duplicate unbudgeted dispatch | Distinguish reservation, dispatch authorization and settlement; disable hidden retries; keep every ambiguous reservation charged to the cap (§7). |
| R06 | P0, M4 | DATABASE constraints describe scoped FKs and active attempts without exact cycle, nullable-FK or lock behavior | Specify deferred current-attempt FK, partial uniqueness, transaction guards and real-DB race tests (§8). |
| R07 | P0, M0 contracts; M2/M4 consumers | ARCHITECTURE interfaces: “bounded”, “canonical” and sequence rules are unspecified | Freeze wire limits, canonical hash profile, duplicate/gap behavior, atomic file durability and error semantics (§9). |
| R08 | P0, M2/M4 | Late usage must not mutate immutable reports | Retain unknown bounds conservatively; sophisticated post-completion corrections deferred. |
| R09 | P0, M1/M3 | THREAT_MODEL ingestion/tools: safe Git invocation, path encoding, scanner-controlled excludes and parser resource behavior need concrete policy | Use object-based export, explicit exclusion manifests, bounded tooling, no target execution and pinned local rules (§4–§5). |
| R10 | P0, M2/M3 | PLAN agent loop: a valid citation does not establish relevant evidence; false-positive suppression can also lack support | Validate all citations, retain invalid/missing counts, abstain on inadequate support, and keep no-triage findings distinct (§10). |
| R11 | P0, M0/M6 | EVALUATION + progress: upstream malformed-prediction denominators and scorer/analyzer separation are unverified | Execute official protocol/error fixtures, isolate label-bearing artifacts, freeze family splits and comparison fingerprints (§11). |
| R12 | P1, M4/M5 | API scaffold has no mutations; planned loopback and host checks alone leave browser-origin policy ambiguous | Exact origin/port checks, JSON-only API, form CSRF, restrictive rendering/cache policy and bounded pagination (§12). |
| R13 | P0, M0; P1, M4 release | DEPENDENCIES + missing locks; no tested restore path | Review complete artifacts, separate migration role, verify clean/upgrade/restore and retained snapshot references (§8, §14). |
| R14 | P1, M4/M5 | ARCHITECTURE polling, metrics and DATABASE retention are qualitative | Bound pools, output, disk and retries; distinguish readiness/liveness and establish resource measurements and retention (§14). |
| R15 | P0, unattended M0 VM gate | `benchmarks/vm/argus-m0-verify.sh`, `stop_guest` and SFTP calls: readiness retries are counted but a connected SFTP session can hang; stop uses unbounded `wait` and ignores termination errors | Bound each transfer/SSH operation and the full verification run; require TERM→KILL escalation plus verified exit before cleanup/sealing; preserve failure evidence (§13 G01). Existing interactive-helper behavior is not a production watchdog. |

## 3. High-level design and ownership

```mermaid
flowchart TD
    Browser[Local browser] --> API[FastAPI and Jinja2]
    API --> DB[(PostgreSQL)]
    Worker[Trusted worker and runtime supervisor] --> DB
    Worker --> Engine[Engine coordinator: no database credentials]
    Engine --> Provider[Provider client: sanitized context and scoped credential]
    Engine --> Tools[No-network scanner, indexer and tool processes]
    Tools --> Snapshot[Sealed read-only snapshot]
    Engine --> Artifacts[Private checkpoints and final artifact]
    Worker --> Artifacts
    CLI[CLI or future MCP adapter] --> Engine
    Evaluator[Official scorer: labels stay here] --> Adapter[Independent evaluator adapter]
    Adapter --> Engine
```

Arrows are data/control relationships, not permission to share filesystems or credentials. CLI/evaluator use a local journal instead of PostgreSQL. The diagram describes planned components, not deployed services.

| Component | Owns | Must not own / receive |
|---|---|---|
| Application service layer | Admission, cancellation, publication transactions and validated queries | Scanner execution, raw model transport, arbitrary file browsing |
| Worker and runtime supervisor | Claims, leases, execution handles, cleanup, durable authorization and artifact ingestion | Repository instructions as launch configuration; target code execution |
| Ingestion component | Approved fetch, commit resolution, safe export, snapshot manifest | Provider credentials, evaluator labels; unrestricted user URLs or Git configuration |
| Engine coordinator | Deterministic retrieval, investigation loop, evidence policy, final assembly | DB credentials; Docker socket; unchecked scanner/plugin imports |
| Scanner/index/tool worker | Parsing and read-only navigation of one snapshot | Network, credentials, host home, daemon socket, `.git`, evaluator records |
| Provider client | Adapter encoding, endpoint policy, sanitized requests and normalized usage | Arbitrary tool execution, arbitrary URLs supplied by model, full repository mount |
| Scorer / summary importer | Labels, frozen splits, scoring / validated summary import | Label-bearing fields in analyzer input; inference triggered by dashboard reads |

These are module and process boundaries, not a request for separate network services. Keep existing packages. Proposed modules are `argus_app/services`, `persistence`, `worker`, and engine `snapshot`, `scanner`, `tools`, `providers`, `triage`, `evidence`, `artifacts`; add a module when its milestone needs it. Share contracts as a small pure Python package with checked-in schemas/fixtures, independently installable in each environment. No imports from application into engine. Contract generation is a development action, not runtime code loading. Provider credentials belong only in the provider process; scanner/parser modules never execute inside that process.

## 4. Ingestion, snapshots and identity

1. Registration accepts a configured local root or explicit HTTPS host/repository policy. Resolve local paths against operator-selected roots, reject symlinks and mounts outside policy, and keep source IDs separate from user display names. Network fetch uses a clean environment, private empty Git configuration and explicit transport options; reject local/file/SSH/helper transports, redirects outside the allowlist and access to loopback, link-local or private destinations. The trusted network policy must cover DNS resolution and connection destination, not just a URL string. No credential helper inheritance.
2. Read committed inputs from Git objects in an isolated ingestion process, without checkout filters, hooks, submodules, LFS helpers or repository config execution. Disable replace-object interpretation and inherited Git object/config paths. Reject gitlinks and unsupported entry types. Explicitly report unsupported input; never pretend an omitted dependency was scanned. Git configuration has multiple scopes and environment overrides, so disabling hooks alone is insufficient. [Git configuration reference](https://git-scm.com/docs/git-config)
3. Initial scans require a full immutable commit ID; symbolic revisions are deferred. Keep two identities: `request_hash` hashes the normalized submitted intent (including original source selector, requested profile/config and explicit caps); `execution_digest` hashes the frozen resolved source/configuration. Replaying a committed idempotency key compares the submitted intent first and does not re-resolve the profile. Recheck the key under the admission lock after preparation so concurrent same-intent submissions converge even if source bytes changed meanwhile. A new commit requires a new scan. A different submitted selector/config on the same key is a conflict. If an admitted pinned commit is unavailable before its first export, fail `source_unavailable`; do not switch to current HEAD.
4. Working-tree input is deferred. Initial scans accept only full immutable committed revisions; full HTTP idempotency is M4.
5. Export regular files into a newly created private directory using constrained opens and no link following. Reject traversal, absolute/reserved paths, `.git` components including case aliases, special files, ambiguous separators, NUL/control characters, invalid UTF-8 paths and path collisions under the supported profile. Do not rewrite source bytes or silently normalize distinct names into one path. List exclusions for binary/oversized files and unsupported encodings; a disallowed unsafe entry rejects export. Preserve raw source line boundaries for citations.
6. Freeze file content hashes, byte lengths, admitted paths, exclusions, source commit, export-policy version and complete snapshot digest. Create read-only mounts for consumers; mode bits alone do not establish immutability against the producing process. Hash before publication, sync files and directory entries, and atomically publish the snapshot manifest. Persist the selected digest exactly once under the current attempt fence before scanner work. Across retries, missing/corrupt sealed input is terminal, not a fresh export.
7. A finding key hashes a domain tag/version, snapshot digest, scanner/rules/config identity, rule ID and canonical primary/secondary location identity. Title, severity, model answer and generated UUID do not determine it. Normalize order and deduplicate identical identities, retaining occurrence metadata. A benchmark uses an adapter-local opaque key; never derive analyzer-visible identifiers from labels or outer finding IDs. Persist all identity versions in manifests.

A read-only exported tree is the analyzer input. Commit objects, source remotes, parent history, labels, split manifests and original evaluator IDs remain outside the data workers. M0 must verify the upstream worktree's reachable history independently; hiding `.git` from a prompt is insufficient.

## 5. Containment and deterministic scanner/tool behavior

The current VM is the M0 benchmark candidate. Its success would establish only its tested boundary. Product containment on CachyOS and nested/sidecar tool containment under the official evaluator each need their own canary evidence. Do not grant a benchmark analyzer the Docker socket as a shortcut to launching isolated tools. Prefer trusted outer orchestration that creates the tool worker; if upstream topology prevents that, M0 must qualify an alternative OS sandbox or report the integration blocked.

Use a pinned runtime profile: unprivileged identity, read-only root and snapshot, no network device/uplink for data workers, no host sockets or credentials, dropped capabilities, no-new-privileges, private bounded scratch, CPU/memory/PID/wall-time bounds and output quotas. Verify effective settings, actual namespace/mount/cgroup state and local denial canaries; a failed connection to a public address is not proof of isolation. The provider process gets only bounded sanitized messages and configured connectivity. Ollama is a configured local endpoint reachable by that client, never by tools; endpoint identity and no fallback remain explicit. No analysis child may escape its supervised resource boundary.

Semgrep runs the pinned community/offline mode with explicit local rules, no registry/auto config, disabled telemetry/version checks and a manifest of effective scanner options, ignore behavior and parse failures. Command flags must be tested against the selected binary; environment flags are defense in depth, not network containment. Scanner timeout, incomplete parsing and skipped files produce coverage/failure metadata; they are not a clean scan. Semgrep's CLI exposes metrics and configuration controls; verify the pinned invocation rather than relying on defaults. [Official CLI reference](https://docs.semgrep.dev/cli-reference)

Never load repository Python modules, parser plugins, custom scanner executables or project tests. Tree-sitter grammars come from reviewed pinned packages. Index only allowed files once per snapshot/grammar digest in bounded scratch; no dynamic grammar compilation. JS/TS/Python symbol lookup reports exact, heuristic, ambiguous or unavailable resolution. A syntactic caller match is not a proven runtime edge. Other languages use bounded file tools; record coverage instead of silently claiming equivalent analysis.

Tool schemas contain no shell, executable or URL fields. File reads use relative manifest paths, one-based inclusive lines and byte/result caps. `grep` begins as bounded literal search; regex support requires a separately bounded implementation. Sort paths/matches deterministically and return `truncated` plus counts. Unknown tools, surplus arguments, invalid ranges and paths not in the snapshot are rejected. Tool errors consume tool-turn/time/output budgets, so an adversary cannot get unlimited work through invalid calls.

Redact every outbound sink, including initial context, file results, filenames when necessary, provider error bodies, tool summaries, logs and artifacts. Keep line-number mapping stable when replacing secrets. A path or binary that cannot be safely disclosed is unavailable to a remote profile and produces an explicit limitation. Redaction does not make arbitrary private code safe for upload: require repository-specific remote opt-in, record its policy version, and block rather than fall back when permission is missing or revoked before a new dispatch.

## 6. Scheduling, launch and recovery protocol

### 6.1 Concurrency and time

Use short `READ COMMITTED` transactions and explicit locks. Queue admission takes a fixed installation-scoped transaction advisory lock, then the repository row for archival/submission serialization; it does not acquire these after a job lock. Existing-job operations lock job → scan → attempt, then usage rows in stable call-ID order. Archival locks only its repository row; it never walks/locks active jobs in that transaction. No file, HTTP, model, process-wait or remote logging operation runs while these locks are held.

The queue cap counts all nonterminal scans, including retry wait and cleanup quarantine. Replay of an existing matching request bypasses admission/worker-health checks, including an archived repository. Fresh requests require an active repository and bounded worker readiness. A full queue returns 429; unhealthy/quarantined controller returns 503. The unique repository/key constraint is the final defense against duplicate admission. API response loss is recovered by replaying the same key.

Enforce a single installation controller through a mechanism qualified in M0. On ownership loss stop launch/dispatch. A replacement reconciles every nonclosed job and runtime identity and verifies no unowned old execution before accepting work. A dedicated session advisory lock is a candidate, not an accepted mechanism. Row-lock competition tests still use two connections, but do not imply multiple production slots. Advisory locks are cooperative and session locks last until release/session end; they are not an OS process fence. [PostgreSQL locking](https://www.postgresql.org/docs/18/explicit-locking.html)

After acquiring row locks, sample DB `clock_timestamp()` for lease/deadline guards; never use a transaction-start timestamp captured before a blocking lock. Guard at the final mutation/publication statement too. Use monotonic process time for local elapsed/request/runtime deadlines; store UTC DB times for cross-process decisions. Lease validity authorizes a bounded transaction, not a promise that physical commit occurs before a wall-clock instant. Locks serialize cancellation/recovery against that transaction. `now()` is transaction-start time, whereas `clock_timestamp()` tracks current time. [PostgreSQL time functions](https://www.postgresql.org/docs/18/functions-datetime.html)

### 6.2 Claim, spawn and cleanup

Claim the oldest ready job with `FOR UPDATE OF scan_jobs SKIP LOCKED LIMIT 1`, then its scan. Recheck cancellation, readiness, deadline, remaining budget, reconciled cleanup and ordinal cap. Close an expired/cancelled job without spawning. Otherwise insert its attempt, set the current pointer, record the execution identity and lease, and commit. The current pointer and lease are authoritative; owner strings or PIDs alone are not fencing tokens.

The runtime adapter must implement `prepare(identity)`, `start(identity)`, `inspect(identity)` and `stop_and_wait(identity)`. For the first Linux product implementation, use a fixed trusted service/container definition with a unique attempt UUID, runtime incarnation/boot identity and a hard runtime limit. A service cgroup owns non-container descendants; trusted supervision must also stop its exact container IDs because daemon-created containers may not be in that cgroup. Do not accept arbitrary unit properties or Compose definitions from a repository. Whole-group kill semantics are available through systemd, but discovery and fencing still require Argus tests. [systemd kill procedure](https://www.freedesktop.org/software/systemd/man/latest/systemd.kill.html)

The runtime mechanism must prevent delayed starts after cleanup, fence stale attempts, and prove absence before slot reuse. The exact mechanism remains open pending M0 feasibility. Labels and PIDs alone are insufficient.

Heartbeat at an initial 10 seconds, lease 45 seconds, with independent bounds on individual operations and engine runtime. Supervision stays responsive during long model calls by polling/subprocess I/O, without sharing a DB session across threads. A valid in-flight operation within its timeout is healthy even when it emits no findings; a blocked event loop, unread pipe or missed control acknowledgement is not. On lease loss/DB uncertainty stop new authorization immediately; request shutdown, then force termination under the independent runtime deadline. Already authorized remote calls may complete and be charged.

Recovery claims a unique cleanup owner plus monotonically increasing generation and expiry under the job lock. Every cleanup state write checks all three. It prevents late start through the qualified mechanism, stops known service/container identities, verifies absence and reconciles durable call/checkpoint records. Only then mark the attempt lost and schedule a retry or terminal state. Cleanup uncertainty quarantines the entire single slot and makes admission unready; expiry of the cleanup lease grants another reconciler the right to continue, not proof of successful teardown.

Retry only known transient operational failures, with at most three attempts total, initial bounded exponential backoff/jitter, original scan deadline and original remaining budgets. Bad schemas, invalid inputs, failed containment and resource/budget exhaustion are terminal. Do not retry malformed provider output as a whole scan to evade a per-finding repair cap. Cancellation and timeout use the same cleanup path; terminal public state follows confirmed cleanup. A shutdown stops claims, drains for a bounded window and reconciles interrupted work. After a reboot all runtime handles must be checked against the new boot identity.

### 6.3 Publication and cancellation

Validate the exact bounded artifact outside DB locks, then lock job/scan/attempt and recheck identity, cancellation, lease, runtime completion and report digest. Bulk insert a bounded final report and close the job in one transaction. No public finding rows exist before this transaction. A successful report replay has the same digest and performs no writes; a different digest conflicts. A DB commit whose response was lost is resolved by reading stored state/digest, never by rerunning the model.

Cancellation locks the same rows. If it commits first, publication is forbidden and no later authorization is issued. If publication commits first, cancel returns 409 for the completed run. A grant already committed before cancellation may race its network send; it remains budgeted/indeterminate as appropriate. Do not claim instantaneous revocation of a provider request. Queued and reconciled retry-wait jobs cancel synchronously; active jobs return 202 until cleanup. No terminal state is rewritten for retry; manual rerun is a new scan/key.

## 7. Provider dispatch, budgets and accounting

| Call state | Meaning | Allowed next state |
|---|---|---|
| `reserved` | Durable bound committed; no dispatch grant issued | `authorized`, or controller-confirmed `not_dispatched` |
| `authorized` | One grant consumed for a specific attempt/call/request digest | `settled` or `indeterminate` |
| `settled` | Validated usage record with immutable settlement | Terminal; no second grant |
| `indeterminate` | Dispatch/charge may have happened; bound remains consumed | Retain bound; post-completion correction machinery deferred |
| `not_dispatched` | Runtime absence and grant history prove no send was authorized | Terminal; no reused call ID |

The engine emits `reserve(call_id, finding_key, request_digest, limits, price_profile_digest)` and waits for a committed response. Authorization is a separate durable transition checked against the current attempt, cancellation and deadline. Duplicate reserve returns state; duplicate authorization never issues a second grant. The dispatcher records consumption before sending and sends at most once per call ID. A crash or lost authorization response burns that grant/bound conservatively; a retry uses a new ID and reservation. No protocol can atomically commit a local transaction and an external provider request. Disable SDK/HTTP automatic retries or route each actual transmission, including JSON repair, through this protocol. Streaming chunks share one call; reopening a stream is a new call.

Under the job/scan lock, create a new reservation only if each budget dimension satisfies:

`settled_consumption + unresolved_reserved_bounds + proposed_bound <= configured_cap`.

An exact reserve replay adds nothing. Authorization checks the existing bound and current fence/cancellation/deadline; it does **not** add `proposed_bound` a second time. Transferring a known settled call out of unresolved bounds and into actual consumption is one atomic transition, not double accounting.

Apply this to money, input/output tokens and request count across all attempts, and to finding-local totals. Keep tool-turn, tool-output, wall-clock and disk limits as additional independent caps. A bound includes maximum allowed input and output, uncached worst-case rates and any documented billable reasoning/tool categories. If a provider cannot expose/enforce a defensible upper bound, it cannot qualify for a strict monetary-cap profile. Pricing is a dated estimate, not a guarantee against a provider changing its bill. Default $0 profiles allow only local/fixture or verified no-charge service; paid keys must not silently rescue a free-tier failure.

Use exact decimal currency amounts with explicit currency and price-profile digest. Unknown usage/cost is null with a reason and retained reserved bound, never zero. Out-of-range usage, contradictory settlements or actual cost above its reservation are accounting incidents: stop further dispatch, retain evidence and surface the overrun. Never discard an observed charge to satisfy a budget assertion. Retry hints must fit the remaining deadline; cancellation interrupts backoff. Resolve model identity/capabilities before experiment freeze and never change provider/model/mode silently.

The final report freezes accounting as known at publication. Unknown calls retain their conservative reserved bounds. Sophisticated late corrections are deferred.

Standalone CLI/evaluator use a private single-writer journal with the same states and budget rules. Acquire an exclusive run lock, fsync intent/grant before send, and refuse concurrent resume. Truncated or contradictory journal tails require reconciliation/fail closed, not automatic deletion. Resume only the exact pinned run configuration; DB independence does not weaken accounting requirements.

## 8. Database low-level design

Keep existing domain tables with execution/cleanup fencing and call states. Snapshots live in private per-scan directories with controlled manual retention; no snapshot registry or correction table is part of the initial design. Use separate migration/runtime roles; engine receives neither.

| Invariant | Enforcement |
|---|---|
| Exactly one job per admitted scan | `scan_jobs.scan_id` PK/FK; insert both records in one service transaction |
| Same request/key returns same scan | Non-null bounded key; `UNIQUE(repository_id, idempotency_key)`; stored submitted intent and request hash; separately frozen resolved execution digest |
| Attempt belongs to current job | `UNIQUE(scan_id, id)` on attempts; composite `(scan_id,current_attempt_id)` FK from jobs, nullable only before claim/after cleanup; default MATCH SIMPLE with explicit disposition checks |
| Circular job/attempt FK is insertable | Create job with null pointer, then attempt, then pointer; declare scoped current-attempt FK deferrable initially deferred for transaction-local transitions; never leave an invalid committed pointer |
| One active attempt per scan | Partial unique index on `scan_attempts(scan_id)` where outcome is active; clear outcome under job lock before creating the next attempt |
| No cross-scan evidence or accounting | Composite scoped FKs for attempt/finding IDs; optional finding ID may be null before publication, but non-null always matches scan and stable finding key |
| No invalid public totals | Nonnegative bounded counts; enums/checks; completed iff final digest and completion timestamp exist; all terminal states have terminal timestamp; cross-row totals checked in service transaction |
| No NaN/infinite money or scores | Finite validation plus explicit SQL numeric exclusions and range checks; fixed precision/scale and maximum values |
| No stale write | Lock job→scan→attempt, current-attempt/owner/lease/cancel guards and affected-row assertions; cleanup uses its fenced path |
| No deletion of active snapshot | Controlled manual retention with exclusive coordination; refuse deletion while active/recoverable work references it |
| No inconsistent call replay | Scoped call PK and unique stable event keys; canonical payload digest equality on replay; insert/settle conflicts are failures |

PostgreSQL numeric types can represent NaN; a nonnegative check alone is insufficient. Keep finite upper bounds and explicit exclusions. [PostgreSQL numeric types](https://www.postgresql.org/docs/18/datatype-numeric.html)

Persist request/snapshot/config and canonical report manifests as immutable versioned data. JSONB holds bounded flexible metadata, not scheduling predicates or the only copy of a relational identity. Use a single report transaction only within the explicit report limit; if real workloads exceed it, design staged transactional promotion separately rather than quietly publishing partial rows.

Exact column/index/query definitions are authoritative in [DATABASE](DATABASE.md#indexes-and-expected-reads). Unique constraints supply indexes; scoped FK-side indexes and cursor order need real query-plan tests. Do not add every filter permutation without measured need.

Use synchronous SQLAlchemy sessions in short service calls and worker operations initially. Do not perform blocking DB calls directly in async event-loop routes. Each concurrent request/heartbeat gets its own session; never share sessions across threads/tasks. Keep explicit transaction boundaries and rollback on failure. SQLAlchemy documents session-per-thread/task ownership. [Session basics](https://docs.sqlalchemy.org/en/20/orm/session_basics.html)

M0 selects and pins a supported PostgreSQL image/version after dependency review. M4 verifies fresh migration, preceding shipped-schema upgrade, migration lock contention and wrong-schema startup refusal against that exact DB. Pause admission/worker for local migrations; restore a backup in a separate test database before treating it as recoverable. No SQLite substitute for row-lock or isolation tests.

## 9. Wire contracts, artifacts and integrity

### 9.1 Contract profile

The first shared-contract package owns strict Pydantic models, exported JSON Schema and valid/invalid golden fixtures. The application and engine pin the same contract version but remain separate installable environments. Until the locks and schemas exist, none of these interfaces is implemented. Reject unknown fields and coercions at privileged boundaries; parse byte limits before JSON/schema processing, then bound nesting, strings and collection sizes. Reject duplicate object keys, nonfinite values and unsupported major versions. Version 1 initially accepts only its exact declared schema revision; add minor-version compatibility only with explicit fixtures.

The authoritative proposed canonical serialization/hash definition, field shapes, framing and compatibility rules are in [API_PROTOCOL](API_PROTOCOL.md#canonical-bytes-fixtures-and-compatibility). M0 must freeze golden vectors for Unicode, decimals, nulls, ordering and rejected malformed inputs before consumers implement it. Hashing is identity, not proof of trustworthy content.

Minimum documents: submitted intent; resolved scan configuration; attempt execution request; source/snapshot manifest; finding/location; tool request/result; model request/usage; reservation/authorization/settlement; checkpoint; final report; evaluation manifest/metric; failure event. Each has version, bounded IDs and parent scope, timestamp where meaningful, plus stable record key or sequence. The idempotency `request_hash` covers normalized submitted intent and excludes idempotency key, request ID and trace ID. The separate `execution_digest` covers resolved commit or sealed snapshot, profile/policy versions, rules/retrieval, generation settings and caps. For a committed source whose export happens after admission, store the resolved commit/config identity first, then freeze the full execution digest when sealing completes before analysis. Trace context is untrusted bounded metadata and never authorizes an action.

The common attempt-event envelope has `schema_version`, `type`, UUID `scan_id`/`attempt_id`, positive integer `seq`, UTC `emitted_at`, and a strictly typed `payload`; its digest covers all these fields. A control response also has `correlation_id` referring to the request's stable event key. Tool calls carry a fixed tool-name enum and per-tool arguments; provider messages are structured content and never an executable command or a raw protocol frame. API errors contain `code`, safe `message`, `request_id` and optional field names, never rejected secret values or stack traces.

Planned CLI/engine exit codes: 0 valid complete report, 2 invalid input, 3 unsupported contract/runtime/capability, 4 scan-wide policy/budget exhaustion, 5 transient operational failure, 6 invalid protocol/artifact, 130 cancellation. The supervisor records timeout/termination separately (124 when exposed by the launcher). Finding-local budget/schema/refusal failures may appear inside a valid completed report; they do not automatically turn every scan into exit 4/6. Exit status without a valid artifact never constitutes success.

### 9.2 IPC and backpressure

Stdout is engine protocol NDJSON only; stderr is bounded sanitized diagnostics. Stdin carries acknowledgements/control. The dedicated reader continuously drains both output streams; DB/HTTP operations may not block pipe draining. Bounded queues exert backpressure and terminate a nonresponsive child when full beyond its deadline; never silently drop accounting/control records. Progress snapshots may be coalesced explicitly. A bad line, oversized frame, unknown type, identity mismatch or EOF mid-record is protocol failure.

Engine events have monotonically increasing attempt-local sequence numbers and digest. Critical controls use stop-and-wait acknowledgement with one writer; only the immediately preceding identical frame is a stream replay no-op. Older frames reconcile through stable ledger/event identities rather than being blindly accepted; gaps/conflicting frames fail. This allows the last-sequence/digest DB design without an unnecessary event-sourcing table. Coalesced progress declares its range; accounting/control events are never coalesced. [Authoritative IPC rules](API_PROTOCOL.md#engine-request-and-ipc)

### 9.3 Artifact lifecycle

Write under private attempt roots with fixed filenames and no symlink following. Checkpoints bind stable finding key, snapshot/config/prompt/provider/model/retrieval/contract versions, completed verdict, provenance and contributing call IDs. A later attempt may reuse only a completed validated checkpoint from a cleaned/reconciled attempt with compatible pinned identity; it revalidates citations against the same snapshot. Reuse is counted separately from newly investigated work. No partial conversation is a verdict.

Write a bounded temporary file, flush/fsync it, atomically rename on the same filesystem and fsync the parent directory before declaring it durable. The journal and its referenced artifacts must both be durable; rename alone is not the entire crash-durability protocol. The worker opens the final artifact once with constrained access, checks regular-file identity/size, reads its bounded bytes and computes digest/validation from those same bytes. Do not hash one pathname and later reopen it for parsing. Untrusted writers must be stopped or excluded before ingestion. Validate unique findings, all references, totals, snapshot/attempt identity and exit success.

Keep the immutable report independent of live status/accounting overlays. Evidence excerpt expiry is displayed by the evidence endpoint as current retention metadata; it does not rewrite a historical report. Report JSON, Markdown and SARIF derive from the same frozen validated document. SARIF gets relative safe URIs, no host paths, a pinned schema version, and explicit scan/tool errors. Diagnostic/control output never contaminates CLI JSON or future MCP stdout.

## 10. ML loop and evidence design

Use typed provider capabilities: native tools, supported JSON/schema modes, seed behavior, resolved model version, input/output limits, usage categories, cache behavior and retry policy. Unknown is distinct from unsupported. Capability negotiation fails before inference if a requested experimental mode cannot run. Initial context is deterministic, bounded, and reserves output space; native context/token counters are checked when available, otherwise a conservative estimate/profile qualification is required.

State machine per finding: `context_ready → awaiting_provider → tool_validation → bounded_tool_execution → awaiting_provider`, ending in `verdict_validation → checkpoint`, or a typed finding failure/review state. Both single-shot and tool-loop use the same admissible payload, verdict schema, evidence rules and redaction. Tool-loop starts with at most eight investigation turns; every retry, repair and invalid tool attempt consumes the relevant independent limits. Parallel provider calls are deferred on the initial host. Deterministic truncation and retrieval-policy identity are recorded; no hidden provider fallback.

Evidence records one-based inclusive lines, snapshot digest, file content hash, role and stable citation ID. Validate path membership and actual line boundaries; excerpts come from the trusted snapshot reader, not copied model text. All referenced graph nodes must exist; inferred edges retain provenance and cannot be upgraded to observed merely because endpoints are valid. Unsupported/binary/excluded files cannot produce validated citations.

Use `true_positive`, `false_positive`, `needs_review` only for triaged findings; scanner-only findings have an explicit untriaged disposition and no fabricated verdict/confidence. A proposed positive without valid supporting evidence becomes review. Suppression also requires claimed supporting evidence; inadequate/contradictory support warrants review. Deterministic validation establishes location/reference/structural policy, not semantic relevance or exploitability: relevance remains a separately assessed research quantity. Record original proposed decision/confidence privately for analysis and surface the validated decision. Accepted D10: if validation changes the decision, final `decision_confidence` is null with a reason rather than relabeling confidence in the original proposal; ordinary schema/refusal failures may have no verdict at all. Qualify the official adapter's missing-confidence behavior instead of inventing scores. Summary is at most 80 words under a fixed Unicode-whitespace token-count policy. `positive_score` is optional ranking information captured before abstention mapping, not inferred from confidence or treated as calibrated probability.

A completed scan means the bounded report was published, not that all files were parsed, all findings triaged or all verdicts correct. Include coverage, per-finding failures and skipped-input counts. Product filters are recorded policy; benchmark adapters bypass those filters and use only official admissible inputs. Security failures terminate the run; ordinary provider refusal/schema exhaustion can produce a review/failure record without pretending it is a confident verdict. Measure citation validity, relevance, verdict accuracy, injection flips, cost and latency separately.

## 11. Official evaluator, splits and research integrity

Retain the pinned upstream evaluator and dataset identities recorded in PROGRESS. Do not replace the official scorer with the local coverage helper. Later official CLI integration must exercise actual CLI grouping, `/health`, one preprocess per repository/commit group, payload parity, valid/missing/malformed/unknown predictions, HTTP errors and timeouts, and compare official success/error denominators with an all-input audit. M0 accepts the verified pinned-task compatibility smoke and inert evaluator rehearsal under the owner-approved G03 alignment. Under the owner-approved D07 amendment, the original bundled-agent topology and five-finding smoke are M6 gates, with security qualification before any official execution. Any cleanup patch or fixture-agent substitution is disclosed in the run manifest.

The scorer owns labels, canonical family mapping, split assignment and result joins. The adapter receives only the official `to_analyzer` projection and permitted tree. Opaque correlation mappings stay outside model/tool-visible files. No rule-text recovery, future commits, severity-based effort, source-class hints or external CVE lookup. Run a metadata canary, history visibility probe and payload-only leakage probe. Generator network acquisition is a separate trusted stage; freeze the generated slice, prerequisites, failures, provenance and checksums before analysis goes offline.

Repository-family split considers URL aliases, forks and overlapping commits; freeze seed, assignments and dataset hashes in M0. About 150 dev findings and the larger research targets remain resource-dependent, not promised run sizes. Freeze prompts, retrieval, limits, model identity, abstention mapping, error inclusion, bootstrap unit/count/seed, degenerate metrics and matching tolerance before held-out scoring. An unknown model cutoff permits only contamination-unverified recent-slice reporting. Provider/model changes create a new configuration/run identity.

The comparison fingerprint separates controlled protocol invariants (dataset/split, inclusion, evaluator, evidence/scoring policy) from declared factors (model, tool mode, retrieval, budget). A deliberate ablation factor may differ without making the experiment unusable; an undeclared confound disables ranking. Compare the common scored set and disclose missingness. Include latency and local compute when monetary costs are zero; never claim the 30% cost gate passed on undefined or incomparable cost. Keep the existing uncertainty and negative-result publication rules.

Evaluation import is a trusted local command accepting a bounded manifest and metric document, not a dashboard URL fetcher. Validate external key/digest replay, sample counts, units, undefined reasons, CI bounds and protocol fingerprint. Never deserialize Python pickles or extract arbitrary archives to import a summary. API/UI renders imported data only; raw labels and private artifacts stay outside the application database.

## 12. API and dashboard contract

Retain the REST paths and public states in ARCHITECTURE. JSON mutations require `application/json`, bounded body, typed IDs, strict fields and explicit idempotency key header on submission. Errors use stable code, safe message and request ID; normalize validation to 400 and distinguish 409 conflict, 413 size, 415 type, 429 queue and 503 readiness. Browser-origin mutations must match the configured scheme/host/port exactly; reject `null`, foreign and malformed Origin. Nonbrowser clients may omit Origin with JSON-only mutations and no permissive CORS. Treat unexpected Fetch Metadata cross-site requests as rejected. Do not trust forwarded headers from arbitrary clients.

Bind loopback, enforce configured Host/port and keep the application single-user. This is not authentication against hostile local software or a malicious browser extension; exposing the listener beyond loopback requires a separate authentication/TLS design. Reads must not mutate durable execution or invoke models. Make readiness distinct from liveness: current `/api/health` is liveness only. Admission checks schema/DB/controller/quarantine readiness; read-only history may remain usable while the worker is unavailable.

HTML forms use a signed per-browser CSRF session/token, HttpOnly/SameSite cookie, exact origin checks and the same application transaction services. Never render repository/model HTML as trusted markup. Escape text, restrict link schemes, strip terminal controls in CLI output, render Markdown without raw HTML and avoid `hx-*` attributes generated from untrusted content. Evidence endpoints accept finding/citation IDs, not filesystem paths.

Serve pinned HTMX with `allowEval=false`, `allowScriptTags=false`, `selfRequestsOnly=true`, `historyCacheSize=0`, and disable injected indicator styles when the CSP excludes inline CSS. Add local `script-src`/`connect-src` deliberately when HTMX ships; the current scaffold CSP intentionally blocks scripts and AJAX. Keep framing/base/form restrictions and use `nosniff`, a restrictive referrer policy and `Cache-Control: no-store` on sensitive HTML/API/fragments. HTMX documents these security/history controls. [HTMX documentation](https://htmx.org/docs/)

History uses bounded keyset pagination by `(created_at,id)`, findings by stable per-scan ordering, and scoped validated cursors bound to filters. A cursor is not authorization. Reports are unavailable until atomic completion; empty/failed/cancelled states render explicitly. Poll initially every two seconds, back off to ten seconds, pause hidden tabs, stop on terminal state and cap concurrent requests. Accessible labels, keyboard navigation, focus preservation and non-color-only statuses are M5 acceptance requirements. No WebSocket/SSE dependency is needed.

## 13. Acceptance matrix and milestone handoffs

Tests should exercise observable invariants and failure points, not mirror implementation details. Use inert repositories, fake providers and separate PostgreSQL/runtime fixtures. Retain run IDs and exact configuration for each live gate.

| Gate | Milestone | Required evidence / fault injection | Closes |
|---|---|---|---|
| G01 | M0 before M1 | Repair guest; bounded pinned SFTP round trip; shell/forward denial; timeout/failed-stop injection and verified VM exit before sealing; unchanged candidate bytes; sealed base and correct backing chain | R15 and VM preparation, prerequisite to R01 |
| G02 | M0 before M1 | Verified BusyBox bytes; Ubuntu no-network container, UID/mount/cgroup/credential canaries, limits and teardown; independently qualify the intended product runtime before it executes untrusted inputs | R01 containment feasibility; not automatic product/evaluator equivalence |
| G03 | M0 feasibility passed. Official CLI in M2/M6 | M0 verified pinned-task protocol, payload and failure behavior plus the inert evaluator tool boundary and scoped teardown. Qualify the Argus adapter and verify actual official CLI integration in M2. In M6 qualify the original bundled-analyzer topology before its five-finding official smoke. The bundle remains quarantined. | R01/R11 integration feasibility |
| G04 | M0 split passed. November feasibility in M8 | Preserve the seeded repository-family split and held-out separation. Complete the November reproduction with dependency, rule, provenance, checksum and isolation prerequisites before recent-slice claims. Keep non-equivalent output outside official scoring and the frozen held-out split. | R11 data prerequisites |
| G05 | M0 before M1 | Reviewed locks/artifacts, Python-only setup, lint/type/test CI, strict shared-schema/golden fixtures, trace propagation and PostgreSQL readiness scaffold; no paid calls | R07/R13 foundation |
| G06 | M0 probe; M4 full suite | Crash before/after runtime registration/start/grant; delayed spawn during cleanup; reboot handle; replacement controller; unknown child quarantines slot | R03/R04 |
| G07 | M1 | Immutable commit unavailable, symbolic revision rejection, symlink/race/reserved-path/huge tree fixtures; same sealed snapshot across retry; scanner failures/coverage, deterministic IDs and SARIF round trip | R02/R09 |
| G08 | M2 | Lost reserve/grant/settlement ACK; hidden retry disabled; refusal/repair/backoff cancellation; unknown tokens/pricing; cap equality/overflow; single-writer journal recovery | R05/R07 |
| G09 | M2/M3 | Invalid/missing/irrelevant citations; false-positive suppression without support; prompt injection; tool path/size/time bounds; unsupported symbol languages and provider capabilities | R10/R09 |
| G10 | M4, real PostgreSQL | Duplicate enqueue at cap, archive race, two claimers, singleton recovery, expired lease after lock wait, cleanup-owner takeover, cancel vs publish, full rollback on bad report | R04/R06 |
| G11 | M4 | Crash before/after final commit; corrupt/symlink/replaced report; sequence conflict/overflow/dead pipes; late call settlement leaves frozen report unchanged; checkpoint compatibility | R07/R08 |
| G12 | M4/M5 | Host/origin/media/CSRF fixtures; hostile text/links/filenames; no-store fragments; keyset pagination under inserts; accessible launch/cancel/evidence browser flow | R12 |
| G13 | M4 release | Fresh/upgrade/restore schema, disk/inode full, DB outage/reconnect, stale runtime identities, manual retention versus active-reference race, clean shutdown; measured host resource profile | R13/R14 |
| G14 | M6/M7/M8 | Fixed 20-dev replay, frozen matched recipes, all-input errors/abstentions, seed/cluster bootstrap edge cases, incompatible import rejection, supported MCP client/jail/stdio smoke, artifact replay | R11 and integration/research release |

G06's small launch feasibility probe is part of M0; durable backend implementation and its full fault suite remain M4. This resolves the apparent dependency on a worker that does not yet exist. G07 likewise elaborates M1 tests without authorizing M1 before G01–G05 and the feasibility probe. No checkbox is satisfied merely by this review.

## 14. Performance, operations and maintenance

Initial profile targets one local worker slot and one provider request at a time. The 3 GiB VM setting in the existing helper is a provisioning choice, not proof that the host can concurrently run PostgreSQL, scanners and Ollama. Measure peak RSS/cgroup memory, scratch bytes/inodes, queue latency, DB lock wait, tool/scan/model latency and p50/p95 end-to-end time on representative inert fixtures. Measure the owner-reported 16 GB host and separate acquisition, scanning and local-model phases when needed. Resource exhaustion is a reported failure, never a reason to disable containment.

The complete [proposed capacity profile](CAPACITY_OPERATIONS.md#proposed-initial-limits) is the authoritative numerical source, including scanner resources, provider calls/tokens, deadlines, queue/pipes/DB and disk bounds. These are assumptions, not performance claims. Freeze effective values during G05; tune only through versioned profiles after measurements. Never raise a cap silently mid-run.

Use structured redacted logs with scan/attempt/finding correlation, stable failure codes and trace links. Avoid IDs, prompts or paths as metric labels. Track reserved, settled and indeterminate accounting separately; emit queue/claim/recovery/quarantine counts and durations. Provider failures and invalid evidence have distinct denominators. Logs/telemetry must be bounded and local by default; do not export repository snippets through tracing. An independent watchdog handles a wedged controller; a heartbeat emitted by the same blocked loop is insufficient evidence of health.

Active scans, unresolved calls and resumable checkpoints protect their private per-scan snapshots. Use controlled manual retention with exclusive coordination and reference checks; automated registry and garbage collection are deferred.

Back up PostgreSQL and referenced immutable manifests/snapshots with a consistent inventory and checksums. Verify restore into a separate database/directory, including report digests, replayable keys and reconciliation of runtime identities; never resume authorized calls automatically from an old backup. After restore mark execution unready until every formerly active attempt and call is reconciled. Migration, runtime, contract and report versions remain independent. Pin dependencies, scanner/rules/grammar/image digests, licenses and asset checksums; broad manifest version ranges are acceptable only when reviewed lockfiles govern execution.

Keep CI credential-free for untrusted changes, using inert fixtures/replay and least permissions; do not grant pull-request code privileged daemon access or provider keys. A separate explicitly provisioned runner performs runtime tests. Static scaffold allowlist tests must be deliberately updated as legitimate imports grow; they do not substitute for runtime behavior/security checks. Add tests at the owning milestone, not an unused framework now.

## 15. Decision and remaining uncertainty

The [full design package](README.md) now separates requirements, component/module models, database schema, wire contracts, sixteen sequence flows, security controls, failure analysis, capacity and traceability. It is a documentation freeze candidate, not implementation approval. Accepted decisions D01–D10 are recorded in ADR-004; low-level runtime qualifications remain open. The amended M0 feasibility scope has passed. M1 awaits implementation approval. The exact runtime backend/evaluator boundary, artifact pins, measured host profile and official error/abstention-confidence behavior remain open. No unverified backend is an implicit fallback.

Residual risks include kernel/daemon/parser defects, imperfect redaction, inference errors, unknown provider behavior/pricing and limited study power. Controls reduce and measure these risks; they do not prove universal containment or correctness. Negative feasibility or research outcomes remain publishable. The next operational step remains guest SFTP repair and validation, followed by the offline isolation and official fixture gates. This review neither starts those operations nor marks their outcomes complete.
