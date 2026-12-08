# Dependency locking

The application in `apps/api` and engine in `engine` have separate uv projects so the CLI and evaluator can use the engine without pulling in the application or database stack. Each directory owns its own `uv.lock`. The application declares its future PostgreSQL tooling as a `persistence` extra. The engine declares Typer and the development tools.

## Resolve and review

From each project directory, resolve against the public Python index using a trusted system Python and minimal environment:

```sh
uv lock --no-config --no-build --no-python-downloads --default-index https://pypi.org/simple
uv lock --check
```

Review package identities, publishers, the complete dependency diff, index origins, and distribution hashes before checking in the lockfiles. Check advisories for changed packages. Reject unexpected direct URLs and indexes. Resolve from approved sources in a staging environment with an empty home and no project credentials.

Install from the reviewed lock in an isolated environment with `uv sync --locked --no-build --no-python-downloads`. Verify distributions against the hashes recorded in the lock and use `--offline` when the verified wheels have been staged. Missing wheels require a separate review before any source build. Run tools with `uv run --locked --no-sync` after installation to prevent an implicit resolver or install during execution. The engine must run without PostgreSQL credentials or a database connection.

At the Revision 5 migration checkpoint, PyPI DNS was unavailable in the execution sandbox. Both lockfiles still need resolution through the approved index. Keep locked installation mandatory once the resolved files have been reviewed.

## Frontend assets and scanner tools

- Serve frontend assets from Argus. For each vendored asset, record its upstream source, exact release, SHA-256 and license. Verify the bytes when updating it. Use released browser-ready assets and plain CSS. Development, CI and deployment do not require a JavaScript toolchain or a CDN.
- Prefer Python bindings and packaged Tree-sitter grammars. Pin and verify scanner binaries, grammar packages, rule bundles and container images separately from the application lockfiles. The analysis sandbox uses those resolved inputs without network access, repository package installs or grammar generation.
- Before adopting an external tool, check its installation, runtime and bundled dependencies for Node.js, npm, npx, Yarn, pnpm and JavaScript build tooling. Document any dependency found and compare a Python integration, packaged grammar or standalone binary before making a decision. Apply the same check to test tools and optional scanner modes.
