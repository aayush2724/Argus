# Argus application

The M0 scaffold serves a loopback FastAPI health endpoint and a Jinja2 page with local CSS. The worker has its own entry point. PostgreSQL coordination, scan submission, HTMX interactions and report views are milestone work. Health reports the web process only.

Run these commands from this directory after a reviewed `uv.lock` is available:

```sh
uv sync --locked --no-build --no-python-downloads
uv run --locked --no-sync uvicorn argus_app.web:create_app --factory --host 127.0.0.1
uv run --locked --no-sync python -m argus_app.worker --check
uv run --locked --no-sync pytest
uv run --locked --no-sync ruff check .
uv run --locked --no-sync mypy argus_app
```

The `persistence` extra declares the PostgreSQL tooling for the application and worker. The engine has a separate environment and never inherits PostgreSQL credentials. See [dependency locking](../../docs/DEPENDENCIES.md) and [ADR-003](../../docs/ADR-003-python-first-architecture.md).
