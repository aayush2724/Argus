#!/usr/bin/bash
set -euo pipefail
export PATH=/usr/bin:/bin
umask 077

helpers=$(dirname -- "$(realpath -- "$0")")
vm="$HOME/Downloads/argus-m0-vm"
target=argus-stage@127.0.0.1
test -r /dev/kvm
test -w /dev/kvm
cd -- "$vm"
test -f guest.qcow2
test ! -e base.qcow2
test -s known_hosts
test -f staging-key
qemu-img check -q -f qcow2 guest.qcow2
run=$(mktemp -d -- "$vm/run.verify.XXXXXXXX")
guest_pid=

stop_guest() {
    if [[ -n $guest_pid ]]; then
        kill -TERM "$guest_pid" 2>/dev/null || true
        wait "$guest_pid" 2>/dev/null || true
        guest_pid=
    fi
}
trap stop_guest EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

sha256sum guest.qcow2 >"$run/live-verified.sha256"
qemu-img create -q -f qcow2 -F qcow2 -b "$vm/guest.qcow2" "$run/guest.qcow2"
bash "$helpers/argus-m0-vm.sh" stage-headless "$run" >"$run/qemu.log" 2>&1 &
guest_pid=$!

connect=(-F /dev/null -i "$vm/staging-key" -o "UserKnownHostsFile=$vm/known_hosts" \
    -o GlobalKnownHostsFile=/dev/null -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes \
    -o IdentityAgent=none -o ForwardAgent=no -o BatchMode=yes -o ConnectTimeout=3)

cd -- "$run"
printf 'argus staging verification\n' >probe.txt
ready=false
for ((attempt = 1; attempt <= 30; attempt++)); do
    if ! kill -0 "$guest_pid" 2>/dev/null; then cat qemu.log >&2; exit 1; fi
    if sftp "${connect[@]}" -P 22227 -b - "$target" >sftp.log 2>&1 <<'SFTP'
ls .
SFTP
    then
        ready=true
        break
    fi
    sleep 2
done
if ! "$ready"; then cat sftp.log qemu.log >&2; exit 1; fi

sftp "${connect[@]}" -P 22227 -b - "$target" >>sftp.log 2>&1 <<'SFTP'
put probe.txt argus-verify.txt
get argus-verify.txt returned.txt
rm argus-verify.txt
get /var/lib/dpkg/status package-status
ls -l /opt/argus-python-3.13.18/bin/python3.13
SFTP
cmp -- probe.txt returned.txt
awk '
    BEGIN { RS=""; FS="\n" }
    {
        name=""; status=""; version=""
        for (i=1; i<=NF; i++) {
            if ($i ~ /^Package: /) name=substr($i,10)
            if ($i ~ /^Status: /) status=substr($i,9)
            if ($i ~ /^Version: /) version=substr($i,10)
        }
        if (name ~ /^(docker[.]io|docker-compose-v2|docker-buildx|openssh-server)$/ &&
            status == "install ok installed" && version != "" && !seen[name]++) {
            print name, version
            count++
        }
    }
    END { if (count != 4) exit 1 }
' package-status | tee package-versions.txt

if timeout 10s ssh "${connect[@]}" -T -p 22227 "$target" 'echo ARGUS_SHELL_UNEXPECTED' >shell.log 2>&1; then
    printf 'Unexpected remote shell access.\n' >&2
    exit 1
fi
grep -F 'This service allows sftp connections only.' shell.log
if timeout 10s ssh "${connect[@]}" -W 127.0.0.1:22 -p 22227 "$target" >forward.log 2>&1; then
    printf 'Unexpected SSH forwarding access.\n' >&2
    exit 1
fi
grep -F 'administratively prohibited' forward.log

stop_guest
rm -- "$run/guest.qcow2"
cd -- "$vm"
sha256sum --strict --check "$run/live-verified.sha256"
cp --update=none-fail -- "$run/live-verified.sha256" live-verified.sha256
bash "$helpers/argus-m0-vm.sh" seal
disposable=$(bash "$helpers/argus-m0-vm.sh" new)
qemu-img info --backing-chain --output=json -f qcow2 "$disposable/guest.qcow2" |
    jq -e --arg base "$vm/base.qcow2" 'length == 2 and .[0]["backing-filename"] == $base'
printf 'Staging validated and base sealed. Evidence: %s\n' "$run"
printf 'Disposable overlay: %s\n' "$disposable"
