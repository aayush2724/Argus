"""Host identity of bounded workloads (option C, owner-approved 2026-12-17).

The deployment truth is ``data/workload-identity.json``: shipped inside the
reviewed, checksum-pinned engine artifact and root-owned once deployed, so no
caller can choose it. ``resolve_identity`` derives the identity from it and
from the host's subordinate-ID files; ``run_bounded`` refuses a spec whose
identity differs, and the resolved identity is part of the execution identity.

* ``subordinate``: the process runs as the configured dedicated account, which
  must own exactly the configured subordinate range (UID and GID) and nobody
  else may overlap it. Workloads run as host ``start + workload_offset``,
  which owns nothing: not the snapshot store, the account's home or its bus.
* ``account``: any other account (development on the operator account).
  Workloads run as that account; the host runtime is limited to trusted
  development fixtures in every mode (``argus.runtime.fixtures``).

There is no fallback: the configured account without its exact dedicated range
is refused, never downgraded to ``account`` mode.
"""

import json
import os
import pwd
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from argus.runtime.errors import SandboxError

DEPLOYMENT_FILE = Path(__file__).with_name("data") / "workload-identity.json"
SUBUID_FILE = Path("/etc/subuid")
SUBGID_FILE = Path("/etc/subgid")
SANDBOX_ID = 65534  # the workload's UID/GID inside its namespaces


@dataclass(frozen=True)
class WorkloadIdentity:
    mode: str          # "subordinate" | "account"
    account: str       # the account that owns the user manager and the snapshot store
    host_uid: int      # host UID every workload process must have
    host_gid: int

    def document(self) -> dict[str, Any]:
        return asdict(self)


def _deployment() -> dict[str, Any]:
    try:
        data = json.loads(DEPLOYMENT_FILE.read_text())
        fields = {k: data[k] for k in ("account", "subordinate_start", "subordinate_count",
                                        "workload_offset")}
    except (OSError, ValueError, KeyError) as exc:
        raise SandboxError(f"workload identity deployment file unusable: {exc}") from None
    if (data.get("version") != 1 or not isinstance(fields["account"], str)
            or not all(type(fields[k]) is int and fields[k] > 0 for k in
                       ("subordinate_start", "subordinate_count", "workload_offset"))
            or fields["workload_offset"] >= fields["subordinate_count"]):
        raise SandboxError("workload identity deployment file is malformed")
    return fields


def _ranges(path: Path) -> list[tuple[str, int, int]]:
    entries = []
    try:
        lines = path.read_text().splitlines()
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise SandboxError(f"cannot read {path}: {exc.strerror}") from None
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        owner, start, count = (line.split(":") + ["", ""])[:3]
        if not start.isdigit() or not count.isdigit():
            raise SandboxError(f"malformed entry in {path}")
        entries.append((owner, int(start), int(count)))
    return entries


def _dedicated(path: Path, account: str, uid: int, start: int, count: int) -> bool:
    """The account owns exactly [start, start+count) and no other entry overlaps it."""
    owned = [(s, c) for owner, s, c in _ranges(path) if owner in (account, str(uid))]
    overlapping = [(o, s, c) for o, s, c in _ranges(path)
                   if s < start + count and start < s + c and o not in (account, str(uid))]
    return owned == [(start, count)] and not overlapping


def resolve_identity() -> WorkloadIdentity:
    """The identity this process's workloads must run as; raises rather than downgrade."""
    euid, egid = os.geteuid(), os.getegid()
    if euid == 0:
        raise SandboxError("the bounded runtime never runs as root")
    try:
        account = pwd.getpwuid(euid).pw_name
    except KeyError:
        raise SandboxError("running account has no passwd entry") from None
    config = _deployment()
    if account != config["account"]:
        return WorkloadIdentity("account", account, euid, egid)
    start, count = config["subordinate_start"], config["subordinate_count"]
    if not (_dedicated(SUBUID_FILE, account, euid, start, count)
            and _dedicated(SUBGID_FILE, account, euid, start, count)):
        raise SandboxError(f"{account} does not own exactly its dedicated subordinate range "
                           f"{start}-{start + count - 1} (UID and GID)")
    host = start + config["workload_offset"]
    return WorkloadIdentity("subordinate", account, host, host)
