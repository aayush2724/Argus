#!/usr/bin/bash
set -euo pipefail
repo=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
envs=$(realpath -e -- "${1:?Supply the directory containing the reviewed apps/api and engine environments}")
api="$envs/apps/api/.venv/bin/python"
engine="$envs/engine/.venv/bin/python"
test -x "$api" && test -x "$engine"
export PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
unset PYTHONPATH

cd "$repo/apps/api"
timeout -k 3s 45s "$api" -m pytest -q -p no:cacheprovider
"$api" -m argus_app.worker --check
"$api" -m ruff check --no-cache argus_app test_web.py test_scaffold_security.py
"$api" -m mypy --cache-dir=/dev/null argus_app

cd "$repo/engine"
"$engine" -m argus status
timeout -k 3s 60s "$engine" -m pytest -q -p no:cacheprovider
"$engine" -m ruff check --no-cache argus tests
"$engine" -m mypy --cache-dir=/dev/null argus tests
