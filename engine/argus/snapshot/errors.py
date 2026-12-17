"""Stable machine-coded failures for snapshot ingestion."""

from enum import StrEnum


class SnapshotErrorCode(StrEnum):
    UNAPPROVED_SOURCE = "unapproved_source"
    UNSUPPORTED_SOURCE = "unsupported_source"
    INVALID_COMMIT_ID = "invalid_commit_id"
    SOURCE_UNAVAILABLE = "source_unavailable"
    INVALID_OBJECT_TYPE = "invalid_object_type"
    UNSAFE_ENTRY = "unsafe_entry"
    UNSUPPORTED_ENTRY = "unsupported_entry"
    LIMIT_EXCEEDED = "limit_exceeded"
    SOURCE_INTEGRITY = "source_integrity"
    GIT_FAILURE = "git_failure"
    GIT_UNSUPPORTED = "git_unsupported"
    UNSAFE_OUTPUT_ROOT = "unsafe_output_root"
    OUTPUT_FAILURE = "output_failure"
    SNAPSHOT_CONFLICT = "snapshot_conflict"
    SNAPSHOT_MISSING = "snapshot_missing"
    SNAPSHOT_CORRUPT = "snapshot_corrupt"
    SANDBOX_UNAVAILABLE = "sandbox_unavailable"
    ISOLATION_FAILURE = "isolation_failure"
    EXECUTION_CONFIG_INVALID = "execution_config_invalid"
    UNTRUSTED_REQUIRES_VM = "untrusted_requires_vm"
    CANCELLED = "cancelled"


class SnapshotError(Exception):
    """Ingestion failure with a stable code and a bounded, non-secret detail."""

    def __init__(self, code: SnapshotErrorCode, detail: str) -> None:
        self.code = code
        self.detail = detail[:200]
        super().__init__(f"{code.value}: {self.detail}")
