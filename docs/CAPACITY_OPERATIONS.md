# Capacity, deployment and operations

Status: assumptions and provisional limits for review, **not measurements or approved runtime configuration**. This document owns numerical defaults in the proposed package. Revision 5's single slot and zero mandatory paid spend remain accepted. No VM, host service, dependency or infrastructure is changed here.

## Hardware and deployment assumptions

PROGRESS records a Ryzen 5 3550H, eight logical CPUs, working KVM reported by the owner, the owner-reported 16 GB RAM and GTX 1650 GPU; 8 GB remains a separate unverified minimum target, roughly 4–4.9 GiB available RAM during earlier inspection and about 438 GiB free project storage then. These are historical observations/design assumptions, not a current resource survey. Normal development stays on CachyOS; disposable benchmark execution stays in the private Ubuntu VM. Do not treat the historical Fedora rootless setup as this host's runtime.

The existing guest launcher assigns 3 GiB RAM/two vCPUs and a 40 GiB sparse virtual disk. This is a provisioning setting, not evidence that scanner/evaluator/model workloads fit. Offline boots omit a NIC; staging has the pinned restricted local endpoint. Real model connectivity requires a separate qualified topology while tools retain independent no-network enforcement. Product Compose PostgreSQL does not become the benchmark daemon.

Provisional memory planning for a host product run, without a benchmark VM:

| Workload | Working allowance / hard-profile candidate | Basis |
|---|---|---|
| OS, desktop and editor | 2–3 GiB allowance | Assumption; measure actual background pressure |
| API + worker/controller | 256 + 128 MiB | Proposed process budgets, not RSS observations |
| PostgreSQL | 512 MiB | Initial container/process envelope; pool/DB configuration must fit |
| Engine coordinator | 128 MiB | Proposed; scanner/parsers excluded from this process |
| Scanner | 1,024 MiB | One isolated scanner at a time; may fail qualification |
| Tool/index worker | 256 MiB | Prefer scanner and index/model phases sequentially |

The application envelope is about 2.25 GiB when all listed allowances overlap. Adding 2–3 GiB desktop use consumes about 4.25–5.25 GiB before a model. A nominal 2 GiB quantized weight file is not a 2 GiB inference footprint: runtime/KV/context overhead may add 1 GiB or more. Thus a local model plus 3 GiB benchmark VM plus the product stack is not a credible default without measurement. Prefer running these modes separately until measurements establish headroom. Measure cgroup peak memory/RSS and OOM behavior; do not sum only model download sizes.

Within a 3 GiB benchmark guest, reserve roughly 0.75 GiB for guest OS/daemon/evaluator (assumption) and qualify the remaining scanner/adapter footprint sequentially. Pin official evaluator concurrency to one when its selected version permits; otherwise qualification must account for its actual behavior. A memory failure is a reported feasibility limit, not permission to remove limits or grow the guest silently.

## Proposed initial limits

Every row is provisional and must be frozen into the effective profile before use. Lower requested limits are allowed; callers/models cannot raise operator maxima. All applicable limits must be finite; the first reached stops the applicable operation. No hidden overflow/fallback profile.

| Dimension | Initial review profile | Enforcement / notes |
|---|---|---|
| Concurrent scans / queue | 1 execution slot; 10 nonterminal scans including retry/cleanup | Singleton + DB admission serialization; quarantine blocks new admission |
| Attempts | 3 total, original deadline/caps preserved | Transient operational retries only; backoff starts 1s, doubles to max 30s with bounded jitter |
| Admission preparation | 60s source resolution/export preparation cap | Trusted isolated process; API request timeout must cover this or return safe replayable timeout |
| Queued scan deadline | 1,800s from admission | Includes queue/backoff/recovery; may expire without execution |
| Attempt/engine runtime | Max 600s, clipped to remaining scan deadline | Independent supervisor watchdog; not three extra budgets |
| Scanner | 120s, 1 CPU-equivalent, 1,024 MiB RAM, 64 PIDs | No network; bounded scratch/raw output; qualify exact binary |
| Ingestion | 60s, 1 CPU, 256 MiB, 32 PIDs | Bounded object/entry/byte acquisition; no target execution |
| Tool/index worker | 1 CPU, 256 MiB, 32 PIDs; tool call 2s; initial index build 30s | Index errors explicit; tool call deadlines separate from parser startup |
| Snapshot | 100,000 entries, 512 MiB total; readable text file max 2 MiB; full manifest max 16 MiB | Incremental limits; exclusions/error policy explicit; first cap wins |
| Scratch | 128 MiB scanner scratch; 64 MiB tool tmpfs; 2 GiB total active workspace ceiling | Disk/inode quota/inspection; snapshot bytes and raw artifacts included in planning |
| Scanner/report counts | Raw output 16 MiB; final report 16 MiB; 1,000 normalized findings | Overflow explicit failure; no silent final truncation |
| Product triage selection | First 10 eligible findings under recorded stable product ordering | Others remain untriaged; benchmark path does not apply this product filter |
| Tool turns/output | At most 8 tool turns; 1 tool call per turn; 32 KiB result, 200 search matches | Invalid calls consume turn/time budgets too; deterministic truncation |
| Provider request context/output | 6,000 input / 1,024 output token maxima; model context at least 8,192 in this profile | Must include serialized messages/tools overhead; tokenizer/capability qualification required |
| Single-shot calls | Max 2 transmissions/finding, including all retry/repair | No silent third call; no tools |
| Agentic calls | Max 8 main provider turns including final answer; at most 2 extra retry/repair transmissions; hard total 10 | Exhaustion becomes review/failure; no extra unbudgeted final call |
| Finding aggregate tokens/time | 60,000 input; 10,240 output; 180s | Shared across retries; exact usage plus unresolved bounds |
| Run aggregate calls/tokens | 100 transmissions; 500,000 input; 100,000 output | All findings/attempts/retries; smallest remaining bound wins |
| Provider call timeout | 30s and within remaining finding/run deadline | Qualified adapters; unknown timeout charge retains reservation |
| Monetary cap | USD 0 mandatory paid spend | Local/fixture or verified no-charge profile only; never auto-use paid keys |
| Heartbeat / lease | 10s / 45s | Responsive bounded supervision, DB current-time fence |
| Stop/cleanup | Grace 5s, force-and-verify window 10s, then quarantine if absence not proven | Independent runtime deadline; do not swallow errors and declare clean |
| JSON HTTP / pagination | 256 KiB body; 25 default/100 max page | Streaming body cap and indexed keyset reads |
| IPC | 64 KiB/frame, depth 16, 256 queued events; 1 MiB diagnostic tail | Dedicated drains, bounded backpressure, no dropped durable controls |
| DB sessions/time | API pool 4, worker pool 2, no overflow; 1 dedicated singleton connection; lock 1s/statement 5s | Set server connection budget to cover these plus migration/admin headroom; measure before tuning |
| UI polling | 2s → bounded backoff max 10s | Pause hidden tab, one in-flight poll, stop on terminal state |

The aggregate input bound is not eight times a fixed prompt: later turns can contain accumulated context. Reserve each actual bounded request. The stated profile deliberately allows aggregate caps/deadlines to stop a run before every theoretical per-finding maximum. Queue capacity is a storage/admission bound, not a promise that ten scans finish within 30 minutes.

Provisional local responsiveness targets: p95 status/history reads under 250ms on a fixture DB with 10,000 published findings and one browser polling; admission's DB-only transaction under 250ms (source preparation excluded); final bounded publication within the configured 5s statement deadline. These are measurement targets, not passed SLOs. Worst-case evidence/report fan-out must be tested within worker memory as well as wire-size caps; reduce a profile/report limit or design bounded promotion explicitly if it fails. Do not claim a 16 MiB parser input consumes only 16 MiB of RAM.

With healthy DB/runtime and a ten-second reconciliation poll, an unresponsive owner is normally detected after the 45s lease and cleanup attempts are bounded by another 15s; scheduling and DB waits add latency. This is a provisional recovery envelope, not a promise that uncertain cleanup resolves automatically. Process-crash RPO targets zero committed DB records under normal durable PostgreSQL settings; disk-loss RPO is the last verified backup, and restore RTO remains unmeasured until T-30. No availability percentage or production SLA is claimed.

Disk estimate: ten prepared 512 MiB snapshots consume up to 5 GiB, plus an active workspace up to 2 GiB, before retained reports/images/VM media. A sparse 40 GiB disk can eventually consume that much host storage; sparse creation is not a disk quota. Keep one active benchmark overlay and budget retained evidence explicitly. Admission rejects insufficient disk/inode headroom; it must not depend on unbounded automatic deletion of pinned evidence.

## Measurement plan and scaling triggers

Measure three modes separately: trusted product with fixture/remote-free provider, product with qualified local model, and disposable VM benchmark. Use small/medium/limit-sized inert snapshots with known findings. Capture peak memory, CPU time, scratch/inodes, scanner parse coverage, p50/p95 phase latency, queue wait, DB lock/statement duration, provider token throughput and forced-cleanup duration. Record censored timeouts separately from completed latency. Increase limits only after a new versioned profile and repeat tests.

| Change | Justification required before proposing it | Consequences to design/test first |
|---|---|---|
| Second worker/slot | Sustained queue delay on representative runs, measured CPU/RAM headroom, useful parallel workload | Global budget/admission accounting, runtime ownership, cleanup quarantine scope and two-slot fault suite; no automatic change |
| Redis/Celery | Measured PostgreSQL queue contention not fixed by indexes/transactions, or demonstrated multi-host delivery/scheduling need | Additional durable-store consistency, retry/fencing/cancel semantics and broker recovery; a broker does not solve exactly-once external calls |
| Object storage | Retention exceeds planned local capacity, shared artifacts across qualified hosts or explicit durable remote reproduction need | Credential policy, immutable object identities, upload atomicity, GC, access control and cost cap |
| Hosted deployment | Explicit user/product requirement | Separate ADR for auth/TLS/tenancy/abuse/private code, credentials, quotas, backups and paid costs |
| Push UI / richer frontend | Measured polling load or interaction requirements exceed bounded polling/cards | Security/accessibility and connection lifecycle tests; retain no-inference reads |

No threshold alone authorizes installation. Optimize the measured bottleneck first; language/framework changes are not a substitute for addressing it.

## Retention backup and restore

Proposed defaults: unreferenced prepared-artifact grace 1 hour; verbose redacted diagnostics 7 days; reconciled snapshot/excerpt reproduction window 30 days; frozen reports/manifests/accounting/imported metrics retained until explicit local deletion. Active scans, unreconciled grants/unknown charges and resumable checkpoints override expiry and pin required bytes. Research scorer artifacts have a separately declared private retention manifest; labels never move into product storage.

Use controlled manual retention in private per-scan directories. Before deletion, verify that no active or recoverable work references the snapshot; automated registry, tombstones and GC are deferred. Keep scan/digest history even when bytes expire; do not mutate frozen reports to conceal missing excerpts.

Before schema changes/destructive maintenance: pause admission/claims, reconcile/stop active execution, take a DB backup and a consistent referenced-artifact inventory/checksum set, then run migrations with a separate role/lock. Restore to a separate DB/directory, verify schema/row scopes/report digests/idempotency keys and available artifact checksums. Reconcile every formerly active runtime/call before enabling admission. An old backup cannot reauthorize a provider request. Use at least two retained backup generations if disk allows; a same-disk backup does not protect against physical disk loss. Independent media/remote retention requires an explicit operator choice, not a new paid service.

## Operational readiness

Liveness checks web process only. Admission readiness requires DB/schema compatibility, controller ownership, runtime qualification, disk headroom and no unresolved slot quarantine. Reviewed dependency-backed setup, PostgreSQL, local lint/type/tests, shared fixtures and contract-level trace propagation passed their recorded M0 checks; hosted CI passed on CPython 3.13.18, while API/worker runtime trace propagation belongs with those M4 boundaries. Logs are local/redacted/bounded by default; metrics exclude high-cardinality IDs/secrets. Unknown cost, retry counts, recovery time and coverage denominators remain separate. The VM staging verifier demonstrated bounded SFTP transfer, explicit access denials, graceful shutdown and cleanup; this does not qualify a future application worker's process supervision or recovery path.
