#!/usr/bin/bash
set -euo pipefail

test "$EUID" -eq 0
media=$(cd -- "$(dirname -- "$0")" && pwd -P)
test "$(findmnt -nr --mountpoint "$media" -o FSTYPE)" = iso9660
options=$(findmnt -nr --mountpoint "$media" -o OPTIONS)
for option in ro nodev nosuid noexec; do
    [[ ,$options, == *,$option,* ]] || { printf 'Mount the gate CD with %s\n' "$option" >&2; exit 1; }
done
mapfile -t args <"$media/gate.args"

exec /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin /usr/bin/bash -o pipefail -c '
    gate=$1
    shift
    timeout -k 15s 240s bash "$gate" "$@" 2>&1 | tee /dev/ttyS0
' bash "$media/gate.sh" "${args[@]}"
