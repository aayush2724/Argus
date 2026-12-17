# Argus engine

The Python analysis engine runs independently of the application, database and AI providers. M1 Phase 1 provides immutable snapshot ingestion, a bounded host runtime and pinned offline Semgrep execution. Finding normalization, reports, SARIF and the scan CLI are Phase 2; triage is later.

Use Python 3.13 or newer and [uv](https://docs.astral.sh/uv/). From this directory:

```sh
uv sync --locked --no-build --no-python-downloads
uv run --locked --no-sync python -m argus status
uv run --locked --no-sync ruff check .
uv run --locked --no-sync mypy argus tests
uv run --locked --no-sync python -m pytest
```

Pytest runs with `-rs`, so every skipped containment test prints its reason. A skip is not containment evidence.

Tests marked `oom` exhaust a unit's cgroup memory on purpose and are deselected by default. Run them once per qualification with `python -m pytest -m oom`. Each one causes a single cgroup-local kernel OOM kill (`constraint=CONSTRAINT_MEMCG`) inside its own `argus-*` unit, not system memory exhaustion. systemd also reports the event on the parent `app.slice` and `user@<uid>.service`, so KDE's `kded6` shows a **"Memory Shortage Avoided"** desktop notification. This is expected for these tests and needs no action.

## Immutable snapshots

`argus.snapshot.seal_snapshot_isolated` is the product path: it exports one full commit ID from an operator-approved local Git source into `<snapshots_root>/<scan_id>/` (`manifest.json` + read-only `files/`). `argus.snapshot.seal_snapshot` runs the same export in the calling process; it is the reference used by tests and must not be used for untrusted sources. No CLI or service entry point calls either yet.

- **Worker:** the only process that parses the untrusted object store (packs, deltas, zlib). It runs in the bounded runtime with the source and engine read-only and **no writable host path**; only its size-bounded private `/tmp` is writable. It writes one `argus-objects/1` stream of raw objects to stdout: the commit, every tree and every referenced blob, including blobs that will be excluded (`argus.snapshot.relay`).
- **Spool:** the parent writes that stream to a new `0600` file in its own locked staging directory. `stream_cap(limits)` caps it exactly: blob bytes ≤ `max_total_bytes`, commit + trees ≤ `max_manifest_bytes` + 16 MiB, plus 128 bytes of framing per entry. Overflow stops the unit and fails with `limit_exceeded`.
- **Independent verification:** after the unit's cleanup is proven, the parent hashes every relayed object against its ID. It reads the approved commit ID, walks the trees from that commit's root tree (same walker as the in-process export), and applies every admission rule and bound itself (`_plan`). It then classifies each blob as text, binary, non-UTF-8 or oversized from the verified bytes, and writes and seals the snapshot itself.
- **What the parent proves:** every committed entry is reached only through the hash chain from the approved commit. A worker that omits, alters, substitutes or adds an object, forges the commit, drops a tree entry and rehashes the tree, duplicates or truncates the stream is refused with `snapshot_corrupt`. The worker sends no file list, labels or digests, so it cannot misclassify. Its error frame can only turn the export into a failure.
- **Publication:** the parent publishes with `RENAME_NOREPLACE` and verifies the published copy against the digest it computed.
- **Manifest format:** unchanged (`manifest_version` 2, `argus.snapshot-manifest.v2`). Correspondence is proven at sealing time, and the manifest already binds `commit` and per-entry `blob_oid`. There is no compatibility impact. The relay-built snapshot of the inert fixture equals `GOLDEN_MANIFEST`/`GOLDEN_CONTENT` (regression test). Relay and in-process exports reach identical verdicts under eight limit profiles and for a SHA-256 repository.
- **Execution configuration:** every limit comes from the trusted `ResolvedExecution`, which must match its recorded digest. Its ingestion runtime section must equal the bounds actually enforced.

Source and export rules:

- **Source checks:** the approved root and the `.git` directory, `HEAD`, `config`, `packed-refs`, `shallow`, `refs/` and every `objects/` entry must be real files or directories, never links or special files. `commondir`, alternates, grafts and partial-clone sources (promisor packs or config) are rejected.
- **Git:** at least Git 2.44 (`cat-file --batch-command` 2.36, `GIT_NO_LAZY_FETCH` 2.44). Only object-reading plumbing runs with a fresh environment, no system/global config, no replace objects, no lazy fetch and no hooks. Raw tree objects are walked directly, and commit, tree and blob bytes are hash-verified against their object IDs.
- **Entries:** symlinks, gitlinks, non-canonical modes, `.git` aliases, traversal, `/` inside a name, control characters, backslashes, invalid UTF-8 and case/NFC collisions reject the whole export. Binary, non-UTF-8 and oversized files are listed exclusions.
- **Staging:** only the parent creates or writes `.staging-<scan_id>-<random>/` (relay spool and build directory) and holds a `flock` on each for its lifetime. `cleanup_abandoned_staging` needs an exclusive lock, so it removes only staging that no live process holds. Published snapshots, unrelated names, links and foreign-owned entries are never touched.
- **Retry:** if a scan is already sealed, `seal_snapshot` requires the trusted recorded `manifest_digest` and re-verifies every byte. Missing or corrupt sealed input is terminal and never re-exported.

| Bound (`IngestLimits`) | Default | Source |
|---|---|---|
| Tree entries | 100,000 | CAPACITY_OPERATIONS |
| Total blob bytes | 512 MiB | CAPACITY_OPERATIONS |
| Tree object bytes | 16 MiB (`max_manifest_bytes`, all paths) | Relay bound, 2026-12-17 |
| Readable text file | 2 MiB (larger files excluded) | CAPACITY_OPERATIONS |
| Manifest | 16 MiB | CAPACITY_OPERATIONS |
| Ingestion wall time | 60 s | CAPACITY_OPERATIONS |
| Path bytes / depth | 1,024 UTF-8 bytes / 64 | Owner-approved 2026-12-16 |

### Exact digest inputs

All digests are `sha256:` over a domain tag followed by canonical JSON (sorted keys, no whitespace, UTF-8, no NaN).

| Identity | Domain tag | Inputs |
|---|---|---|
| `content_digest` | `argus.snapshot-content.v1\0` | `export_policy_version`; `files[]` as `path`, `size`, `sha256`, `executable`; `exclusions[]` as `path`, `reason`, `size`. Ordered by UTF-8 path bytes. |
| `manifest_digest` | `argus.snapshot-manifest.v2\0` | The manifest body: `manifest_version`, `export_policy_version`, `source_id`, `commit`, `object_format`, `content_limits` (all limits except `wall_seconds`), `content_digest`, `files[]` (with `blob_oid`), `exclusions[]` (with `blob_oid`) and `totals`. |
| Execution configuration digest | `argus.execution-config.v1\0` | `ResolvedExecution`: `ingestion.limits` (all `IngestLimits`, including `wall_seconds`); `ingestion.runtime` (256 MiB, 32 tasks, 100% CPU, 16 MiB scratch, 5 s backstop); and `scanner` (all `ScannerLimits`). |
| `execution_digest` | `argus.scan-execution.v1\0` | Snapshot `content_digest` and `manifest_digest`; the execution configuration digest and document; scanner identity (version, wheel SHA-256, artifact files digest); rule profile name and SHA-256; trust-anchor SHA-256; host loader, libc and `uname` SHA-256; and the exact invocation. |

`source_id`, commit, object format and blob IDs are provenance: they change `manifest_digest`, never `content_digest`.

`wall_seconds` and every runtime limit are execution configuration. Nothing execution-related is stored with the snapshot; a manifest document with an `execution` field is corrupt.

`seal_snapshot_isolated` and `run_semgrep` both take the caller's `argus.execution.ResolvedExecution` and its trusted recorded digest. Both refuse a mismatch before anything runs, so the configuration recorded in `execution_digest` is the one ingestion and the scanner actually enforced.

The retry digest is `manifest_digest`.

### Disk and scratch bounds

| Writer | Bound | Enforcement |
|---|---|---|
| Ingestion worker | No host write path | Mount view (escape probe: `/out`, source, snapshots → `ENOENT`/`EROFS`) |
| Any workload's scratch | 16 MiB (ingestion), 128 MiB (scanner) | tmpfs `size=`; `ENOSPC` tested; also charged to the unit's `MemoryMax` |
| Relay spool (parent) | `stream_cap(limits)` ≈ 556 MiB at defaults | Exact byte cap in the runtime's capture; overflow → `output_limit` → `limit_exceeded` |
| Built snapshot (parent) | `max_total_bytes` + `max_manifest_bytes` | Verified limits applied before writing; write errors (`ENOSPC`) → `output_failure`, nothing published |
| Scanner raw output | 16 MiB stdout, 1 MiB stderr | Capture cap |

Before ingestion starts, the snapshots root must have free space for the spool plus the largest permitted snapshot (`required_free_bytes`, ≈ 1.06 GiB at defaults). Otherwise it fails with `output_failure` before anything runs. This admission check is advisory: it races with other writers and does not reserve space for concurrent ingestions. Aggregate store size and retention have no quota.

## Bounded host runtime

`argus.runtime.run_bounded` runs one fixed, trusted command per transient user unit `argus-<kind>-<attempt uuid>.service` in `app.slice`:

- **systemd user unit:** cgroup `MemoryMax`, `MemorySwapMax=0`, `TasksMax`, `CPUQuota`, `RuntimeMaxSec` and `NoNewPrivileges`, with whole-group kill.
  - **Seccomp deny-list:** `SystemCallFilter=~@clock @cpu-emulation @debug @keyring @module @obsolete @raw-io @reboot @swap bpf userfaultfd io_uring_*` with EPERM, and `SystemCallArchitectures=native`.
- **bubblewrap inside the unit:** an empty read-only root, declared binds only and a size-bounded private `/tmp`.
  - **Namespaces:** new user, PID, IPC, UTS, network (loopback only) and cgroup namespaces. `--disable-userns` blocks further user namespaces, so nested mount or network namespaces fail.
  - **Process:** a cleared environment, with all capabilities dropped.
- **Gated start:** bwrap completes its mounts, then blocks on a private FIFO passed as fd 3 (`OpenFile=`). While it is held, the parent requires:
  - systemd's `ControlGroup` and the kernel's `/proc/<MainPID>/cgroup` both to equal `<manager>/app.slice/<unit>`
  - one held process to hold the gate FIFO (same mount ID and inode in `/proc/<pid>/fdinfo/3`, readable across UIDs) and a non-host root
  - every process in the cgroup to carry exactly the workload identity's host UID and GID (real, effective, saved, filesystem)
  - all four effective cgroup limit files to be readable

  Unknown or unexpected placement stops the unit by exact name and fails closed. A `before_start` hook can verify the sandbox's own mount view through `/proc/<pid>/root` before the payload runs. The gate fd is closed before exec.
- **Completion:** `RemainAfterExit=yes` keeps the unit until the parent has read `Result`, the exit status and `MemoryPeak`. The parent then stops that exact unit.
- **Cleanup proof:** proven only when placement was identified and both the unit and the identified cgroup are absent.

Stdout and stderr are drained concurrently under caps. Truncation is never reported as completion. When systemd or unprivileged user namespaces are unavailable, the runtime raises instead of running anything unconfined.

UID 65534 inside is a user-namespace mapping. Its host identity (`argus.runtime.identity`, recorded in the execution identity) has two modes:

- **`account`** (development): workloads run as the account that owns the user manager, today the operator. The mount view, not file ownership, is the boundary.
- **`subordinate`** (option C, mandatory for `argus-runner`): a helper outside the unit creates a user namespace mapping sandbox 65534 to one subordinate host ID (`231070`) and a private mount namespace in which every bind source is staged; the unit joins both with `nsenter --setuid 65534 --setgid 65534` before the same bwrap. Workloads run as a host UID that owns nothing. Writable host binds are refused in this mode.

The identity comes only from the root-owned deployment file `argus/runtime/data/workload-identity.json`. The configured account without exactly its dedicated subordinate range is refused, never downgraded. `ARGUS_DEV_SUBORDINATE_UID` (tests only, `tests/conftest.py`) rehearses option C on one ID of the operator's own range.

**Trusted fixtures only.** The host runtime refuses any input that is not a listed trusted development fixture (`untrusted_requires_vm`): ingestion checks the requested commit and scanning the verified snapshot's `content_digest` against `argus/runtime/data/host-fixtures.json`. The list ships in the reviewed artifact, is root-owned once deployed, and no caller parameter widens it; `tests/test_fixture_allowlist.py` rebuilds every listed fixture. Untrusted repositories require VM-backed execution.

| Workload | Memory | Tasks | CPU | Time | Scratch | Output |
|---|---|---|---|---|---|---|
| Ingestion | 256 MiB | 32 | 1 | 60 s + 5 s backstop | 16 MiB | relay stream ≤ `stream_cap`, spooled to a file |
| Scanner | 1,024 MiB (engine stops at 900 MiB) | 64 | 1 | 120 s; 30 s per file | 128 MiB | 16 MiB raw, 1 MiB diagnostics |

`MemoryPeak` observed on 2026-12-16:

| Run | Peak |
|---|---|
| Canary fixture scan | 37.2 MiB |
| Synthetic scan, 2 × 889 KB Python snapshot (5.2 s) | 189.9 MiB |
| Isolated ingestion (staged export, superseded) | 13–16 MiB |
| Isolated ingestion, object relay, 7 files incl. 2 × 1.9 MB (2026-12-17) | 14.1 MiB |

`RawScanArtifact.memory_peak_bytes` reports the peak for every scan, including OOM results.

## Pinned offline Semgrep

`argus.scanner.semgrep.run_semgrep` runs Semgrep 1.189.0's native `semgrep-core` (never the Python CLI or its dependency set) with `-j 1`, the hashed local rule file, an explicit target list, prefilters disabled and `-json_nodots`.

- **Inputs inside the sandbox:** the verified artifact, the host glibc loader, libc and `uname`, a null CA trust anchor, the rule file, the target list and the sealed snapshot. All are read-only.
  - `semgrep-core` shells out to `uname -s`.
  - It refuses to start without a trust store; the anchor has no private key, so it can validate nothing.
- **Status:**
  - `completed` only when every submitted target is in `paths.scanned` and no error is reported.
  - `incomplete` for parse errors or unscanned targets.
  - Otherwise `timeout`, `cancelled`, `oom`, `output_limit` or `failed`.
- **Repository suppressions:** `# nosemgrep` results are counted and kept, never dropped.
- **Input integrity:** `run_semgrep(snapshots_root, scan_id, expected_manifest_digest, execution, expected_execution_digest, artifact_root)` checks inputs at three points:
  - **Before launch:** it re-verifies the snapshot against the trusted digest.
  - **While the unit is held:** it verifies the sandbox's own read-only view of the snapshot, the artifact and the rules, and requires the mounted snapshot to be the verified directory inode.
  - **After the scan:** it verifies the snapshot again.

  A rewrite between verification and mount, and a byte-identical replacement directory, are both refused. Checksums detect change; they do not prevent it. No workload has a write path to published snapshots in its mount view. In `account` mode a workload that escaped the sandbox would run as the snapshot owner's UID; in `subordinate` mode it runs as an ID that owns nothing (see [workload UID](#shared-uid-between-workloads-and-published-snapshots)).

Install the pinned artifact once (outside Git). If the reviewed wheel is not already available locally:

```sh
mkdir -m 700 -p ~/.cache/argus-wheel
curl -q --proto '=https' --fail -o ~/.cache/argus-wheel/semgrep.whl \
  'https://files.pythonhosted.org/packages/0b/79/02f1fcff3b474a5f46d3502f51c894bf4f1d99e401061474b0bf4cb723f0/semgrep-1.189.0-cp310.cp311.cp312.cp313.cp314.cp315.py310.py311.py312.py313.py314.py315-none-manylinux_2_34_x86_64.whl'
echo '9e811f0c93b0ca03a3c7400aa9ba9626ff665ca077172070a0d0f97c45f88739  '"$HOME"'/.cache/argus-wheel/semgrep.whl' | sha256sum --strict -c -
uv run --locked --no-sync python -m argus.scanner.artifact install ~/.cache/argus-wheel/semgrep.whl ~/.local/share/argus/scanner/semgrep-1.189.0
```

The installer re-verifies the wheel and all 27 pinned file hashes. Every scan verifies them again, on the host and through the sandbox's mount view.

Local containment qualification needs a user systemd session, bubblewrap and the installed artifact. `ARGUS_SEMGREP_ARTIFACT` overrides the artifact location.

```sh
uv run --locked --no-sync python -m pytest tests/test_sandbox.py tests/test_isolated_ingestion.py tests/test_semgrep.py
uv run --locked --no-sync python -m pytest -m oom   # once per qualification
```

## Dedicated runtime account (owner provisioning)

**Not provisioned. No privileged command has been run.** The provisioning package below is ready for the owner's review and approval.

**Owner decisions (2026-12-17):**

- **Workload UID:** option C is approved and implemented.
- **Untrusted repositories:** VM-backed execution is required. The restricted host runtime may be used for trusted development fixtures only (enforced, see [bounded host runtime](#bounded-host-runtime)); no equivalence with M0 isolation is claimed.

`argus-runner` is a locked, no-login system account whose own user manager runs the runtime. It has no sudo, no supplementary groups and no credentials, and cannot read `/home/aayush27` (`0700`). The engine, its venv and the scanner artifact are root-owned and read-only.

### Shared UID between workloads and published snapshots

With the account alone (option A), every workload would run as `argus-runner`'s UID, which owns the snapshot store, spools and its user manager; an escape from bwrap's mount namespace could rewrite snapshots or reach `/run/user/<uid>/bus` and start units that outlive the cleanup proof.

| Option | Workload host UID | Privileged change | Status |
|---|---|---|---|
| A. `argus-runner` only | = store owner | Account | Superseded by C |
| B. Separate store and runner accounts | ≠ store owner | Account + root-owned broker or polkit rule | Not designed |
| C. **Approved.** `argus-runner` + its own subordinate range; sandbox 65534 maps to host `231070` | ≠ store owner, no home, no bus access | Account + `usermod --add-subuids/--add-subgids` | Implemented; qualified unprivileged on one operator-range ID; to qualify as `argus-runner` |

How C runs (in `run_bounded`):

- `newuidmap` is blocked by `NoNewPrivileges`, and `bwrap --userns` fails to switch GID, so the mapping is made **outside** the unit by `unshare --user --mount --map-users=0:<account>:1 --map-users=65534:231070:1` (same for groups). That helper also stages every bind source on a private tmpfs at `/mnt/bN`, invisible to the host, so sources under the account's `0700` directories stay readable without widening any permission.
- The unit runs `nsenter --user --mount --setuid 65534 --setgid 65534 -- bwrap …` with unchanged unit properties; the helper is closed and reaped in `finally`.
- `/proc/<pid>/fd` is unreadable across the UID change, so the gate is identified by `fdinfo` (mount ID, inode). bwrap's own parent directories for binds are created `0755` so the parent can still verify the held view.
- Observed: every unit process at host UID 165535 (rehearsal ID), `CapEff 0`, `NoNewPrivs 1`, `Seccomp 2`, nested user namespaces refused.

The dedicated range `165536-231071` does not overlap the operator's `100000-165535`, which its rootless Podman containers use.

### Comparison with M0-qualified isolation (Q06)

Q06 qualified the product container profile **inside the disposable offline benchmark VM**. The runtime here runs on the host kernel. They are not equivalent, and no equivalence is claimed.

| Property | M0 Q06 (evidence) | M1 runtime, operator account (qualified locally) | + `argus-runner` (A) | + subordinate UID (C, implemented) |
|---|---|---|---|---|
| Kernel boundary | Separate guest kernel (offline VM) | **Host kernel, shared with the desktop session** | Host kernel | Host kernel |
| Workload host UID | 65534 in the guest, no remap; owns nothing | Operator UID (65534 is a mapping) | `argus-runner` = store owner | Subordinate UID ≠ store owner (enforced per process) |
| Read-only root and snapshot | Yes | Yes (empty root, declared read-only binds) | Same | Same |
| Network | None | Own net namespace, loopback only | Same | Same |
| Credentials and sockets | Canaries absent; Docker socket excluded | No daemon; no host sockets in view | Same; account has no credentials | Same |
| Capabilities / no-new-privileges | `--cap-drop ALL`, `no-new-privileges`; probe asserted `CapEff 0`, `NoNewPrivs 1` | `CapEff 0`, `NoNewPrivs 1` observed (matched) | Same | Observed |
| Seccomp | Docker builtin default profile, an **allow-list**: daemon reported `seccomp Profile: builtin`, `daemon.json` empty, no per-container override. In-container `Seccomp:` not asserted | systemd **deny-list**, `Seccomp: 2` observed. **Weaker than Q06** | Same (weaker) | Same (weaker) |
| LSM confinement | AppArmor (daemon reported `apparmor`; `docker-default` applies when no override is given) | None (CachyOS host; no AppArmor/SELinux profile). **Weaker than Q06** | Same (weaker) | Same (weaker) |
| Nested user namespaces | Default seccomp profile blocks `unshare(CLONE_NEWUSER)` without `CAP_SYS_ADMIN`; not asserted | Refused (`--disable-userns`) | Same | Observed |
| Scratch | 4 MiB tmpfs, `noexec,nosuid,nodev`; capacity asserted | 16 / 128 MiB tmpfs, `ENOSPC` tested | Same | Same |
| cgroup memory/PIDs/CPU/time | 64 MiB (no swap), 16 PIDs, 0.5 CPU; live limits verified | Live limits verified, `MemorySwapMax=0`, `MemoryPeak` | Requalify | Rehearsed on operator range; requalify as `argus-runner` |
| Cleanup and faults | Exit, SIGKILL, timeout; exact container and cgroup; control survived | Exact unit and cgroup absence proof; timeout, cancel, OOM, output limit | Requalify | Rehearsed on operator range; requalify as `argus-runner` |

Sources: `benchmarks/vm/argus-m0-busybox.sh` (`create_fixture`, the `dockerd` invocation) and the `docker info` section of `run.nj8G4G5Z/product-serial.Uc2vCEeX.log`.

**Weaker than Q06 in every host option:**

- **Kernel boundary.** Q06 ran inside a separate guest kernel; every host option shares the host kernel.
- **Seccomp.** Q06 used Docker's default allow-list profile; the host uses a systemd deny-list.
- **LSM.** Q06 had AppArmor; the host has no LSM profile.

**What C restores:** a workload UID that owns nothing, as in Q06. A alone does not.

**Decision (2026-12-17):** untrusted repositories require VM-backed execution. The host runtime, including option C, is restricted to trusted development fixtures. Phase 1 acceptance uses only inert fixtures, so it does not depend on the VM path.

The VM path reuses M0 infrastructure:

- the sealed base, verified against `run.verify.s96lhoIC/sealed-base.sha256`, with a fresh overlay per run
- the pinned staging upload
- the Q06-qualified container profile
- the same checksum-pinned deployment bundle (`engine.tar`, `semgrep.tar`, `wheels.tar`).

The guest provides a pinned Python 3.13. Its Git version is not recorded and must meet the engine's 2.44 minimum before ingestion can run there.

### Provisioning package (for approval)

`engine/deploy/build-artifacts.sh OUT` (unprivileged) builds the bundle:

| File | Content |
|---|---|
| `engine.tar` | Every file Git tracks or would track under `engine/`, including new untracked files; regular files only; never `.venv`, caches or ignored files |
| `semgrep.tar` | The installed artifact after verifying its 27 pinned hashes (modes `0555`/`0444` kept) |
| `wheels.tar` | The 22 wheels `uv.lock` pins for Linux (runtime + dev group: on-host qualification runs pytest), fetched by `deploy/fetch_wheels.py` as the operator over HTTPS and checked against the lock's SHA-256; no sdists |
| `requirements.txt` | `uv export --locked --all-groups` with hashes |
| `provision.sh` | The provisioning script (also in `engine.tar`) |
| `SHA256SUMS` | Digests of the five files above. **The owner pins one value: `sha256(SHA256SUMS)`** |
| `FILES.txt`, `SOURCE.txt` | Per-file engine digests; Git head, uncommitted list, `uv.lock` digest (review only) |

Archives are deterministic (sorted, mtime 0, root ownership in metadata); rebuilding gives the same digests. Root never uses the network: the venv is created with `uv venv --python /usr/bin/python3.14` and `uv pip sync --offline --no-index --require-hashes --no-build` from `wheels.tar`.

`provision.sh` steps (as root; each fails closed, exiting non-zero at the first unmet expectation):

| Step | Does |
|---|---|
| `preflight` | Read-only: tools present (`systemd-run`, `bwrap`, `unshare`, `nsenter`, `newuidmap` with caps, `uv`, `python3.14`); account, group, home, `/opt/argus`, linger entry and ledger absent; `165536-231071` unallocated in both files; no process in it |
| `provision` | Ledger first (`/var/lib/argus-provision`, pre-provisioning hashes of `/etc/subuid`/`/etc/subgid`); `useradd --system` (refuses if subordinate IDs were auto-allocated); exact range; home `0700`; linger; then checks the account |
| `deploy BUNDLE PIN` | Checks `sha256(SHA256SUMS)` = PIN and every file; refuses non-regular or unsafe tar members; extracts into a fresh `/opt/argus`; offline venv; root-owned, no group/other write; then `verify` |
| `verify` | Release = ledger; ownership, modes, engine file digests, no extra files, no bytecode; Semgrep artifact; account (no shell, locked, no groups, exact range, home, linger, user manager and bus, not in sudoers); identity resolves to `subordinate 231070 231070` as `argus-runner` |
| `qualify [--oom]` | `verify`, then the full live suite as `argus-runner` with a cleared environment and `ARGUS_REQUIRE_LIVE=1`; any skip fails; log kept under the ledger. After the tests end, owner write is restored inside its own scratch directory only, which is then removed (sealed snapshots are read-only while tests run) |
| `rollback` | Only ledger entries, each re-identified (release digest, UID, home owner): `/opt/argus`, linger, user manager (fails if any account or workload-ID process remains), home, the exact subordinate range, account and group; then requires `/etc/subuid`/`/etc/subgid` to equal their pre-provisioning hashes before removing the ledger |
| `rollback-verify` | Nothing of the above remains, no process or file (in `/opt /var/lib /var/tmp /tmp`) owned by the workload ID |

**Commands for approval** (run in `bash`, from the bundle directory the owner built and reviewed):

```sh
D=~/.local/share/argus/deploy/bundle-<timestamp>      # printed by the build
cat "$D/SOURCE.txt"; less "$D/FILES.txt" "$D/provision.sh"   # review
PIN=<sha256 of SHA256SUMS you reviewed>
podman ps -a --format '{{.Names}}' | sort > ~/.local/share/argus/deploy/podman-before.txt
sudo bash "$D/provision.sh" preflight
sudo bash "$D/provision.sh" provision
sudo bash "$D/provision.sh" deploy "$D" "$PIN"
sudo bash "$D/provision.sh" qualify
sudo bash "$D/provision.sh" qualify --oom            # once, for acceptance
sudo cp /var/lib/argus-provision/qualify-*.log ~/.local/share/argus/evidence/<run>/   # then chown to the operator
podman ps -a --format '{{.Names}}' | sort | diff - ~/.local/share/argus/deploy/podman-before.txt && echo podman-unchanged
```

Rollback, at any point after `provision` started: `sudo bash "$D/provision.sh" rollback` (it ends with `rollback-verify`). A failed step leaves the ledger, so rollback still knows exactly what was created. Redeploying a new engine: `rollback`, then the sequence again with the new bundle.

**Rehearsed unprivileged (2026-12-17)** with `ARGUS_REHEARSAL_ROOT` (file operations under scratch, account operations logged, qualification as the operator in `account` mode and then option C on host ID 165535): preflight, provision, deploy (a wrong pin refused), verify, qualify (184 passed in each mode, 0 skipped), `qualify --oom` (2 passed in each mode), rollback (also from a half-deployed state, where a read-only artifact first made it stop: fixed), rollback-verify. Afterwards: 0 `argus-*` units, 12 Podman containers unchanged, no process at UID 165535. Account checks, `runuser` qualification and the subid file hashes can only run as root.

**Operator qualification as `argus-runner` (2026-12-17):** provisioning, deployment and verification passed; live suite 184 passed, 0 skipped (43.21 s; an earlier run 184 passed in 42.97 s, whose cleanup failed on read-only snapshots, fixed in `provision.sh`); `oom` 2 passed (1.36 s). No units, workload processes or scratch directories remained; Podman inventory unchanged. Logs are in the evidence store. The deployed release predates the cleanup fix, which touches only `provision.sh`; the final bundle includes it.

Still open after provisioning:

- **Sources:** onboarding approved sources into the account is not designed; the host path accepts only the listed fixtures anyway.
- **VM path** before any non-fixture source (reuse of M0 infrastructure above).

## Known limitations

- **Host identity:** until `argus-runner` is provisioned and qualified, workloads run in `account` mode under the operator's user manager, so an escape from bwrap and the seccomp policy lands as the operator. As `argus-runner`, option C is mandatory and an escape lands as host ID `231070`, which owns nothing; it still shares the host kernel.
- **Fixture allowlist scope:** a listed commit requested from a store that holds other objects still has that store's pack and zlib data decoded by Git in the bounded worker before the relay's hash checks reject anything unlisted.
- **Kernel boundary:** unlike M0 Q06, which ran inside a disposable VM, the product runtime shares the host kernel. No host option restores that boundary.
- **Host runtime pieces:** the host glibc loader, libc and `uname` enter the scanner sandbox. They are trusted OS files whose hashes are recorded in `execution_digest`, but they are not pinned, so an OS update changes execution identity.
- **Seccomp and LSM scope:** the filter is a deny-list built from systemd's maintained groups. M0 Q06 used Docker's default allow-list profile plus AppArmor, so this is weaker. `mount`, `unshare` and `clone` stay allowed so bwrap can start. Without a user-namespace capability they fail with EPERM. There is no LSM profile.
- **Identification and `/proc`:** identification reads `wchan` and `/proc/<pid>/root` of the held process. A kernel that hides `wchan` fails closed rather than running.
- **Disk admission:** the free-space check before ingestion is advisory. It races with other writers and does not reserve space across concurrent ingestions. Store size and retention have no quota; a full disk fails the write with `output_failure` and nothing is published.
- **Git parsing in the worker:** the worker can still fail or stall (bounded by time, memory, tasks and the stream cap), but it cannot change what is published. A genuine source fault in the middle of a blob (a truncated pack, or the worker's deadline) ends the stream inside a body. The parent then reports `snapshot_corrupt` rather than the underlying cause. It still fails closed.
- **Spool reuse:** in `account` mode the spool lives under the same UID as the workload. Every object is therefore hashed again when the parent reads it for use, not only when it indexes the stream. A rewrite between the two is refused (tested).
- **In-process export:** `seal_snapshot` parses the object store in the caller. It is kept as the reference export for tests and must not be wired to untrusted sources.
- **Identification time:** held-view verification runs inside the unit's `RuntimeMaxSec`, so large snapshots spend part of the scanner budget on verification.
- **Digest persistence:** the recorded manifest and execution digests are supplied by the caller. Persisting them once under an attempt fence is M4 work.
  - A crash after publication but before the digest is recorded leaves a sealed scan that only an operator can resolve.
- **Hosted CI:** it has no bubblewrap, so the live containment tests skip there. They qualify only on a host where they actually run with `ARGUS_REQUIRE_LIVE=1`.

The [benchmark helpers](../benchmarks/SMOKE.md) run separately from the application. See [dependency locking](../docs/DEPENDENCIES.md).
