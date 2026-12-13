#!/usr/bin/bash
set -euo pipefail
repo=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
scratch=$(mktemp -d -- "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/argus-ci.XXXXXXXX")
umask 077
mkdir "$scratch/home"
trap 'rm -rf -- "$scratch"' EXIT
if [[ -n ${RUNNER_TOOL_CACHE:-} ]]; then
    python=$(find "$RUNNER_TOOL_CACHE/Python" -path '*/3.13.*/x64/bin/python3.13' -print | sort -V | tail -1)
else
    python=$(command -v python3)
fi
test -x "$python"
"$python" -I -c 'import sys; assert sys.version_info >= (3,13)'

url=https://files.pythonhosted.org/packages/fa/b1/e01d6b8b1941530c1cac5553cbcfd3d28715afb18438032b7fe6a87f8dda/uv-0.13.14-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl
digest=85c4e2d5f0523ada5960ac12795462083e0b5a28a32498637563704d7bff4632
curl -q --proto '=https' --fail --silent --show-error --max-time 45 "$url" -o "$scratch/uv.whl"
printf '%s  %s\n' "$digest" "$scratch/uv.whl" | sha256sum --strict --check
"$python" -I - "$scratch" <<'PY'
from pathlib import Path
import sys
import zipfile

root = Path(sys.argv[1])
with zipfile.ZipFile(root / "uv.whl") as wheel:
    member, = (name for name in wheel.namelist() if name.endswith(".data/scripts/uv"))
    binary = root / "uv"
    binary.write_bytes(wheel.read(member))
    binary.chmod(0o700)
PY

for project in apps/api engine; do
    mkdir -p "$scratch/$project"
    cp "$repo/$project/pyproject.toml" "$repo/$project/uv.lock" "$scratch/$project/"
    env -i PATH=/usr/bin:/bin HOME="$scratch/home" UV_CACHE_DIR="$scratch/cache" \
        "$scratch/uv" --no-config sync --directory "$scratch/$project" --locked --no-build --no-python-downloads --python "$python"
done
env -i PATH=/usr/bin:/bin bash "$repo/benchmarks/check-development.sh" "$scratch"
cd "$repo"
PYTHONDONTWRITEBYTECODE=1 "$scratch/apps/api/.venv/bin/python" -m unittest discover -s benchmarks -p test_contract_fixtures.py -k canonical
PYTHONDONTWRITEBYTECODE=1 "$scratch/apps/api/.venv/bin/python" -m unittest discover -s benchmarks -p test_contract_fixtures.py -k pydantic
env -i PATH=/usr/bin:/bin HOME="$scratch/home" \
    PYTHONPATH="$repo/packages/contracts/src:$repo/packages/contracts" PYTHONDONTWRITEBYTECODE=1 \
    "$scratch/apps/api/.venv/bin/python" -m unittest discover -s benchmarks -p test_shared_contracts.py -v
