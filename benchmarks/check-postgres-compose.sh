#!/usr/bin/bash
set -euo pipefail
umask 077
test "$EUID" -ne 0
repo=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
source=$(realpath -e -- "${1:?Supply the verified PostgreSQL OCI directory}")
tool=$(realpath -e -- "${2:?Supply the verified Compose binary directory}")
binary="$tool/docker-compose-linux-x86_64"
expected=850a2f036953dbe09006295666ee46737e4a15f9ede370bf3bf5718ec0a9e087
uid=$(id -u)
runtime=${XDG_RUNTIME_DIR:?Run from the logged-in CachyOS desktop session}
runtime=$(realpath -e -- "$runtime")
[[ -d $runtime && $(stat -c %u -- "$runtime") == "$uid" && $(stat -c %a -- "$runtime") == 700 ]] || {
    echo "XDG_RUNTIME_DIR must be a mode-0700 directory owned by uid $uid" >&2
    exit 1
}
bus="$runtime/bus"
[[ -S $bus && $(stat -c %u -- "$bus") == "$uid" ]] || {
    echo "The logged-in user D-Bus socket is unavailable: $bus" >&2
    exit 1
}
dbus_address="unix:path=$bus"
if ! env -i PATH=/usr/bin:/bin HOME="$HOME" XDG_RUNTIME_DIR="$runtime" \
    DBUS_SESSION_BUS_ADDRESS="$dbus_address" systemctl --user show-environment >/dev/null; then
    echo "The systemd user session is not reachable; open a terminal in the active desktop login" >&2
    exit 1
fi
printf '%s  %s\n' "$(jq -er '.digest | sub("^sha256:";"")' "$tool/asset.json")" "$binary" | sha256sum --strict --check
printf '%s  %s\n' c7a16500f728a9c09731e772f228ee7a29615585e8019772f05b620522f62d03 "$source/manifest.json" | sha256sum --strict --check
listeners=$(ss -H -ltn 'sport = :55432')
test -z "$listeners"

mkdir -p "$repo/benchmarks/runs"
root=$(mktemp -d "$repo/benchmarks/runs/pg-compose.XXXXXXXX")
mkdir "$root/home" "$root/tmp"
printf 'Compose evidence: %s\n' "$root"
pod() {
    env -i PATH=/usr/bin:/bin HOME="$root/home" XDG_RUNTIME_DIR="$runtime" TMPDIR="$root/tmp" \
        DBUS_SESSION_BUS_ADDRESS="$dbus_address" \
        podman --root "$root/storage" --runroot "$root/run" --storage-driver vfs --events-backend=file "$@"
}
compose() {
    env -i PATH=/usr/bin:/bin HOME="$root/home" DOCKER_HOST="unix://$root/pod.sock" \
        ARGUS_POSTGRES_PASSWORD_FILE="$root/password" timeout -k 5s 70s \
        "$binary" -f "$root/compose.json" -p argus-m0pg "$@"
}
service=
needs_down=false
cleanup() {
    local status=$?
    if [[ -n $service ]]; then
        if "$needs_down" && ! compose down --volumes -t 4 >>"$root/cleanup.log" 2>&1; then status=1; fi
        kill "$service" 2>/dev/null || true
        wait "$service" || true
    fi
    if [[ -d $root/storage ]]; then
        local remaining
        if ! remaining=$(pod ps -aq 2>>"$root/cleanup.log") || [[ -n $remaining ]]; then
            echo "Preserving private storage because empty inventory was not proven: $root" >&2
            exit 1
        fi
        if pod network exists argus-m0pg_dev_db 2>/dev/null || pod volume exists argus-m0pg_argus_dev_data 2>/dev/null; then
            echo "Preserving private storage because this run's Compose network or volume remains: $root" >&2
            exit 1
        fi
        if ! pod unshare rm -rf -- "$root/storage" >>"$root/cleanup.log" 2>&1; then status=1; fi
    fi
    rm -f -- "$root/password" "$root/postgres.tar"
    exit "$status"
}
trap cleanup EXIT

skopeo copy "dir:$source" "docker-archive:$root/postgres.tar:localhost/argus-m0-postgres:verified" >"$root/import.log" 2>&1
pod load -i "$root/postgres.tar" >>"$root/import.log" 2>&1
test "$(pod image inspect --format '{{.Id}}' localhost/argus-m0-postgres:verified)" = "$expected"
unlink "$root/postgres.tar"
jq '.services.postgres.image="localhost/argus-m0-postgres:verified"' "$repo/apps/api/compose.postgres.dev.json" >"$root/compose.json"
openssl rand -hex 32 >"$root/password"
pod system service --time=0 "unix:$root/pod.sock" >"$root/service.log" 2>&1 &
service=$!
for ((i=0;i<30;i++)); do [[ ! -S $root/pod.sock ]] || break; sleep .2; done
test -S "$root/pod.sock"
compose config --quiet
needs_down=true
if ! compose up -d --wait --wait-timeout 45 >"$root/startup.log" 2>&1; then
    cat "$root/startup.log" >&2
    exit 1
fi
listeners=$(ss -H -ltn 'sport = :55432')
[[ $listeners == *127.0.0.1:55432* && $listeners != *0.0.0.0:55432* && $listeners != *'[::]:55432'* ]]
result=$(compose exec -T postgres sh -ec 'PGPASSWORD=$(cat /run/secrets/postgres_password) psql -X -h 127.0.0.1 -U argus -d argus -v ON_ERROR_STOP=1 -Atc "SELECT current_database(),42"')
test "$result" = "argus|42"
compose down --volumes -t 4
needs_down=false
listeners=$(ss -H -ltn 'sport = :55432')
test -z "$listeners"
test -z "$(pod ps -aq)"
! pod network exists argus-m0pg_dev_db
! pod volume exists argus-m0pg_argus_dev_data
printf 'ARGUS_POSTGRES_COMPOSE_LIVE_OK %s\n' "$result"
