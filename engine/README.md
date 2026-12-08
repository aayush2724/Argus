# Argus engine

The Python analysis engine runs independently of the application. Scanning and triage are future milestones.

Use Python 3.13 or newer and [uv](https://docs.astral.sh/uv/). From this directory, run these commands after a reviewed `uv.lock` is available:

```sh
uv sync --locked --no-build --no-python-downloads
uv run --locked --no-sync python -m argus status
uv run --locked --no-sync ruff check .
uv run --locked --no-sync mypy argus
```

The Typer entry point reports scaffold status without the web app, worker or database. The test directory is currently empty. The [benchmark helpers](../benchmarks/SMOKE.md) run separately from the application. See [dependency locking](../docs/DEPENDENCIES.md).
