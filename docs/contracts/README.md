# Contract examples and canonical package

The canonical v1 schemas, Pydantic models and shared valid/invalid fixtures now live in the [contract source package](../../packages/contracts/README.md). The generated Draft 2020-12 schemas are under `packages/contracts/schemas/v1/`; Pydantic models are under `packages/contracts/src/argus_contracts/`; their fixtures are under `packages/contracts/fixtures/v1/`.

The small files in this directory are historical architecture examples retained for design context and are not an independent contract authority. The executable M0 parity suite validates the canonical package. The examples do not prove database scope, source authorization, evidence relevance, transaction fencing, provider grants, or runtime isolation.

See [contract validation status](../CONTRACT_VALIDATION.md) for exact checks, semantic limitations and milestone-specific integration work.
