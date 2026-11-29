"""Public synthetic ControlStore/native-loop integration; no scientific admission."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest

from alpha_core import DataError

JOB = "4c657d82-fc1a-44d8-b49b-bfdcfe93c52c"


def test_unpinned_native_source_fails_closed_before_any_launch(tmp_path: Path) -> None:
    from alpha_cli._native_loop_admission import NativeLaunch, measure_native_proposal

    with pytest.raises(DataError, match="requires pinned source"):
        measure_native_proposal(tmp_path, "INCONCLUSIVE")
    package = tmp_path / "rdagent"
    package.mkdir()
    (package / "__init__.py").write_text("")
    with pytest.raises(DataError, match="source tree mismatch"):
        measure_native_proposal(tmp_path, "INCONCLUSIVE")
    with pytest.raises(DataError, match="source tree mismatch"):
        NativeLaunch(tmp_path, "INCONCLUSIVE")
    (package / "alias.py").symlink_to(package / "__init__.py")
    with pytest.raises(DataError, match="symlinks are unsupported"):
        measure_native_proposal(tmp_path, "INCONCLUSIVE")


def test_native_launch_rejects_mode_path_and_study_without_authority(tmp_path: Path) -> None:
    from alpha_cli._native_loop_admission import NativeLaunch

    with pytest.raises(DataError, match="invalid fixed native fixture source/mode"):
        NativeLaunch(tmp_path, "APPROVED")
    with pytest.raises(DataError, match="invalid fixed native fixture source/mode"):
        NativeLaunch(Path("relative-source"), "INCONCLUSIVE")
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path)
    with pytest.raises(DataError, match="invalid fixed native fixture source/mode"):
        NativeLaunch(alias, "INCONCLUSIVE")
    with pytest.raises(DataError, match="native scientific study blocked"):
        NativeLaunch(tmp_path, "INCONCLUSIVE", study=cast("Any", object()))


def test_rule_runtime_file_measurement_rejects_symlinks_and_bytecode(tmp_path: Path) -> None:
    from alpha_cli._native_rule_environment import _files

    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "module.py").write_bytes(b"VALUE = 1\n")
    (tmp_path / "pkg" / "__pycache__").mkdir()
    (tmp_path / "pkg" / "__pycache__" / "module.cpython-312.pyc").write_bytes(b"\0")
    assert _files(tmp_path, source=True) == {
        "pkg/module.py": hashlib.sha256(b"VALUE = 1\n").hexdigest()
    }
    with pytest.raises(DataError, match="unqualified bytecode"):
        _files(tmp_path)
    root_alias = tmp_path.parent / f"{tmp_path.name}-alias"
    root_alias.symlink_to(tmp_path)
    with pytest.raises(DataError, match="root symlink is unsupported"):
        _files(root_alias)
    (tmp_path / "pkg" / "link.py").symlink_to(tmp_path / "pkg" / "module.py")
    with pytest.raises(DataError, match="package symlink is unsupported"):
        _files(tmp_path, source=True)


@pytest.fixture
def source() -> Path:
    configured = os.environ.get("ALPHA_RDAGENT_SOURCE")
    if not configured:
        pytest.skip("explicit pinned ALPHA_RDAGENT_SOURCE required")
    return Path(configured).resolve()


def test_admitted_worker_rejects_a_workspace_outside_its_temp_root(
    source: Path, tmp_path: Path
) -> None:
    from alpha_cli._native_loop_admission import WORKER

    if not (WORKER / ".venv/bin/python").is_file():
        pytest.skip("requires the locked workers/rdagent environment")
    payload = tmp_path / "alpha-native-fixture-outside" / f"payload-{JOB}"
    payload.mkdir(parents=True)
    (payload.parent / "synthetic-only").write_text("ALPHA synthetic native lifecycle v1\n")
    completed = subprocess.run(
        [
            str(WORKER / ".venv/bin/python"),
            "-I",
            str(WORKER / "fixture_entry.py"),
            str(source),
            "admitted",
            "{}",
        ],
        cwd=payload,
        env={"PATH": os.defpath, "LANG": "C.UTF-8", "TMPDIR": "/tmp"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert completed.returncode != 0
    assert "admitted probe requires its synthetic owner workspace" in completed.stderr
    assert list(payload.iterdir()) == []
