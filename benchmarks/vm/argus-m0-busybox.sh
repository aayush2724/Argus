#!/usr/bin/bash
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
test "$EUID" = 0
test "$(hostname -s)" = argus-benchmark
case "$(systemd-detect-virt --vm)" in qemu|kvm) ;; *) exit 1 ;; esac
test "$(ls /sys/class/net)" = lo
routes=$(ip -4 route show table main)
test -z "$routes"
routes=$(ip -6 route show table main)
test -z "$routes"
test -f /sys/fs/cgroup/cgroup.controllers
for unit in docker.service docker.socket containerd.service; do
    test "$(systemctl is-enabled "$unit")" = masked
    test "$(systemctl is-active "$unit")" = inactive
done
test ! -S /run/docker.sock
if pgrep -x 'dockerd|containerd|containerd-shim' >/dev/null; then exit 1; fi

digest=${1:?Supply the host-verified archive SHA-256}
[[ $digest =~ ^[0-9a-f]{64}$ ]]
profile=${2:-baseline}
case "$profile" in baseline|product|evaluator) ;; *) exit 1 ;; esac
image=sha256:8992dc6a2cd2d075316dd580003d230c925012b6862b73f148abe0cc826854b2
work=$(mktemp -d /run/argus-busybox.XXXXXXXX)
unit="${work##*/}.service"
cid=
control_cid=
owner=
evaluator_unit=
started=false
mounted=false
docker() { timeout -k 2s 25s /usr/bin/docker --config "$work/client" --host "unix://$work/docker.sock" "$@"; }
ctl() { timeout -k 2s 10s systemctl "$@"; }
cgroup_empty() {
    local events="$1/cgroup.events"
    [[ ! -e $events ]] || grep -qx 'populated 0' "$events"
}
owner_absent() {
    local state job target=${1:-$owner}
    state=$(ctl show -p ActiveState --value "$target") || return 1
    job=$(ctl show -p Job --value "$target") || return 1
    [[ $state == inactive || $state == failed ]] &&
        [[ -z $job || $job == 0 ]] && cgroup_empty "/sys/fs/cgroup/system.slice/$target"
}
cleanup() {
    local failed=0
    if [[ -n $owner ]]; then
        if ! owner_absent; then ctl stop "$owner" || failed=1; fi
        owner_absent || failed=1
    fi
    if [[ -n $evaluator_unit ]]; then
        if ! owner_absent "$evaluator_unit"; then ctl stop "$evaluator_unit" || failed=1; fi
        owner_absent "$evaluator_unit" || failed=1
    fi
    if [[ -n $cid ]]; then docker rm -f "$cid" || failed=1; cid=; fi
    if [[ -n $control_cid ]]; then docker rm -f "$control_cid" || failed=1; control_cid=; fi
    if "$started"; then
        timeout -k 2s 20s systemctl stop "$unit" || failed=1
        started=false
    fi
    test ! -S "$work/docker.sock" || { echo 'Private socket survived stop' >&2; return 1; }
    if pgrep -x 'dockerd|containerd|containerd-shim' >/dev/null; then
        echo 'Runtime process survived stop' >&2
        return 1
    fi
    if "$mounted"; then timeout -k 2s 10s umount "$work" || return 1; mounted=false; fi
    rmdir "$work" || return 1
    return "$failed"
}
on_exit() {
    local rc=$?
    trap - EXIT
    if ((rc)); then
        echo "Gate failed. Preserve serial evidence; inspect $unit and $work." >&2
        set +e
        if [[ -n $evaluator_unit ]]; then journalctl -b -u "$evaluator_unit" -n 25 --no-pager; fi
        if [[ -n $owner ]]; then journalctl -b -u "$owner" -n 25 --no-pager; fi
        if "$started"; then journalctl -b -u "$unit" -n 60 --no-pager; fi
        if cleanup; then
            printf 'ARGUS_BUSYBOX_FAILURE_CLEANUP_OK\n'
        else
            printf 'ARGUS_BUSYBOX_FAILURE_CLEANUP_FAILED\n' >&2
        fi
    fi
    exit "$rc"
}
trap on_exit EXIT
trap 'printf "Gate command failed at line %s: %s\n" "$LINENO" "$BASH_COMMAND" >&2' ERR
trap 'exit 130' INT
trap 'exit 143' TERM

mount -t tmpfs -o size=512M,mode=0700,nosuid,nodev tmpfs "$work"
mounted=true
src=/srv/argus-stage/incoming
for file in fixture.tar fixture.sha256; do
    test -f "$src/$file" && test ! -L "$src/$file" || exit 1
done
test "$(stat -c %s "$src/fixture.tar")" -lt 104857600
printf '%s  fixture.tar\n' "$digest" >"$work/fixture.sha256"
cmp "$work/fixture.sha256" "$src/fixture.sha256"
install -m 0400 "$src/fixture.tar" "$work/fixture.tar"
(cd "$work"; sha256sum --strict --check fixture.sha256)
mkdir "$work/client"
printf '{}\n' >"$work/daemon.json"
printf 'argus guest canary\n' >"$work/guest-canary"
snapshot_mount=()
if [[ $profile != baseline ]]; then
    mkdir -m 0555 "$work/snapshot"
    printf 'synthetic committed source\n' >"$work/snapshot/source.txt"
    chmod 0444 "$work/snapshot/source.txt"
    mkdir -m 0755 "$work/credentials"
    printf 'synthetic credential canary\n' >"$work/credentials/token"
    chmod 0444 "$work/credentials/token"
    snapshot_mount=(--mount "type=bind,source=$work/snapshot,target=/snapshot,readonly,bind-recursive=disabled")
fi
timeout -k 2s 20s systemd-run --quiet --unit "$unit" \
    -p RuntimeMaxSec=180s -p TimeoutStopSec=10s -p KillMode=control-group \
    /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin /usr/bin/dockerd \
    --config-file "$work/daemon.json" --host "unix://$work/docker.sock" \
    --data-root "$work/data" --exec-root "$work/exec" --pidfile "$work/dockerd.pid" \
    --storage-driver vfs --bridge none --iptables=false --ip6tables=false \
    --ip-forward=false --ip-masq=false --userland-proxy=false
started=true
ready=false
for ((attempt=0; attempt<20; attempt++)); do
    if timeout -k 1s 2s /usr/bin/docker --config "$work/client" --host "unix://$work/docker.sock" info >"$work/info" 2>&1; then
        ready=true
        break
    fi
    sleep 1
done
"$ready"
cat "$work/info"
test "$(docker info --format '{{.DockerRootDir}}')" = "$work/data"
containers=$(docker ps -aq)
images=$(docker image ls -aq)
test -z "$containers"
test -z "$images"
docker load --input "$work/fixture.tar"
test "$(docker image ls --no-trunc -aq | sort -u)" = "$image"
test "$(docker image inspect --format '{{.Os}}/{{.Architecture}} {{.Id}}' "$image")" = "linux/amd64 $image"

if [[ $profile == evaluator ]]; then
    mkdir -p "$work/evaluator/.git"
    printf 'true_positive\n' >"$work/evaluator/labels.json"
    printf 'synthetic history canary\n' >"$work/evaluator/.git/HEAD"
    evaluator_unit="${work##*/}-evaluator.service"
    media=$(dirname -- "$0")
    # ISO files retain host ownership. Give the capability-free service root-owned inputs.
    install -m 0400 -- "$media/evaluator_fixture.py" "$media/fixture_analyzer.py" "$work/"
    timeout -k 2s 12s systemd-run --quiet --unit "$evaluator_unit" --service-type=exec \
        -p PrivateNetwork=yes -p ProtectSystem=strict -p PrivateDevices=yes \
        -p ProtectHome=yes -p NoNewPrivileges=yes -p CapabilityBoundingSet= \
        -p "RestrictAddressFamilies=AF_INET AF_NETLINK" -p "ReadWritePaths=$work/evaluator" \
        -p "InaccessiblePaths=$work/credentials $work/docker.sock" \
        -p RuntimeMaxSec=140s -p TimeoutStopSec=4s -p KillMode=control-group \
        -p MemoryMax=64M -p CPUQuota=50% -p TasksMax=16 \
        --setenv ARGUS_FAKE_CREDENTIAL=synthetic /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin \
        /usr/bin/python3 -I "$work/evaluator_fixture.py" "$work/fixture_analyzer.py" "$work/evaluator"
    for ((attempt=0; attempt<30; attempt++)); do
        [[ ! -f $work/evaluator/ready ]] || break
        sleep 0.2
    done
    test -f "$work/evaluator/ready"
    evaluator_pid=$(ctl show -p MainPID --value "$evaluator_unit")
    [[ $evaluator_pid =~ ^[1-9][0-9]*$ ]]
    evaluator_net=$(readlink "/proc/$evaluator_pid/ns/net")
    test "$evaluator_net" != "$(readlink /proc/1/ns/net)"
    listeners=$(ss -H -ltn 'sport = :8000')
    test -z "$listeners"
    networks=$(docker network ls -q --no-trunc | sort)
    volumes=$(docker volume ls -q | sort)
    printf 'PASS synthetic evaluator HTTP and payload boundary\n'
fi

create_fixture() {
    docker create --pull=never --network none --read-only --user 65534:65534 "${snapshot_mount[@]}" \
    --cap-drop ALL --security-opt no-new-privileges --memory 64m --memory-swap 64m \
    --cpus 0.5 --pids-limit 16 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=4m,mode=1777 \
    --no-healthcheck --log-driver local --log-opt max-size=1m --log-opt max-file=1 --log-opt compress=false \
    --entrypoint /bin/busybox "$image" sh -ec '
        fail() { printf "BusyBox assertion failed: %s\n" "$1" >&2; exit 1; }
        test "$(id -u):$(id -g)" = 65534:65534 || fail "UID/GID"
        test "$(ls /sys/class/net)" = lo || fail "loopback-only interfaces"
        routes=$(ip -4 route) || fail "IPv4 route query"
        test -z "$routes" || fail "empty IPv4 route table"
        routes=$(ip -6 route) || fail "IPv6 route query"
        test -z "$routes" || fail "empty IPv6 route table"
        grep -Eq "^NoNewPrivs:[[:space:]]+1$" /proc/self/status || fail "no-new-privileges"
        grep -Eq "^CapEff:[[:space:]]+0+$" /proc/self/status || fail "zero effective capabilities"
        test ! -e "$1" || fail "guest canary hidden"
        test ! -S /run/docker.sock || fail "stock Docker socket hidden"
        test ! -S "$2" || fail "private Docker socket hidden"
        if touch /probe 2>/tmp/root-error; then fail "root write denied"; fi
        # VFS can mount a backing subdirectory at /. Check the mount point and its flags.
        awk "\$5 == \"/\" && \$6 ~ /^ro(,|$)/ { found=1 } END { exit !found }" \
            /proc/self/mountinfo || fail "read-only root mount"
        touch /tmp/probe || fail "writable scratch"
        if test "$3" != baseline; then
            test ! -e "$4" && test ! -e /snapshot/credentials/token || fail "synthetic credential file hidden"
            test -z "${ARGUS_FAKE_CREDENTIAL+x}" || fail "synthetic credential environment hidden"
            test "$(cat /snapshot/source.txt)" = "synthetic committed source" || fail "snapshot content"
            awk "\$5 == \"/snapshot\" && \$6 ~ /^ro(,|$)/ { found=1 } END { exit !found }" \
                /proc/self/mountinfo || fail "read-only snapshot mount"
            if touch /snapshot/new 2>/tmp/snapshot-error; then fail "snapshot write denied"; fi
            test "$(df -k /tmp | awk "END {print \$2}")" = 4096 || fail "4 MiB scratch capacity"
            echo ARGUS_PRODUCT_CREDENTIAL_BOUNDARY_OK
            echo ARGUS_PRODUCT_SNAPSHOT_OK
        fi
        if test "$3" = evaluator; then
            test ! -e /snapshot/.git && test ! -e /snapshot/labels.json || fail "history and labels absent from snapshot"
            test ! -e "$5/.git" && test ! -e "$5/labels.json" || fail "private evaluator data hidden"
            test -x /bin/wget || fail "missing reachability probe"
            if wget -T 2 -q -O /dev/null http://127.0.0.1:8000/health; then fail "evaluator endpoint reachable from tool"; fi
            echo ARGUS_EVALUATOR_TOOL_BOUNDARY_OK
        fi
        echo ARGUS_BUSYBOX_PROBE_OK
        exec sleep 90
    ' probe "$work/guest-canary" "$work/docker.sock" "$profile" "$work/credentials/token" "$work/evaluator"
}

verify_probe() {
    local ok running pid container_ns guest_ns group ns limit
    ok=false
    for ((attempt=0; attempt<15; attempt++)); do
        docker logs "$cid" >"$work/container.log" 2>&1
        if grep -qx ARGUS_BUSYBOX_PROBE_OK "$work/container.log"; then ok=true; break; fi
        running=$(docker inspect --format '{{.State.Running}}' "$cid")
        if [[ $running = false ]]; then
            docker inspect --format 'BusyBox exited with status {{.State.ExitCode}}' "$cid"
            docker logs "$cid" >"$work/container.log" 2>&1
            break
        fi
        sleep 1
    done
    cat "$work/container.log"
    "$ok"
    docker inspect --format '{{json .HostConfig}}' "$cid"
    test "$(docker inspect --format '{{.HostConfig.NetworkMode}} {{.HostConfig.ReadonlyRootfs}} {{.HostConfig.Privileged}} {{len .HostConfig.Binds}} {{len .HostConfig.PortBindings}}' "$cid")" = 'none true false 0 0'
    test "$(docker inspect --format '{{index .HostConfig.Tmpfs "/tmp"}}' "$cid")" = 'rw,noexec,nosuid,nodev,size=4m,mode=1777'
    docker inspect --format '{{json .Mounts}}' "$cid" | python3 -c '
import json, sys
mounts = json.load(sys.stdin) or []
profile, source = sys.argv[1:]
snapshot = []
for mount in mounts:
    if mount["Type"] == "tmpfs" and mount["Destination"] == "/tmp":
        continue
    if (profile != "baseline" and mount["Type"] == "bind"
            and mount["Source"] == source and mount["Destination"] == "/snapshot"
            and mount["RW"] is False and mount["Propagation"] == "rprivate"):
        snapshot.append(mount)
        continue
    raise SystemExit("Unexpected mount")
if len(snapshot) != (1 if profile != "baseline" else 0):
    raise SystemExit("Incorrect snapshot mount count")
print("Only approved snapshot mount" if snapshot else "No external mounts")' "$profile" "$work/snapshot"
    pid=$(docker inspect --format '{{.State.Pid}}' "$cid")
    [[ $pid =~ ^[1-9][0-9]*$ ]]
    if [[ $profile != baseline ]]; then
        grep -qx ARGUS_PRODUCT_SNAPSHOT_OK "$work/container.log"
        grep -qx ARGUS_PRODUCT_CREDENTIAL_BOUNDARY_OK "$work/container.log"
        printf 'Container UID/GID maps:\n'
        cat "/proc/$pid/uid_map" "/proc/$pid/gid_map"
    fi
    if [[ $profile == evaluator ]]; then
        grep -qx ARGUS_EVALUATOR_TOOL_BOUNDARY_OK "$work/container.log"
    fi
    for ns in net mnt; do
        container_ns=$(readlink "/proc/$pid/ns/$ns")
        guest_ns=$(readlink "/proc/1/ns/$ns")
        test "$container_ns" != "$guest_ns"
        if [[ $profile == evaluator && $ns == net ]]; then
            test "$container_ns" != "$evaluator_net"
        fi
    done
    group=$(sed -n 's/^0:://p' "/proc/$pid/cgroup")
    [[ "$group" == /*"$cid"* ]]
    cg="/sys/fs/cgroup$group"
    test "$(cat "$cg/memory.max")" = 67108864
    test "$(cat "$cg/memory.swap.max")" = 0
    test "$(cat "$cg/cpu.max")" = '50000 100000'
    test "$(cat "$cg/pids.max")" = 16
    printf 'Effective cgroup limits:\n'
    for limit in memory.max memory.swap.max cpu.max pids.max; do printf '%s %s\n' "$limit" "$(cat "$cg/$limit")"; done
}

remove_fixture() {
    local remaining
    test "$(docker rm -f "$cid")" = "$cid"
    printf 'Removed exact container %s\n' "$cid"
    cid=
    remaining=$(docker ps -aq --no-trunc)
    test "$remaining" = "$control_cid"
    cgroup_empty "$cg"
}

verify_owner_result() {
    local result status
    result=$(ctl show -p Result --value "$owner")
    status=$(ctl show -p ExecMainStatus --value "$owner")
    printf 'Owner %s result %s, main status %s\n' "$owner" "$result" "$status"
    case "$phase" in
        failure) [[ $result == exit-code && $status == 42 ]] ;;
        interrupt) [[ $result == signal && $status == 9 ]] ;;
        timeout) [[ $result == timeout ]] ;;
    esac
}

cid=$(create_fixture)
[[ $cid =~ ^[0-9a-f]{64}$ ]]
docker start "$cid"
verify_probe
remove_fixture
if [[ $profile != baseline ]]; then
    # Pass a script path so systemd does not expand Bash variables in ExecStart.
    cat >"$work/owner.sh" <<'OWNER'
umask 077
test -z "${ARGUS_FAKE_CREDENTIAL+x}"
timeout -k 2s 8s docker --config "$1/client" --host "unix://$1/docker.sock" start "$2"
sleep 60 &
printf '%s\n' "$!" >"$1/$3.child"
while [[ ! -f $1/$3.fail ]]; do sleep 0.1; done
if [[ $3 == interrupt ]]; then kill -KILL "$$"; fi
exit 42
OWNER
    control_cid=$(create_fixture)
    [[ $control_cid =~ ^[0-9a-f]{64}$ ]]
    docker start "$control_cid"
    control_pid=$(docker inspect --format '{{.State.Pid}}' "$control_cid")
    [[ $control_pid =~ ^[1-9][0-9]*$ ]]
    control_group=$(sed -n 's/^0:://p' "/proc/$control_pid/cgroup")
    [[ "$control_group" == /*"$control_cid"* ]]
    for phase in failure interrupt timeout; do
        owner="${work##*/}-$phase.service"
        cid=$(create_fixture)
        [[ $cid =~ ^[0-9a-f]{64}$ ]]
        lifetime=45
        if [[ $phase == timeout ]]; then lifetime=25; fi
        timeout -k 2s 12s systemd-run --quiet --unit "$owner" --service-type=exec \
            -p "RuntimeMaxSec=${lifetime}s" -p KillMode=control-group -p TimeoutStopSec=4s \
            -p MemoryMax=64M -p TasksMax=16 -p CPUQuota=50% \
            --setenv ARGUS_FAKE_CREDENTIAL=synthetic /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin \
            /usr/bin/bash -e "$work/owner.sh" "$work" "$cid" "$phase"
        for ((attempt=0; attempt<20; attempt++)); do
            [[ ! -s $work/$phase.child ]] || break
            sleep 0.2
        done
        verify_probe
        owner_group=$(ctl show -p ControlGroup --value "$owner")
        test "$owner_group" = "/system.slice/$owner"
        child=$(cat "$work/$phase.child")
        [[ $child =~ ^[1-9][0-9]*$ ]]
        grep -qx "$child" "/sys/fs/cgroup$owner_group/cgroup.procs"
        test "$(docker inspect --format '{{.State.Running}}' "$cid")" = true
        printf 'Active %s owner %s child %s container %s\n' "$phase" "$owner" "$child" "$cid"
        if [[ $phase != timeout ]]; then touch "$work/$phase.fail"; fi
        for ((attempt=0; attempt<30; attempt++)); do
            if owner_absent; then break; fi
            sleep 1
        done
        owner_absent
        verify_owner_result
        # Docker's workload lives outside the systemd controller group.
        remove_fixture
        test "$(docker inspect --format '{{.State.Running}} {{.State.Pid}}' "$control_cid")" = "true $control_pid"
        test "$(cat "$work/snapshot/source.txt")" = 'synthetic committed source'
        test ! -e "$work/snapshot/new"
        printf 'PASS product %s scoped teardown; control %s survived\n' "$phase" "$control_cid"
        owner=
    done
    if [[ $profile == evaluator ]]; then
        test "$(ctl show -p MainPID --value "$evaluator_unit")" = "$evaluator_pid"
        touch "$work/evaluator/interrupt"
        for ((attempt=0; attempt<20; attempt++)); do
            if owner_absent "$evaluator_unit"; then break; fi
            sleep 0.5
        done
        owner_absent "$evaluator_unit"
        test "$(ctl show -p Result --value "$evaluator_unit")" = signal
        test "$(ctl show -p ExecMainStatus --value "$evaluator_unit")" = 9
        test "$(docker inspect --format '{{.State.Running}} {{.State.Pid}}' "$control_cid")" = "true $control_pid"
        evaluator_unit=
        printf 'PASS synthetic evaluator interruption and scoped teardown\n'
    fi
    test "$(docker rm -f "$control_cid")" = "$control_cid"
    control_cid=
    cgroup_empty "/sys/fs/cgroup$control_group"
fi
containers=$(docker ps -aq)
test -z "$containers"
if [[ $profile == evaluator ]]; then
    test "$(docker network ls -q --no-trunc | sort)" = "$networks"
    test "$(docker volume ls -q | sort)" = "$volumes"
fi
cleanup
if [[ $profile == product ]]; then
    printf 'ARGUS_M0_PRODUCT_BASELINE_OK\nARGUS_M0_PRODUCT_ISOLATION_OK\n'
fi
if [[ $profile == evaluator ]]; then printf 'ARGUS_M0_EVALUATOR_REHEARSAL_OK\n'; fi
printf 'ARGUS_BUSYBOX_ISOLATION_AND_TEARDOWN_OK\n'
