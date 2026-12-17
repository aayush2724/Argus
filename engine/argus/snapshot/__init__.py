"""Immutable committed-source snapshots for the standalone engine.

``seal_snapshot_isolated`` is the product path: untrusted Git object parsing runs
only in the bounded sandbox and the parent verifies every object against the
approved commit. ``seal_snapshot`` parses the object store in the calling
process; it is the reference export used by tests and must not be used for
untrusted sources.
"""

from argus.snapshot.errors import SnapshotError, SnapshotErrorCode
from argus.snapshot.git_source import MIN_GIT_VERSION, SourcePolicy
from argus.snapshot.seal import (
    EXPORT_POLICY_VERSION,
    MANIFEST_VERSION,
    IngestLimits,
    SealedSnapshot,
    SnapshotRequest,
    cleanup_abandoned_staging,
    content_digest,
    load_sealed_snapshot,
    manifest_digest,
    seal_snapshot,
)

__all__ = [
    "EXPORT_POLICY_VERSION",
    "MANIFEST_VERSION",
    "MIN_GIT_VERSION",
    "IngestLimits",
    "SealedSnapshot",
    "SnapshotError",
    "SnapshotErrorCode",
    "SnapshotRequest",
    "SourcePolicy",
    "cleanup_abandoned_staging",
    "content_digest",
    "load_sealed_snapshot",
    "manifest_digest",
    "seal_snapshot",
    "seal_snapshot_isolated",
]


def __getattr__(name: str) -> object:
    # Lazy: the sandboxed worker imports this package and must not load the host runtime.
    if name == "seal_snapshot_isolated":
        from argus.snapshot.isolated import seal_snapshot_isolated
        return seal_snapshot_isolated
    raise AttributeError(name)
