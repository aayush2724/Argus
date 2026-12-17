"""Development-only switch: rehearse option C (subordinate workload UID) on the operator account.

Set ``ARGUS_DEV_SUBORDINATE_UID=<uid>`` to run every workload as that single
host UID from the operator's own subordinate range. It replaces only the
deployment file the identity is resolved from, for this test process. The
deployed engine never reads this variable: ``argus.runtime.identity`` takes
the identity solely from its root-owned deployment file. Qualification as
``argus-runner`` runs with a cleared environment, so this is never active there.
"""

import atexit
import json
import os
import pwd
import shutil
import tempfile
from pathlib import Path

from argus.runtime import identity

_DEV_UID = os.environ.get("ARGUS_DEV_SUBORDINATE_UID")
if _DEV_UID:
    account = pwd.getpwuid(os.geteuid()).pw_name
    entries = [line.split(":") for line in Path("/etc/subuid").read_text().splitlines()
               if line.startswith(f"{account}:")]
    start, count = int(entries[0][1]), int(entries[0][2])
    if not start <= int(_DEV_UID) < start + count:
        raise RuntimeError("ARGUS_DEV_SUBORDINATE_UID is outside the operator's own range")
    dev_dir = tempfile.mkdtemp(prefix="argus-dev-identity-")
    atexit.register(shutil.rmtree, dev_dir, True)
    dev_file = Path(dev_dir) / "workload-identity.json"
    dev_file.write_text(json.dumps({
        "version": 1, "account": account, "subordinate_start": start,
        "subordinate_count": count, "workload_offset": int(_DEV_UID) - start}))
    identity.DEPLOYMENT_FILE = dev_file
