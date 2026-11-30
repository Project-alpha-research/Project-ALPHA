"""The installed rule runtime is re-measured; no qualified profile is inferred."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from alpha_core import DataError


@pytest.fixture
def configured_rule_source() -> Path:
    from alpha_cli._native_rule_environment import WORKER

    configured = os.environ.get("ALPHA_RDAGENT_SOURCE")
    if configured is None:
        pytest.skip("explicit ALPHA_RDAGENT_SOURCE and qualified rule profiles required")
    source = Path(configured).resolve()
    assert (source / "rdagent").is_dir(), "configured native source is missing/broken"
    for name in (".venv-rule-qualified", ".venv-economics-qualified"):
        runtime = WORKER / name
        assert (runtime / "bin/python").is_file(), f"configured worker {name} is missing"
        assert (runtime / "rule-profile.json").is_file(), f"configured profile {name} is missing"
    return source


@pytest.mark.parametrize("costed", [False, True])
def test_qualified_installed_bytes_are_rechecked_before_admission(
    monkeypatch: pytest.MonkeyPatch, costed: bool, configured_rule_source: Path
) -> None:
    from alpha_cli._native_rule_environment import WORKER, measure_rule_environment

    runtime = WORKER / (".venv-economics-qualified" if costed else ".venv-rule-qualified")
    target = runtime / "lib/python3.12/site-packages/alpha_strategies/rules.py"
    original = Path.read_bytes

    def changed_read(path: Path) -> bytes:
        raw = original(path)
        return raw + b"\n# substituted bytes\n" if path == target else raw

    monkeypatch.setattr(Path, "read_bytes", changed_read)
    with pytest.raises(DataError, match="installed rule runtime bytes changed"):
        measure_rule_environment(costed)


def test_runtime_inventory_rejects_cache_and_symlink(tmp_path: Path) -> None:
    from alpha_cli._native_rule_environment import _files

    cached = tmp_path / "stale.pyc"
    cached.write_bytes(b"unqualified bytecode")
    with pytest.raises(DataError, match="unqualified bytecode"):
        _files(tmp_path)
    cached.unlink()
    (tmp_path / "linked.py").symlink_to(Path(__file__))
    with pytest.raises(DataError, match="package symlink"):
        _files(tmp_path)
