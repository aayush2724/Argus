#!/usr/bin/bash
set -euo pipefail
umask 077

helpers=$(dirname -- "$(realpath -- "$0")")
iso=${1:?Supply the output ISO path}
gate=${2:?Supply the reviewed guest gate script}
shift 2
test ! -e "$iso" && test ! -L "$iso" || exit 1
test -f "$gate"
args=$(mktemp)
trap 'rm -f -- "$args"' EXIT
for arg in "$@"; do
    [[ $arg != *$'\n'* ]] || { echo 'Gate arguments must each fit on one line.' >&2; exit 1; }
    printf '%s\n' "$arg" >>"$args"
done

assets=()
if [[ ${gate##*/} == argus-m0-busybox.sh && ${2:-} == evaluator ]]; then
    assets=("fixture_analyzer.py=$helpers/../fixture_analyzer.py"
            "evaluator_fixture.py=$helpers/argus-m0-evaluator-fixture.py")
fi
timeout -k 2s 30s xorriso -as mkisofs -quiet -R -V ARGUS_BUSYBOX -graft-points \
    -o "$iso" "run.sh=$helpers/argus-m0-cd-run.sh" "gate.sh=$gate" "gate.args=$args" "${assets[@]}"
