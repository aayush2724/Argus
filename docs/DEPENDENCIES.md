# Dependency locking

The application in `apps/api` and engine in `engine` have separate uv projects so the CLI and evaluator can use the engine without pulling in the application or database stack. Each directory owns its own `uv.lock`. The application declares its future PostgreSQL tooling as a `persistence` extra. The engine declares Typer and the development tools.

## Resolve and review

From each project directory, resolve against the public Python index using a trusted system Python and minimal environment:

```sh
uv lock --no-config --no-build --no-python-downloads --default-index https://pypi.org/simple
uv lock --check
```

Review package identities, publishers, the complete dependency diff, index origins, and distribution hashes before checking in the lockfiles. Check advisories for changed packages. Reject unexpected direct URLs and indexes. Resolve from approved sources in a staging environment with an empty home and no project credentials.

Install from the reviewed lock in an isolated environment with `uv sync --locked --no-build --no-python-downloads`. Verify distributions against the hashes recorded in the lock and use `--offline` when the verified wheels have been staged. Missing wheels require a separate review before any source build. Run tools with `uv run --locked --no-sync` after installation to prevent an implicit resolver or install during execution. The engine must run without PostgreSQL credentials or a database connection.

Both lockfiles were resolved against approved public PyPI on 2026-12-13 and pass `uv lock --check --offline`. The API lock now contains 43 package records and 584 artifact hashes; the engine lock contains 24 records and 304 hashes. All external records use the approved registry and HTTPS PyPI artifact URLs. The 42 releases from the earlier baseline were reviewed against PyPI metadata in `/tmp/argus-artifact-review.Mm16ATRP/pypi-release-review.json`. The later contract-test addition pins `jsonschema==4.26.0`, adding `attrs==26.1.0`, `jsonschema-specifications==2025.9.1`, `referencing==0.37.0` and `rpds-py==2026.9.1`. These are dev-only schema validation dependencies. All 82 locked artifact entries for those five packages matched PyPI filenames, SHA-256 hashes and sizes; the JSON Schema wheel has PyPI-verified Trusted Publishing provenance. An OSV batch query on 2026-12-13 returned no matches for the five exact versions. No new product runtime dependency was added. The API smoke recorded a Starlette TestClient deprecation warning for its httpx backend.

## Frontend assets and scanner tools

- Serve frontend assets from Argus. For each vendored asset, record its upstream source, exact release, SHA-256 and license. Verify the bytes when updating it. Use released browser-ready assets and plain CSS. Development, CI and deployment do not require a JavaScript toolchain or a CDN.
- Prefer Python bindings and packaged Tree-sitter grammars. Pin and verify scanner binaries, grammar packages, rule bundles and container images separately from the application lockfiles. The analysis sandbox uses those resolved inputs without network access, repository package installs or grammar generation.
- Before adopting an external tool, check its installation, runtime and bundled dependencies for Node.js, npm, npx, Yarn, pnpm and JavaScript build tooling. Document any dependency found and compare a Python integration, packaged grammar or standalone binary before making a decision. Apply the same check to test tools and optional scanner modes.

On 2026-12-13, PyPI upstream links, wheel tags and downloaded SHA-256 hashes matched these candidates. The manifest and exact bytes are in `/tmp/argus-artifact-review.Mm16ATRP`. These are candidate inputs for qualification, with no native code executed during acquisition.

| Package | Verified candidate |
|---|---|
| Semgrep | 1.189.0, linux/amd64, shared CPython 3.13/3.14 wheel |
| Tree-sitter | 0.27.0, separate linux/amd64 binding wheels for CPython 3.13 and 3.14 |
| Tree-sitter grammars | Python 0.25.0, JavaScript 0.25.0, TypeScript 0.23.2, linux/amd64 ABI3 wheels |

The pinned Tree-sitter 0.27.0 binding and Python 0.25.0, JavaScript 0.25.0 and TypeScript 0.23.2 grammar wheels passed inert Python, JavaScript, TypeScript and TSX parse checks on CPython 3.13.18. The Semgrep 1.189.0 CPython 3.13.18 wheel also passed a sanitized offline local canary with the generator's Python include glob. This is runtime-input smoke evidence only; it does not qualify the M1 execution sandbox or full generator.

### M1 scanner artifact and host product runtime (Phase 1)

No Python dependency was added and both lockfiles are unchanged. The engine extracts only Semgrep's native `semgrep-core` and its 26 bundled shared libraries from the reviewed wheel above (SHA-256 `9e811f0c…`). The 27 per-file hashes are pinned in `engine/argus/scanner/artifact.py`, and `semgrep-core` matches the binary that passed the M0 offline canary (`08a09733…`). Semgrep's Python CLI and its dependency set, including the `mcp` and `wcmatch` metadata conflict above, are never installed or executed. The installed artifact lives outside Git, by default `~/.local/share/argus/scanner/semgrep-1.189.0`.

The scanner rule profile is the M0 canary rule, copied byte-for-byte to `engine/argus/scanner/data/argus-m0-canary.rules.json` (SHA-256 `10e785b8…`). `semgrep-core` refuses to start without a CA trust store, so the engine ships a self-signed null trust anchor whose private key was destroyed at generation (`null-trust-anchor.crt`, SHA-256 `e16d5c11…`). It can validate no TLS peer, and the sandbox has no network.

The host product runtime uses distribution-signed OS components, not lockfile packages. Each has a qualified minimum:

| Component | Qualified on CachyOS | Role |
|---|---|---|
| bubblewrap | 0.13.1 (signed package) | Namespaces, empty read-only root, declared binds, bounded `/tmp`, capability drop |
| systemd user manager | 262.2 | Transient unit per attempt: cgroup memory/swap/tasks/CPU/runtime, whole-group kill, exact cleanup |
| Git | 2.56.1 (minimum 2.44 enforced) | Object-reading plumbing for ingestion |
| glibc loader, libc, `uname` | glibc 2.44 | Bound read-only into the scanner sandbox; hashes recorded in the scan execution digest, not pinned |

M0 qualified rootless Podman for PostgreSQL on this host and Docker inside the benchmark VM (Q06). The scanner uses bubblewrap under a transient systemd user unit instead, for four reasons:

- **No daemon:** there is no daemon or runtime socket to protect, consistent with SC12.
- **Single cgroup:** every descendant stays in one unit cgroup, so whole-group kill and exact cleanup are direct.
- **No image:** no container image or second glibc distribution has to be acquired and reviewed.
- **Minimal sandbox:** the sandbox contains only the verified artifact, three host runtime files, the anchor, the rules, the target list and the read-only snapshot.

This mechanism is qualified locally by `engine/tests/test_sandbox.py`, `test_isolated_ingestion.py` and `test_semgrep.py`. Hosted CI has no bubblewrap and skips those tests.

The syscall policy uses systemd's own `SystemCallFilter=` deny-list groups and bwrap's `--disable-userns`, with no new package. The deny-list groups are `@clock @cpu-emulation @debug @keyring @module @obsolete @raw-io @reboot @swap`, plus `bpf`, `userfaultfd` and `io_uring_*`. Workloads observed `Seccomp: 2`, and nested user namespaces were refused with ENOSPC.

The dedicated runtime account in `engine/README.md` needs only shadow-utils, systemd, GNU tar and coreutils already on the host; no rsync. Option C (implemented) uses the installed util-linux `unshare`/`nsenter`, which `sandbox_available` now requires. The deployment venv is installed offline by root from `wheels.tar`: the exact wheels `uv.lock` pins (runtime and dev group, since on-host qualification runs pytest), downloaded by `engine/deploy/fetch_wheels.py` (standard library only) as the operator and checked against the lock's SHA-256, then installed with `uv pip sync --offline --no-index --require-hashes --no-build`. No new dependency is introduced. Snapshot ingestion's object relay (`argus.snapshot.relay`) uses only the standard library. A rootless Podman probe (6.2.1 with crun, already qualified in M0 for PostgreSQL) ran as a subordinate host UID with no image and left no container or image behind. It is recorded as an alternative only, not a dependency.

## Development readiness

Run the [Node-free development check](../benchmarks/check-development.sh) from the repository root against reviewed isolated uv environments. It verifies the API and worker, then checks the engine independently. The hash-pinned [manual local CI entry point](../benchmarks/run-ci.sh) passed on CachyOS: six API tests, 16 subtests, worker/engine entry points, Ruff, mypy, canonical JSON tests, Pydantic fixture validation and all five shared contract tests. The manual workflow passed in [GitHub Actions run 49089355915](https://github.com/aayush2724/Argus/actions/runs/49089355915) on `fec075a57b8ae73931516b80da41e67a8b5e387b`. External policy was outside the CI verification.

```bash
env -i PATH=/usr/bin:/bin bash benchmarks/check-development.sh /tmp/argus-dev-readiness.MH4a6mee
```

The official PostgreSQL 17.12 linux/amd64 image in `/tmp/argus-postgres-candidate.o2smII4g` passed manifest, config and all 13 compressed/uncompressed layer checks. It also passed live `pg_isready` and authenticated SQL in a private rootless network-disabled Podman container. The opt-in [development Compose definition](../apps/api/compose.postgres.dev.json) pins the platform digest, disables pulls, uses an internal network and loopback publication, and reads a private password file. The first live Compose attempt exposed a checker bug: it set `XDG_RUNTIME_DIR` to private scratch, so netavark and Podman could not see the real desktop session bus or systemd user runtime. The helper now validates the actual mode-0700 user runtime and bus, requires `systemctl --user` readiness, and passes only those two session coordinates into its otherwise sanitized Podman environment. The retry emitted `ARGUS_POSTGRES_COMPOSE_LIVE_OK argus|42`; the port, private container, project volume and network checks passed. Logs and hashes are preserved in `benchmarks/runs/pg-compose.ZRD4MYEI`.

## Pinned SastBench generator preflight

The inspected source is pinned at `b8d95b7720491b21d039b7504999577ba7ebb12`. Its declared generator requirements are version ranges, including unpinned `semgrep`; the code defaults to the registry alias `p/security-audit`, and no checked-in or locally cached rule bundle is present. That alias is mutable and network-resolved, so a generator artifact cannot yet be reproduced from the repository pin alone. Do not substitute Argus's inert canary rule or claim equivalent methodology. Before a one-month run, freeze and hash the resolved rule/config closure, Semgrep binary and full Python lock, then record whether the resolved rules match any known original SastBench generation environment. Until that environment is known, label the output a new reproduction under an explicit tool/rule profile.

The generator reads NVD, clones public repositories and scans their historical source. Its static review shows no necessary target code execution, but the upstream clone/mining path is untrusted input and the documented implementation can consume `GITHUB_TOKEN` from dotenv. A feasibility run must therefore use a fresh unprivileged network-constrained environment, no token or inherited Git credentials/config/hooks, immutable output/work roots, allowlisted acquisition endpoints, disabled build hooks and hard CPU/memory/disk/time/process limits. Extract and scan historical repositories only after the pinned code, lock and rule inputs are frozen; retain commit-only metadata and data output outside the analyzer context. Do not run the upstream generator on the normal host.

The reviewed replacement profile pins Semgrep 1.189.0 and overrides `mcp` to 1.30.0 and `wcmatch` to 11.2, the fixed releases for advisories affecting Semgrep's declared 1.29.0 and `~=8.3` dependencies. Its 80-package OSV query returned zero hits, and all 1,026 locked artifact hashes matched PyPI version metadata. Installed in a disposable CPython 3.13.18 venv, it passed a local canary scan. However, `uv pip check` rejects the combination because the two fixed versions violate Semgrep's published dependency metadata. The upstream incompatibility is not waived; a narrow smoke does not prove compatibility for every generator path. The current Semgrep release is the latest reviewed here, and upstream has an open request to permit `wcmatch>=11.2`.

The older Semgrep 1.157.0 candidate's OSV evidence remains preserved in `benchmarks/runs/generator-preflight.h47aPcHn`: advisories affected `mcp==1.23.3`, `opentelemetry-api==1.37.0`, `pyjwt==2.12.1` and `wcmatch==8.5.2`. Those packages were not installed or executed. The replacement profile reduces the findings but is not an acceptable generator environment because of the unresolved metadata incompatibility. Do not suppress the conflict, use vulnerable versions, or run the generator under this profile.

The owner-approved M8 deferral permits a one-month non-equivalent feasibility reproduction before any recent-slice claim, and only with a compatible reviewed dependency profile, frozen hashed local rule bundle and a network-constrained unprivileged mining runtime. The one-rule Argus canary is a runtime smoke, not a methodology rule bundle. The pinned SastBench source uses Git mining and can consume dotenv GitHub credentials; no credential-free isolated clone run has been qualified. The November output does not exist, must be excluded from official scoring, and the original-method equivalence question remains unresolved. A CachyOS `universal-ctags` 6.2.1 package was signature-verified and tested after extraction into `/tmp` without host installation, but this alone does not remove the execution blockers.

These findings are distinct from `diskcache==5.6.3` and `orjson==3.13.0` in the bundled analyzer's oneshot wheelhouse; those remain quarantined under the owner-approved M6 deferral. The local replacement dependency profile was installed and used only for the narrow canary. No upstream generator code was executed.
