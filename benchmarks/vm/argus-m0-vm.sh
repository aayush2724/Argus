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
            "argus-m0-sshd.conf=$helpers/argus-m0-sshd.conf" "staging-key.pub=$vm/staging-key.pub"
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
        sha256sum --strict --check live-verified.sha256
        qemu-img check -q -f qcow2 guest.qcow2
        mv -T --update=none-fail -- guest.qcow2 base.qcow2
        chmod a-w -- base.qcow2
        ;;
    new)
        cd -- "$vm"
        test -f base.qcow2
        test ! -w base.qcow2
        run=$(mktemp -d -- "$vm/run.XXXXXXXX")
        if ! qemu-img create -q -f qcow2 -F qcow2 -b "$vm/base.qcow2" "$run/guest.qcow2"; then
            rmdir -- "$run"
            exit 1
        fi
        printf '%s\n' "$run"
        ;;
    stage|stage-headless|upload-fixture|offline-run)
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
                launch -display "$display" -serial none \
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
        printf 'Usage: %s prepare|reuse-media|install|offline|provision|seal|new|stage RUN|stage-headless RUN|upload-fixture RUN ARCHIVE SHA256|offline-run RUN\n' "$0" >&2
        exit 2
        ;;
esac
