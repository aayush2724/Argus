"""Trusted-fixture allowlist for the restricted host runtime (owner decision 2026-12-17).

Untrusted repositories require VM-backed execution. The host runtime (isolated
ingestion and scanning under ``run_bounded``) accepts only reviewed development
fixtures, identified by content, never by a caller-supplied flag:

* ingestion: the requested commit ID must be listed (a commit ID fixes the
  whole exported tree, verified object by object by the relay);
* scanning: the verified snapshot's ``content_digest`` must be listed (the
  exact bytes the scanner parses).

The list is ``data/host-fixtures.json``, shipped inside the reviewed,
checksum-pinned engine artifact and root-owned once deployed: the runtime
account cannot change it and no caller parameter can widen it. Changing it is a
reviewed redeploy. ``tests/test_fixture_allowlist.py`` rebuilds every listed
fixture and fails if an entry no longer matches its fixture.

Residual (documented): an allowlisted commit requested from an untrusted object
store still has that store's pack and zlib data decoded by Git inside the
bounded ingestion worker before the relay's hash checks reject anything else.
"""

import json
import re
from collections.abc import Mapping
from functools import cache
from pathlib import Path

ALLOWLIST_FILE = Path(__file__).with_name("data") / "host-fixtures.json"
_OID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


class UntrustedInput(Exception):
    """The input is not a listed trusted development fixture."""


@cache
def _allowlist() -> tuple[Mapping[str, str], Mapping[str, str]]:
    try:
        data = json.loads(ALLOWLIST_FILE.read_text())
        commits, contents = data["ingestion_commits"], data["scan_contents"]
    except (OSError, ValueError, KeyError) as exc:
        raise UntrustedInput(f"host fixture allowlist unusable: {exc}") from None
    if (data.get("version") != 1 or not isinstance(commits, dict)
            or not isinstance(contents, dict)
            or not all(_OID.fullmatch(k) and isinstance(v, str) for k, v in commits.items())
            or not all(_DIGEST.fullmatch(k) and isinstance(v, str) for k, v in contents.items())):
        raise UntrustedInput("host fixture allowlist is malformed")
    return commits, contents


def require_fixture_commit(commit: str) -> None:
    if commit not in _allowlist()[0]:
        raise UntrustedInput("commit is not a listed trusted development fixture; "
                             "untrusted repositories require VM-backed execution")


def require_fixture_content(content_digest: str) -> None:
    if content_digest not in _allowlist()[1]:
        raise UntrustedInput("snapshot content is not a listed trusted development fixture; "
                             "untrusted repositories require VM-backed execution")
