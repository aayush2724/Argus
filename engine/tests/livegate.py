"""Live-test gate: skip visibly by default, fail when live evidence is required.

Set ``ARGUS_REQUIRE_LIVE=1`` for a qualification run so that missing
prerequisites (no user manager, no bwrap, no artifact) fail collection
instead of producing an all-skipped, exit-0 run.
"""

import os

import pytest


def live_gate(reason: str | None) -> pytest.MarkDecorator:
    if reason is not None and os.environ.get("ARGUS_REQUIRE_LIVE") == "1":
        raise RuntimeError(f"ARGUS_REQUIRE_LIVE=1 but live prerequisites are missing: {reason}")
    return pytest.mark.skipif(reason is not None, reason=reason or "live prerequisites present")
