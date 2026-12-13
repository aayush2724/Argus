#!/usr/bin/bash
set -euo pipefail
export PATH=/usr/bin:/bin
umask 077

helpers=$(dirname -- "$(realpath -- "$0")")
vm="$HOME/Downloads/argus-m0-vm"
target=argus-stage@127.0.0.1
test -r /dev/kvm && test -w /dev/kvm || { echo 'KVM unavailable.' >&2; exit 1; }
cd -- "$vm"
test -f guest.qcow2
test ! -e base.qcow2
test ! -e live-verified.sha256
test -s known_hosts
test -f staging-key
listeners=$(ss -H -ltn 'sport = :22227')
test -z "$listeners"
timeout 120s qemu-img check -q -f qcow2 guest.qcow2
run=$(mktemp -d -- "$vm/run.verify.XXXXXXXX")
printf 'Private verification evidence: %s\n' "$run"
guest_pid=

cleanup() {
    local result=$?
    if [[ -n $guest_pid ]]; then
        kill -TERM "$guest_pid" 2>/dev/null || true
        for ((i=0; i<5; i++)); do
            kill -0 "$guest_pid" 2>/dev/null || break
            sleep 1
        done
        kill -KILL "$guest_pid" 2>/dev/null || true
        for ((i=0; i<5; i++)); do
            kill -0 "$guest_pid" 2>/dev/null || break
            sleep 1
        done
        if kill -0 "$guest_pid" 2>/dev/null; then
            printf 'QEMU PID %s still exists. Stop here and inspect.\n' "$guest_pid" >&2
        else
            wait "$guest_pid" 2>/dev/null || true
        fi
    fi
    if ((result)); then printf 'Verification stopped. Inspect %s before retrying.\n' "$run" >&2; fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

timeout 120s sha256sum guest.qcow2 >"$run/live-verified.sha256"
timeout 30s qemu-img create -q -f qcow2 -F qcow2 -b "$vm/guest.qcow2" "$run/guest.qcow2"
bash "$helpers/argus-m0-vm.sh" stage-headless "$run" verify >"$run/qemu.log" 2>&1 &
guest_pid=$!

connect=(-F /dev/null -i "$vm/staging-key" -o "UserKnownHostsFile=$vm/known_hosts" \
    -o GlobalKnownHostsFile=/dev/null -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes \
    -o IdentityAgent=none -o BatchMode=yes -o ConnectTimeout=3)

cd -- "$run"
sftp_batch() { timeout -k 2s 10s sftp "${connect[@]}" -P 22227 -b - "$target"; }
denied() {
    local log=$1 pattern=$2 status=0
    shift 2
    "$@" >"$log" 2>&1 || status=$?
    [[ $status != 0 && $status != 124 && $status != 137 ]]
    rg -qi -- "$pattern" "$log"
    printf 'PASS %s\n' "$log"
}

printf 'argus staging verification\n' >probe.txt
ready=false
for ((attempt = 1; attempt <= 20; attempt++)); do
    kill -0 "$guest_pid"
    if sftp_batch <<< 'pwd' >ready.log 2>&1; then ready=true; break; fi
    sleep 2
done
"$ready" || { cat ready.log qemu.log >&2; exit 1; }
rg -Fx 'Remote working directory: /incoming' ready.log
ss -H -ltn 'sport = :22227' >listener.log
awk 'END {exit !(NR == 1 && $4 == "127.0.0.1:22227")}' listener.log

sftp_batch >sftp.log 2>&1 <<'SFTP'
put probe.txt argus-verify.txt
get argus-verify.txt returned.txt
rm argus-verify.txt
SFTP
cmp -- probe.txt returned.txt
printf 'PASS pinned SFTP and byte-for-byte round trip\n'
denied jail-read.log 'no such file|not found' sftp_batch <<< 'get /etc/passwd outside.txt'
test ! -e outside.txt
denied jail-write.log 'permission denied' sftp_batch <<< 'put probe.txt /outside.txt'

denied tty.log 'PTY allocation request failed' \
    timeout -k 2s 10s ssh "${connect[@]}" -tt -p 22227 "$target" </dev/null
denied shell.log 'This service allows sftp connections only' \
    timeout -k 2s 10s ssh "${connect[@]}" -T -p 22227 "$target" </dev/null
denied command.log 'This service allows sftp connections only' \
    timeout -k 2s 10s ssh "${connect[@]}" -T -p 22227 "$target" 'printf ARGUS_UNEXPECTED'
if rg -q '^ARGUS_UNEXPECTED$' command.log; then exit 1; fi
denied tcp.log 'administratively prohibited' \
    timeout -k 2s 10s ssh "${connect[@]}" -W 127.0.0.1:22 -p 22227 "$target"
denied socket.log 'remote port forwarding failed' \
    timeout -k 2s 10s ssh "${connect[@]}" -o ExitOnForwardFailure=yes -N \
    -R /incoming/argus-test.sock:127.0.0.1:1 -p 22227 "$target"

# Use the empty agent for this probe only. Put its IdentityAgent first because
# OpenSSH keeps the first value and checks that socket before requesting forwarding.
denied agent-client.log 'This service allows sftp connections only' \
    timeout -k 2s 10s ssh-agent -a "$PWD/agent.sock" \
    ssh -o "IdentityAgent=$PWD/agent.sock" "${connect[@]}" -A -vv -T -p 22227 "$target" 'printf ARGUS_UNEXPECTED'
rg -i 'requesting (authentication )?agent forwarding' agent-client.log
rg -i 'session_auth_agent_req.*agent forwarding disabled' serial.log
printf 'PASS guest denied the agent forwarding request\n'

# Ask for an ACPI power button event and require QEMU to report guest shutdown.
timeout -k 2s 55s python3 - >shutdown.log <<'PY'
import json
import socket

def verify_shutdown(event):
    assert event["data"]["guest"] and event["data"]["reason"] == "guest-shutdown", event
    print(json.dumps(event))

with socket.socket(socket.AF_UNIX) as sock:
    sock.settimeout(45)
    sock.connect("qmp.sock")
    with sock.makefile("rb") as stream:
        assert "QMP" in json.loads(stream.readline())
        shutdown = None
        for command in ("qmp_capabilities", "system_powerdown"):
            sock.sendall(json.dumps({"execute": command}).encode() + b"\n")
            while True:
                reply = json.loads(stream.readline())
                if "event" in reply:
                    if reply["event"] == "SHUTDOWN":
                        shutdown = reply
                    continue
                assert "return" in reply, reply
                break
        if shutdown is None:
            shutdown = next((event for event in map(json.loads, stream)
                             if event.get("event") == "SHUTDOWN"), None)
        if shutdown is None:
            raise SystemExit("Missing guest shutdown event")
        verify_shutdown(shutdown)
PY
for ((i=0; i<10; i++)); do
    kill -0 "$guest_pid" 2>/dev/null || break
    sleep 1
done
if kill -0 "$guest_pid" 2>/dev/null; then exit 1; fi
wait "$guest_pid"
guest_pid=
listeners=$(ss -H -ltn 'sport = :22227')
test -z "$listeners"
printf 'PASS guest shutdown and listener cleanup\n'

cd -- "$vm"
timeout 120s sha256sum --strict --check "$run/live-verified.sha256"
timeout 120s qemu-img check -q -f qcow2 guest.qcow2
cp --update=none-fail -- "$run/live-verified.sha256" live-verified.sha256
bash "$helpers/argus-m0-vm.sh" seal
expected=$(cut -d ' ' -f 1 "$run/live-verified.sha256")
printf '%s  base.qcow2\n' "$expected" >"$run/sealed-base.sha256"
disposable=$(bash "$helpers/argus-m0-vm.sh" new)
timeout 30s qemu-img info --backing-chain --output=json -f qcow2 "$disposable/guest.qcow2" >"$run/backing-chain.json"
jq -e --arg base "$vm/base.qcow2" 'length == 2 and .[0]["full-backing-filename"] == $base and .[1].filename == $base' "$run/backing-chain.json"
timeout 120s qemu-img check -q -f qcow2 "$disposable/guest.qcow2"
test ! -w base.qcow2
timeout 120s sha256sum --strict --check "$run/sealed-base.sha256"
printf 'Staging validated and base sealed. Evidence: %s\n' "$run"
printf 'Disposable overlay: %s\n' "$disposable"
