# M0 BusyBox container gate on the disposable Ubuntu VM

Passed on 2026-12-12. The private `run.xICAlr17/busybox-serial.7RtlV7hh.log` contains both success markers, the no-external-mounts check, effective memory/swap/CPU/PID limits and exact container removal. The host had no remaining QEMU process or staging listener and the overlay and sealed base verified after exit. See the [progress evidence](../../PROGRESS.md#m0-busybox-isolation-and-teardown-passed--2026-12-12) and [next runtime gate](../../docs/M0_RUNTIME_QUALIFICATION.md).

## 1. Acquire and verify on a trusted connected Linux machine

Use an already reviewed Skopeo installation and Bash, Python 3.11+, coreutils and jq. Skopeo is absent in the current workspace environment. If unavailable, stop and use a trusted acquisition machine with the Argus checkout and reviewed tools. Do not substitute an existing Docker daemon or install an unreviewed binary. See the [publisher](https://hub.docker.com/_/busybox) and [Skopeo copy reference](https://github.com/containers/skopeo/blob/main/docs/skopeo-copy.1.md).

From the repository root, in Bash:

```bash
(
  set -euo pipefail
  umask 077
  command -v skopeo >/dev/null
  out=$(mktemp -d /tmp/argus-busybox-acquire.XXXXXXXX)
  printf 'Private acquisition directory: %s\n' "$out"
  mkdir "$out/empty-home"
  printf '{"auths":{}}\n' >"$out/auth.json"
  skopeo_bin=$(command -v skopeo)
  skopeo_clean() {
    timeout -k 5s 120s env -i PATH=/usr/bin:/bin HOME="$out/empty-home" \
      "$skopeo_bin" "$@"
  }
  manifest=5624bb6777cf469b1fb50ae3f981b15d2715ee2fffaf20b9998cfb7843726835
  config=8992dc6a2cd2d075316dd580003d230c925012b6862b73f148abe0cc826854b2
  ref="docker://docker.io/library/busybox@sha256:$manifest"
  date -u >"$out/provenance.txt"
  skopeo_clean --version >>"$out/provenance.txt"
  printf '%s\n' "$ref" 'linux/amd64' "sha256:$config" >>"$out/provenance.txt"
  skopeo_clean inspect --authfile "$out/auth.json" --raw "$ref" >"$out/manifest.json"
  (cd "$out"; printf '%s  manifest.json\n' "$manifest" | sha256sum --strict --check)
  jq -e --arg config "sha256:$config" '.config.digest == $config and (.layers | length == 1)' "$out/manifest.json"
  skopeo_clean --override-os linux --override-arch amd64 copy --src-authfile "$out/auth.json" \
    "$ref" "docker-archive:$out/fixture.tar:localhost/argus/busybox:m0"
  timeout -k 2s 30s python3 benchmarks/vm/check-busybox-archive.py "$out/fixture.tar" |
    tee "$out/archive-verification.txt"
  tail -n 1 "$out/archive-verification.txt" >"$out/fixture.sha256"
  (cd "$out"; sha256sum --strict --check fixture.sha256)
  printf 'Verified archive and checksum: %s\n' "$out"
)
```

Expected: manifest checksum passes, jq prints `true`, the checker confirms the pinned config and uncompressed layer digest, and `fixture.tar: OK` appears. The registry manifest pin identifies the published image; the config digest anchors the layer's uncompressed bytes. The archive SHA-256 is measured from the resulting tar and detects changes during transfer. Stop at any mismatch or unsuccessful command. Do not swap in a tag or regenerate the checksum from unexpected bytes. If using a separate machine, transfer the tar to CachyOS and compare against the checksum recorded independently at acquisition. Keep the manifest, provenance and reports.

## 2. Stage on CachyOS

From the repository root, use the completed staging gate's fresh overlay in two terminals, with no Argus guest already running. If it has since been used, create a separate overlay with `bash benchmarks/vm/argus-m0-vm.sh new` and substitute its path in both commands.

Terminal A:

```bash
run="$HOME/Downloads/argus-m0-vm/run.xICAlr17"
timeout -k 15s 10m bash benchmarks/vm/argus-m0-vm.sh stage "$run"
```

This opens the guest console with the existing restricted NAT and a forward bound to `127.0.0.1:22227`. In terminal B, substitute the real private acquisition directory and run:

```bash
(
  set -euo pipefail
  acquire=/tmp/argus-busybox-acquire.REPLACE_WITH_PRINTED_DIRECTORY
  run="$HOME/Downloads/argus-m0-vm/run.xICAlr17"
  (cd "$acquire"; sha256sum --strict --check fixture.sha256)
  digest=$(cut -d ' ' -f 1 "$acquire/fixture.sha256")
  timeout -k 5s 60s bash benchmarks/vm/argus-m0-vm.sh upload-fixture \
    "$run" "$acquire/fixture.tar" "$digest"
  printf 'Host-verified SHA-256 for the guest command: %s\n' "$digest"
)
```

Strict SSH host pin checking and the chroot protect the transfer. Expect successful uploads and renames for both files. Failures, partial uploads or changed host keys stop the procedure. After success, sign in as `argus` in the Ubuntu console and run `sudo systemctl poweroff`. Wait for terminal A to return normally. On the host, `ss -H -ltn 'sport = :22227'` must show no listener. Stop if shutdown timed out or a listener remains.

## 3. Execute the single test inside the offline guest

If the VM is already booted with the earlier CD, run `sudo systemctl poweroff`
in Ubuntu and wait for its CachyOS launcher to return normally. Stop if the
launcher timed out or the guest is still running. Boot the **same overlay**
with the updated CD. From the repository root on CachyOS, including from fish:

```bash
bash benchmarks/vm/argus-m0-vm.sh busybox-offline \
  "$HOME/Downloads/argus-m0-vm/run.xICAlr17" \
  "$HOME/Downloads/argus-busybox-acquire.gIOT1cm7/fixture.tar" \
  b4c752248f571a0fc47e9ed8c9feec289898f39b867fc48f852985a2df73a1f8
```

The launcher checks the host archive against the independently recorded digest
before putting that digest on the CD as data. The CD contains `run.sh`, the
reviewed `gate.sh` and `gate.args`. The VM boots without a network adapter or
host filesystem mounts. The launcher prints the private serial log path and
keeps the ten-minute outer timeout.

Sign in as `argus` in Ubuntu, then type:

```bash
sudo mount -o ro,nodev,nosuid,noexec -L ARGUS_BUSYBOX /mnt
sudo bash /mnt/run.sh
```

Stop if the mount fails. Once the CD is mounted, `sudo bash /mnt/run.sh` is the
only gate command. The wrapper requires the CD filesystem and mount flags above,
starts the gate with a clean environment, retains the 240-second timeout and
15-second kill grace, and logs to both the console and the serial port. For
future gates, the same media builder can package a different reviewed `gate.sh`
and its host-supplied arguments. The guest command stays the same.

The probe rehashes a private copy before loading it. It requires an idle guest with stock Docker and containerd units masked. The temporary daemon listens only on its private Unix socket, uses a 512 MiB capped tmpfs, and has a bounded lifetime. It loads exactly one image by config ID and runs it without pulls, a network, host mounts, or elevated container privileges. The container runs as UID/GID 65534. It must see only loopback, have a read-only root and writable 4 MiB scratch, and lack capabilities, guest canary access and Docker sockets. The guest checks mount and network namespace separation and measures memory, swap, CPU and PID limits from the live cgroup. This is guest-local isolation and does not establish user namespace remapping. See [Docker daemon settings](https://docs.docker.com/reference/cli/dockerd/) and [Docker none networking](https://docs.docker.com/engine/network/drivers/none/).

The container uses Docker's `local` log driver with a `1m` rotation threshold and a single retained file. Set `compress=false` explicitly because Docker Engine 29.1.3 rejects its default compression with a one-file limit. [Docker local log options](https://docs.docker.com/engine/logging/drivers/local/)

The root check reads the mount point and its read-only flag from the kernel mount table. With VFS, Docker can mount a backing subdirectory at the container's `/`. The check still requires a denied write to the root and writable scratch. [Linux mountinfo fields](https://man7.org/linux/man-pages/man5/proc_pid_mountinfo.5.html)

The run in `busybox-serial.M0mnsqwS.log` started the container, which exited before its probe marker, and recorded `ARGUS_BUSYBOX_FAILURE_CLEANUP_OK`. After graceful shutdown, confirm overlay integrity, the sealed-base checksum and no staging listener before retrying with the corrected CD and the same staged overlay. The gate rechecks the staged archive before loading it. If the container exits early, the serial log now includes its exit status and any named probe failure.

Expect both `ARGUS_BUSYBOX_PROBE_OK` and `ARGUS_BUSYBOX_ISOLATION_AND_TEARDOWN_OK`, including **64 MiB memory, zero swap, half a CPU and 16 PIDs**. The final marker requires removal of the exact container, private daemon shutdown, absence of its socket/processes, and tmpfs teardown. On any timeout, missing assertion or cleanup failure, preserve the serial output and stop. `ARGUS_BUSYBOX_FAILURE_CLEANUP_OK` confirms cleanup after a failed gate and the run still exits with its original failure status. `ARGUS_BUSYBOX_FAILURE_CLEANUP_FAILED` records a cleanup failure. After success, run `sudo systemctl poweroff` in the guest. From CachyOS, verify the sealed base again:

```bash
(
  set -euo pipefail
  cd "$HOME/Downloads/argus-m0-vm"
  listeners=$(ss -H -ltn 'sport = :22227')
  test -z "$listeners"
  sha256sum --strict --check run.verify.s96lhoIC/sealed-base.sha256
)
```

Expect no listener and `base.qcow2: OK`. Retain the serial log, exact archive digest and run path. This is a single successful-run probe. Interruption, ownership fencing, and evaluator topology require their own evidence. Do not start the official evaluator on the basis of this probe alone.
