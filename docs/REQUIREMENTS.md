# Requirements and use cases

Status: accepted Revision 5 goals organized into stable requirement IDs; detailed mechanisms and numbers remain proposed. [Status legend](README.md#status-and-authority).

## Problem, people and use cases

Static scanners find suspicious patterns but often lack enough context to explain whether a finding matters. Argus tests whether bounded code investigation improves triage enough to justify its extra latency and cost. It also demonstrates safe local execution and recovery. It does not certify that a repository is secure.

The primary user is the owner/researcher developing and evaluating Argus on one laptop. A local repository owner wants a reproducible scan with inspectable citations. A reviewer/interviewer wants to replay artifacts, understand limitations and verify claims. These are personas of the same single-user deployment, not multiple accounts or a new authorization system.

| Use case | Trigger → expected result | Requirements |
|---|---|---|
| UC01 | Register an approved source → canonical repository ID, no code execution | REQ-02, REQ-26 |
| UC02 | Submit a scan → durable job, bounded execution, visible status | REQ-03–05, REQ-11–16 |
| UC03 | Investigate findings → supported verdict or explicit review with citations/cost | REQ-06–10, REQ-27 |
| UC04 | Cancel/recover → no stale publication, unknown charges remain visible | REQ-12–16 |
| UC05 | Inspect/export → the same immutable result in UI/JSON/Markdown/SARIF | REQ-17–18, REQ-24 |
| UC06 | Run headlessly or from future MCP → same core policies without DB/UI | REQ-19, REQ-23 |
| UC07 | Evaluate and compare → matched reproducible metrics with honest uncertainty | REQ-19–22, REQ-36 |
| UC08 | Maintain installation → reviewed artifacts, restore and retention evidence | REQ-28–35 |

## Functional and quality requirements

Every ID below names a requirement, not a claim of implementation. “Must” preserves the intended acceptance bar. Tests and milestones are in [TEST_STRATEGY](TEST_STRATEGY.md).

| ID | Requirement and measurable intent | Category |
|---|---|---|
| REQ-01 | Operate as one local operator; bind product HTTP to loopback and keep research execution independent of the UI | Scope/deployment |
| REQ-02 | Accept only operator-approved local roots/remote sources; reject unsupported source/transport behavior before analysis | Functional/security |
| REQ-03 | Analyze one sealed immutable snapshot; never execute target code, hooks, filters, submodule helpers, builds or package installs | Security/reproducibility |
| REQ-04 | Run pinned offline Semgrep and produce deterministic normalized/deduplicated finding identities | Functional |
| REQ-05 | Record scan coverage, exclusions, parser/scanner errors and product filters; never present incomplete scanning as clean | Functional/honesty |
| REQ-06 | Provide single-shot triage with strict verdict/evidence/usage contracts and explicit unsupported/failure states | Functional/ML |
| REQ-07 | Provide bounded tool-assisted investigation using authorized read-only tools and declared language coverage | Functional/security |
| REQ-08 | Validate citation location independently; distinguish relevance and verdict correctness; abstain on inadequate support | ML/security |
| REQ-09 | Support qualified Gemini, Groq and Ollama configurations through one explicit capability contract; no silent fallback | Integration |
| REQ-10 | Reserve bounded spend/tokens/calls before dispatch; include retries and indeterminate charges across attempts | Reliability/cost |
| REQ-11 | Admit a scan/job atomically, return 202 only after commit, and replay identical idempotent requests | Durability/API |
| REQ-12 | Bound admission and claims; fence stale attempts with leases and preserve the single execution slot | Concurrency |
| REQ-13 | Discover/terminate old execution and fence cleanup ownership before reuse; fail closed on uncertain containment | Reliability/security |
| REQ-14 | Make cancellation durable and race consistently with publication; terminal states do not reopen | Concurrency/API |
| REQ-15 | Reuse only valid completed compatible checkpoints; retain prior usage and restart incomplete investigations | Recovery |
| REQ-16 | Publish one immutable final report atomically; reject conflicting replay and never leak partial final rows | Durability |
| REQ-17 | Generate Markdown, JSON and SARIF from one validated result, without sensitive host paths | Integration/privacy |
| REQ-18 | Provide same-origin repository/scan/history/evidence UI with bounded polling and no inference on reads | Functional/UX |
| REQ-19 | Use the pinned official SastBench evaluator and preserve its inputs, grouping and scoring/error semantics | Research/integration |
| REQ-20 | Freeze repository-family splits; keep labels/history/prohibited metadata outside analyzer visibility | Research/security |
| REQ-21 | Report defined metrics, uncertainty, abstention, coverage, latency and known/estimated/unknown costs | Research/honesty |
| REQ-22 | Import bounded validated evaluation summaries; reject conflicting keys and incompatible comparisons | Functional/research |
| REQ-23 | Keep standalone CLI/evaluator DB-independent; future M7 MCP reuses the jail/contracts with clean stdio | Integration |
| REQ-24 | Validate versioned process/artifact/API contracts and canonical identities; reject malformed/unsupported data | Maintainability/security |
| REQ-25 | Enforce CPU, memory, processes, disk, output, count and wall-time limits at each boundary | Performance/security |
| REQ-26 | Enforce local host/origin/media/CSRF policy and safe escaped rendering; arbitrary filesystem downloads are forbidden | Application security |
| REQ-27 | Minimize/redact outbound code and telemetry; require explicit private-code remote-provider permission | Privacy |
| REQ-28 | Review locks, distributions, scanner/rule/grammar/image/static-asset identities and licenses; no JavaScript toolchain for product setup | Supply chain |
| REQ-29 | Correlate redacted bounded logs/traces and durable status; distinguish liveness, readiness and stalled execution | Operations |
| REQ-30 | Version schema changes, separate runtime/migration privilege and verify backup/restore before destructive maintenance | Data reliability |
| REQ-31 | Protect live/recoverable artifacts from deletion and report expiration without mutating historical results | Retention/privacy |
| REQ-32 | Keep normal development on CachyOS and disposable benchmark execution in the isolated VM within measured laptop capacity | Deployment |
| REQ-33 | Require USD 0 mandatory paid model/hosting spend; unsupported free/local conditions are limitations, not automatic paid fallback | Cost constraint |
| REQ-34 | Keep a small modular Python system with independently locked app/engine projects; defer extra infrastructure until measured need | Maintainability |
| REQ-35 | Measure queue, scan/tool/model/recovery/DB latency and resource peaks before publishing capacity claims | Performance |
| REQ-36 | Preregister matched experiments and research gates, publish negative/inconclusive outcomes and separate engineering success from scientific improvement | Research |

## Non-goals and constraints

Keep Revision 5's P2 exclusions: no automatic fixes, DAST, target-code execution, hosted multi-user service, new broker, expanded scanners or GitHub Actions product integration. Authentication/TLS becomes a separate design if loopback operation changes. CI itself remains required by M0. MCP packaging waits until M7; its architectural compatibility is designed now.

The budget assumes an existing laptop, not free electricity or unlimited local compute. The owner-reported 16 GB RAM, eight logical CPUs, GTX 1650 and recorded Ryzen/KVM environment limit simultaneous VM, database and model workloads. An 8 GB minimum remains an unverified portability target, not a claim about the current laptop. See [capacity assumptions](CAPACITY_OPERATIONS.md), not a fictitious benchmark. Official data/model cutoff provenance, free-tier availability and live provider capabilities are qualification inputs, not stable promises.

## Research success and acceptance

M0 success is feasibility evidence, not accuracy. Preserve its original single-container gate, grouping/payload/export/isolation checks, frozen split, reviewed setup/CI/DB readiness and versioned contract fixtures. Under the owner-approved D07 amendment, the approximately five-finding original bundled-agent official smoke and its topology-specific security qualification move to M6; qualify that topology before any official execution. The owner-approved closure decisions accept pinned-task compatibility and inert rehearsal for G03 and defer November generator feasibility to M8 before recent-slice claims. Official CLI integration belongs to the later adapter and evaluation milestones.

M2's planned dev gate compares single-shot MCC against random and the comparable bundled baseline, with invalid evidence below 10%; uncertainty may make the outcome inconclusive. M3's existing gate is a paired 95% interval for tool-loop minus single-shot MCC entirely above zero, or matched MCC with at least 30% lower comparable cost. Matching tolerance must be preregistered; zero/unknown comparable cost cannot satisfy the cost branch. Held-out scoring follows recipe freeze. Confidence is a model assertion; positive ranking scores are not calibrated probabilities. Full statistical and abstention policy remains authoritative in [EVALUATION](EVALUATION.md).
