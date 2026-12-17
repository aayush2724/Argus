# Argus progress

## Current state

**M0 COMPLETE under the amended acceptance scope.** **M1 IN PROGRESS.** Phase 1 final hardening is implemented and locally qualified on the operator's user manager. Phase 1 is **qualified on the dedicated account**: option C and the fixture-only host runtime are implemented and qualified as `argus-runner`; the Phase 1 checkpoint awaits commit approval. Phase 2 has not started and G07 has not passed. The owner approved deferring November generator feasibility to M8 and accepting pinned-task compatibility and the inert evaluator rehearsal for G03. Official CLI integration is assigned to later milestones. The original bundled analyzer remains quarantined pending M6 topology qualification and smoke. See [ADR-004](docs/ADR-004-execution-contracts.md#owner-approved-m0-closure-decisions--2026-12-13).

## M1 Phase 1: option C, fixture-only host runtime and final provisioning package · 2026-12-17

**Implemented (nothing privileged run; nothing committed):**
- **Fixture-only host runtime:** `argus/runtime/data/host-fixtures.json` (root-owned once deployed) lists the reviewed fixture commits and scan content digests. `seal_snapshot_isolated` and `run_semgrep` refuse anything else with `untrusted_requires_vm`. There is no caller flag, and tests rebuild every listed fixture to catch drift. In-process `seal_snapshot` is asserted unreachable from engine code.
- **Option C:** `argus/runtime/identity.py` resolves the identity from the deployment file and the subordinate-ID files, as `subordinate` (host ID 231070) or `account`. The configured account without exactly its range is refused, never downgraded. `run_bounded` helper-stages a user and mount namespace outside the unit, enters it with `nsenter --setuid/--setgid 65534`, refuses writable host binds, and requires every cgroup process to carry the exact host UID/GID. Gate identification moved to `/proc/<pid>/fdinfo` (readable across UIDs). The identity is in the execution digest (`argus.execution-config.v2`).
- **Fixes found on the way:** bwrap-created bind parents are now `0755` (the parent verifies the held view across UIDs); gate and spool fds are closed on launch failure.
- **Package:** `deploy/build-artifacts.sh` adds `wheels.tar` (22 lock-pinned wheels fetched unprivileged by `deploy/fetch_wheels.py`, hash-checked against `uv.lock`), `requirements.txt` and `provision.sh`, with one `SHA256SUMS` pin. `deploy/provision.sh` is fail-closed with a creation ledger and exact-resource rollback.

**Checks:** `ARGUS_REQUIRE_LIVE=1`: 184 passed, 0 skipped. Option C (operator range ID 165535) rehearsed through the whole live suite and the `oom` tests (passed). The OOM tests were rerun because the launch chain changed (`nsenter` is now the unit's main process). Ruff and strict mypy clean; local CI 175 passed, 9 skipped (no artifact). Unprivileged rehearsal: preflight, provision, deploy (wrong pin refused), verify, qualify, qualify --oom, rollback, rollback-verify. After it: 0 argus units, 12 Podman containers, no process at 165535.

**Operator qualification (owner-run, 2026-12-17):** account provisioned, release deployed and verified; as `argus-runner` in option C mode, 184 live tests passed (0 skipped, 43.21 s) and both `oom` tests passed (1.36 s). No units, workload processes or scratch directories remained, and Podman was unchanged. A first qualification run passed its tests but failed cleanup (read-only sealed snapshots); `provision.sh` now restores owner write inside its own scratch directory after the tests, and the final bundle includes it. The host runtime stays trusted-fixture-only; VM-backed execution remains mandatory for untrusted repositories.

## M1 Phase 1: owner runtime decisions and reviewed deployment · 2026-12-17

**Owner decisions:**
- Option C (dedicated subordinate range for workloads) is approved.
- Untrusted repositories require VM-backed execution.
- The restricted host runtime is for trusted development fixtures only.
- No equivalence with M0 isolation is claimed.

**Preflight (unprivileged, read-only):**
- `argus-runner` and all target paths are absent.
- `getsubids` shows only `aayush27 100000 65536` (uid and gid).
- Nothing overlaps `165536-231071`; no process uses the range, and no file in `/tmp`, `/var/tmp` or the operator's home does. The privileged whole-tree check is part of the owner's preflight.

**Deployment:**
- `engine/deploy/build-artifacts.sh` replaces the broad `rsync`. It builds two deterministic, root-owned-metadata archives from the exact Git file set (regular files only; no `.venv` or caches) and the hash-verified Semgrep artifact, plus digests, a per-file listing and the source state.
- Root verifies pinned digests on its own staging copy, extracts without overwriting, and runs `tar --compare` against the archives.
- The venv is recreated with `uv sync --locked --no-build` from the system `uv`.
- Rollback removes only the enumerated resources and is verified against preflight snapshots of `/etc/subuid`, `/etc/subgid` and the Podman container list.

**Rehearsal (unprivileged):**
- Two builds gave identical digests.
- Scratch extraction: `tar --compare` matched apart from ownership.
- `uv sync` wrote nothing outside its cache.
- Artifact verification passed.
- `ARGUS_REQUIRE_LIVE=1` from the deployed copy: 165 passed, 0 skipped; no units left.
- Finding: the artifact root must be `0555`; step 4 sets it.

**Host-state note:** `redis-shim` (a `redis:7-alpine` container started with auto-removal) was removed with its anonymous volume at 01:28:20, in the same second the user session shut down for the reboot. Neither Argus nor this work touched it. The 12 `translog-*` containers are intact.

## M1 Phase 1: final hardening and runtime qualification review · 2026-12-17

**1. Snapshot completeness (object relay).**
- The ingestion worker no longer writes anything on the host. It relays the approved commit, every tree and every referenced blob as one framed stdout stream (`argus.snapshot.relay`, format `argus-objects/1`).
- The parent spools that stream under an exact cap. After proven cleanup, it:
  - verifies every object hash
  - walks the trees itself from the approved commit ID with the shared walker
  - applies `_plan` and classifies blobs from verified bytes
  - writes, publishes and verifies the snapshot itself
- The staged-export path (`stage_export`, `import_staged`, worker locks) was removed.
- Adversarial stream tests refuse every case with `snapshot_corrupt`:
  - omitted blob
  - altered bytes under the original ID
  - substituted blob with its own ID
  - tree entry dropped and tree rehashed
  - forged commit
  - extra, duplicate or truncated object
  - trailing data
- A worker sends no labels, so binary content is still excluded by the parent. A worker error frame can only fail the export.
- The spool stays writable by the workload's UID until option C. The parent therefore hashes every object again when it reads it for use. A same-length rewrite of a blob or tree after indexing is refused (tests fail without the re-hash and pass with it).
- Relay and in-process exports reach identical verdicts in all eight limit profiles: default, `max_text_file_bytes=4` (two digests), and five distinct `limit_exceeded` causes. A SHA-256 repository also round-trips.

**2. Manifest format.** No change is needed; it stays v2. The relay-built inert fixture equals the existing golden manifest and content digests, so there is no compatibility impact.

**3. Disk and scratch bounds.**
- Enforced:
  - the worker has no host write path (escape probe: `/out`, source and snapshots give `ENOENT`/`EROFS`; scratch writable)
  - tmpfs scratch, with `ENOSPC` tested
  - the exact relay spool cap (`OUTPUT_LIMIT` maps to `limit_exceeded`; live test)
  - a tree-bytes bound (`max_manifest_bytes`) applied on every path
  - parent writes bounded by verified limits
  - `ENOSPC` while building gives `output_failure` with nothing published (test)
- Advisory only: the `statvfs` admission check, which needs about 1.06 GiB at defaults.
- Runtime: the spool fd is never closed while its writer thread is alive, so a late write cannot land on a reused descriptor.
- Relay ingestion peak: 14.1 MiB (2 × 1.9 MB files).

**4–5. Account, shared UID and M0 comparison.**
- Under the current runtime, `newuidmap` fails under `NoNewPrivileges` ("Could not set caps").
- A trusted-parent user namespace plus `nsenter --setuid 65534` before the unchanged bwrap ran every unit process as subordinate host UID 165535. Observed: `CapEff 0`, `NoNewPrivs 1`, `Seccomp 2`, nested user namespaces refused, and parent `/proc/<pid>/root`/`wchan`/`fd` access intact. This was an unprivileged spike with the operator's range; no files were written.
- Recommended: option C, a dedicated range `165536-231071` for `argus-runner`.
- Comparison with Q06, from the harness flags and the serial log's `docker info`:
  - Matched: `--cap-drop ALL`, `no-new-privileges`, read-only root and snapshot, no network and limits.
  - Weaker on the host: a shared host kernel instead of a VM; a systemd deny-list instead of Docker's builtin allow-list seccomp profile (`seccomp Profile: builtin`, no override); and no LSM (host LSMs are `capability,landlock,lockdown,yama,bpf`, whereas Q06 had AppArmor).
  - No equivalence is claimed.

**6. Commands.** Exact preflight, provisioning (base and option C), verification, qualification and rollback are in `engine/README.md`. None has been run.

**7–9. Qualification and host state.**
- `ARGUS_REQUIRE_LIVE=1`, real HOME, two consecutive runs: 162 passed, 0 skipped, 2 `oom` deselected (about 40 s each).
- OOM tests were not rerun: the runtime change touched stdout capture and `OUTPUT_LIMIT` detection only, not memory-outcome classification.
- Ruff clean; strict mypy: 25 files, no issues; `git diff --check` clean.
- Local CI (clean HOME) exited 0: 153 passed, 9 skipped (live Semgrep without the artifact; not counted as qualification).
- Host state: 0 `argus-*` units; 13 podman containers and images unchanged; no privileged command run; no host setting changed.
- Evidence outside Git: `~/.local/share/argus/evidence/m1-phase1-20261216T194250/` (`relay-live-runs.log`, `relay-local-ci.log`, `relay-peak.log`, `uid-separation-spike.md`).

**Remaining limitations:**
- no VM kernel boundary; deny-list seccomp and no LSM, both weaker than Q06
- a genuine mid-blob source fault is reported as `snapshot_corrupt`; it still fails closed
- the workload UID equals the operator (today) or the store owner (option A) until option C is implemented and qualified
- deny-list seccomp
- unpinned host glibc
- advisory disk admission and no store quota
- digest persistence (M4)
- hosted CI skips live tests

## M1 Phase 1: security fixes, syscall policy and runtime account plan · 2026-12-16

**OOM notification investigation (accepted by the owner).** The desktop "Memory Shortage Avoided" notification came from my deliberate 48 MiB scanner fault-injection test. It was a cgroup-local kernel OOM kill (`CONSTRAINT_MEMCG`) in `argus-scan-0d0ad117…`. systemd-oomd took no action, and nothing outside the unit was affected. Evidence is in `~/.local/share/argus/incidents/2026-12-16-oom-argus-scan-0d0ad117/`. OOM tests now carry an `oom` marker, are deselected by default and run once per qualification.

Fixes:

1. **Ingestion filesystem isolation.**
   - The worker's only writable bind is its attempt's empty staging at `/out`.
   - The parent and the worker hold shared locks; cleanup needs an exclusive lock.
   - After proven cleanup, the parent copies the listed files while re-hashing them (size, SHA-256 and recomputed Git blob ID) through `O_NOFOLLOW|O_NONBLOCK` opens, then publishes the copy.
   - The tests found a hang: a planted FIFO blocked a plain open. It was fixed with `O_NONBLOCK`.
2. **Cleanup verification.**
   - Units use an explicit `app.slice`.
   - bwrap blocks on an fd-3 FIFO after its mounts. While it is held, systemd's `ControlGroup` and the kernel's `/proc/<MainPID>/cgroup` must both equal the expected path, and the held process must own the gate and a sandbox root.
   - Unknown placement stops the exact unit and fails closed.
   - `CleanupProof.proven` requires identification.
3. **Execution identity.**
   - `manifest.json` no longer carries `execution`; a document containing one is corrupt.
   - `argus.execution.ResolvedExecution` holds the ingestion limits, ingestion runtime bounds and scanner limits, with digest domain `argus.execution-config.v1`.
   - Both `seal_snapshot_isolated` and `run_semgrep` refuse a configuration that differs from its recorded digest or from the enforced runtime bounds. The configuration in `execution_digest` is therefore the one actually enforced.
4. **Scanner input integrity.**
   - The snapshot is re-verified against the trusted digest before launch.
   - While the unit is held, the snapshot, artifact and rules are verified through the sandbox's own `/proc/<pid>/root` view, and the mount must be the verified inode.
   - The snapshot is re-verified after the scan.

Also:
- **Syscall policy:** a systemd `SystemCallFilter` deny-list (EPERM), native architecture only, and bwrap `--disable-userns`.
- **Retained units:** units are kept with `RemainAfterExit` until the parent reads `Result` and `MemoryPeak`.

Evidence (local; `~/.local/share/argus/evidence/m1-phase1-*`):
- **Final runs after the review fixes:**
  - **Default suite:** 142 passed, 0 skipped and 2 deselected, in three consecutive runs.
  - **OOM tests:** `-m oom`, rerun once because outcome classification changed, passed 2. It produced exactly 2 OOM kills, both `CONSTRAINT_MEMCG` inside `argus-*` units, and none elsewhere.
  - **Cleanup:** zero `argus-*` units remained after every run.
  - **Podman:** 13 containers and the image set were unchanged after the spike.
- **OOM run:** `-m oom` once passed 2, each causing exactly one `CONSTRAINT_MEMCG` kill in its own unit.
- **Isolation tests:**
  - **Worker escape probe**, using the real spec: the snapshots root, sibling snapshot and sibling staging returned ENOENT; the source, the root and `/out/..` returned EROFS; a hardlink into `/out` returned EXDEV; only `/out` was writable. The sibling snapshot verified byte-for-byte afterwards.
  - **Locking:** a sandboxed shared lock blocked host cleanup across the bind.
  - **Tampered worker output:** a symlink, a FIFO, rewritten bytes and a forged manifest with a stale blob ID were all refused; the last was caught by blob-ID recomputation. An unlisted file was not copied. The correspondence of the snapshot to the commit's tree is still trusted to the worker. A worker that recomputes blob IDs, or drops or relabels files, is not detected (open limitation).
  - **Syscalls:** `Seccomp: 2`; `ptrace`, `bpf`, `io_uring_setup`, `keyctl`, `perf_event_open`, `userfaultfd`, `init_module`, `reboot`, `swapon` and `clock_settime` returned EPERM; nested user namespaces returned ENOSPC; mount and network namespaces returned EPERM; no inherited fds.
  - **Placement:** a forced unexpected slice failed closed with the unit removed.
  - **Race simulations:** a rewrite between verification and mount, and a byte-identical replacement directory, were both refused.
- **Normal peaks:** canary scan 37.2 MiB and synthetic 2 × 889 KB scan 189.9 MiB, both under the 1 GiB limit; isolated ingestion 13–16 MiB under 256 MiB.
- **Static and local CI checks:** Ruff and mypy strict passed (22 files). `git diff --check` passed. Local CI exited 0 with 133 passed, 9 skipped and 2 deselected. The skips were the live Semgrep tests, because the artifact is not visible under the script's clean `HOME`.

Runtime identity:
- **M0 precedent:** the M0 dedicated account (`argus-sastbench`, Fedora) was launched by owner-typed `sudo systemd-run` and is not automatable product infrastructure.
- **Plan:** `engine/README.md` now has exact preflight, provisioning, verification, qualification and rollback commands for a locked no-login `argus-runner` system account with linger, plus a root-owned read-only engine and artifact under `/opt/argus`. **Not run.**
- **Alternative:** rootless Podman (`--rootfs`, `--user 65534`) ran a probe as subordinate host UID 165533 with seccomp mode 2 and no privileged change. It shares the operator's subordinate range with other rootless containers.

Not established:
- the dedicated account (owner provisioning pending)
- separate store and workload UIDs
- an allow-list seccomp profile
- pinned host glibc
- staging quota
- hosted-CI containment
- fenced digest persistence (M4)

## M1 Phase 1: ingestion hardening, bounded runtime and offline Semgrep · 2026-12-16

Owner decisions implemented: `content_digest` (consumer-visible content only), `manifest_digest` (provenance, content-shaping limits and content digest; the trusted retry digest) and a scan `execution_digest` that records `wall_seconds`; path bounds of 1,024 bytes and depth 64; the manifest stays engine-local. Exact inputs are in `engine/README.md`. Golden fixture: commit `0a5c2612…`, content `sha256:8ea52f25…`, manifest `sha256:493cf4e8…`. The previous single digest changed because the manifest format moved from v1 to v2.

Ingestion hardening: lstat checks of Git control files and the whole object store (links, special files, promisor packs, alternates, grafts and partial-clone config rejected), Git 2.44 minimum, hash verification of commit and tree objects as well as blobs, a re-seal that requires the recorded digest, and `flock`-protected staging with scoped cleanup. A bounded host runtime runs one transient user systemd unit per attempt with bubblewrap inside. Ingestion runs in it with 256 MiB, 32 tasks, 1 CPU and 60 s plus a 5 s backstop. The source is read-only, the trusted parent re-verifies the output, and the isolated digests equal the in-process golden digests.

Offline Semgrep runs the native `semgrep-core` 1.189.0, extracted from the reviewed wheel with 27 pinned file hashes, against the hashed M0 canary rule. The sandbox holds only the verified artifact, the host loader, libc and `uname`, a null trust anchor, the rules, the targets and the read-only snapshot. Limits are 1 GiB, 64 tasks, 1 CPU, 120 s and 128 MiB scratch.

Spike findings now enforced:
- The Python-CLI mode of the binary aborts without CA certificates, so it is never used.
- Engine mode needs `uname` and a trust store, so those two are supplied as reviewed host pieces.
- Prefilters hide parse failures, so they are disabled.
- Exit 0 accompanies `PartialParsing`, so coverage compares submitted targets with `paths.scanned` and errors.
- `# nosemgrep` results are reported with `is_ignored` and counted.

Evidence (local, CachyOS, Python 3.14 environment): 128 engine tests passed in four consecutive full runs, with zero `argus-*` units left afterwards. These include:

- **Sandbox probes:** UID 65534 through a single-ID userns map, `CapEff` 0, `NoNewPrivs` 1, only `lo`, a host-loopback listener that received nothing, and no `/home`, `/etc`, runtime-dir, bus or Docker/Podman socket paths. Writes to the root and to a read-only bind fail with EROFS, and scratch overflow fails with ENOSPC. Effective cgroup files read back the configured memory, swap, PID and CPU values, and fork failures are counted at the PID limit.
- **Fault cases:** OOM, timeout, cancellation, exit 42, stdout overflow and a bounded stderr tail. An unrelated control unit survived every case.
- **Real Semgrep:** a hit on the positive fixture and none on the negative control; parse error reported as incomplete; deterministic results and execution digest; and real timeout, OOM, cancellation and output-limit results.

Two test defects were found and fixed:
- The memory probe allocated untouched zero pages that the cgroup never charged.
- Effective-limit capture could race process exit; it now retries until all kernel files are read.

Ruff, mypy strict and `benchmarks/check-development.sh` (exit 0) passed. Under its clean environment the eight live Semgrep tests skipped visibly because the artifact lives under the real home directory.

Not established:
- hosted-CI containment (no bubblewrap there, so those tests skip)
- a seccomp filter (Seccomp 0 observed)
- pinned host glibc
- guaranteed limit observation for very short runs
- a snapshots-root filesystem quota
- fenced digest persistence (M4)

G07 has not passed; normalization, deduplication, coverage reporting, CLI and SARIF are Phase 2.

## M1 Phase 1 slice 1: immutable snapshot ingestion · 2026-12-16

Implemented `engine/argus/snapshot` (standard library and system Git only; no new dependencies, locks unchanged). A full commit ID from an operator-approved local source is exported by walking raw Git objects with a fresh environment, no system/global config, no replace objects, lazy fetch or hooks, into a private per-scan snapshot. Unsafe entries reject the whole export, binary/non-UTF-8/oversized files are listed exclusions, bounds come from CAPACITY_OPERATIONS, publication is fsynced and atomic no-replace, and retries re-verify every file against the recorded digest. Missing or corrupt sealed input is terminal.

Evidence: 66 engine tests passed locally (Python 3.14 local environment), including symbolic/abbreviated/missing/non-commit IDs, unapproved and redirected sources, `.git` aliases, traversal, separators inside entry names, control/invalid UTF-8 names, case/NFC and file/directory collisions, symlinks, gitlinks, non-canonical modes, hook/filter/config execution canaries, replace refs, entry/byte/path/depth/manifest/wall-time limits with no partial output, a staging symlink race, tampered and forged snapshots, working-tree and history changes after sealing, and pinned golden commit/digest. Ruff, mypy strict and `benchmarks/check-development.sh` passed locally; CI now runs the engine tests.

Not established: ingestion process isolation and resource bounds, read-only consumer mounts, scoped cleanup of interrupted staging directories, `objects/pack` symlink inspection, and fenced persistence of the recorded digest (M4). Path byte/depth bounds (1,024/64) and including `source_id`/`wall_seconds` in the digest await owner review. Scanner integration has not started.

## Amended M0 acceptance audit · 2026-12-13

| Check | Evidence and result |
|---|---|
| PostgreSQL and Compose | PostgreSQL 17.12 from the verified image passed authenticated SQL in a rootless, network-disabled container. The corrected live Compose run validated the Compose binary and image manifest, waited for service health, returned `argus|42`, removed its exact container, volume and network, passed the empty container/network/volume and port-55432 checks, and emitted `ARGUS_POSTGRES_COMPOSE_LIVE_OK`. Evidence: `benchmarks/runs/pg-compose.ZRD4MYEI`. |
| Scanner and parser | Tree-sitter 0.27.0 with pinned Python 0.25.0, JavaScript 0.25.0 and TypeScript 0.23.2 grammars passed inert Python/JavaScript/TypeScript/TSX parse checks on CPython 3.13.18 using reviewed local wheels. Semgrep 1.189.0 on CPython 3.13.18 passed a sanitized offline local canary using the generator's `*.py` include glob; the local rule SHA-256 is `10e785b82693c623560b11f1b8632458a6dedc82b7d6950e8a4669211840417d`. These establish the tested binaries and fixtures only, not full generator behavior or M1 isolation. |
| One-month generator — deferred to M8 | The pinned November 2026 NVD query returned 17,750 records. The owner-approved M8 deferral preserves the clearly non-equivalent feasibility scope, excluded from official scoring; the published-method equivalence question remains unresolved. Semgrep 1.189.0 profile resolution contains 80 packages; zero OSV hits and all 1,026 locked wheel hashes matched PyPI version metadata. However, `uv pip check` reports two upstream metadata conflicts: Semgrep declares `mcp==1.29.0` but the reviewed fixed version is 1.30.0, and declares `wcmatch~=8.3` while the reviewed fixed version is 11.2. An offline CPython 3.13.18 scan smoke passed with both overrides, but that does not make the combination upstream-supported. `universal-ctags` 6.2.1 was verified by CachyOS package signature, extracted without installation, and passed an inert function-tag test. The generator has not run: its arbitrary Git clone workload still lacks a qualified network-constrained disposable runtime, and no complete pinned local methodology bundle exists. The local one-rule canary is not the original methodology bundle. There is no generated artifact and no official scoring. Do not execute until the dependency compatibility and rule-bundle/isolation gates are met. These generator findings are separate from analyzer-only `diskcache`/`orjson`; neither set is suppressed. |
| Grouping, payload and split | Verified all 2,737 rows across 275 raw repository/commit groups using the pinned grouping method. The inert compatibility smoke verified the pinned task's payload projection and scorer behavior. A single committed trusted file exported without history. GitHub fork ancestry and shared commit IDs were checked. Seed 42 gave 151 dev and 2,586 held-out findings with zero exclusions. The scorer-only manifest reproduced byte-for-byte, SHA-256 `841e4de6d55c0c7d234f8701c74962ef8b7426dd5d7f25960568020ac624ed10`. The metadata and split are owner-only in ignored `benchmarks/runs/sastbench-scorer.Re8wSQkf`. |
| Shared contracts | Implemented 27 versioned root contracts in `packages/contracts` across API, engine IPC, checkpoints, reports, usage and evaluation import/page families. Generated Draft 2020-12 schemas and shared valid/invalid fixtures passed four parity tests with Pydantic 2.14.4 and the trusted jsonschema 4.26.0 validator. Structural parity is tested; path/credential policy and count arithmetic remain Pydantic semantic checks. Live API/worker/IPC/database/artifact/import integration remains pending because those boundaries do not exist yet. |
| Hosted CI and trace | [GitHub Actions run 49089355915](https://github.com/aayush2724/Argus/actions/runs/49089355915) passed on `fec075a57b8ae73931516b80da41e67a8b5e387b`. The sole job, `verify`, and all four steps passed on CPython 3.13.18. Logs show six API tests, 15 subtests, worker/engine entry points, Ruff, mypy, canonical JSON and Pydantic checks, and five shared-contract tests including the engine-request trace round trip. One Starlette/httpx deprecation warning remains. |
| VM preparation and containment | G01 passed pinned staging, SSH denial, VM exit, sealing and backing-chain verification. The shutdown guard rejected a simulated QMP timeout (exit 124) and a shutdown event with a surviving inert child (exit 1). Neither case reached sealing. G02 passed offline BusyBox isolation and Q06 product rehearsal, with scoped cleanup. See the recorded VM staging, BusyBox and Q06 results below. |
| Evaluator boundary and fencing | G03 passed the pinned-task compatibility smoke and inert Q07 rehearsal under the amended roadmap. G04 passed grouping, payload parity, history-free export and the frozen family split. G06 passed inert controller exclusivity, late-start rejection, scoped cleanup, takeover and reboot/crash reconciliation. See the recorded evaluator and ownership runs below. |
| Documentation qualification | All 27 Mermaid diagrams rendered without Node.js and their SVGs parsed. Shared schemas and canonical fixtures passed their recorded validation. No frontend script is currently vendored. |

G05 foundation evidence is covered by the live PostgreSQL, tooling, contracts and hosted CI rows. M0 acceptance applies to the exercised topologies and contracts. M1 owns the implemented scanner workflow and its containment tests. M2 owns official Argus adapter CLI integration and D10 compatibility. M4 owns durable recovery, real stale-write transactions and runtime trace propagation. M6 retains the quarantined original analyzer gate. M8 owns the deferred generator run and its research limitations.

### Owner-approved amendment: November generator feasibility · 2026-12-13

The initial Semgrep 1.157.0 candidate lock (79 packages) reported OSV advisories for MCP SDK 1.23.3, OpenTelemetry API 1.37.0, PyJWT 2.12.1 and wcmatch 8.5.2. MCP, OpenTelemetry and wcmatch were Semgrep dependencies; PyJWT was an MCP dependency. That historical candidate was not installed or executed. It is separate from the quarantined analyzer's diskcache/orjson findings. The reviewed Semgrep 1.189.0 replacement profile and its remaining metadata incompatibilities are documented below.

The original approval defined this feasibility run subject to a fully reviewed dependency set, a pinned and hashed local rule bundle, explicit `non-equivalent to the original published methodology` labeling, exclusion from official scoring, and preservation of original-methodology equivalence as an unresolved research limitation. This approval is recorded in [ADR-004](docs/ADR-004-execution-contracts.md#owner-approved-amendment-november-generator-feasibility--2026-12-13). The 80-package reviewed override profile has no known OSV hits and exact artifact hashes, but retains the two Semgrep metadata incompatibilities listed above. The constrained local scanner smoke does not establish support for the full generator. The owner subsequently moved this run to M8 before any recent-slice claim. No output was produced. A secure end-to-end feasibility run remains blocked until those constraints are resolved without executing unreviewed dependencies, the local rule bundle is frozen, and Git clone/network execution is isolated.

### Additional M0 qualification evidence · 2026-12-13

- Tree-sitter and Semgrep inputs passed the listed CPython 3.13.18 inert runtime checks. No untrusted repository code was run.
- Added a contract-only traceparent round-trip check for a versioned `engine.request`; it preserves trace context and scan/attempt/execution IDs through canonical JSON framing. This is feasibility evidence, not API-to-worker runtime propagation, telemetry export, or M4 functionality.
- Rendered all 27 documentation Mermaid fences using the temporary Node-free profile under `/tmp/argus-mermaid-env`; every SVG passed standard-library XML parsing and SVG root/dimension checks. This found semicolon punctuation that Mermaid 12 treated as statement separators in sequence messages. Replaced those separators with commas without changing flow meaning, then rerendered all diagrams successfully (`ARGUS_MERMAID_RENDER_OK 27`). The temporary profile's 50 wheel hashes matched PyPI metadata and OSV returned zero hits; the renderer is not an Argus runtime dependency. See [validation details](docs/CONTRACT_VALIDATION.md), including the renderer's missing PyPI provenance attestation.
- The hash-pinned local CI workflow passed in an isolated temporary environment: API tests 6/6 plus 16 subtests; worker and engine entry points; Ruff and mypy; canonical JSON and Pydantic checks; all five shared contract tests including trace-context round trip. One non-blocking Starlette/httpx deprecation warning remains. Hosted results are recorded in the audit above.
- No frontend JavaScript artifact exists to pin. The original bundled analyzer remains quarantined under the owner-approved D07 amendment.

The frontend currently consists of `index.html` and local `app.css`; static inspection found no script tag, CDN URL or vendored JavaScript asset. There is therefore no frontend artifact to pin today. If HTMX or another browser library is introduced in M5, record source, release, digest and license before use.

The manual hosted workflow is read-only and Node-free, with a ten-minute job timeout. Local `benchmarks/run-ci.sh` includes the new contract parity suite. Hosted verification passed on the selected checkpoint as recorded above. External branch protection and Actions policy were not inspected in this audit.

## PostgreSQL Compose session-bus diagnosis · 2026-12-13

- Reviewed `/home/aayush27/Documents/Argus/benchmarks/runs/pg-compose.ET6yIEKf`. Image manifest and Compose binary checks passed; startup failed when netavark could not contact the user scope bus. The helper had set `XDG_RUNTIME_DIR` to its private per-run directory, which hid `/run/user/<uid>/bus` and `/run/user/<uid>/systemd/private` from netavark and Podman's systemd healthcheck integration. The failure was caused by helper environment sanitization, not a missing host systemd user session. A read-only check outside the sandbox confirmed `systemctl --user show-environment` succeeds.
- `cleanup.log` records removal of only `argus-m0pg-postgres-1`, `argus-m0pg_argus_dev_data`, and `argus-m0pg_dev_db`. The failed run's private store remains as preserved evidence; the retry helper now refuses to delete it unless its container, exact Compose network and volume are absent.
- Updated the helper to require the caller's actual owned mode-0700 runtime directory, owned bus socket and a working `systemctl --user` session. It injects only the explicit user bus address/runtime path while retaining the isolated HOME, TMPDIR, Podman root/runroot and private API socket. The corrected retry in `benchmarks/runs/pg-compose.ZRD4MYEI` emitted `ARGUS_POSTGRES_COMPOSE_LIVE_OK argus|42`; the script's final scoped inventory and listener assertions passed. The run left only private storage bookkeeping and preserved logs.

## M0 inert compatibility and independent readiness · 2026-12-13

- Verified the active dependency chain `dspy-ai 3.5.0 → dspy 3.5.0 → diskcache 5.6.3 / orjson 3.13.0`. Both are mandatory DSPy dependencies. Latest published releases and the recorded advisories provide no fixed version. DSPy initializes the disk cache at import; the bundled agent's later no-cache option cannot remove it. Orjson remains imported with disk cache off. The verified wheelhouse remains quarantined, and no original analyzer or scorer source was modified.
- The [inert compatibility smoke](benchmarks/SMOKE.md#inert-compatibility-smoke) passed against the verified pinned task. It exchanged real loopback HTTP, preserved payload and correctness behavior, handled per-finding and startup failures, rejected synthetic credential forwarding, and closed only its owned listener. It did not execute the original analyzer, official CLI, a model, or a Docker launch.
- The verified CPython 3.14 Tree-sitter binding parsed inert Python, JavaScript, TypeScript and TSX snippets successfully. PostgreSQL 17.12's official linux/amd64 manifest, config and 13 compressed/uncompressed layers matched. The opt-in Compose definition passed static and live checks; the corrected run returned authenticated SQL `argus|42` and passed exact teardown and loopback checks.
- At that checkpoint, the reusable Node-free development check passed six tests, 16 subtests, worker/engine entry points, Ruff and mypy. The signed-validator fixture and canonical suites passed again. The then-pending full shared models and Pydantic parity are now implemented and fixture-validated as recorded in the current audit above; hosted CI and scanner production inputs remain pending.

## M0 Q07 inert evaluator rehearsal passed · 2026-12-13

- Independently checked all 145 lines in `run.bbJUtXrp/evaluator-serial.0HbfAHnm.log`. The trusted evaluator passed its private HTTP and payload boundary. Four tool runs passed label/history, credential/socket and endpoint exclusion, read-only snapshot/root, and the measured Q06 cgroup limits. The controlled failure, SIGKILL and timeout removed their exact workloads while the same control survived. The evaluator's own interruption and exact teardown passed, followed by both final markers. The network and volume inventory checks covered the inert topology.
- Independently confirmed no QEMU process or TCP 22227 listener, matching sealed-base checksum, and a healthy 46.2 MiB overlay with a direct backing chain.
- Closed the synthetic rehearsal only. The pinned SastBench runner still has unsafe stock launch behavior, described in the [actual pinned topology review](docs/M0_RUNTIME_QUALIFICATION.md#actual-pinned-topology-preflight). No official evaluator or analyzer was executed.

## M0 pinned evaluator artifact and development preflight · 2026-12-13

- Verified the official Python 3.10 slim base candidate for linux/amd64 by exact platform manifest, raw config, four compressed layers and four uncompressed digests at `/tmp/argus-evaluator-base.ZYHD0qPz`. The platform digest is `sha256:7b6bd969dda3ecfca0655524e338b57a8b8cd692a9362e3d55b5a3ef49b07256`. An analyzer image has not been built.
- Resolved wheel-only candidates using the pinned source requirements. Verified 25 evaluator CPython 3.12 and 78 oneshot CPython 3.10 wheels against the resolved hashes at `/tmp/argus-sastbench-inputs.rjnj0V3Z`. OSV matched `diskcache==5.6.3` and `orjson==3.13.0` in the oneshot bundle. The matching records published no fixed version. These wheels are retained for review. They were not installed or imported.
- Compared all 42 distinct locked application/engine releases against public PyPI release metadata. Project links, release identities, sizes and artifact hashes were reviewed. The recorded links identify upstream projects and do not establish independent publisher signer attestations. The chosen locked development wheels installed without builds in private temporary environments. Six API/scaffold tests and 14 subtests passed. Worker and engine entry points, Ruff and mypy passed. Starlette emitted a TestClient deprecation warning about its httpx backend. Compose/PostgreSQL readiness and CI remain pending.
- Verified exact candidate wheel bytes for Semgrep 1.189.0, Tree-sitter 0.27.0 bindings for CPython 3.13 and 3.14, and Python 0.25.0, JavaScript 0.25.0 and TypeScript 0.23.2 grammars. [Artifact review](docs/DEPENDENCIES.md) holds the scope. Rule-bundle selection and runtime parser ABI/scanner checks remain pending.
- At that checkpoint, the signed-validator contract suite, canonical vectors and local pinned cleanup patch check passed. Shared production contract models and Pydantic parity were then pending; see the current audit above for their later completion and the remaining runtime-boundary work.

## M0 Q07 rehearsal readiness failure · 2026-12-13

- Independently inspected `run.bbJUtXrp/evaluator-serial.ej8NkYqN.log`. The guest verified the archive and loaded the pinned BusyBox image into the private daemon. The gate failed `test -f "$work/evaluator/ready"` because the evaluator service could not read `/mnt/fixture_analyzer.py`. The ISO retained UID 1000 and mode 0600 on that file, while the root service runs with no DAC override. HTTP, tool isolation and scoped interruption assertions were not reached.
- `ARGUS_BUSYBOX_FAILURE_CLEANUP_OK` confirms cleanup of the failed service and its cgroup, private daemon/socket, runtime processes and scratch. No tool container was started. The sealed base matched and the staged overlay passed QCOW2 integrity and direct backing-chain inspection once unlocked. The corrected CD copies both reviewed scripts to root-owned mode 0400 files outside the service-writable subtree.
- Generated and checked both uv lockfiles. OSV returned zero matches for 42 distinct locked public package versions. Reverified the signed Ubuntu ISO manifest and ISO bytes, the sealed base, the BusyBox manifest/config/layer/archive, and the exact SastBench checkout and dataset. No upstream evaluator code was run.
- At that checkpoint, four illustrative schemas and eleven fixtures were checked using privately extracted, distribution-signed validator packages with UUID and RFC 3339 format checking. Complete shared schemas and Pydantic parity were then pending; see the current audit above for the later canonical package validation.

## M0 Q06 product isolation passed · 2026-12-12

- Independently checked all four workload configurations in `run.nj8G4G5Z/product-serial.Uc2vCEeX.log`. The normal, failure, interruption and timeout runs each passed read-only snapshot/root, credential/socket exclusion, no network, namespace separation, UID/GID mapping observation, 4 MiB scratch and live cgroup limits. The four Docker configurations expose only the approved non-recursive read-only snapshot. The in-container UID/GID was 65534; the logged maps show no user namespace remap.
- Verified exit 42, SIGKILL with main status 9, and watchdog timeout with main status 15. Each removed its exact container and checked its owner/container cgroups. The same unrelated control container and PID survived all three cases before explicit teardown. All three final markers appeared.
- Independently confirmed no QEMU process or TCP 22227 listener, matching base checksum, and a healthy 45.4 MiB overlay with the expected direct backing chain.

## M0 Q07 pinned source restored · 2026-12-12

- Fetched only `b8d95b7720491b21d039b7504999577ba7ebb12b` from `https://github.com/RivalSecurity/sastbench.git` to a private bare object store using HTTPS, an empty home and no checkout. Strict Git object checks passed. Verified the dataset's recorded SHA-256 `57c765633bdefc2130d3725dd9648bc49b85456e4dd733c55f49d44d883c9487` on the committed blob and clean detached checkout at `/tmp/argus-sastbench-m0`. The static startup-cleanup patch test passed without executing upstream code.
- Reviewed the pinned evaluator, task, Docker/Compose helpers and bundled launch definitions. The official evaluator keeps ground truth for scoring, but its upstream tool worktree, credential plumbing, unpinned builds and broad cleanup still need containment. The prepared CD rehearsal uses only local inert code and the already verified BusyBox fixture. Live Q07 rehearsal and qualification of the actual pinned topology remain pending.
- Verified Q07 Bash and systemd unit syntax, pinned BusyBox applets, and the extracted CD fixture and digest. Local loopback tests passed payload exclusion, credential rejection and the fixture's SIGKILL path. The Git commit contains a signature header; acquisition verification used HTTPS and the exact Git object ID, without independent signer-key verification.

## M0 Q06 interruption harness correction · 2026-12-12

- Independently checked `run.nj8G4G5Z/product-serial.qec2bdSm.log`. The baseline and deliberate exit-42 case passed the snapshot, container credential/socket exclusion, namespace and measured cgroup checks. The deliberate failure removed only its workload and left the same control PID running. The interrupt container passed the same isolation checks and had a live controller child before injection.
- The interrupt assertion expected systemd `Result=signal`, but systemd expanded `$$` in the inline command to a literal `$` before passing it to Bash. The journal shows the invalid kill argument, exit status 1 and `Result=exit-code`. Systemd also attempted to expand the controller environment assertion, so that assertion was not established by the failed run. The timeout and final success path were not reached.
- `ARGUS_BUSYBOX_FAILURE_CLEANUP_OK` follows exact removal of the interrupted workload and control. The cleanup checks covered the owner cgroup, private daemon, socket, processes and scratch mount. The sealed-base checksum matched. The overlay was still locked by the offline guest during inspection and needs an integrity check after normal shutdown.
- The controller now runs a private Bash script via a file path. It still starts with a clean environment and checks the fake credential is absent. The gate checks SIGKILL status 9 as well as systemd's signal result and records the actual result for all three fault cases.
- Host verification passed for the pinned archive, rebuilt CD contents, shell and systemd syntax, exit 42 and SIGKILL under stubbed Docker, credential rejection and the three phase result assertions. The corrected live interrupt and watchdog cases still need a guest run.

## M0 unacknowledged-start and abrupt-restart suite passed · 2026-12-12

- In `run.CdzlbApr/ownership-abrupt-cut-serial.SopFaJ9T.log`, verified both pending-start scenarios. One dispatch was still invisible and one unit was queued with the reply withheld from the controller. The gate held cleanup certification, rejected the delayed stale generation, proved the exact prior unit absent without workload execution, and removed each inert replacement by exact identity. The sibling `.log.cut` confirms the private QEMU monitor acknowledged exit.
- In `ownership-abrupt-resume-serial.0PjpuqUX.log`, verified the transition from `da3ef7f9-24e3-409c-85c5-b66b01a59f53` to `b3ed1692-49e9-48c5-a4f8-7ea00b13d43a`. The final marker requires the saved unit absent, the old start generation rejected and the replacement reconciled. It does not qualify physical power loss or stale application writes.
- The operator reported both phases' host checks passed. Independently confirmed no QEMU process or TCP 22227 listener, a matching sealed-base checksum, and an intact 27.2 MiB overlay with the expected direct backing chain. Prepared Q06 normal, failure, interruption and watchdog runs with a synthetic snapshot, credential canaries and an unrelated control container. Live Q06 evidence remains pending.
- Q06 shell syntax, wrapper CD and archive arguments, pinned applets, mount allowlist, injected exit and scoped removal fixtures plus the four scaffold security tests passed. The watchdog and actual Docker/systemd recovery require the guest run.

## M0 expanded two-boot ownership suite passed · 2026-12-12

- Independently checked `run.vP38GXBc/ownership-recovery-serial.zB0d86kl.log`. It records the before-registration, after-registration and queued-launch fences, denial while the runtime was live, cleaner takeover before and after stop, watchdog expiry, exact unit absence and both reboot markers.
- `ownership-recovery-serial.uSoLPmfH.log` shows boot ID `f633566f-048e-4e69-989a-fbf290ef73ea` changed to `fd35d7e8-4d15-47aa-8289-154296bbfeea`. The suite verified that the old runtime was absent, rejected the stale generation, stopped the replacement and emitted `ARGUS_M0_OWNERSHIP_RECOVERY_PROBE_OK`.
- The operator reported passing intermediate host checks and graceful final shutdown. Independently confirmed current listener and QEMU cleanup, matching sealed-base checksum, and QCOW2 integrity and direct backing chain for the 33.5 MiB overlay.
- Prepared the next disposable sequence for withheld start acknowledgements and QEMU-initiated guest interruption. The product snapshot profile and pinned evaluator review are separate. Stale application writes remain scheduled against the actual application transaction boundary.
- Shell syntax, CD extraction, mount allowlist fixtures and `git diff --check` passed. Diskless QEMU acknowledged the monitor exit command. Simulated recovery passed both withheld acknowledgement cases and rejected same-boot and surviving-unit resumes. Live abrupt recovery and the product profile remain pending.

## M0 first live runtime ownership probe passed · 2026-12-12

- Independently checked `run.OrseJDMm/ownership-serial.bQNAu5ZQ.log`. On boot `1a1f6753-63c4-4a92-a836-beaa32803fea`, a second controller was denied while the owner held the slot. After SIGKILL, the replacement found the exact live service cgroup `/system.slice/argus-ownership-md2gy2i1.service`, stopped and verified it empty, and rejected the delayed old launch. All four pass lines and `ARGUS_M0_OWNERSHIP_PROBE_OK` were present.
- Operator reported graceful shutdown. Independent host checks found no QEMU process or TCP 22227 listener. The base checksum matched; read-only QCOW2 checks passed for the 18.9 MiB overlay and its direct sealed-base backing chain. The ownership log did not capture a QMP shutdown event.
- Prepared a separate CD mode for registration/queued-launch crash barriers, cleanup takeover, live-runtime rejection, watchdog expiry and across-boot reconciliation. Its guest run and the product/evaluator boundary checks remain pending.

## M0 BusyBox isolation and teardown passed · 2026-12-12

- Independently checked `run.xICAlr17/busybox-serial.7RtlV7hh.log`. Ubuntu 24.04.5 with Docker Engine 29.1.3 verified the staged archive and loaded the pinned image. `ARGUS_BUSYBOX_PROBE_OK` passed the runtime UID/GID, networking, capabilities, guest-file/socket, read-only root and writable-scratch checks. Docker inspection recorded `none` networking, an unprivileged container, bounded logs, and the restricted scratch mount. The guest reported no external mounts.
- The gate measured 64 MiB memory, zero swap, half a CPU and 16 PIDs in the live cgroup. It verified namespace separation, removed the exact container, and emitted `ARGUS_BUSYBOX_ISOLATION_AND_TEARDOWN_OK` after the private daemon, socket, processes and tmpfs were cleaned up.
- The operator reported graceful shutdown. Independent host checks found no QEMU process or TCP 22227 listener. The sealed base still matched its recorded digest at mode 0400, and the overlay passed QCOW2 integrity with the expected two-image backing chain. The BusyBox gate did not capture a QMP shutdown event.
- The BusyBox baseline qualifies a single pinned container in this offline VM. Ownership, crash recovery, stale launch prevention and both production-shaped isolation boundaries require separate evidence.
- Prepared the first inert ownership CD probe. Shell syntax, archive verification, CD extraction, scaffold security tests, and the inert benchmark support/HTTP tests passed. A simulated runtime passed cleanup and a simulated task leak was rejected. Live ownership results are pending. The pinned evaluator patch test was skipped because its checkout was absent, and web tests remain dependency-blocked.

## M0 BusyBox probe exited after startup · 2026-12-12

- In `run.xICAlr17/busybox-serial.M0mnsqwS.log`, Ubuntu 24.04.5 and Docker Engine 29.1.3 verified the staged archive and started the container on Docker's `none` network. The container exited before its probe marker. The old probe did not name failed assertions or log the output of an exited container, so the saved log cannot establish the first failed assertion.
- The log shows removal of the exact container and `ARGUS_BUSYBOX_FAILURE_CLEANUP_OK`. This records successful cleanup of the private service, socket, runtime processes and tmpfs. The sealed-base and host archive checksums still matched. QEMU was still running offline at inspection, so the overlay remains locked until graceful shutdown.
- Corrected the root-mount check to accept a read-only VFS backing subdirectory mounted at `/`. Added named probe failures and serial capture on early exit. The gate now also requires successful route, namespace and empty-daemon queries before accepting their results.

## M0 BusyBox guest startup failure · 2026-12-12

- In `run.xICAlr17/busybox-serial.9mtokSja.log`, the guest reported `fixture.tar: OK` and loaded the pinned image. Docker Engine 29.1.3 refused startup because compression was enabled with a one-file log limit. The container probe did not run.
- The failure handler removed the exact container. The serial log did not record the result of private daemon, socket and tmpfs teardown before guest shutdown. The host check found no QEMU process or TCP 22227 listener. The sealed base checksum matched and the staged overlay passed read-only QCOW2 integrity and backing-chain checks.
- The corrected CD gate disables log compression while retaining the one-file limit and `1m` rotation threshold. It records the result of failure-path cleanup and retains the original failure status. The offline isolation and teardown gate still needs a passing guest run.

## M0 BusyBox archive verified on CachyOS · 2026-12-12

- Independently rehashed the saved registry manifest and image config in private acquisition directory `argus-busybox-acquire.gIOT1cm7`. Both hashes matched the approved pins. The manifest points to the pinned config, which declares `linux/amd64` and a single filesystem layer. The acquisition record identifies Skopeo 1.25.2, commit `bd981d14098835b559d02e7ca46d2a9696490e12`, package `1.25.2-1.1`.
- Reran the read-only archive checker. The archive contains the pinned config and its single uncompressed layer matched DiffID `sha256:694513db893ff4e10dc49777fded0ab7c3126938f95834c705d8e4c267101cca`. The 1,737,728-byte tar matched both the recorded sidecar and independently supplied transfer SHA-256 `b4c752248f571a0fc47e9ed8c9feec289898f39b867fc48f852985a2df73a1f8`. The checker output also matched the saved acquisition report.
- At acquisition, the sealed base still matched its saved checksum and the disposable overlay passed QCOW2 integrity and points to that base. See the startup failure entry above for subsequent guest evidence and the [offline container isolation and teardown gate](benchmarks/vm/BUSYBOX_GATE.md) for the retry.

## M0 VM staging gate passed · 2026-12-12

- Independently checked private run `run.verify.s96lhoIC`. Transfer files matched byte for byte; logs captured `/incoming`, the read/write jail denials, PTY/shell/command and TCP/Unix socket forwarding denials, and the client agent request with explicit guest refusal. QEMU recorded `guest: true, reason: guest-shutdown`. A host check found no QEMU process and no listener on TCP 22227.
- Sealed base mode is 0400. Independently recomputed SHA-256 `55ec5b25ce2fa5c653a8e742409814512660eb6d9ae0145823108fbd4453b8b3` against the saved record. Both base and `run.xICAlr17/guest.qcow2` passed `qemu-img check`; the overlay chain contains exactly that overlay and the sealed base. The unsealed `guest.qcow2` is absent.
- Prepared the [Ubuntu BusyBox gate](benchmarks/vm/BUSYBOX_GATE.md) with a pinned acquisition procedure, archive checker and offline guest probe. No fixture was acquired or executed. Container isolation, runtime ownership/fencing, product and evaluator qualification, and official smoke remain pending.

## M0 staging repair prepared

- The failed live transcript still reports `subsystem request failed on channel 0`. The original dedicated SSH config omitted the SFTP subsystem mapping. The candidate QCOW2 passed read-only integrity and the stored pre-run SHA-256, and the provisioning marker and serial public host key matched the stored pin. Host KVM access was confirmed through the approved host check. The sandbox has no KVM device.
- Prepared an offline console repair that preserves the host key and staging account, adds the SFTP mapping and chroot, and restricts writes to `/incoming`. The verifier now requires pinned transfer and guest-side forwarding-denial evidence, bounds its probes, and requires guest shutdown and QEMU/listener exit before sealing. The staging user no longer reads the guest package database.
- Bash syntax, host OpenSSH effective settings with a throwaway key, synthetic QMP guest/host shutdown cases, and `git diff --check` passed. Guest repair, live SSH checks, graceful shutdown and base/overlay sealing remain pending the console steps in the [VM runbook](benchmarks/vm/README.md). Neither BusyBox nor the evaluator was run.

## M0 live staging and agent probe follow-up

- The owner applied the guest repair. `run.verify.GjwelP21` captured passing pinned SFTP, byte-for-byte transfer, jail read/write denials, PTY/shell/command denials and TCP/Unix socket forwarding denials. `agent-client.log` confirmed a command denial but lacked a forwarding request. The verifier stopped at the client log assertion before checking the guest diagnostic or requesting graceful shutdown. QEMU recorded SIGTERM from the cleanup path.
- Host inspection found no QEMU process or listener on port 22227. Both QCOW2 files passed integrity checks, the candidate matched the run's pre-boot checksum, and the preserved temporary overlay still points to the unsealed candidate. No `base.qcow2` or top-level sealing checksum exists.
- Fixed the host probe to point OpenSSH at its disposable empty agent and recognize the current and older client log wording. The verifier still requires explicit client request and guest refusal evidence. Run the verifier again from CachyOS with the guest off. Agent forwarding denial, graceful shutdown and sealing remain pending.

## Architecture consistency review · 2026-12-12

- Reconciled active ERDs, database constraints/transactions, sequence and state diagrams, APIs, LLD, failure matrix and test mappings with accepted ADR-004: private per-scan immutable commit snapshots and controlled manual retention; no automatic snapshot registry or post-completion correction subsystem; conservative uncertain-call bounds; runtime fencing mechanism open. Existing unrelated SFTP edits were preserved.
- Reviewed all 36 requirement mappings for semantic coverage and milestone fit; strengthened tests for immutable inputs, evaluator confidence compatibility, privacy, manual retention, and resource qualification. Added [M0 runtime qualification](docs/M0_RUNTIME_QUALIFICATION.md).
- Narrow checks passed for 27 diagram blocks, sequence participants and ER entities, all 14 illustrative JSON files parsing, immutable commit/decimal patterns and 36 mapped requirement IDs. No trusted local Draft 2020-12 validator or approved Node-free Mermaid renderer was found; actual schema/fixture validation and diagram rendering remain pending. [Exact validation procedure](docs/CONTRACT_VALIDATION.md). No dependencies, infrastructure or runtime components were installed or changed. M0 remains incomplete.

## Owner decisions and freeze candidate · 2026-12-11

- Owner accepted scoped D01–D10; [ADR-004](docs/ADR-004-execution-contracts.md) records accepted invariants and explicit deferrals. The [freeze candidate](docs/ARCHITECTURE_FREEZE.md) lists contradictions and unresolved qualification. The owner reports 16 GB RAM, eight logical CPUs and GTX 1650; prior free-memory readings remain historical, while 8 GB is an unverified minimum target.
- Eleven illustrative JSON files parse and all 36 requirement IDs have traceability rows; these checks do not establish JSON Schema validity or semantic traceability. No approved Node-free Mermaid validator or installed JSON Schema validator was found; an offline isolated uv resolution found no cached `jsonschema`. No dependencies were installed. Mermaid rendering and complete schema/fixture validation remain pending.
- Existing physical database and flow diagrams still depict deferred registry/correction mechanisms; they are explicitly marked superseded, not reconciled. Therefore this package is not yet a consistent implementation-ready freeze. M0 remains incomplete, no infrastructure was modified and the earlier SFTP edits were preserved.

## Pre-implementation architecture review · 2026-12-11

- Expanded the review package in response to the full architecture brief: [index/status/decision register](docs/README.md), requirements REQ-01–REQ-36, system/module models, full proposed PostgreSQL column/ER/transaction specification, HTTP/IPC contracts, sixteen sequence flows and state machines, security controls SC01–SC18, failures F01–F20, provisional laptop capacity/retention/restore policy, and test traceability T-01–T-36/C01–C18. Added illustrative JSON schemas/fixtures under `docs/contracts`, not runtime code.
- Corrected the earlier ADR-004 label: it is **proposed for owner review**, not accepted and not a new plan revision. D01–D10 distinguish proposed refinements, smaller alternatives and open qualifications. The accepted Revision 5 plan and all original M0 acceptance items remain in force. No implementation approval is inferred from this package.
- Expanded-package static checks passed: 24 Markdown files, 151 local links/anchors, 27 balanced Mermaid fences including all 16 requested sequence flows, seven inline JSON examples and eleven strict JSON files. ID coverage/uniqueness checks passed for requirements, tests, races, controls, failures, findings, gates and proposed decisions. Mermaid rendering and full JSON Schema/Pydantic validation were not run; no validator/dependencies were installed. No runtime gates were executed. Git HEAD remained `0755df5476affeb4b3b7be3db2cf153ac60963a0`; no commit, push or history rewrite occurred.

- Reviewed Revision 5 plans, all existing ADRs, architecture/database/threat/evaluation/dependency documents, application and engine scaffolds, tests, benchmark helpers and VM tooling against the recorded checkpoint. Preserved the existing SFTP fix and pending guest repair; no VM, daemon, provider or evaluator was run for this review.
- Added the [comprehensive review](docs/PRE_IMPLEMENTATION_REVIEW.md) with evidence, findings R01–R15, HLD/LLD contracts, transaction and runtime fencing, snapshot identity, dispatch accounting, immutable artifacts, browser policy, resource/retention limits and acceptance gates G01–G14. [ADR-004](docs/ADR-004-execution-contracts.md) records the design refinements. Updated domain summaries and checklist links to use the same contracts.
- Kept the Python-first stack, single worker slot, PostgreSQL ownership, independent official evaluator, zero-paid-spend default and milestone dependencies. M0 qualification remains incomplete and M1 has not started. Review requirements and proposed resource defaults are not measured results.
- Documentation validation passed across nine review/domain/planning files: 73 local links and anchors resolved, 15 finding IDs and 14 gate IDs were unique, code fences were balanced, and `git diff --check` passed. No dependency-backed, PostgreSQL or containment tests were run for this documentation-only review.

## M0 live staging attempt · 2026-12-11

- Ran `bash benchmarks/vm/argus-m0-verify.sh` with host execution. The temporary KVM overlay booted and SSH reached subsystem negotiation using the serial-pinned host key, but SFTP failed with `subsystem request failed on channel 0`. Local evidence is in `~/Downloads/argus-m0-vm/run.verify.ziM6KTAD`. The helper exited 1 and stopped its VM; it did not seal the base or reach transfer, shell/forwarding denial, package inventory or final overlay acceptance checks.
- The dedicated SSH configuration lacked a `Subsystem sftp internal-sftp` declaration. Added it before the `Match` block. Host OpenSSH effective-configuration validation with a throwaway host key confirmed the subsystem, forced internal SFTP, disabled forwarding, disabled TTY and public-key authentication. The correction has not yet been applied to or tested in the guest. The [VM runbook](benchmarks/vm/README.md) records the console repair and rerun commands.
- After the failed run, read-only `qemu-img check` passed and SHA-256 verification against the helper's pre-run record confirmed the original `guest.qcow2` bytes were unchanged. The failed overlay and logs are retained. Live SFTP, base sealing, dependency locks, the offline container gate and the official smoke remain pending. No model call or paid spend occurred.

## Planning history

| Revision | Documented outcome |
|---|---|
| 2 · 2026-11-08 | Advisor-reviewed research design with the official SastBench evaluator, a frozen repository split, restricted analysis and transparent scoring. |
| 3 · 2026-11-22 | Hybrid local-first plan, provider adapters, API-owned PostgreSQL and database-independent benchmark artifacts. |
| 4 · 2026-11-22 | Durable jobs and attempts, retry/cost accounting, enforceable isolation, evidence presentation, evaluation lab and fault-injection gates. Updated the checklist and architecture references. |

## M0 source inspection

- Cloned the official SastBench repository to a temporary directory without a working-tree checkout and inspected commit `b8d95b7720491b21d039b7504999577ba7ebb12b`.
- Confirmed in the pinned source that the evaluator prepares a Git worktree, starts a Dockerized agent, calls `/preprocess` per repository/commit and sends `to_analyzer` to `/analyze` per finding. The evaluator retains ground truth for scoring.
- The evaluator mounts its worktree into the agent container. M0 still needs to prove that Argus can give its repository tools a separate, history-free snapshot and enforce network isolation. The bundled baseline is a comparison agent and does not establish those controls.
- No evaluator or generator runs, model calls, or infrastructure changes yet.

## Next implementation gate

M0 starts with pinned official evaluator and recent generator feasibility, including repository tool isolation. Record the pinned revisions, test commands, observed outcomes, costs and blockers before marking any task complete. [Milestone checklist](TODO.md)

## M0 feasibility inspection · 2026-11-24

- Cloned `https://github.com/RivalSecurity/sastbench.git` into a temporary directory and checked out `b8d95b7720491b21d039b7504999577ba7ebb12b`. This is the revision inspected, not yet a completed evaluator run or a frozen generator selection.
- The dataset at `data/sastbench-v0.1-original.json` has SHA-256 `57c765633bdefc2130d3725dd9648bc49b85456e4dd733c55f49d44d883c9487`. A local JSON count found 2,737 findings, 151 distinct repository URLs and 275 repository/commit pairs: 299 true positives and 2,438 approximate negatives. No split was created.
- Docker 29.9.2 and Compose 5.6.1 are available; access to the Docker socket required execution outside the sandbox. Universal Ctags 6.2.1 is installed; Semgrep was not found on `PATH`. The generator additionally requires Python dependencies and network access to NVD and source repositories.
- The official runner calls `cleanup_orphaned_docker_networks()` at startup. At this revision it stops and removes containers whose names start with `eval_` and removes similarly named networks without proving they belong to the current run. It also has a cleanup routine for labeled Neo4j resources. Use an isolated Docker daemon or a reviewed run-scoped mitigation before executing it on a shared daemon. The bundled analyzers are configured for remote model providers; a no-paid-call configuration still needs to be established.
- The upstream README references `data/sastbench-v0.1-jan2024-jun2024.json`, but this checkout contains `data/sastbench-v0.1-original.json` instead. Verify the intended dataset and use its actual path in the smoke command.
- No evaluator or generator run, isolation test, model call, benchmark result or paid spend occurred in this inspection. M0 acceptance items remain open.

## M0 offline protocol probe · 2026-11-24

- Ran `python3 benchmarks/probe_sastbench_protocol.py /tmp/argus-sastbench-m0` against the pinned checkout. It passed: the real upstream `process_commit` task made one preprocess call and two analyze calls for two fixture findings, forwarded their `to_analyzer` objects, and compared returned predictions with the held-back labels.
- The probe substitutes Celery, repository, Docker and HTTP interactions; it does not execute the official CLI or establish grouping, container isolation, score aggregation or end-to-end feasibility. No model call or paid spend occurred.
- The available Docker contexts point at existing daemons rather than an established dedicated test daemon. The upstream task also forwards selected host credential variables to the analyzer container. A safe official run still requires an isolated daemon or reviewed run-scoped cleanup, and a credential-free analyzer configuration.

## M0 official smoke inspection · 2026-11-24

**Stop condition reached:** no dedicated disposable Docker daemon or VM has been established. `docker context ls` lists `default` (system socket) and `desktop-linux` (Docker Desktop socket); neither is known to be isolated from other workloads. No daemon was used, no official CLI was run, and no smoke harness was implemented in this inspection.

- Rechecked `git rev-parse HEAD` and `sha256sum data/sastbench-v0.1-original.json` in the temporary upstream checkout: both match the pinned commit and dataset hash above. `git diff --exit-code b8d95b7720491b21d039b7504999577ba7ebb12b -- evaluation agents data/sastbench-v0.1-original.json` found no tracked changes to the inspected sources or dataset. The checkout has an untracked Python bytecode cache from the earlier probe.
- Source trace: `evaluation/evaluation_cli.py` copies the host environment to the Celery worker, runs global cleanup, groups by `(repo_url, commit_hash)`, submits one `process_commit` task per group, and computes and reports metrics. `evaluation/tasks.py` creates a worktree, starts the analyzer, calls `/health`, `/preprocess`, and `/analyze` for each payload. The result compares `prediction` against the label. The earlier probe exercised only the mocked task path; the CLI, grouping and scoring remain unverified at runtime.
- Credential paths: `evaluation/tasks.py` explicitly forwards nonempty `GCP_CREDENTIALS_PATH`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GOOGLE_APPLICATION_CREDENTIALS`, `VERTEXAI_PROJECT`, and `VERTEXAI_LOCATION` to containers. An agent config can also mount a file referenced by `api_key` and set Google credential paths; config files themselves are mounted. The bundled oneshot and simple React Compose files additionally interpolate those six variables and may mount `GOOGLE_APPLICATION_CREDENTIALS`; mini SWE agent Compose interpolates `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`, `GOOGLE_APPLICATION_CREDENTIALS`, `VERTEXAI_PROJECT`, and `VERTEXAI_LOCATION`. Image-defined environment and a selected analyzer's Compose file can add more; no blanket credential-free guarantee has been established. No variable values were inspected or recorded.
- Cleanup and failures: startup cleanup selects resources by broad `eval_` names or `created_by=llm_sast_eval` labels, not by current-run ownership. Normal task completion calls per-project cleanup, but an exception after container creation can bypass that call because its `finally` only attempts worktree cleanup. The runner also deletes fixed Celery SQLite filenames from its working and evaluation directories. A separate run directory and failure-safe resource ownership are necessary.
- Scoring risk to test: `_calculate_metrics` selects successful rows by `status` and constructs confusion cells only for recognized label/prediction pairs; `process_commit` sets status success even when a response has an absent or invalid prediction. This requires a real CLI test, including error denominators and partial failures, before relying on scores. No benchmark accuracy is claimed.
- Safe next step: provision a dedicated disposable VM or daemon with no access to the host's existing Docker sockets or credentials; use a credential-free environment and fixture analyzer, preloaded dependencies/images and local fixture repositories to avoid external networking. Verify independent egress denial, resource limits, unique run ownership, teardown on success/failure, and unchanged unrelated resources before any official smoke. This is a proposed design, not a verified execution path. Approval is required before installing privileged services or using an existing daemon.

Checklist: **PASS** pin and dataset integrity; **PASS (mocked only)** task payload and label comparison; **NOT TESTED** official CLI, grouping, aggregation, malformed/missing fields, invalid predictions, timeouts and partial failures; **NOT ESTABLISHED** isolation, credential exclusion and cleanup; **M1 not ready** because M0 feasibility gates remain open. The safe existing probe can be reproduced with `python3 benchmarks/probe_sastbench_protocol.py /tmp/argus-sastbench-m0`; it is not an official smoke test. No safe official smoke command is available yet.

## M0 offline smoke building blocks · 2026-11-24

- Read-only inspection found QEMU, Podman, `unshare`, `newuidmap`, and `newgidmap` on PATH, but no `dockerd-rootless.sh`. No dedicated guest or daemon was established or accessed. No privileged service was installed and no existing Docker workload was accessed.
- Added an offline fixture HTTP analyzer, fresh allowlisted process-environment builder, unique run ID generator and input-based coverage audit. These are components, not a CLI launcher or a Docker cleanup implementation. The environment builder was tested using fake credential variables; container images, mounts and actual CLI execution remain unverified.
- `python3 -m unittest discover -s benchmarks -p 'test_*.py' -v`: the sandbox denied loopback socket creation; rerunning with permission for loopback passed all five tests, including fixture prediction, missing response field, HTTP failure and timeout cases. No external network or Docker was used. The audit tests include an unmatched error and retain every input in the denominator. Neither upstream score aggregation nor official error handling was executed.
- [Offline instructions and isolation prerequisites](benchmarks/SMOKE.md) describe the proposed VM, dependencies, and outstanding implementation. No full fixture repository, official CLI invocation, ownership inventory, or cleanup test exists yet. M0 remains incomplete and M1 is not ready.

## M0 Docker cleanup review

- Inspected all Docker references in pinned `evaluation/` and bundled analyzer Compose files without contacting a Docker daemon. Startup has two daemon-wide selectors; the normal task builds and runs a Compose service, discovers a container by project/service labels, and later removes it and tears down the Compose project. A failure can bypass teardown. An additional `run_docker_command` helper has Compose teardown and name-based network removal, but has no callers in the inspected checkout. Compose configuration can itself specify mounts, privileges and named resources.
- Added `benchmarks/sastbench-disable-global-cleanup.patch` as a minimal proposal that removes the two global startup cleanup calls from a copy of the pinned CLI. It is not applied to the upstream checkout and does not make the remaining teardown safe, handle orphans, or isolate credentials. Unique names and labels reduce accidents but cannot constrain a process with daemon access; use a disposable VM with a private daemon.
- `python3 -m unittest discover -s benchmarks -p 'test_cleanup_patch.py' -v` passed (one offline test). The test checked the exact pinned CLI contents, applied the patch in a temporary directory, and verified neither broad startup cleanup function is called. This prevents selection by those two startup paths for any inventory; normal cleanup and real Docker resources were not tested. See [SMOKE.md](benchmarks/SMOKE.md) for the next safe command, remaining risks, and reproduction steps. No official evaluator run occurred; M0 is incomplete.

## M0 Docker safety assessment

- Rechecked the pinned evaluator commit and dataset SHA-256; both match the values above. Reviewed CLI, task, utility, analyzer and Compose Docker references without contacting any daemon or external service. The startup cleanup patch leaves per-project `docker rm -f` and Compose `down -v --remove-orphans`, configuration-defined resources, image builds, credential forwarding and failed-start cleanup gaps untouched.
- A private rootless daemon can separate Docker inventories if configured with independent socket and storage, but does not by itself isolate same-user host files, credentials, kernel or resource use. A mock is useful for offline tests but does not exercise real Docker. The recommended real smoke boundary remains a disposable VM with a private daemon, offline inputs, no host mounts/socket or credentials, and verified egress and resource controls. See [SMOKE.md](benchmarks/SMOKE.md) for assumptions and remaining implementation.
- `python3 -m unittest discover -s benchmarks -p 'test_*.py' -v`: the sandboxed run had five passing tests and one setup error because socket creation was denied. The permitted loopback-only rerun passed all six tests, with no failures or skips. No Docker resources were touched. The official CLI, real cleanup, container credential isolation and score aggregation remain untested; M0 remains incomplete.

## M0 rootless Docker feasibility · 2026-11-25

- **NOT VERIFIED.** A separate rootless daemon remains the first candidate for the synthetic smoke. Fedora package and kernel inspection found Docker/Compose, RootlessKit, UID/GID helpers with capabilities, subordinate-ID allocation room, user and network namespaces, and cgroup v2 controllers. The rootless launcher is missing. The sandbox could not confirm the host service configuration, SELinux enforcement, socket permissions for a dedicated account, or KVM acceleration.
- Reviewed the fixture, protocol probe and startup cleanup patch. The patch removes two global calls only. Earlier source findings on forced project cleanup, orphan risks, mounts and credential forwarding still apply. GitHub confirmed the pinned commit, but the local checkout is absent, so the dataset hash and patch applicability were not rechecked. Docker/Compose behavior and all isolation controls remain unverified.
- Offline tests: four helper tests passed in the sandbox, HTTP setup hit a sandbox socket restriction, and the pinned patch test skipped. The permitted loopback rerun had five passes and one skip (missing pinned checkout). No daemon or evaluator was contacted.
- Updated the [smoke runbook](benchmarks/SMOKE.md) with the rootless checks and VM fallback. No host setup changed. The next change requires approval before account creation or provisioning. The official smoke is not ready.

## M0 dedicated account preflight

- **Stopped before creation.** `getent passwd argus-sastbench` and `getent group argus-sastbench` returned no records. `namei -l /var/lib/argus-sastbench` reported `No such file or directory`. The read-only `/usr/sbin/useradd -D` check returned `Cannot open audit interface - aborting.` in the Codex sandbox.
- Read the account allocation policy and found `HOME_MODE 0700`, 65,536-ID subordinate ranges, and `CREATE_MAIL_SPOOL=yes`. The live defaults and UID/GID conflicts were not fully verified. A mail spool is a possible side effect to account for before retrying.
- No privileged command ran, no host account or files changed, and no daemon was contacted. No post-creation verification or rollback was needed. See [the dedicated account preflight](benchmarks/SMOKE.md#dedicated-account-preflight) for the stop condition and proposed rollback.

## M0 approved account creation attempt

- Final preflight passed. The account, group, home and mail spool were absent, no supplementary membership was listed, and a 65,536-ID block starting at 589824 was available in both subordinate ID files.
- The approved `sudo /usr/sbin/useradd` invocation stopped for the host password. Canceled the prompt. Exit 1 reported `sudo: a password is required`; account and group lookups still returned 2. No account resources were created and no rollback is needed.
- The checked account databases and defaults, Docker and containerd configuration, and Docker socket metadata matched the before-attempt baseline. No daemon was contacted. Account creation requires local sudo authentication. See [the approved attempt](benchmarks/SMOKE.md#approved-account-creation-attempt).

## M0 dedicated account created from Fedora terminal

- The owner created `argus-sastbench` and verified UID/GID 957, a private `0700` home at `/var/lib/argus-sastbench`, no supplementary groups and subordinate UID/GID `589824:65536`. Local `getent`, `id`, `stat` and mapping checks confirmed the identity, private group, mode, maps and `/usr/sbin/nologin`. The mail spool path is absent. Home ownership was masked in the sandbox. The password-status query was denied and the private home contents were inaccessible, so host verification is still required for both before staging.
- Rootless prerequisites rechecked: Docker CE/CLI 29.10.1, Compose 5.8.0, RootlessKit 3.3.0, mapping helper file capabilities, user/network namespaces and cgroup v2 are present. The launcher is absent. The matching Moby release provides a launcher that can be staged as a single file without changing existing packages or Docker configuration.
- Added proposed [staging, transient launch and rollback commands](benchmarks/SMOKE.md#account-verification-and-proposed-launcher-staging). No launcher was downloaded to the host, no service was started, and no daemon or evaluator was contacted. Runtime feasibility remains **NOT VERIFIED**. Next approval covers launcher staging only.

## M0 conditional launcher staging verification

- Host metadata confirmed `/var/lib/argus-sastbench` is `0700`, owned by `957:957`. Host `sudo -n /usr/bin/passwd -S argus-sastbench` returned `sudo: a password is required`, so password-lock verification blocked the authorized copy. No launcher was staged or executed.
- The official Moby release identifies `54cd494d0b39abfc7a958fcc876f706271f8b909`. The tag and exact-commit source bytes matched in memory, passed shell syntax checking, and yielded SHA-256 `200203633806081a401e60aefdf68a8fa73fc7dc80aa854c52a69d47710a3488`. The runbook now checks this digest before staging and calls for checking it again afterward. Engine, RootlessKit, namespace tools and mapping-helper capabilities were rechecked. No Docker daemon, package installation or service change was involved.

## M0 launcher staging approved, pending local sudo

- Fedora host output supplied by the owner was `argus-sastbench L 2026-11-25 -1 -1 -1 -1`, confirming the password lock. Local read-only lookups still show UID/GID 957, the private group, `/usr/sbin/nologin`, and both `589824:65536` mappings.
- The protected single-file copy needs local sudo authentication. No copy was attempted. The [host terminal procedure](benchmarks/SMOKE.md#account-verification-and-proposed-launcher-staging) checks the home and destination, verifies the pinned source SHA-256, copies only the launcher, and checks root ownership, mode 0555 and the installed checksum. Post-copy verification is pending. No package, service, network or Docker action occurred.

## M0 launcher staged and transient supervisor reviewed

- The owner successfully staged the verified Moby launcher at `/var/lib/argus-sastbench/dockerd-rootless.sh` on Fedora. Pre-copy checksum passed. Reported installed owner/group is `0:0`, mode `0555`, SHA-256 `200203633806081a401e60aefdf68a8fa73fc7dc80aa854c52a69d47710a3488`. No daemon was started.
- Static review checked the account, mapping helper capabilities, systemd 259, cgroup v2 controllers, RootlessKit driver options and the pinned launcher's namespace setup. Read-only host checks found SELinux enforcing, `/dev/net/tun` present (character device, mode 0666, `0:0`), and the proposed unit name unused. Shell syntax and static `systemd-analyze verify` checks passed. The unit's SELinux and namespace behavior remains untested.
- The [transient supervisor runbook](benchmarks/SMOKE.md#transient-supervisor-review-and-commands) now has a no-daemon probe, a separately approved empty-daemon mode, validation commands and rollback. Runtime checks are **NOT VERIFIED**. No daemon, container, package or system configuration action was performed in this review.

## M0 no-daemon preflight approved, pending local sudo

- Rechecked the Fedora host before execution. SELinux was `Enforcing`, TUN was present, cgroup v2 exposed CPU, memory and PID controllers, and the Argus unit was `not-found`/`inactive`. The system Docker socket was `0660`, `0:964`, inode `2791`; Docker Desktop's socket was absent. Port 18080 and the host scratch path were unused. The ID mapping helpers retained their file capabilities.
- Removed the empty-daemon branch from the approved command. The standalone probe checks outer and inner isolation, the effective cgroup and tmpfs limits, subordinate mappings, synthetic HTTP and host metadata before and after. Shell syntax and static systemd property verification passed. These checks were static, with no transient unit started.
- Host `sudo -n -l` failed with `sudo: a password is required`. No probe was started. Resource, namespace, route, SELinux compatibility and teardown measurements remain **NOT VERIFIED**. The exact [local command](benchmarks/SMOKE.md#transient-supervisor-review-and-commands) requires an interactive Fedora terminal. The empty daemon remains outside this approval.

## M0 first no-daemon probe and network investigation

- The Fedora journal confirms the owner's successful probe: mappings, 1 CPU, 2 GiB RAM, zero swap, 256 tasks, capped tmpfs mounts, outer loopback only, and synthetic HTTP 200. It also contains the gVisor loopback warning and inner default route via `10.0.2.1`. The unsuccessful test-IP connections do not establish egress denial. No daemon was launched.
- Installed RootlessKit is 3.3.0. Upstream for that version warns in the CLI but passes the flag to the gVisor driver, which conditionally omits gateway-to-loopback NAT. That is source evidence rather than a runtime guarantee. pasta is installed; slirp4netns is absent. Use the no-uplink outer systemd namespace as the independent barrier. The revised [no-daemon command](benchmarks/SMOKE.md#transient-supervisor-review-and-commands) adds host and outer loopback canaries and explicit namespace comparisons. It was syntax-checked, not run, and requires new approval.
- Read-only teardown found the unit collected (`not-found`, `inactive`, `dead`, `MainPID=0`), no probe PIDs or account/subordinate processes, no listed Argus mounts, namespace pins, sockets, listeners, cgroup, or scratch path. The staged launcher and journal remain intentionally. System Docker socket metadata matched the prior baseline and the Desktop socket remained absent. Normal exit left no observed runtime resources; forced-failure and timeout cleanup remain untested. No daemon was contacted and no host resources were changed during this review.
- The owner approved the revised no-daemon probe, including the temporary loopback listener. `sudo -n -l` returned `sudo: a password is required`. The probe did not start and needs local authentication. The empty-daemon launch remains outside this approval.

## M0 revised no-daemon network probe passed

- The owner ran the revised probe from Fedora. The 23:53 journal confirms distinct host, outer and inner network namespaces, an outer namespace with loopback only, negative canary checks followed by inner HTTP 200, and RootlessKit in the Argus cgroup. CPU, RAM, swap, PID and tmpfs limits matched the thresholds. The gVisor warning persisted; the tested gateway-to-outer-loopback path was blocked despite it.
- The unit deactivated and was collected. Read-only follow-up found no Argus process, cgroup, port 18080–18082 listener, scratch directory or host canary directory. SELinux remained enforcing. The system Docker socket retained mode 0660, owner/group 0:964 and inode 2791. Desktop socket absent. No existing daemon was contacted.
- Network isolation passed for the synthetic RootlessKit probe. Docker, BuildKit, container networking and cleanup under failure or timeout remain unverified. Review the exact empty-daemon command and obtain separate approval before starting it.

## M0 empty rootless daemon safety review

- Confirmed installed Engine 29.10.1 build `54cd494` matches the staged launcher. Reviewed Moby's automatic containerd selection, launcher mount and network handling, and Docker 29's default image store. The proposal uses a fresh VFS data root, masked host socket and credential paths, and verifies a private managed containerd. The empty test needs Unix sockets only, so it adds a cgroup IP deny rule with an in-unit TCP test and disables bridge/firewall/proxy setup. SELinux stays enforcing.
- The exact [empty-daemon command and rollback](benchmarks/SMOKE.md#proposed-empty-daemon-test) include pre-launch guards, read-only queries to the new private socket only, and post-exit checks for orphaned processes, mounts, socket metadata and host forwarding settings. Shell/Python syntax checks, static systemd verification and config-only `dockerd --validate` passed. No RootlessKit, daemon, container, or build was started. Launch requires separate approval. Container/build behavior and fault or timeout cleanup remain unverified.

## M0 empty-daemon startup failure and teardown review

- Fedora's 2026-11-26 journal shows the resource and IPv4/IPv6 TCP-denial checks passed. RootlessKit's child then hit `open /etc/hosts: no such file or directory` while preparing its namespace, before dockerd started. The private /etc tmpfs hid the file. The parent survived the 45-second readiness wait, the five-second stop-SIGTERM phase and SIGABRT. systemd sent SIGKILL to RootlessKit PID 253706 and collected the unit. The reason the parent did not exit is unverified.
- User cleanup results and read-only host checks agree. Unit `not-found`/`inactive`/`dead`, `MainPID=0`, no cgroup, no observed Argus processes, sockets, mounts, namespace references, or scratch/runtime paths. Only root-owned containerd PID 1105 and dockerd PID 1264 matched. System Docker socket metadata matched the baseline, the Desktop socket was absent, and SELinux was enforcing. No daemon was contacted.
- The revised [empty-daemon command](benchmarks/SMOKE.md#proposed-empty-daemon-test) supplies a synthetic, read-only loopback hosts file, makes the final stop signal explicit, and verifies the detached network namespace through RootlessKit's child mount view. Shell syntax and static systemd property verification passed. The retry was not run and requires approval.

## M0 revised empty-daemon test conditionally approved

- Rechecked the approved block: the synthetic hosts file is temporary and read-only inside the unit, inherited isolation and limits are unchanged, and the timeout policy applies to the whole service cgroup. The only Docker API requests are `/_ping` and `/info` over the new private Unix socket. No pull, build, container, or registry operation is in the block.
- Read-only Fedora preflight passed. SELinux remained enforcing, TUN and both mapping helpers were present, and the previous Argus unit was `not-found`/`inactive` with `MainPID=0` and no cgroup. No Argus runtime processes, sockets, mounts, namespace references or scratch inputs were found. System socket metadata remained unchanged.
- `sudo -n -l` returned `sudo: a password is required`. The revised run did not start and needs local Fedora authentication. Startup and post-run checks remain pending. Container-level testing is outside the current approval.

## M0 empty-daemon mount namespace failure and private hosts fix

- The next Fedora run never entered the service payload. systemd reported 226/NAMESPACE while binding the synthetic hosts file under the private /etc. The matching SELinux audit event (PID 257529) shows init_t denied file creation for hosts with label net_conf_t. systemd had ordered the parent tmpfs before its nested bind; the missing target could not be created. Upstream v259 applies the tmpfs read-only flag later, so read-only mode alone does not explain the failure.
- Read-only cleanup checks found the unit collected, MainPID=0, no cgroup, Argus processes, sockets, mounts, namespace pins, scratch paths or hosts staging directories. Host Docker/containerd socket metadata was unchanged, host forwarding remained IPv4 1 and IPv6 0, and SELinux was enforcing. No Docker daemon was contacted.
- The updated [empty-daemon command](benchmarks/SMOKE.md#proposed-empty-daemon-test) avoids the hosts bind, creates the file under a temporary name inside the capped unit-only /etc, renames it and checks mode 0444. The private directory is set to 0555 after setup; its mount remains writable and the owner can restore write access. Host /etc and DNS files remain hidden. No other isolation or limit was relaxed. Shell and Python syntax, unit properties and guard order passed static checks. In-unit SELinux and startup behavior remain unverified. No unit or launcher ran during this review, and fresh approval is required.

## M0 private hosts retry conditionally approved

- Reviewed the exact approved block. The private mount and ownership guards precede the hosts write, the payload compares the result to exactly two localhost records, and host configuration inputs are not writable binds. Network, resource and time limits and whole-cgroup termination are unchanged. No SELinux policy or enforcement change is in the block. Static shell and isolation checks passed.
- Fedora preflight found no prior Argus processes, sockets, cgroup, mounts, namespace references or temporary inputs. The unit was `not-found`/`inactive`, `MainPID=0`. SELinux was enforcing, TUN and mapping helper capabilities were present, host socket metadata was unchanged, and forwarding remained IPv4 1 and IPv6 0.
- Cached sudo authentication was unavailable (`sudo: a password is required`). The revised run did not start. Startup and cleanup measurements remain pending a single authenticated run from a Fedora terminal. Container and build tests remain outside the approval.

## M0 private daemon started; validation diagnosis pending

- The Fedora 00:43 run started private containerd and Docker 29.10.1 with VFS. Journal credentials put both at host UID/GID 957 in the Argus service cgroup. Docker announced the private Unix socket at 00:43:37.989, the validation shell exited 1 at 00:43:38.582, and Docker completed shutdown at 00:43:39.588. There was no readiness or final inventory marker. Timing strongly suggests a post-readiness assertion failure, but the first failed check was not logged.
- The leading hypothesis is the old exact socket mode check: pinned Moby adds a sticky bit to the Unix socket under `XDG_RUNTIME_DIR`, so expected access bits `0660` may have been reported as mode `1660`. No actual mode survives in the record. Other early mount, namespace and identity checks remain possible. The [instrumented retry](benchmarks/SMOKE.md#proposed-empty-daemon-test) logs readiness, socket metadata and failure location. It still requires owner/group 957:957 and access bits 0660, allowing only the documented sticky bit. No isolation guard was removed.
- The per-container cgroup warning does not negate the enclosing systemd cgroup. Its one CPU, 2 GiB, zero swap and 256-task limits were observed before startup. Docker-level resource flags and actual container/build placement remain unverified and are outside this retry.
- Read-only cleanup found the collected unit, `MainPID=0`, no Argus processes, sockets, mounts, namespace references, cgroup or temporary paths. Existing Docker and containerd socket metadata matched the baseline, SELinux stayed enforcing, and host forwarding stayed IPv4 1 / IPv6 0. The daemon was not rerun during diagnosis. Fresh approval is required for a diagnostic run.

## M0 diagnostic run approved, pending local sudo

- Reviewed the approved block. Syntax, unit restrictions, exact 957:957 socket ownership with modes 0660 or 1660 only, and readiness and failure logging passed static checks. No credential-bearing environment is passed into the unit.
- Read-only host preflight found no Argus processes, sockets, mounts, namespaces, cgroups or scratch paths. SELinux was enforcing. Existing host socket metadata and forwarding matched the baseline.
- Cached sudo authentication was unavailable. No diagnostic unit started. Runtime results remain pending one authenticated Fedora run; container tests remain outside approval.
- On recheck, the latest journal was still the 00:43 partial startup, with no instrumented readiness or socket-mode entries. The unit and scratch path remained absent, SELinux was enforcing, socket and forwarding metadata matched, and sudo still required local authentication.

## M0 diagnostic run preflight passed; run blocked on sudo

- Read the current `benchmarks/SMOKE.md` run block and verified the approved invocation and its unchanged isolation/limit settings. Host preflight returned SELinux `Enforcing`; account UID/GID and sole group 957; transient unit `not-found`/`inactive`, MainPID 0 and no ControlGroup; absent `/var/tmp/argus-empty` and `/run/user/957`; no UID 957 process, Argus mount, nsfs path or Unix socket.
- Existing socket metadata matched baseline: `/run/docker.sock` 660, `0:964`, device:inode `31:2791`; `/run/containerd/containerd.sock` 660, `0:0`, device:inode `31:3208`; Docker Desktop socket absent. Forwarding remained IPv4 1 / IPv6 0. No Docker daemon was contacted.
- The first unpassed preflight step attempted read-only launcher metadata with `sudo -n stat`; it returned `sudo: a password is required`. `sudo -n -v` confirmed authentication is unavailable in this execution context. The one approved diagnostic run was **not started**; RootlessKit and Docker readiness, socket mode, process identities, runtime cgroups/namespaces, API metadata and post-run cleanup therefore remain unmeasured. Launcher hash/metadata could not be freshly verified.
- No retry was made. The owner can run the approved block once from an authenticated Fedora terminal using the exact commands recorded in [SMOKE.md](benchmarks/SMOKE.md#m0-diagnostic-run-preflight-blocked-before-execution). No system change, daemon start or Docker resource access occurred. Container-level testing remains out of scope.

## M0 empty-daemon validation passed; container gate planned

- The owner reports the diagnostic empty-daemon validation passed. No raw
  journal or command output accompanied the report, so exact socket mode,
  process/cgroup measurements, Docker API values and teardown evidence are
  recorded as reported rather than independently re-measured. No containers,
  builds, image pulls or SastBench execution were part of that result.
- Added a plan-only next gate to [SMOKE.md](benchmarks/SMOKE.md#proposed-next-gate-one-offline-container-isolation-test): one short-lived, non-privileged container from a trusted, immutable, checksum-verified local image archive; no external network, host mounts or existing Docker endpoint. The test inspects the exact container, host PID/UID mappings, network namespace and route, inherited systemd cgroup limits, SELinux state, and teardown. Cleanup is by exact container ID only; no prune/Compose/global cleanup.
- Do not claim per-container CPU/memory/PID limits: the prior daemon warned that rootless per-container cgroups were unavailable. The plan verifies inheritance of the enclosing one-CPU, 2 GiB, zero-swap, 256-task service cgroup and avoids stress/exhaustion. Image acquisition/staging and the container run each require explicit approval. No image was pulled/staged and no container was created. The diagnostic runbook's evidence requirements and risk section identify shared-kernel and unverified OCI behavior.

## M0 offline container gate statically reviewed

- Added the marked outer wrapper and container payload to [SMOKE.md](benchmarks/SMOKE.md#proposed-next-gate-one-offline-container-isolation-test). The wrapper assembles the prior empty-daemon checks, the container payload and normal daemon shutdown. It owns transient-unit termination and host inventory. The payload uses the verified config ID, a literal private Unix endpoint and exact-ID cleanup.
- Passed `bash -n` for the extracted container payload, outer wrapper and assembled service payload. The inner probe passed `sh -n`. Embedded Python compiled, local Docker CLI 29.10.1 help and the API v1.57 schemas covered the options and fields, and synthetic inspection and UID/GID map cases passed. `git diff --check` passed. The optional `systemd-analyze verify` check exited 1 when the sandbox denied socket credential options. No effective unit properties were measured.
- Ready for approval review. Execution still requires the independently verified BusyBox publisher, platform manifest digest, image config ID, archive SHA-256 and approved staging. SELinux bind setup, OCI probes, UID/GID maps, inherited cgroup limits and teardown require runtime evidence. No Docker daemon contact, fixture staging or execution occurred.

## M0 checkpoint after environment-file remediation

- Local security commit `1a49d807964e20b5dbe434fc0478e81407448299` contains only the restored ignore rules. The M0 file hashes matched before and after the commit.
- The empty-daemon pass remains owner-reported. The next gate is one offline container in the private rootless service. The container payload, wrapper and assembled service passed `bash -n`, the inner probe passed `sh -n`, and embedded Python parsed. The daemon and both HTTP probes select the private socket, and all Docker CLI operations use the socket-identity-checked helper at `/var/tmp/argus-empty/runtime/docker.sock`. Cleanup is limited to the returned container ID and the identified transient unit. The official evaluator's wider cleanup remains outside this gate.
- Proposed acquisition candidate for the x86_64 host is the Docker Official Image `docker.io/library/busybox:1.37.0-musl`, platform `linux/amd64`. Published platform manifest digest is `sha256:5624bb6777cf469b1fb50ae3f981b15d2715ee2fffaf20b9998cfb7843726835` and published image config ID is `sha256:8992dc6a2cd2d075316dd580003d230c925012b6862b73f148abe0cc826854b2`. Both remain candidates pending independent registry confirmation. [Docker Official Images metadata](https://raw.githubusercontent.com/docker-library/repo-info/master/repos/busybox/remote/1.37.0-musl.md)
- Operator approval for acquisition is next. Record publisher, platform, registry evidence, tool/version and UTC time. Confirm the manifest independently, export by immutable reference, check the archived config and required applets, and compute the archive SHA-256 on the exact exported bytes. Recompute after offline transfer. Require one matching image below 100 MiB and the documented checksum sidecar. Staging root-owned read-only inputs and executing the reviewed one-time wrapper require separate approvals. Effective SELinux, UID/GID, network, cgroup and teardown evidence remains pending. The evaluator/generator smoke, frozen split and remaining scaffold/contract gates also remain open.

## BusyBox provenance verified before acquisition

- On 2026-11-26 from 14:01:11 through 14:01:17 UTC, Python 3.14.10 (urllib.request, json and hashlib) queried the Docker Hub repository API and the Registry V2 manifest endpoints over HTTPS. Docker Hub returned the active library/busybox repository. The Hub listing identifies BusyBox as a Docker Official Image maintained by the Docker Community. [Publisher listing](https://hub.docker.com/_/busybox)
- The registry returned index `sha256:f6a95d611e0a8780fabdb2aec43e31275b2720dfefa3e41b16835bfc42454478` for `1.37.0-musl`. Its sole exact linux/amd64 descriptor selected manifest `sha256:5624bb6777cf469b1fb50ae3f981b15d2715ee2fffaf20b9998cfb7843726835`. SHA-256 over the raw index and child-manifest responses matched their Docker-Content-Digest headers. The child manifest fetched by digest names config `sha256:8992dc6a2cd2d075316dd580003d230c925012b6862b73f148abe0cc826854b2`. Both candidates matched. [Registry manifest](https://registry-1.docker.io/v2/library/busybox/manifests/sha256:5624bb6777cf469b1fb50ae3f981b15d2715ee2fffaf20b9998cfb7843726835)
- Verification used metadata only. Archive SHA-256, archived config bytes, fixture applets and runtime behavior have no acquisition or execution measurements.

## CachyOS recovery checkpoint · 2026-12-08

- Acquired `b165cd7dc97ebc27d0e6d584b36c9577c45489f0` at depth one with no checkout in a credential-free Bubblewrap sandbox. The original object-only acquisition is retained in quarantine. Strict Git object checks passed. The object store contains one commit, nine trees and 28 blobs, all accounted for by the audited tree. Both known infected Argus commits and the listed historical malware blobs were absent. The working copy was created from that object store. Local `main` tracks `origin/main`, hooks are disabled, the configured refspec fetches only `main`, and pulls are fast-forward only.
- The current host has Git 2.56.1, Node.js 24.22.3, npm 12.2.3, Python 3.14.10, uv 0.13.13 and Bubblewrap 0.13.1. A read-only, credential-free Bubblewrap run passed all three API scaffold security tests and four benchmark helper tests. The HTTP fixture, upstream task probe, Docker and official evaluator were outside that run.
- The local Git author uses the GitHub username and its noreply address. Microsoft VS Code 1.149.0 has built-in Git support, GitLens and GitHub Pull Requests. An authenticated push or PR action was not attempted.
- The API lockfile pins TypeScript 5.9.3, `@types/node` 20.19.43 and `undici-types` 6.21.0 with npm registry URLs and SHA-512 integrity values. The engine has no runtime dependencies and declares mypy, pytest and Ruff as development dependencies. It has no audited Python lockfile. The execution session could not resolve npm or PyPI. Offline `npm ci --ignore-scripts` stopped at an uncached artifact, and offline uv resolution could not resolve mypy from the available cache. No project dependencies were installed.
- The earlier Fedora account, staged launcher, SELinux configuration, socket metadata, service baseline and empty-daemon result do not establish the CachyOS runtime. This host reports cgroup v2, but Docker and RootlessKit were absent and the dedicated benchmark account was not found. The BusyBox platform manifest and config ID were previously verified as metadata. The image archive, archive checksum and container-level isolation are still pending.
- The next M0 gate is the single offline container isolation test. First establish a disposable runtime for CachyOS or a disposable VM, then verify and stage the exact fixture archive. Record namespace, cgroup, socket and teardown checks before attempting the official five-finding smoke. The generator smoke, seeded split, schema parity and remaining scaffolding stay open in [TODO.md](TODO.md#m0--feasibility-and-foundation).

## Revision 5 migration and M0 preflight · 2026-12-08

- [ADR-003](docs/ADR-003-python-first-architecture.md) records the Python-first decision. The application scaffold now has a loopback FastAPI entry point, local Jinja2 page and CSS, and a separate worker check. The engine has a standalone Typer status command. The old application manifests and TypeScript entry point were removed. The durable worker, PostgreSQL migrations and dashboard interactions remain milestone work.
- Seven dependency-free tests passed in a fresh Bubblewrap filesystem view, including checks for the former loader and package-hook paths, plus the four benchmark helpers. Python and TOML syntax checks and the worker's fail-closed scaffold check passed. The broader benchmark suite could not open the loopback fixture socket and skipped the cleanup-patch test because the pinned upstream checkout was unavailable. Benchmark helpers and prior Fedora results were preserved.
- The application and engine have separate uv manifests. Both resolver runs hit PyPI DNS failures. Reviewed lockfiles, dependency installation, and dependency-backed web tests, Ruff and mypy runs remain pending. See [dependency locking](docs/DEPENDENCIES.md).
- M0 preflight found cgroup v2 and an installed Podman package. The version probe hit a read-only restriction on rootless runtime state. Docker, RootlessKit, the dedicated Fedora account and the fixture archive with its checksum sidecar were unavailable in this environment. Neither Podman compatibility with the pinned evaluator nor the offline container boundary has been demonstrated. No container or evaluator ran. Resume at the [offline container isolation gate](benchmarks/SMOKE.md#proposed-next-gate-one-offline-container-isolation-test) with a disposable runtime and the exact verified fixture archive.

## M0 dependency and runtime blocker diagnosis · 2026-12-08

- IPv4 and IPv6 socket creation returned `EPERM` in the execution sandbox before DNS queries could be sent. The PyPI lookup failures are consistent with that restriction. No host DNS changes were made. Neither uv lockfile was generated, no dependency artifacts were verified or installed, and the dependency-backed application and engine checks remain pending.
- Eight dependency-free tests passed in a read-only Bubblewrap view: four scaffold security tests and four benchmark helper tests. Separately verified the pinned upstream evaluator CLI against its Git blob ID and applied the existing cleanup patch to an inert copy. AST inspection confirmed that the patch removes exactly the two broad cleanup calls and preserves the order of the remaining evaluator utility calls. Loopback fixture tests and live evaluator cleanup remain unverified.
- An isolated local Podman 6.2.1 probe with private VFS storage exited before starting a runtime because `newuidmap` could not set capabilities. The pinned evaluator requires the Docker CLI, Compose service and project labels, port discovery, exact-ID container cleanup, and a Docker SDK connection. Podman compatibility requires a live check with a Compose provider and a private socket. Docker with Compose is the reference runtime for a disposable VM. [Pinned evaluator utilities](https://github.com/RivalSecurity/sastbench/blob/b8d95b7720491b21d039b7504999577ba7ebb12b/evaluation/utils.py) · [Podman Compose documentation](https://docs.podman.io/en/latest/markdown/podman-compose.1.html)
- Fixture provenance remains verified at the manifest and config metadata level. Image acquisition, archive checksum verification, offline container isolation and the official five-finding smoke remain pending. A disposable VM with egress during artifact acquisition and Docker with Compose can unblock both dependency verification and fixture staging. Disable external egress before the single-container gate and record isolation and teardown before running the official evaluator.
- M0 acceptance remains open. In addition to the runtime gates and reviewed locks, the generator slice, grouping and payload parity, single-commit export, frozen split, scaffold validation and schema contract checks are still tracked in [TODO.md](TODO.md#m0--feasibility-and-foundation).

## M0 disposable guest preflight · 2026-12-08

- Read-only host inspection found an AMD Ryzen 5 3550H with AMD-V, eight logical CPUs and loaded `kvm` and `kvm_amd` modules. Sysfs reports KVM as device `10:232`. The execution sandbox exposes no `/dev/kvm`, so interactive host device presence and permissions remain unverified. The project filesystem had 438 GiB free and approximately 4 GiB of RAM was available during inspection.
- QEMU, qemu-img and libvirt tools were absent. Local package metadata lists the QEMU packages in the signed `extra` repository. No approved network-enabled command runner is available in this session. The earlier IP socket restriction and Podman UID namespace failure remain the relevant blockers. No packages or guest were installed.
- Selected Ubuntu Server 24.04 LTS amd64 for the disposable guest. Verify Canonical's image signing key, signature over `SHA256SUMS`, and SHA-256 of the exact ISO before boot. Both Argus projects require Python 3.13 or later, so plan a separately verified interpreter alongside the guest's system Python. The acquisition guest gets only dedicated virtual media and temporary egress. The offline gate uses a boot without a virtual NIC. Preserve the runbook's container isolation and teardown assertions, and record the guest's actual security policy separately from the historical Fedora SELinux evidence. [Canonical image verification](https://documentation.ubuntu.com/security/software-integrity/image-verification/)
- Exact checkpoint: interactive host KVM access and privileged QEMU installation, followed by verified guest provisioning. Reviewed uv locks, dependency tests, BusyBox staging, the offline container gate and the official evaluator smoke remain pending.

## M0 host KVM accessible; VM installation pending · 2026-12-08

- The owner verified that `/dev/kvm` exists and is accessible from the normal CachyOS terminal. A second read-only check found eight logical CPUs, 4.9 GiB of available RAM and 438 GiB free on the project filesystem. QEMU is still absent. The configured `extra` repository offers `qemu-system-x86`, `qemu-img` and `qemu-ui-gtk`, with trusted package signatures required by the reported pacman policy.
- Prepared a standalone host helper outside the repository for the official Ubuntu 24.04.5 Server amd64 ISO, a 40 GiB qcow2 disk, 3 GiB RAM and two vCPUs. The helper verifies the signature against Canonical's pinned image-signing fingerprint and checks the exact ISO before boot. Shell syntax and usage handling passed. The VM installer and offline boot both omit a virtual NIC, clipboard sharing and host filesystem mounts. [Ubuntu release index](https://releases.ubuntu.com/24.04.5.1/?C=M%3BO%3DA) · [Canonical image verification](https://documentation.ubuntu.com/security/software-integrity/image-verification/)
- Next checkpoint is the privileged host QEMU installation, then actual ISO signature and checksum verification and the first offline guest boot. No host device permissions were changed. The ISO, guest and M0 runtime gates have no execution results yet.

## M0 QEMU installed; verified media acquisition pending · 2026-12-08

- The owner reported a successful signed package transaction and QEMU and qemu-img 11.1.4. The local QEMU binary advertises the KVM accelerator, Q35 machine and GTK clipboard and OpenGL options. A paused software-emulation probe with scratch media accepted the Q35 disk, CD-ROM, boot and no-NIC flags without executing guest code. The real KVM guest and GTK window remain to be measured.
- Canonical's release index confirms `ubuntu-24.04.5-live-server-amd64.iso` under `/24.04.5.1/` alongside the signed checksum list. The published Ubuntu CD Image Automatic Signing Key fingerprint matches the helper's pin. [Official release index](https://releases.ubuntu.com/24.04.5.1/?C=M%3BO%3DA) · [Canonical verification guide](https://documentation.ubuntu.com/security/software-integrity/image-verification/)
- Hardened the standalone provisioning helper to download into a private temporary directory and publish only after signature verification, ISO hashing and sparse-disk creation. Bash syntax, cleanup after an actual sandbox DNS failure and refusal to overwrite an existing VM directory passed. The sandbox cannot resolve the Canonical release or archive endpoints, so the actual ISO and its signature still need verification from the normal host terminal before the first offline installer boot.

## M0 hybrid development and benchmark VM · 2026-12-09

- Inspected the portfolio VM disk metadata read-only. The 20 GiB disk has no backing file or listed internal snapshot. No verified pre-use base surfaced. The portfolio disk and transfer ISO were excluded from the benchmark VM.
- Reused the existing Ubuntu Server 24.04.5 amd64 installer. Canonical's pinned image key verified the checksum manifest, and the copied ISO matched its SHA-256. The host helper created a separate 40 GiB sparse qcow2 disk with no backing file in `~/Downloads/argus-m0-vm`. The guest has yet to boot. The owner can launch it with `bash "$HOME/Downloads/argus-m0-vm.sh" install` from the normal terminal, where KVM was already verified.
- The standalone host helper now supports sealing a provisioned base, creating a private qcow2 overlay per run, loopback-only restricted SSH staging, checksum-gated fixture upload, and bounded offline boots with serial capture. A guest SSH configuration limits the staging account to SFTP with forwarding disabled. Bash syntax, synthetic overlay creation, out-of-scope path rejection, and fixture hash failure before SSH passed. Guest SSH setup, live transfer, offline job wiring, and runtime teardown evidence are pending.
- Trusted application and engine development stays on CachyOS with separate locked environments. Both uv locks still require an approved network-enabled resolution, followed by artifact review and wheel-only installation. The Ubuntu base still needs the contained Docker and Compose runtime and an equivalent implementation of the runbook's in-guest isolation assertions. No benchmark command, offline container gate or official smoke ran. Revision 5 and the original acceptance checklist remain in force.

## M0 offline guest boot reported; provisioning prepared · 2026-12-09

- The owner reported a successful offline login to Ubuntu Server 24.04.5 on `argus-benchmark` as `argus`. The guest is unsealed and OpenSSH has not been installed. The execution sandbox still has no KVM device.
- Prepared a read-only provisioning ISO containing the reviewed guest script, restricted SSH configuration and the dedicated staging public key. Provisioning retains QEMU's restricted network and uses a separate HTTPS CONNECT forward limited to Ubuntu package sources and Astral's GitHub release endpoints. The script uses Canonical-signed apt repositories for Docker, Compose, Buildx and OpenSSH, and verifies the pinned Astral CPython 3.13.18 archive before unpacking. Stock Docker, containerd and SSH units remain masked so the benchmark can use a separate runtime. The guest sends its staging host public key over the virtual serial link for host-side pinning.
- Bash syntax checks, seed-image inventory, four proxy denial cases, OpenSSH effective configuration with a throwaway key, and a paused QEMU network configuration probe passed. Guest apt resolution, binary installation, SFTP login and base sealing have yet to run. The host dependency resolver helper uses clean copies of both manifests, public PyPI, no source builds, and no automatic Python downloads. Neither lock has been generated or reviewed.
- Next checkpoint is the one-time provisioning boot and guest script invocation, followed by live SFTP and disposable overlay verification. BusyBox archive staging, an Ubuntu-compatible implementation of the offline gate, actual container teardown evidence and the official smoke remain pending. No M0 criterion was marked complete by the provisioning checks.

## M0 provisioning marker and SSH pin verified · 2026-12-09

- The local provisioning serial log contains exactly one `ARGUS_PROVISION_OK` marker and one ED25519 host-key record. The serial key matches the local `known_hosts` pin byte for byte. The log and machine-specific key material remain outside the repository.
- The reviewed guest script emits the marker after the pinned Python archive check, successful version commands for Python, Docker, Compose and Buildx, SSH validation, and the package query. The serial file does not contain the version strings. Read-only `qemu-img check` passed on the unsealed guest disk, which has no backing image.
- Added a host verifier that boots a temporary overlay, checks SFTP upload/download against the serial-pinned host key, records installed package versions from the guest package database, and requires explicit rejection of shell and TCP forwarding. It stops the validation VM, preserves the check output, verifies that the candidate base bytes stayed unchanged, seals the candidate and checks the backing chain of a newly created disposable image. Bash syntax and the missing-KVM stop path passed in this session. Live SFTP, sealing and the disposable overlay check remain pending the owner's normal terminal run.
- Both uv locks, dependency-backed tests, BusyBox archive staging, the Ubuntu offline container gate and the official SastBench smoke remain pending.

## Revision 5 local Git checkpoint · 2026-12-09

- Versioned six previously standalone provisioning and dependency helpers with a [VM runbook](benchmarks/vm/README.md). VM disks, ISOs, private keys, local environments and run artifacts are excluded from Git. The live provisioning evidence remains local.
- Eight dependency-free regression tests passed in a read-only Bubblewrap view. Four shell scripts, eight Python files and both TOML manifests passed syntax checks. Four proxy denial cases and synthetic tests for the seal guard, overlay backing chain, run-path guard and fixture digest rejection passed.
- Next runtime step remains the live SFTP validation from an interactive CachyOS terminal with KVM, followed by sealing and checking the first disposable overlay. Neither live staging nor the offline isolation gate ran during the checkpoint. Dependency-backed tests, benchmark execution and M0 acceptance remain pending.
