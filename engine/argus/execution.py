"""Trusted resolved execution configuration of one scan attempt (ADR-004 D01).

The caller records ``ResolvedExecution.digest()`` with the attempt. Isolated
ingestion and the scanner both refuse a configuration that does not match the
recorded digest, and take every limit they enforce from it. The workload
identity (host UID mode) is part of it and must equal the deployment's
(``argus.runtime.identity``), so a recorded execution states the identity its
workloads actually ran as.
"""

import hashlib
from dataclasses import dataclass
from typing import Any

from argus.runtime.errors import SandboxError
from argus.runtime.identity import WorkloadIdentity, resolve_identity
from argus.snapshot.seal import canonical_json

# v2: adds the workload identity (2026-12-17).
EXECUTION_CONFIG_DOMAIN = b"argus.execution-config.v2\0"


class IdentityMismatch(Exception):
    """The recorded workload identity is not the one this deployment enforces."""


@dataclass(frozen=True)
class ResolvedExecution:
    ingestion: dict[str, Any]  # {"limits": IngestLimits fields, "runtime": isolation bounds}
    scanner: dict[str, int]  # ScannerLimits fields
    identity: dict[str, Any]  # WorkloadIdentity fields

    def document(self) -> dict[str, Any]:
        return {"ingestion": self.ingestion, "scanner": self.scanner, "identity": self.identity}

    def digest(self) -> str:
        return "sha256:" + hashlib.sha256(
            EXECUTION_CONFIG_DOMAIN + canonical_json(self.document())).hexdigest()

    def matches(self, expected_digest: str) -> bool:
        return self.digest() == expected_digest

    def enforced_identity(self) -> WorkloadIdentity:
        """The recorded identity, only if it is this deployment's.

        Raises ``SandboxError`` when the deployment identity cannot be resolved
        and ``IdentityMismatch`` when the record states another identity."""
        actual = resolve_identity()
        if self.identity != actual.document():
            raise IdentityMismatch(f"recorded workload identity {self.identity} is not the "
                                   f"deployment's {actual.document()}")
        return actual


def current_identity() -> dict[str, Any]:
    """The deployment's workload identity document, for building a ``ResolvedExecution``."""
    try:
        return resolve_identity().document()
    except SandboxError as exc:
        raise IdentityMismatch(str(exc)) from None
