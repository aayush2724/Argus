#!/usr/bin/bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077

test "$EUID" -eq 0
test "$(hostname -s)" = argus-benchmark
case "$(systemd-detect-virt --vm)" in qemu|kvm) ;; *) exit 1 ;; esac
. /etc/os-release
test "$ID:$VERSION_CODENAME:$(dpkg --print-architecture)" = ubuntu:noble:amd64
cd -- "$(dirname -- "$0")"
ssh-keygen -l -f staging-key.pub

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cat >/etc/netplan/90-argus-qemu.yaml <<'NETPLAN'
network:
  version: 2
  ethernets:
    argusnic:
      match:
        macaddress: "52:54:00:42:27:01"
      dhcp4: true
      dhcp6: false
NETPLAN
netplan apply
cat >"$work/ubuntu.sources" <<'APT'
Types: deb
URIs: https://archive.ubuntu.com/ubuntu/
Suites: noble noble-updates
Components: main universe
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg

Types: deb
URIs: https://security.ubuntu.com/ubuntu/
Suites: noble-security
Components: main universe
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
APT

proxy=http://10.0.2.100:3128
apt=(apt-get -o "Dir::Etc::sourcelist=$work/ubuntu.sources" \
    -o 'Dir::Etc::sourceparts=-' -o "Acquire::https::Proxy=$proxy" \
    -o 'APT::Update::Error-Mode=any')

# The gate needs its own daemon. Keep system daemons and stock SSH sockets off.
systemctl mask --now docker.service docker.socket containerd.service ssh.service ssh.socket
"${apt[@]}" update
packages=(ca-certificates curl openssh-server docker.io docker-compose-v2 docker-buildx \
    uidmap rootlesskit slirp4netns dbus-user-session)
DEBIAN_FRONTEND=noninteractive "${apt[@]}" install -y --no-install-recommends "${packages[@]}"

archive=cpython-3.13.18+20261201-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz
python_prefix=/opt/argus-python-3.13.18
curl -q --fail --show-error --location --proxy "$proxy" --noproxy '' \
    --proto '=https' --proto-redir '=https' --output "$work/$archive" \
    "https://github.com/astral-sh/python-build-standalone/releases/download/20261201/$archive"
printf '%s  %s\n' 6b9a3ca15bd1a14613d89ad374d7bd2e020e7a5ac7df2ad0159fd10d8605a182 "$work/$archive" \
    | sha256sum --strict --check
if [[ ! -d "$python_prefix" ]]; then
    install -d -m 0755 "$work/python"
    (umask 022
        tar -xzf "$work/$archive" -C "$work/python" --strip-components=1 --no-same-owner --no-same-permissions
    )
    test -x "$work/python/bin/python3.13"
    mv -T -- "$work/python" "$python_prefix"
fi
"$python_prefix/bin/python3.13" --version
docker --version
docker compose version
docker buildx version

if ! id argus-stage >/dev/null 2>&1; then
    useradd --system --user-group --create-home --home-dir /home/argus-stage --shell /usr/sbin/nologin argus-stage
fi
install -d -o argus-stage -g argus-stage -m 0700 /home/argus-stage/.ssh
install -o argus-stage -g argus-stage -m 0600 staging-key.pub /home/argus-stage/.ssh/authorized_keys
install -m 0600 argus-m0-sshd.conf /etc/argus-stage-sshd.conf
ssh-keygen -A
install -d -m 0755 /run/sshd
/usr/sbin/sshd -t -f /etc/argus-stage-sshd.conf
cat >/etc/systemd/system/argus-stage-sshd.service <<'UNIT'
[Unit]
Description=Argus benchmark SFTP staging
After=network.target

[Service]
ExecStartPre=/usr/bin/install -d -m 0755 /run/sshd
ExecStart=/usr/sbin/sshd -D -e -f /etc/argus-stage-sshd.conf

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now argus-stage-sshd.service
dpkg-query -W -f='${Package} ${Version}\n' "${packages[@]}"
printf 'ARGUS_SSH_HOST_KEY '
awk '{print $1, $2}' /etc/ssh/ssh_host_ed25519_key.pub
printf 'ARGUS_PROVISION_OK\n'
{
    printf 'ARGUS_SSH_HOST_KEY '
    awk '{print $1, $2}' /etc/ssh/ssh_host_ed25519_key.pub
    printf 'ARGUS_PROVISION_OK\n'
} >/dev/ttyS0
systemctl poweroff
