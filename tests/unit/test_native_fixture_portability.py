"""Non-Linux development hosts can import native code but cannot execute it."""

from __future__ import annotations

import subprocess
import sys
from typing import cast

import pytest

from alpha_cli import durable_lease


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_retained_child_observer_rejects_without_accessing_process(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", platform)
    with pytest.raises(durable_lease.DurableLeaseError, match="requires Linux"):
        durable_lease._observe_retained_child(cast(subprocess.Popen[bytes], object()))
