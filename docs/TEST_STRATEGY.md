# Test strategy and requirement traceability

Status: proposed test plan. IDs are stable; listed tests are **not reported as passed**. Existing evidence is in PROGRESS. Documentation checks do not satisfy runtime acceptance.

## Layers and milestone discipline

Use unit tests for pure normalization/budget/evidence/context policy; contract fixtures for every boundary and canonical vector; real PostgreSQL for constraints/locks/rollback; runtime integration for OS isolation; deterministic fake-provider fault injection for recovery; matched clean/adversarial fixtures for prompt behavior; official evaluator plumbing for grouping/scoring; and browser/CLI/MCP end-to-end tests for user-visible flows. Mocking Docker or DB cannot qualify containment or concurrency. Reversible prose edits need no product tests.

Keep ordinary CI credential-free and deterministic, using fixed replay. Privileged runtime tests use a separately provisioned isolated runner/VM with reviewed fixtures, never arbitrary PR code plus host daemon/provider secrets. Retain command, version, run ID, observed result and artifact checksums for each live gate. Test skipped due to environment means not verified, not passed.

## Requirement traceability

| Requirement | Component | Invariant | Failure scenario | Acceptance test | Milestone / gate |
|---|---|---|---|---|---|
| REQ-01 | API/CLI/evaluator | Local listener; headless path independent | Remote bind or DB needed by evaluator | T-01 loopback bind/host checks; app/DB down headless smoke | M0/M2, G03/G05 |
| REQ-02 | Ingestion | Approved sources only | SC01 hostile redirect/transport | T-02 root/host/DNS/redirect policy canaries | M0/M1, G03/G07 |
| REQ-03 | Snapshot/runtime | Same immutable tree; no target execution | F18 links/hooks/history/races | T-03 inert export and visibility canaries; lost snapshot | M0/M1, G02/G03/G07 |
| REQ-04 | Scanner/normalizer | Same input/config gives stable keys | Parse drift/order/duplicates | T-04 known findings, shuffled output dedup, offline pinned scan | M1, G07 |
| REQ-05 | Coverage/report | Omissions/failures explicit | Timeout appears clean | T-05 parse/skip/filter/timeout coverage and untriaged fixtures | M1, G07 |
| REQ-06 | Single-shot | Strict outcome and bounded repair | F08/F16 bad JSON/refusal | T-06 adapter fake replies and evaluator smoke | M2, G08/G09 |
| REQ-07 | Tools/index | No unauthorized read/command | SC07 path/tool manipulation | T-07 schemas/jail/limits/language resolution fixtures | M3, G09 |
| REQ-08 | Evidence | Validity ≠ relevance ≠ correctness | F16 invented/irrelevant/suppression evidence | T-08 line/hash/graph/support fixtures, D10 null final confidence after downgrade, official-adapter missing-confidence qualification and blinded relevance rubric | M2/M3/M6, G09/G14 |
| REQ-09 | Provider adapters | Capability failures explicit | F07/F08 unsupported mode/fallback | T-09 per-provider contract and bounded qualification smoke | M2, G08 |
| REQ-10 | Budget/ledger | Every transmission reserved | F09/F12 ACK loss/cap races | T-10 journal/DB call-state/cap/unknown-charge tests; C10/C12–C14 | M2/M4, G08/G10/G11 |
| REQ-11 | Admission | One durable request/key | F05/F06 lost ACK/duplicates | T-11 concurrent same/different-intent submissions and replay | M4, G10 |
| REQ-12 | Jobs/worker | Fenced one-slot execution | F01/F03 two claimers/late owner | T-12 C02/C04–C06/C08 DB races and singleton restart | M0 probe/M4, G06/G10 |
| REQ-13 | Supervisor/reconciler | No slot reuse before absence | F02/F14 late child/cleanup death | T-13 C05/C07–C09 exact-identity stop and quarantine | M0 probe/M4, G06/G13 |
| REQ-14 | Cancel service | Cancel/publication serialize | F13 cancel during grant/commit | T-14 C10/C11 queued/retry/active cancellation | M4, G10/G11 |
| REQ-15 | Checkpoints | Completed compatible reuse only | F10 truncated/wrong snapshot | T-15 C15 corruption/version/model mismatch and prior usage | M3/M4, G09/G11 |
| REQ-16 | Publication | Exactly one immutable report | F05/F11 partial/conflicting final | T-16 C11/C14/C16 full rollback and digest replay | M4, G11 |
| REQ-17 | Export | Same result across formats | Host path/protocol contamination | T-17 JSON/Markdown/SARIF round trip and clean stdout | M1/M7, G07/G14 |
| REQ-18 | Dashboard | Read-only inference-free accessible views | Stale state/hostile HTML | T-18 real browser launch/cancel/page/evidence/terminal/error flows | M5, G12 |
| REQ-19 | Official adapter | Official grouping/payload/error semantics | Mock mistaken for official run | T-19 M0 pinned-task compatibility and inert evaluator rehearsal; M2 Argus adapter smoke with app down; original bundled-agent smoke after M6 topology qualification | M0/M2/M6, G03 |
| REQ-20 | Scorer/split | No labels/history; family separation | SC16 metadata/fork leakage | T-20 payload probes/canaries/fork overlap/frozen split hashes | M0/M6, G03/G04/G14 |
| REQ-21 | Scoring | Defined denominators/uncertainty | Error exclusions/degenerate metrics | T-21 all-input error/abstention/AP/bootstrap fixtures | M6/M8, G14 |
| REQ-22 | Importer | Atomic summary with honest compatibility | F19 key conflict/confounded ranking | T-22 malformed/undefined/CI/fingerprint/replay fixtures | M5/M6, G14 |
| REQ-23 | CLI/future MCP | Same core jail; clean stdio | Adapter bypass or DB import | T-23 app-down CLI/evaluator; supported MCP client and rejection smoke | M2/M7, G03/G14 |
| REQ-24 | Contracts/artifacts | Strict bytes/identity/version/sequence | F11/F17 wrong scope/oversized/gap | T-24 full 40/64-hex commit acceptance and symbolic rejection; canonical valid/invalid vectors; Pydantic/schema parity; M4 IPC stall | M0/M4, G05/G11 |
| REQ-25 | Runtime/caps | Bounded all applicable resources | F12/F15 pressure/hung child | T-25 OS limits/output/disk/watchdog/timeout fixtures | M0–M4, G02/G07/G09/G13 |
| REQ-26 | API/UI | Origin/media/CSRF/escaping enforced | SC13/SC14 drive-by mutation/XSS | T-26 exact-origin/media/CSRF/CSP/host/rendering browser tests | M4/M5, G12 |
| REQ-27 | Redactor/provider | No unauthorized private upload | SC09/SC10 opt-in revoke/secret leak | T-27 M1 report/log canaries; M2/M3 every outbound context/tool/error/trace sink, opt-in/revocation/endpoint fixtures | M1–M3, G08/G09 |
| REQ-28 | Setup/CI | Reviewed locked artifacts, no JS toolchain | SC18 unexpected dependency/build hook | T-28 clean Python-only install, hash/license/advisory artifact review | M0, G05 |
| REQ-29 | Logs/readiness | Redacted durable progress; true readiness | F04/F17 timer hides wedged worker | T-29 DB/pipe/watchdog failure; trace correlation/no-secret assertions | M0/M4, G05/G13 |
| REQ-30 | DB/maintenance | Compatible migration + restorable backup | F15/F20 failed migration/restore | T-30 real fresh/upgrade/rollback/restore/inventory tests; C18 | M4, G13 |
| REQ-31 | Retention | Live/recoverable artifacts pinned | F18 deletion/attach race | T-31 C17 concurrent manual deletion versus active/recoverable references; crash during deletion and retained digest | M4, G13 |
| REQ-32 | Deployment | Host/VM workloads stay isolated/bounded | Resource overlap or host socket exposure | T-32 staged/offline topology and peak-memory measurements | M0/M4, G01/G02/G13 |
| REQ-33 | Profiles | No mandatory paid fallback | Free quota unavailable | T-33 fake billing/free denial, USD0 cap, explicit unsupported state | M0/M2/M6, G08/G14 |
| REQ-34 | Module boundary | App/engine independent; no premature services | Circular imports/DB into engine | T-34 import/dependency-direction and separate environment checks | M0/M7, G05/G14 |
| REQ-35 | Capacity | Published numbers have measurements | Tail latency/OOM hidden | T-35 representative inert load; queue/DB/scan/model/cleanup measurements; 16 GB host and separately the 8 GB target when available | M1/M4/M8, G07/G13/G14 |
| REQ-36 | Study | Frozen matched protocol, negative results retained | Tuning on held-out/confounded ablation | T-36 preregistration/fingerprint/recipe freeze and replay checks | M2/M3/M6/M8, G14 |

## Concurrency and crash races

Inject barriers around actual transaction/OS boundaries with two connections/processes, not sleeps hoping to race. Every scenario asserts durable rows, runtime inventory, accounting and public response/state. C01–C18 describe the M4 implementation unless explicitly part of the inert M0 runtime probe; they are not tests already implemented.

| Race | Required interleaving / assertion | Owner tests |
|---|---|---|
| C01 duplicate and ambiguous admission | Two same-key transactions; lose ACK after commit; exactly one scan/job and original response; changed intent conflicts | T-11 |
| C02 admission cap | Last free slot taken by two requests; exactly one fresh admission; existing replay bypasses cap | T-11/T-12 |
| C03 archive/submission | Repository lock order chooses winner; no fresh admission after archive wins; committed replay still works | T-11 |
| C04 competing claimers | Lock first ready row in one connection; other skips it; production singleton still limits active execution | T-12 |
| C05 singleton/session loss | Controller ownership is lost while old controller remains alive; replacement reconciles old runtime before claim/grant | T-12/T-13 |
| C06 expiry during lock wait | Attempt lease expires while writer waits; current DB-time guard rejects it after lock acquisition | T-12 |
| C07 delayed spawn versus cleanup | Pause start before/after registration; cleanup completes, then delayed start resumes; no stale analysis can start under the qualified mechanism | T-13 |
| C08 heartbeat/progress versus recovery | Expired owner emits progress/usage while reconciler claims cleanup; stale updates fail; no fake healthy lease | T-12/T-29 |
| C09 cleanup takeover | Owner A stalls; lease expires; B increments generation; A resumes and cannot write proof/retry state | T-13 |
| C10 cancel versus grant | Force both orders; no new grant after cancel commits; prior grant retained/possibly charged | T-10/T-14 |
| C11 cancel versus publication | Force both lock winners; one terminal state, zero partial final rows, deterministic HTTP outcome | T-14/T-16 |
| C12 duplicate reserve/grant/ACK loss | Same ID/request repeats; never a second dispatch grant; contradictory request digest fails | T-10 |
| C13 simultaneous remaining-cap use | Two proposed calls with combined bounds over cap; at most the fitting authorization(s) commit | T-10 |
| C14 duplicate/late settlement | Same/different settlement payloads race; exact replay no-op, conflicts fail; unknown bounds retained and frozen report unchanged | T-10/T-16 |
| C15 checkpoint/journal writers | Kill around write/fsync/rename; two standalone resumes compete; no truncated completed verdict or double run lock | T-15 |
| C16 final bytes/commit replay | Replace path between hash/parse attempts; kill before/after TX09 commit; same validated bytes only, one final result | T-16/T-24 |
| C17 manual deletion versus reference | Coordinate exclusive maintenance with claim/recovery; active or recoverable input is never deleted | T-31 |
| C18 migration/restore versus admission | Maintenance lock/schema check blocks new claims; restored active grants require reconciliation, no auto resend | T-30 |

## Original gates remain authoritative

The [gate matrix](PRE_IMPLEMENTATION_REVIEW.md#13-acceptance-matrix-and-milestone-handoffs) groups these tests. Preserve the offline container gate, grouping/parity/history-free export/tool isolation, frozen seeded family split, reviewed app/worker/engine setup, Compose/local CI/trace feasibility/lint/type/test readiness, Python-only toolchain/artifact provenance, and versioned shared-schema fixtures in M0. The [D07 amendment](ADR-004-execution-contracts.md#owner-approved-amendment-to-d07--2026-12-13) schedules original bundled-agent topology qualification and its official smoke in M6. G03 accepts the pinned-task compatibility smoke and inert rehearsal in M0. Official CLI integration belongs to M2/M6. The November generator run is deferred to M8 before recent-slice claims.

M0's launch probe establishes feasibility with inert processes. The durable worker and complete recovery suite stay M4. M0 is complete under the amended scope. M1 remains unstarted and awaits implementation approval. A design review cannot turn an unchecked requirement into a verified result.

## Semantic traceability review — 2026-12-12

All 36 rows were reviewed against their requirement text, owning component, failure, test and milestone. REQ-01–05 cover local/headless operation, source admission, immutable export, deterministic findings and honest coverage; REQ-06–10 cover provider/tool/evidence contracts and budget accounting; REQ-11–16 cover durable admission, fencing, cancellation, checkpoint reuse and atomic publication; REQ-17–24 cover exports, UI, official scoring, split secrecy, metrics, import, CLI/MCP and versioned contracts; REQ-25–31 cover limits, browser controls, privacy, supply chain, observability, migrations and retention; REQ-32–36 cover host/VM deployment, zero-paid operation, dependency boundaries, measurements and research freeze. The listed owners and milestone dependencies match that scope, subject to the test gaps below. This is design traceability, not test execution.

Gaps corrected in the matrix: T-19 distinguishes M0 pinned-task compatibility and inert rehearsal from the M2 Argus adapter and the owner-deferred M6 bundled-agent smoke; T-24 requires immutable-commit rejection cases; T-08 covers D10 confidence downgrade and official adapter compatibility; T-27 distinguishes M1 report/log redaction from M2/M3 outbound provider sinks; T-31/C17 tests controlled manual deletion and crash rather than deferred GC; T-35 separates the current 16 GB host from the unverified 8 GB target. C14 retains uncertain charges without deferred correction records; C07 tests the late-start invariant without prescribing a gate. T-01–T-36 are test specifications, not implemented suites: exact fixtures, expected outputs and executable test names still must be implemented at their milestones.

Additional acceptance details: T-02 includes DNS/redirect rebinding at the actual connection and an explicit unsupported case when policy cannot be enforced. T-03 independently verifies offline product and evaluator topology, and rejects a symbolic revision. T-10 tests the exact encoded request/model/price bound and loss of each acknowledgement. T-16 tests a report hash over the same bytes ingested and no partial rows. T-18 covers keyboard/focus and no model calls on reads. T-21 specifies all-input denominators, unsupported/undefined intervals, abstention sensitivity and no invented positive scores. T-22 rejects incompatible undeclared comparison factors; T-23 checks MCP malformed findings/paths and stdout purity. T-28 reviews artifact origin, license and hashes, and absence of Node toolchains in product/CI. T-30 verifies a separate restore and prevents re-dispatch from old backups. T-32 requires effective limits and before/after host inventory on both topologies. T-36 requires negative and inconclusive outcomes to remain publishable.
