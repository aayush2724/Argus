# M0 runtime qualification plan

VM staging, the single-container BusyBox baseline, the native ownership probes, Q06 product isolation and the inert Q07 rehearsal passed. The pinned evaluator checkout and dataset are verified. Actual pinned-topology qualification remains pending. Full PostgreSQL worker recovery remains M4.

## First executable probe

The [ownership probe](../benchmarks/vm/argus-m0-ownership.sh) tests a candidate using a local file lock, a launch generation and an attempt-scoped systemd unit. A generation is a number a delayed controller must recheck under the lock before starting work. The probe holds a controller at registration, checks that a competitor is denied, starts an inert parent and child, kills the controller, and has a replacement discover and stop the unit by its preassigned name. It then releases the delayed controller after cleanup and checks that it is denied. This is one synchronized case spanning Q01–Q05. The complete matrix below remains the acceptance criterion.

On CachyOS, from the repository root, paste the following. It creates a **fresh** disposable disk and leaves the passing BusyBox overlay and its staged archive intact. The launcher prints its serial evidence path.

```bash
bash -ec '
  vm="$HOME/Downloads/argus-m0-vm"
  listeners=$(ss -H -ltn "sport = :22227")
  test -z "$listeners"
  (cd "$vm" && sha256sum --strict --check run.verify.s96lhoIC/sealed-base.sha256)
  run=$(bash benchmarks/vm/argus-m0-vm.sh new)
  printf "Ownership overlay: %s\n" "$run"
  exec bash benchmarks/vm/argus-m0-vm.sh ownership-offline "$run"
'
```

Sign in as `argus` in Ubuntu and type:

```bash
sudo mount -o ro,nodev,nosuid,noexec -L ARGUS_BUSYBOX /mnt
sudo bash /mnt/run.sh
```

The wrapper uses the existing CD label, serial logging and timeouts. Expect the four `PASS` lines and `ARGUS_M0_OWNERSHIP_PROBE_OK`. Stop on a mount failure, nonzero exit, timeout, missing marker or cleanup ambiguity. Preserve the log and overlay. After the run, use `sudo systemctl poweroff`, wait for the launcher to return, and verify the staging listener is absent, the printed overlay passes `qemu-img check` and the sealed base still matches.

The first live run passed in `run.OrseJDMm/ownership-serial.bQNAu5ZQ.log` on 2026-12-12. It proved the single registered-controller case, SIGKILL after startup, exact cgroup reconciliation and the delayed pre-start fence. Host checks after exit confirmed no QEMU process or TCP 22227 listener, an intact 18.9 MiB overlay with a direct sealed-base backing chain, and a matching base checksum. [Progress evidence](../PROGRESS.md#m0-first-live-runtime-ownership-probe-passed--2026-12-12)

## Expanded two-boot ownership suite

The [expanded recovery suite](../benchmarks/vm/argus-m0-ownership-recovery.sh) consolidates the same-boot fault tests, then records a small reboot witness on a fresh overlay, requests a guest reboot, and checks from a new boot that the old unit is absent and a stale generation is rejected. Both boots use the same overlay and reviewed wrapper. The sealed base and the previous two evidence overlays stay intact.

Passed in `run.vP38GXBc`. The first log recorded all seven assertion lines and both reboot markers. The second recorded distinct boot IDs, exact unit reconciliation and the final recovery marker. The overlay passed integrity and backing-chain checks. [Progress evidence](../PROGRESS.md#m0-expanded-two-boot-ownership-suite-passed--2026-12-12)

From the repository root on CachyOS, paste the following. Keep the terminal open through both boots. The launcher uses QEMU's existing no-reboot flag, so the guest's reboot request returns control to the host before the second launch.

```bash
bash -ec '
  shopt -s nullglob
  vm="$HOME/Downloads/argus-m0-vm"
  verify_host() {
    local listeners
    listeners=$(ss -H -ltn "sport = :22227")
    test -z "$listeners"
    (cd "$vm" && sha256sum --strict --check run.verify.s96lhoIC/sealed-base.sha256)
  }
  verify_host
  run=$(bash benchmarks/vm/argus-m0-vm.sh new)
  printf "Recovery overlay: %s\n" "$run"
  for phase in 1 2; do
    bash benchmarks/vm/argus-m0-vm.sh ownership-offline "$run" recovery
    logs=("$run"/ownership-recovery-serial.*.log)
    test "${#logs[@]}" -eq "$phase"
    if [[ $phase == 1 ]]; then
      marker=ARGUS_M0_OWNERSHIP_REBOOT_REQUESTED
    else
      marker=ARGUS_M0_OWNERSHIP_RECOVERY_PROBE_OK
    fi
    awk -v marker="$marker" "{sub(/\r\$/, \"\"); if (\$0 == marker) ++hits} END {exit hits != 1}" "${logs[@]}"
    verify_host
    qemu-img check "$run/guest.qcow2"
  done
'
```

Sign in as `argus` and use the same two commands on each boot:

```bash
sudo mount -o ro,nodev,nosuid,noexec -L ARGUS_BUSYBOX /mnt
sudo bash /mnt/run.sh
```

On boot 1, expect three `PASS crash and late-start fence` lines for before registration, after registration and queued launch, two `PASS cleanup takeover` lines for before and after stop, `PASS live runtime blocks cleanup completion`, and `PASS watchdog expired and removed runtime`. The wrapper prints `ARGUS_M0_OWNERSHIP_REBOOT_READY` and `ARGUS_M0_OWNERSHIP_REBOOT_REQUESTED` before the launcher cycles to boot 2. On boot 2, expect distinct boot IDs in `PASS reboot reconciliation` and the final `ARGUS_M0_OWNERSHIP_RECOVERY_PROBE_OK`. After that marker run `sudo systemctl poweroff` in Ubuntu and let the host checks finish.

On either boot, stop on command failure, missing or repeated marker, timeout, unexpected unit, unchanged boot ID or unproven cleanup. Preserve both serial paths and the overlay. A failed first boot must not proceed to the second. The lab advances cleanup generations deliberately; it does not qualify lease timing.

## Unacknowledged-start and abrupt-restart suite

Passed in `run.CdzlbApr`. The saved logs verify deny-and-reconcile for both not-yet-visible and queued dispatch, QEMU monitor exit, a distinct boot ID, stale start rejection, and scoped absence of the old and replacement units. The final host checks independently confirmed an intact 27.2 MiB overlay with a direct sealed-base chain and no remaining QEMU process or port 22227 listener. [Progress evidence](../PROGRESS.md#m0-unacknowledged-start-and-abrupt-restart-suite-passed--2026-12-12)

Use a fresh disposable overlay for the unacknowledged-start and abrupt-restart cases. The first boot checks both an absent unit with dispatch still pending and a queued unit whose acknowledgement is withheld from the controller. The replacement must keep the slot closed while dispatch is pending, reject a delayed old dispatch, stop or account for the exact unit, and prove the workload marker was never written before starting a replacement. Then the wrapper syncs the live witness and signals a private host QEMU monitor to exit without guest shutdown. This exercises guest restart recovery after interruption. QEMU can still close its disk normally, so physical power loss and a daemon that fails before acknowledging its own request remain unqualified.

On CachyOS, from the repository root:

```bash
bash -ec '
  shopt -s nullglob
  vm="$HOME/Downloads/argus-m0-vm"
  verify_host() {
    listeners=$(ss -H -ltn "sport = :22227")
    test -z "$listeners"
    (cd "$vm" && sha256sum --strict --check run.verify.s96lhoIC/sealed-base.sha256)
  }
  verify_host
  run=$(bash benchmarks/vm/argus-m0-vm.sh new)
  printf "Abrupt recovery overlay: %s\n" "$run"
  bash benchmarks/vm/argus-m0-vm.sh ownership-offline "$run" abrupt-cut
  cut_logs=("$run"/ownership-abrupt-cut-serial.*.log.cut)
  test "${#cut_logs[@]}" -eq 1
  grep -qx ARGUS_M0_HOST_QMP_QUIT_OK "${cut_logs[0]}"
  verify_host
  qemu-img check "$run/guest.qcow2"
  bash benchmarks/vm/argus-m0-vm.sh ownership-offline "$run" abrupt-resume
  resume_logs=("$run"/ownership-abrupt-resume-serial.*.log)
  test "${#resume_logs[@]}" -eq 1
  tr -d "\r" < "${resume_logs[0]}" | grep -x ARGUS_M0_OWNERSHIP_ABRUPT_PROBE_OK
  verify_host
  qemu-img check "$run/guest.qcow2"
'
```

On both Ubuntu boots:

```bash
sudo mount -o ro,nodev,nosuid,noexec -L ARGUS_BUSYBOX /mnt
sudo bash /mnt/run.sh
```

Expect `PASS unacknowledged start quarantined and fenced not-yet-visible`, `PASS unacknowledged start quarantined and fenced queued`, and `ARGUS_M0_OWNERSHIP_ABRUPT_READY` on boot 1. The host records `ARGUS_M0_HOST_QMP_QUIT_OK` before opening boot 2. Do not shut down or restart boot 1 manually after the ready marker. On boot 2, expect `PASS abrupt restart reconciliation` with distinct boot IDs and `ARGUS_M0_OWNERSHIP_ABRUPT_PROBE_OK`. Then run `sudo systemctl poweroff`. On failure, missing evidence, a timeout, a surviving unit or a disk mismatch, stop and preserve the logs and overlay. If the host reports a cut failure and the guest remains up, power it off normally.

## Preconditions

1. Use the [verified sealed base](../benchmarks/vm/README.md) and preserve the staging evidence. Use a fresh disposable overlay with no host sockets, host mounts or NIC.
2. Use only inert native processes for the first run. For subsequent container probes, verify provenance, immutable platform/config identity and the archive checksum before staging. See the [pinned BusyBox baseline](../benchmarks/vm/BUSYBOX_GATE.md) for the procedure.
3. Record host/guest/runtime versions, boot identity, fixture digests, namespace/mount/cgroup baselines, CPU/RAM/PID/disk/time caps, private runtime endpoint and exact owned-resource inventory. Do not touch existing host Docker contexts. Use synthetic files and fake credentials, no target repository code or provider calls.

## Inert ownership and crash probes

The chosen candidate must define an independently discoverable attempt identity, ownership check, bounded lifetime and precise evidence for absence. A label or reused PID alone is insufficient. Instrument synchronization barriers and inject process death at each boundary; do not rely on sleeps to manufacture a race.

| Probe | Procedure and required pass evidence |
|---|---|
| Q01 controller exclusivity | Start two inert controllers simultaneously, including two different eligible jobs. Exactly one owns the slot. Kill/partition the owner; the replacement does not launch until old runtime ownership is reconciled. |
| Q02 late-start prevention | Pause old controller before and after registration and immediately before spawn. Begin cleanup, let replacement verify and then release the delayed controller. No old analysis child may start or access the snapshot after cleanup is declared complete. Repeat across controller restart. |
| Q03 stale termination | Spawn an inert child, grandchild and any runtime-managed test container. Lose controller ownership and force expiry. Confirm exact identities are terminated, their process/container descendants absent and stale progress/authorization/publication rejected. Avoid signaling an unrelated process with a reused PID. |
| Q04 ownership and cleanup takeover | Interrupt cleanup, let its ownership expire, and continue with a new owner. An old cleanup actor cannot certify completion or schedule work after takeover. If absence is unprovable, quarantine the one slot and reject new work. |
| Q05 crash/reboot recovery | Crash before/after ownership registration, spawn and cleanup; repeat after guest reboot. Enumerate runtime objects independently of controller memory. A candidate that cannot discover or prevent late children fails. Record every stop result and wall time. |
| Q06 product isolation | Using a harmless fixture, inspect actual UID/GID mappings, mount and network namespaces, read-only snapshot/root, absence of sockets/credentials, capabilities and effective CPU/RAM/PID/disk bounds. Run local canaries and prove cleanup after success, failure, interruption and timeout. |
| Q07 evaluator topology | In the pinned official evaluator topology, prove labels/history/host sockets remain outside the analysis tools, and tool processes have no egress while the evaluator-facing component has only the connectivity needed. Repeat ownership and cleanup probes applicable to that topology. A VM or product-only pass does not establish this. |

Capture sanitized logs, versioned test harness, commands, synchronized event timeline, exact process/container/namespace identities, exit statuses, before/after inventory and artifact hashes. A timeout, unknown ownership, unexplained resource, failed denial canary or incomplete cleanup is a failed gate; do not treat a label, failed public connection or timeout alone as proof. Quarantine on uncertainty and do not silently fall back to the host daemon. Apply the same pass criteria to any alternative implementation mechanism.

## Q06 product isolation

Passed in `run.nj8G4G5Z/product-serial.Uc2vCEeX.log`. The normal path and all three fault cases passed, and the same unrelated control survived until explicit teardown. The host confirmed QEMU and listener exit, base checksum and overlay integrity. [Progress evidence](../PROGRESS.md#m0-q06-product-isolation-passed--2026-12-12)

The product profile runs the normal container probe followed by three reconciliations on one offline boot. It exposes exactly one synthetic read-only snapshot and writable 4 MiB scratch. The probe checks the live mount flag and write denial, exact allowlisted mount, individual guest file and environment credential canaries, Docker socket exclusion, namespace separation, UID/GID maps and effective limits. Each fault is applied only after the controller's child and its exact container are observed live. The controller exits with status 42 in the failure case, receives a self-directed SIGKILL in the interruption case, and is stopped by systemd after 25 seconds in the watchdog case. The harness requires an empty controller cgroup and removes the exact Docker container, verifies its cgroup is empty, and checks that the unrelated control container stayed running with the same PID. The control is removed only after the three cases finish.

From the repository root on CachyOS, paste this once. It prompts for the staging guest's login screen before transferring assets, then waits for graceful staging shutdown and begins offline execution automatically:

```bash
bash -ec '
  shopt -s nullglob
  vm="$HOME/Downloads/argus-m0-vm"
  archive="$HOME/Downloads/argus-busybox-acquire.gIOT1cm7/fixture.tar"
  digest=b4c752248f571a0fc47e9ed8c9feec289898f39b867fc48f852985a2df73a1f8
  vmctl=benchmarks/vm/argus-m0-vm.sh
  verify_host() {
    local listeners
    listeners=$(ss -H -ltn "sport = :22227")
    test -z "$listeners"
    (cd "$vm" && sha256sum --strict --check run.verify.s96lhoIC/sealed-base.sha256)
  }
  verify_host
  printf "%s  %s\n" "$digest" "$archive" | sha256sum --strict --check
  run=$(bash benchmarks/vm/argus-m0-vm.sh new)
  printf "Product overlay: %s\n" "$run"
  timeout -k 15s 10m bash "$vmctl" stage "$run" &
  staging_pid=$!
  read -r -p "Press Enter here when Ubuntu shows its login prompt. "
  timeout -k 5s 60s bash "$vmctl" upload-fixture "$run" "$archive" "$digest"
  printf "Upload passed. Run sudo systemctl poweroff in Ubuntu.\n"
  wait "$staging_pid"
  verify_host
  qemu-img check "$run/guest.qcow2"
  bash "$vmctl" product-offline "$run" "$archive" "$digest"
  logs=("$run"/product-serial.*.log)
  test "${#logs[@]}" -eq 1
  for marker in ARGUS_M0_PRODUCT_ISOLATION_OK ARGUS_BUSYBOX_ISOLATION_AND_TEARDOWN_OK; do
    tr -d "\r" <"${logs[0]}" | grep -x "$marker"
  done
  verify_host
  qemu-img check "$run/guest.qcow2"
'
```

After the transfer succeeds, sign in as `argus` and run `sudo systemctl poweroff` in the staging guest. In the automatically opened offline guest, sign in and type:

```bash
sudo mount -o ro,nodev,nosuid,noexec -L ARGUS_BUSYBOX /mnt
sudo bash /mnt/run.sh
```

Expect `ARGUS_PRODUCT_SNAPSHOT_OK`, `ARGUS_PRODUCT_CREDENTIAL_BOUNDARY_OK`, three `PASS product … scoped teardown` lines, `ARGUS_M0_PRODUCT_ISOLATION_OK` and `ARGUS_BUSYBOX_ISOLATION_AND_TEARDOWN_OK`. Run `sudo systemctl poweroff` to let the final host checks finish. On a pin or transfer error, a missing marker, an unexpected process or mount, a fault that fires before the child and container are observed live, failed teardown or a timeout outside the injected watchdog case, stop and preserve the serial log and overlay. If staging fails with the guest still open, power it off normally.

The first Q06 run in `run.nj8G4G5Z` passed normal isolation and scoped recovery from exit 42, then failed when systemd expanded the inline Bash controller's variables before execution. The failure handler cleaned up the exact resources. Retry using `product-offline` with that same staged overlay after graceful shutdown and read-only host checks. Reuse the approved archive digest and the same two guest commands. The launcher generates a fresh CD and serial file. Require `exit-code` with status 42, `signal` with status 9, and `timeout` before accepting the corresponding teardown markers. [Failure evidence](../PROGRESS.md#m0-q06-interruption-harness-correction--2026-12-12)

## Q07 evaluator isolation

The approved public pin and dataset were independently verified after a shallow, object-only HTTPS fetch with an empty home and hooks disabled. The clean detached checkout is at `/tmp/argus-sastbench-m0`, with the bare acquisition store retained separately. No upstream code, Docker build or official benchmark was executed.

Review the pinned checkout statically. The following reads committed path names and runs the local patch test against the reviewed revision without importing or executing upstream code:

```bash
bash -ec '
  upstream=/tmp/argus-sastbench-m0
  pin=b8d95b7720491b21d039b7504999577ba7ebb12b
  test -d "$upstream" || { echo "STOP: verified evaluator checkout absent" >&2; exit 1; }
  test "$(git -C "$upstream" rev-parse HEAD)" = "$pin"
  test -z "$(git -C "$upstream" status --porcelain)"
  git -C "$upstream" ls-tree -r --name-only "$pin" |
    rg "evaluation_cli|compose|Dockerfile"
  PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s benchmarks -p test_cleanup_patch.py -v
'
```

The static patch test passed. The pinned launch definitions show one evaluator-side HTTP client using a guest-loopback published port. The task sends only `to_analyzer` to `/analyze`, but mounts a Git worktree and forwards selected environment/config credentials. Bundled Compose can add credential mounts. The bundled Dockerfiles require network builds from unpinned artifacts. Startup cleanup uses broad selectors, and failure paths can leave resources. The local patch only removes the two startup calls. [Pinned launch utility](https://github.com/RivalSecurity/sastbench/blob/b8d95b7720491b21d039b7504999577ba7ebb12b/evaluation/utils.py) · [Smoke preparation](../benchmarks/SMOKE.md)

**Inert rehearsal.** Create a fresh disposable overlay, stage only the independently verified BusyBox archive using the existing pinned SFTP commands, power off the staging guest and boot the same overlay with `evaluator-offline RUN ARCHIVE SHA256`. In Ubuntu use the same `mount` and `sudo bash /mnt/run.sh` commands as Q06. The read-only CD contains only reviewed local scripts. The trusted fixture holds synthetic labels and history. Its isolated guest-loopback HTTP endpoint accepts only the intended payload and rejects a payload containing the held-back fields. The tool retains the Q06 read-only snapshot and independent network namespace, checks that the endpoint and synthetic label/history/credential files are inaccessible, and has only loopback and no IPv4/IPv6 routes. The rehearsal checks exact container cleanup, surviving control identity, evaluator SIGKILL and service cleanup, and unchanged network and volume inventories. It does not create additional Docker networks or volumes.

The rehearsal passed in `run.bbJUtXrp/evaluator-serial.0HbfAHnm.log`. All four tool invocations passed the boundary and live limit assertions, the same unrelated control survived all disruptions, and the evaluator interruption and teardown completed. Final host listener, checksum and disk checks independently passed. [Progress evidence](../PROGRESS.md#m0-q07-inert-evaluator-rehearsal-passed--2026-12-13)

Require `PASS synthetic evaluator HTTP and payload boundary`, `ARGUS_EVALUATOR_TOOL_BOUNDARY_OK`, all three scoped workload teardown markers, `PASS synthetic evaluator interruption and scoped teardown`, `ARGUS_M0_EVALUATOR_REHEARSAL_OK` and `ARGUS_BUSYBOX_ISOLATION_AND_TEARDOWN_OK`. Stop on any leaked canary, unexpected network, missing marker, teardown failure or integrity error. Shut down the guest and verify no listener, a matching base digest and a healthy disposable overlay.

The first rehearsal in `run.bbJUtXrp/evaluator-serial.ej8NkYqN.log` passed archive verification and private daemon startup. The readiness assertion failed because the capability-free service could not read the host-owned `0600` fixture on the CD. The failure cleanup marker passed before the guest was shut down. The corrected gate copies both reviewed CD scripts into owner-only files in the existing private scratch directory. They sit outside the service's writable subtree. Retry the same staged overlay after verifying its integrity and the sealed-base checksum. [Progress evidence](../PROGRESS.md#m0-q07-rehearsal-readiness-failure--2026-12-13)

### Actual pinned topology preflight

The closest stock candidate reviewed is the bundled oneshot agent. The exact checkout and dataset are verified, and the local patch test still passes. Stock launch remains blocked by these source-level findings:

| Boundary | Pinned behavior | Required before the next guest boot |
|---|---|---|
| Artifact acquisition | The launch helper unconditionally builds the Compose analyzer. Its Dockerfile uses a mutable Python tag, `apt-get` and unpinned Python installs. | Build a reviewed offline analyzer image from verified bytes, record its digest, and ensure the runtime launch cannot build or pull. |
| History and labels | The task mounts a Git worktree at `/workspace`. The oneshot analyzer copies that tree. The task sends `to_analyzer` over HTTP and retains ground truth for scoring. | Replace the analysis mount with a read-only tracked export. Keep Git and labels on the trusted side. Verify the actual analyzer input tree and HTTP payload using private canaries. |
| Credentials and connectivity | The task forwards environment and credential-file/config mounts. The oneshot agent requires an API key and configures OpenAI or Vertex AI. A loopback-published HTTP port restricts inbound access, while stock Compose does not establish analyzer egress denial or a local free model route. | Approve an explicit local-only model route or another contained, cost-capped configuration. Sanitize the evaluator environment, remove credential binds, and constrain each side to those endpoints. Prove tool IPv4, IPv6, DNS and socket denial. |
| Teardown | The patch disables two startup-wide cleanup routines. The task stops the analyzer on its success path, while its `finally` block handles the Git worktree. The launch can fail after creating resources and before returning their IDs. | Own exact resources before use. On failure and interruption reconcile the exact container and project networks/volumes, prove absence, and verify unrelated controls survive. |

Do not launch the stock Compose definition. The next runnable CD should retain `sudo bash /mnt/run.sh` and package a reviewed fail-closed launch with the verified bundle and synthetic canaries. Run the actual topology qualification with inert inputs before the five-finding smoke. [Pinned task](https://github.com/RivalSecurity/sastbench/blob/b8d95b7720491b21d039b7504999577ba7ebb12b/evaluation/tasks.py) · [Pinned oneshot Dockerfile](https://github.com/RivalSecurity/sastbench/blob/b8d95b7720491b21d039b7504999577ba7ebb12b/agents/oneshot_analyzer/Dockerfile)

Candidate artifact evidence on 2026-12-13:

- `/tmp/argus-evaluator-base.ZYHD0qPz` contains the official Python 3.10 slim platform manifest, raw config and all four layers. The linux/amd64 manifest digest is `sha256:7b6bd969dda3ecfca0655524e338b57a8b8cd692a9362e3d55b5a3ef49b07256`. Compressed hashes and uncompressed filesystem digests matched. The stock auxiliary OS packages and final analyzer image remain unverified.
- `/tmp/argus-sastbench-inputs.rjnj0V3Z` contains the candidate wheel locks and verified bytes for 25 evaluator CPython 3.12 wheels and 78 oneshot CPython 3.10 wheels. These were acquired without installing. OSV checked 99 distinct package versions including scanner/parser candidates. The oneshot bundle matched advisories for `diskcache 5.6.3` and `orjson 3.13.0`, with no fixed version in the returned advisory records. Quarantine this bundle. A reviewed replacement resolution or an explicit mitigation and qualification is required before its use.
- The next decision is a reviewed no-paid local model path and safe launch definition, with a history-free export and exact resource ownership. Retain the official scorer and payload semantics. The read-only wrapper workflow can then carry the verified bundle. Repeating the inert rehearsal would not qualify this launch.

The separately identified [inert compatibility smoke](../benchmarks/SMOKE.md#inert-compatibility-smoke) exercises the original pinned task over real loopback HTTP with a verified local fixture. Its strict adapter rejects credential and mount changes and independently closes the exact owned listener on failure. The original bundled analyzer remains blocked on the mandatory DSPy dependencies and the actual deployment boundary. No change to analyzer or scorer source has been applied.

## Application write fencing

Schedule stale progress, authorization and publication tests against the real application transactions when those boundaries exist. The inert probe exercises runtime admission and cleanup, while M4 owns durable lease and takeover timing.

M0 has passed the amended feasibility scope. The pinned-task compatibility smoke and inert rehearsal satisfy G03. Official CLI integration belongs to M2/M6, and the November generator feasibility run is deferred to M8 before recent-slice claims. See the [final audit](../PROGRESS.md#amended-m0-acceptance-audit--2026-12-13). The [D07 amendment](ADR-004-execution-contracts.md#owner-approved-amendment-to-d07--2026-12-13) schedules the original bundled-agent smoke and its topology gate in M6 and keeps that wheelhouse quarantined.

## Historical preparation checklist

- Generate the API and engine lockfiles on CachyOS with `bash benchmarks/vm/argus-m0-locks.sh` when the approved PyPI connection is available. The helper uses copies of both manifests and installs nothing. Stop if a lock already exists or resolution requires a source build or alternate index. Review sources, transitive versions and artifact hashes under the [dependency policy](DEPENDENCIES.md) before installing into isolated environments and running the dependency-backed tests.
- Verify scanner/parser artifact provenance and hashes, and prepare the existing shared-contract fixtures and offline regression commands. Keep schema validation and Mermaid rendering pending when approved tools are unavailable. These tasks do not require the ownership overlay. [Contract validation procedures](CONTRACT_VALIDATION.md)
- If the pinned upstream checkout is available and verified, review its evaluator launch definitions and run the local patch applicability test without importing or running upstream code. This prepares Q07 without enabling the official evaluator. [Smoke preparation](../benchmarks/SMOKE.md)
