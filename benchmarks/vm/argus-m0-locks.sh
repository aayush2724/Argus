#!/usr/bin/bash
set -euo pipefail
umask 077
repo=$(realpath -- "$(dirname -- "$(realpath -- "$0")")/../..")
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
mkdir -m 700 -- "$scratch/home"

for project in apps/api engine; do
    lock="$repo/$project/uv.lock"
    if [[ -e "$lock" || -L "$lock" ]]; then
        printf 'Lockfile already exists: %s\n' "$lock" >&2
        exit 1
    fi
    mkdir -p -- "$scratch/$project"
    cp -- "$repo/$project/pyproject.toml" "$scratch/$project/"
    (
        cd -- "$scratch/$project"
        env -i PATH=/usr/bin:/bin HOME="$scratch/home" UV_CACHE_DIR="$scratch/cache" \
            /usr/bin/uv lock --no-config --no-build --no-python-downloads \
            --python /usr/bin/python3 --default-index https://pypi.org/simple
    )
done

for project in apps/api engine; do
    cmp -- "$scratch/$project/pyproject.toml" "$repo/$project/pyproject.toml"
done
for project in apps/api engine; do
    cp --update=none-fail -- "$scratch/$project/uv.lock" "$repo/$project/uv.lock"
done
printf 'Both lockfiles are ready for review.\n'
