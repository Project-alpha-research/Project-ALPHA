"""The code hashes that name the run glue file by file also read the modules split out of it."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from alpha_cli import _hypothesis_scan, follow_replay

GLUE = {"_runner.py", "_run_bar_store.py", "_run_options.py", "_run_oos_scope.py"}


@pytest.mark.parametrize(
    "code_hash",
    [follow_replay.engine_code_sha256, _hypothesis_scan.runtime_identity],
    ids=["follow", "hypothesis-scan"],
)
def test_the_code_hash_reads_every_run_glue_module(
    monkeypatch: pytest.MonkeyPatch, code_hash: Callable[[], object]
) -> None:
    read: set[str] = set()
    real = Path.read_bytes

    def spy(path: Path) -> bytes:
        if path.parent.name == "alpha_cli":
            read.add(path.name)
        return real(path)

    monkeypatch.setattr(Path, "read_bytes", spy)
    code_hash()
    assert read >= GLUE
