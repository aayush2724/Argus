#!/usr/bin/env bash
# Build the reviewed, checksum-pinned deployment artifacts for the argus-runner account.
#
#   bash engine/deploy/build-artifacts.sh OUT_DIR [SEMGREP_ARTIFACT_DIR]
#
# Unprivileged (the only network access is fetch_wheels.py, as the invoking user).
# Writes OUT_DIR (must not exist) with:
#   engine.tar        the engine tree: exactly the files Git tracks or would track under
#                     engine/, including new untracked ones (never .venv, caches or ignored
#                     files), regular files only
#   semgrep.tar       the installed, hash-verified Semgrep artifact (27 pinned files)
#   wheels.tar        the exact wheels uv.lock pins (runtime and dev group: qualification
#                     runs pytest on the host), each SHA-256-checked against the lock
#   requirements.txt  uv export of the lock with hashes (installed with --require-hashes)
#   provision.sh      the provisioning script (also inside engine.tar)
#   SHA256SUMS        digests of the five files above; the owner pins sha256(SHA256SUMS)
#   FILES.txt         per-file SHA-256 of the engine tree, for review
#   SOURCE.txt        Git HEAD, uncommitted-change list and uv.lock digest the build came from
# Archives are deterministic: sorted names, mtime 0, owner root:root; engine modes u=rwX,go=rX.
set -euo pipefail
umask 077

out=${1:?usage: build-artifacts.sh OUT_DIR [SEMGREP_ARTIFACT_DIR]}
semgrep=${2:-$HOME/.local/share/argus/scanner/semgrep-1.189.0}
repo=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
engine=$repo/engine

test ! -e "$out" || { echo "refusing: $out exists" >&2; exit 1; }
test -d "$semgrep" && test ! -L "$semgrep" || { echo "missing artifact: $semgrep" >&2; exit 1; }

list=$(mktemp)
wheels=$(mktemp -d)
trap 'rm -rf "$list" "$wheels"' EXIT
git -C "$engine" ls-files -z --cached --others --exclude-standard -- . >"$list"
# Regular files only: no links, devices or sockets can enter the archive.
while IFS= read -r -d '' rel; do
    if [[ -L $engine/$rel || ! -f $engine/$rel ]]; then
        echo "refusing non-regular file: $rel" >&2; exit 1
    fi
    case $rel in .venv/*|*/__pycache__/*|.pytest_cache/*|.mypy_cache/*|.ruff_cache/*)
        echo "refusing cache path: $rel" >&2; exit 1;;
    esac
done <"$list"
if find "$semgrep" -mindepth 1 ! -type f ! -type d | grep -q .; then
    echo "refusing: artifact contains a non-regular entry" >&2; exit 1
fi

# Check the artifact against its pinned hashes before packing it.
(cd "$engine" && uv run --locked --no-sync python -m argus.scanner.artifact verify "$semgrep" -) \
    >/dev/null || { echo "artifact verification failed" >&2; exit 1; }

tar_opts=(--sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner
          --format=posix --pax-option=exthdr.name=%d/PaxHeaders/%f,delete=atime,delete=ctime)
mkdir -m 0700 "$out"
tar "${tar_opts[@]}" --mode=u=rwX,go=rX -C "$engine" --null --verbatim-files-from -T "$list" \
    -cf "$out/engine.tar"
# The artifact keeps the installer's read-only modes (0555 binary/dirs, 0444 files).
tar "${tar_opts[@]}" -C "$semgrep" -cf "$out/semgrep.tar" .

(cd "$engine" && uv export --locked --no-emit-project --all-groups --format requirements-txt \
    --no-header) >"$out/requirements.txt"
/usr/bin/python3.14 -I "$engine/deploy/fetch_wheels.py" "$engine/uv.lock" \
    "$out/requirements.txt" "$wheels/wheels" >/dev/null
tar "${tar_opts[@]}" --mode=u=rwX,go=rX -C "$wheels" -cf "$out/wheels.tar" wheels
install -m 0644 "$engine/deploy/provision.sh" "$out/provision.sh"

(cd "$out" && sha256sum engine.tar semgrep.tar wheels.tar requirements.txt provision.sh \
    >SHA256SUMS)
(cd "$engine" && xargs -0 sha256sum -- <"$list" | sort -k2) >"$out/FILES.txt"
{
    echo "head $(git -C "$repo" rev-parse HEAD)"
    echo "uv.lock $(sha256sum <"$engine/uv.lock" | cut -d' ' -f1)"
    echo "files $(tr -cd '\0' <"$list" | wc -c)"
    echo "uncommitted:"
    git -C "$repo" status --porcelain -- engine
} >"$out/SOURCE.txt"
chmod 0444 "$out"/*
chmod 0755 "$out"
cat "$out/SHA256SUMS"
echo "pin: $(sha256sum "$out/SHA256SUMS" | cut -d' ' -f1)  SHA256SUMS"
