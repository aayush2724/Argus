"""Ingestion worker entry point, executed only inside the bounded sandbox.

Standard library only. Reads one bounded JSON request on stdin and writes one
``argus-objects/1`` relay stream to stdout (see ``argus.snapshot.relay``). It
has no writable host path and never decides what the snapshot contains: the
trusted parent verifies every object from the approved commit ID and builds
the snapshot itself.
"""

import json
import sys
from pathlib import Path

from argus.snapshot.errors import SnapshotError
from argus.snapshot.git_source import SourcePolicy
from argus.snapshot.relay import emit_error, emit_objects
from argus.snapshot.seal import IngestLimits, SnapshotRequest

MAX_REQUEST_BYTES = 64 * 1024


def main() -> int:
    out = sys.stdout.buffer
    raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
    try:
        if len(raw) > MAX_REQUEST_BYTES:
            raise ValueError("request too large")
        request = json.loads(raw)
        source_id = request["source_id"]
        emit_objects(
            SourcePolicy({source_id: Path(request["source_root"])}),
            SnapshotRequest(request["scan_id"], source_id, request["commit"]),
            IngestLimits(**request["limits"]),
            out,
        )
    except SnapshotError as exc:
        emit_error(out, exc.code.value, exc.detail)
    except (ValueError, KeyError, TypeError):
        emit_error(out, "isolation_failure", "malformed request")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
