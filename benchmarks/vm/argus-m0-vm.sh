#!/usr/bin/bash
set -euo pipefail
umask 077
export PATH=/usr/bin:/bin

vm="$HOME/Downloads/argus-m0-vm"
iso=ubuntu-24.04.5-live-server-amd64.iso
release=https://releases.ubuntu.com/24.04.5.1
fingerprint=843938DF228D22F7B3742BC0D94AA3F0EFE21092
ssh_port=22227
nic_mac=52:54:00:42:27:01
helpers=$(dirname -- "$(realpath -- "$0")")

launch() {
    test -r /dev/kvm
    test -w /dev/kvm
    exec env -u SSH_AUTH_SOCK -u SSH_AGENT_PID -u GITHUB_TOKEN -u GH_TOKEN \
        qemu-system-x86_64 -no-user-config -machine q35,accel=kvm -cpu host \
        -m 3072 -smp 2 -monitor none "$@"
}

verify_manifest() {
    gpgv --homedir "$PWD/gnupg" --keyring "$PWD/image-signing.gpg" SHA256SUMS.gpg SHA256SUMS
    awk -v iso="$iso" '
        length($1) == 64 && $1 ~ /^[[:xdigit:]]+$/ && ($2 == iso || $2 == "*" iso) {
            digest = $1
            count++
        }
        END {
            if (count != 1) exit 1
            print digest "  " iso
        }
    ' SHA256SUMS > iso.sha256
}

download() {
    curl -q --fail --show-error --location --proto '=https' --proto-redir '=https' \
        --connect-timeout 15 --retry 2 --remove-on-error --output "$2" "$1"
}

case "${1:-}" in
    prepare|reuse-media)
        command -v qemu-img >/dev/null
        if [[ -e "$vm" || -L "$vm" ]]; then
            printf 'VM directory already exists: %s\n' "$vm" >&2
            exit 1
        fi
        staging=$(mktemp -d -- "${vm}.partial.XXXXXXXX")
        trap 'rm -rf -- "$staging"' EXIT
        trap 'exit 130' INT
        trap 'exit 143' TERM
        trap 'exit 129' HUP
        cd -- "$staging"
        mkdir -m 700 -- gnupg
        if [[ $1 == reuse-media ]]; then
            source_dir="$HOME/VMs/portfolio-preview"
            cp --reflink=auto -- "$source_dir/.ubuntu-verify/pubring.kbx" ubuntu-image-source.kbx
            cp -- "$source_dir/SHA256SUMS" "$source_dir/SHA256SUMS.gpg" .
            keyring="$PWD/ubuntu-image-source.kbx"
        else
            download https://archive.ubuntu.com/ubuntu/project/ubuntu-archive-keyring.gpg ubuntu-archive.gpg
            keyring="$PWD/ubuntu-archive.gpg"
            download "$release/SHA256SUMS" SHA256SUMS
            download "$release/SHA256SUMS.gpg" SHA256SUMS.gpg
        fi
        gpg --no-options --batch --no-autostart --homedir "$PWD/gnupg" \
            --no-default-keyring --keyring "$keyring" \
            --export "$fingerprint" > image-signing.gpg
        test -s image-signing.gpg
        verify_manifest
        if [[ $1 == reuse-media ]]; then
            cp --reflink=auto -- "$source_dir/$iso" "$iso"
        else
            download "$release/$iso" "$iso"
        fi
        sha256sum --strict --check iso.sha256
        qemu-img create -f qcow2 -o preallocation=off guest.qcow2 40G
        mv -T --update=none-fail -- "$staging" "$vm"
        printf 'Verified VM media prepared in %s\n' "$vm"
        ;;
    provision)
        cd -- "$vm"
        test -f guest.qcow2
        test -r /dev/kvm
        test -w /dev/kvm
        if [[ ! -f staging-key ]]; then
            ssh-keygen -q -t ed25519 -N '' -C argus-benchmark-staging -f staging-key
        fi
        seed=$(mktemp -d -- "$vm/provision.XXXXXXXX")
        trap 'rm -rf -- "$seed"' EXIT
        xorriso -as mkisofs -quiet -R -V ARGUS_PROVISION -graft-points \
            -o "$seed/guest-provision.iso" \
            "provision.sh=$helpers/argus-m0-guest-provision.sh" \
            "argus-m0-sshd.conf=$helpers/argus-m0-sshd.conf" "repair.sh=$helpers/argus-m0-guest-repair.sh" \
            "staging-key.pub=$vm/staging-key.pub"
        log=$(mktemp -- "$vm/provision.XXXXXXXX.log")
        printf -v proxy_cmd '%q' "$helpers/argus-acquisition-proxy.py"
        (launch -display gtk,gl=off,clipboard=off -serial "file:$log" \
            -nic "user,model=virtio-net-pci,mac=$nic_mac,restrict=on,guestfwd=tcp:10.0.2.100:3128-cmd:/usr/bin/env -i /usr/bin/python3 -I $proxy_cmd" \
            -drive file=guest.qcow2,format=qcow2,if=virtio -cdrom "$seed/guest-provision.iso" -boot order=c)
        awk '
            { sub(/\r$/, "") }
            /^ARGUS_PROVISION_OK$/ { done_count++ }
            /^ARGUS_SSH_HOST_KEY ssh-ed25519 [a-zA-Z0-9+\/=]+$/ {
                count++
                key = $2 " " $3
            }
            END {
                if (count != 1 || done_count != 1) exit 1
                print "[127.0.0.1]:22227 " key
            }
        ' "$log" >"$seed/known_hosts"
        ssh-keygen -lf "$seed/known_hosts"
        if [[ -e known_hosts ]]; then
            cmp -- known_hosts "$seed/known_hosts"
        else
            mv -T --update=none-fail -- "$seed/known_hosts" known_hosts
        fi
        printf 'Provisioning marker received. SSH host identity pinned.\n'
        ;;
    repair)
        cd -- "$vm"
        test -f guest.qcow2
        test ! -e base.qcow2
        test -r /dev/kvm
        test -w /dev/kvm
        qemu-img check -q -f qcow2 guest.qcow2
        seed=$(mktemp -d -- "$vm/repair.XXXXXXXX")
        trap 'rm -f -- "$seed/repair.iso"; rmdir -- "$seed"' EXIT
        xorriso -as mkisofs -quiet -R -V ARGUS_REPAIR -graft-points \
            -o "$seed/repair.iso" "repair.sh=$helpers/argus-m0-guest-repair.sh" \
            "argus-m0-sshd.conf=$helpers/argus-m0-sshd.conf"
        printf 'Offline repair console. Boot limit: 10 minutes.\n'
        export -f launch
        timeout --kill-after=10s 10m bash -ec \
            'launch -display gtk,gl=off,clipboard=off -serial "file:$2" -nic none -no-reboot \
                -drive file=guest.qcow2,format=qcow2,if=virtio -cdrom "$1" -boot order=c' \
            bash "$seed/repair.iso" "$seed.serial.log"
        ;;
    install|offline)
        cd -- "$vm"
        test -f guest.qcow2
        boot=(-boot order=c)
        if [[ $1 == install ]]; then
            verify_manifest
            sha256sum --strict --check iso.sha256
            boot=(-cdrom "$iso" -boot once=d,order=c -no-reboot)
        fi
        launch -display gtk,gl=off,clipboard=off -serial none -nic none \
            -drive file=guest.qcow2,format=qcow2,if=virtio "${boot[@]}"
        ;;
    seal)
        cd -- "$vm"
        test -s known_hosts
        timeout 120s sha256sum --strict --check live-verified.sha256
        timeout 120s qemu-img check -q -f qcow2 guest.qcow2
        mv -T --update=none-fail -- guest.qcow2 base.qcow2
        chmod a-w -- base.qcow2
        ;;
    new)
        cd -- "$vm"
        test -f base.qcow2
        test ! -w base.qcow2
        run=$(mktemp -d -- "$vm/run.XXXXXXXX")
        if ! timeout 30s qemu-img create -q -f qcow2 -F qcow2 -b "$vm/base.qcow2" "$run/guest.qcow2"; then
            rmdir -- "$run"
            exit 1
        fi
        printf '%s\n' "$run"
        ;;
    stage|stage-headless|upload-fixture|offline-run|busybox-offline|product-offline|evaluator-offline|ownership-offline)
        caller_dir=$PWD
        run=$(realpath -e -- "${2:?Supply the run directory printed by new}")
        if [[ ${run%/*} != "$vm" || ${run##*/} != run.* ]]; then
            printf 'Expected a disposable run directory under %s\n' "$vm" >&2
            exit 1
        fi
        cd -- "$run"
        test -f guest.qcow2
        test ! -L guest.qcow2
        case "$1" in
            stage|stage-headless)
                display=none
                if [[ $1 == stage ]]; then display=gtk,gl=off,clipboard=off; fi
                extra=()
                if [[ $1 == stage-headless && ${3:-} == verify ]]; then
                    extra=(-qmp unix:qmp.sock,server=on,wait=off -no-reboot)
                    serial=file:serial.log
                else
                    serial=none
                fi
                launch -display "$display" -serial "$serial" "${extra[@]}" \
                    -nic "user,model=virtio-net-pci,mac=$nic_mac,restrict=on,hostfwd=tcp:127.0.0.1:$ssh_port-:22" \
                    -drive file=guest.qcow2,format=qcow2,if=virtio
                ;;
            upload-fixture)
                archive=${3:?Supply the verified BusyBox archive path}
                digest=${4:?Supply the independently recorded archive SHA-256}
                if [[ $archive != /* ]]; then
                    archive="$caller_dir/$archive"
                fi
                [[ $digest =~ ^[0-9a-f]{64}$ ]]
                test -f "$archive"
                test ! -L "$archive"
                test "$(stat -c %s -- "$archive")" -lt 104857600
                payload=$(mktemp -d -- "$run/upload.XXXXXXXX")
                trap 'rm -rf -- "$payload"' EXIT
                cd -- "$payload"
                cp --reflink=auto -- "$archive" fixture.tar
                printf '%s  fixture.tar\n' "$digest" > fixture.sha256
                sha256sum --strict --check fixture.sha256
                sftp -F /dev/null -P "$ssh_port" -b - -i "$vm/staging-key" \
                    -o "UserKnownHostsFile=$vm/known_hosts" -o GlobalKnownHostsFile=/dev/null \
                    -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes -o IdentityAgent=none \
                    -o ClearAllForwardings=yes argus-stage@127.0.0.1 <<'SFTP'
put fixture.tar fixture.tar.part
put fixture.sha256 fixture.sha256.part
rename fixture.tar.part fixture.tar
rename fixture.sha256.part fixture.sha256
SFTP
                ;;
            busybox-offline|product-offline|evaluator-offline|ownership-offline)
                gate=argus-m0-ownership.sh
                args=()
                prefix=ownership
                qmp=()
                if [[ $1 == busybox-offline || $1 == product-offline || $1 == evaluator-offline ]]; then
                    archive=${3:?Supply the host-verified BusyBox archive path}
                    digest=${4:?Supply the independently recorded archive SHA-256}
                    [[ $digest =~ ^[0-9a-f]{64}$ ]]
                    if [[ $archive != /* ]]; then archive="$caller_dir/$archive"; fi
                    test -f "$archive" && test ! -L "$archive" || exit 1
                    test "$(stat -c %s -- "$archive")" -lt 104857600
                    actual=$(timeout -k 2s 30s sha256sum <"$archive")
                    if [[ ${actual%% *} != "$digest" ]]; then
                        echo 'Host archive does not match the supplied SHA-256.' >&2
                        exit 1
                    fi
                    gate=argus-m0-busybox.sh
                    args=("$digest")
                    prefix=busybox
                    if [[ $1 == product-offline ]]; then
                        args+=(product)
                        prefix=product
                    elif [[ $1 == evaluator-offline ]]; then
                        args+=(evaluator)
                        prefix=evaluator
                    fi
                elif [[ ${3:-} == recovery ]]; then
                    gate=argus-m0-ownership-recovery.sh
                    prefix=ownership-recovery
                elif [[ ${3:-} == abrupt-cut || ${3:-} == abrupt-resume ]]; then
                    gate=argus-m0-ownership-recovery.sh
                    args=("$3")
                    prefix="ownership-${3}"
                elif [[ -n ${3:-} ]]; then
                    printf 'Unknown ownership probe mode.\n' >&2
                    exit 2
                fi
                test -f "$vm/base.qcow2"
                test ! -w "$vm/base.qcow2"
                timeout 30s qemu-img info --backing-chain --output=json -f qcow2 guest.qcow2 |
                    jq -e --arg base "$vm/base.qcow2" 'length == 2 and .[0]["full-backing-filename"] == $base and .[1].filename == $base' >/dev/null
                seed=$(mktemp -d -- "$run/media.XXXXXXXX")
                trap 'rm -f -- "$seed/gate.iso" "$seed/qmp.sock"; rmdir -- "$seed"' EXIT
                log=$(mktemp -- "$run/$prefix-serial.XXXXXXXX.log")
                bash "$helpers/argus-m0-gate-media.sh" "$seed/gate.iso" \
                    "$helpers/$gate" "${args[@]}"
                printf 'Offline console; private serial log: %s\n' "$log"
                export -f launch
                if [[ ${3:-} == abrupt-cut && $1 == ownership-offline ]]; then
                    qmp=(-qmp "unix:$seed/qmp.sock,server=on,wait=off")
                fi
                boot=(timeout --kill-after=15s 10m bash -ec
                    'log=$1; iso=$2; shift 2
                     launch -display gtk,gl=off,clipboard=off -serial "file:$log" -nic none -no-reboot \
                        -drive file=guest.qcow2,format=qcow2,if=virtio -cdrom "$iso" -boot order=c "$@"'
                    bash "$log" "$seed/gate.iso" "${qmp[@]}")
                if ((${#qmp[@]})); then
                    "${boot[@]}" &
                    guest_pid=$!
                    if ! python3 -I "$helpers/argus-m0-qmp-cut.py" "$log" "$seed/qmp.sock" | tee "$log.cut"; then
                        echo 'Abrupt-cut proof failed. Power off the guest normally and preserve the evidence.' >&2
                        wait "$guest_pid" || true
                        exit 1
                    fi
                    wait "$guest_pid"
                else
                    "${boot[@]}"
                fi
                ;;
            offline-run)
                log=$(mktemp -- "$run/serial.XXXXXXXX.log")
                printf 'Offline serial log: %s\n' "$log"
                export -f launch
                timeout --kill-after=15s 10m bash -ec \
                    'launch -display none -serial "file:$1" -nic none -no-reboot \
                        -drive file=guest.qcow2,format=qcow2,if=virtio' bash "$log"
                ;;
        esac
        ;;
    *)
        printf 'Usage: %s prepare|reuse-media|install|offline|provision|repair|seal|new|stage RUN|stage-headless RUN|upload-fixture RUN ARCHIVE SHA256|offline-run RUN|busybox-offline RUN ARCHIVE SHA256|product-offline RUN ARCHIVE SHA256|evaluator-offline RUN ARCHIVE SHA256|ownership-offline RUN [recovery|abrupt-cut|abrupt-resume]\n' "$0" >&2
        exit 2
        ;;
esac
