#!/usr/bin/bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

test "$EUID" -eq 0
test "$(hostname -s)" = argus-benchmark
case "$(systemd-detect-virt --vm)" in qemu|kvm) ;; *) exit 1 ;; esac
cd -- "$(dirname -- "$0")"
id argus-stage >/dev/null
test -s /etc/ssh/ssh_host_ed25519_key
install -d -o root -g root -m 0755 /run/sshd
sshd -t -f "$PWD/argus-m0-sshd.conf"
install -d -o root -g root -m 0755 /srv/argus-stage
install -d -o argus-stage -g argus-stage -m 0700 /srv/argus-stage/incoming
install -d -o root -g root -m 0755 /etc/systemd/system/argus-stage-sshd.service.d
# Keep the targeted agent-denial diagnostic on the private VM serial log.
printf '[Service]\nStandardError=file:/dev/ttyS0\n' >/etc/systemd/system/argus-stage-sshd.service.d/serial.conf
install -o root -g root -m 0600 argus-m0-sshd.conf /etc/argus-stage-sshd.conf
sshd -t -f /etc/argus-stage-sshd.conf
printf 'ARGUS_SFTP_REPAIR_OK\n'
