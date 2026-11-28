"""The protected-files check names exactly the paths that need the owner's label."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "protected_paths", ROOT / "scripts/protected_paths.py"
)
assert _SPEC and _SPEC.loader
protected_paths = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(protected_paths)


def test_guard_tests_workflows_gate_scripts_and_the_lock_are_protected() -> None:
    changed = [
        "tests/bias_guards/test_x.py",
        "tests/oracles/test_y.py",
        ".github/workflows/ci.yml",
        "scripts/gate_select.py",
        "scripts/protected_paths.py",
        "uv.lock",
        "README.md",
        "apps/alpha-cli/src/alpha_cli/main.py",
        "tests/unit/test_z.py",
    ]
    assert protected_paths.protected(changed) == sorted(changed[:6])


def test_a_protected_change_fails_without_the_label_and_passes_with_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class Done:
        stdout = "uv.lock\nREADME.md\n"

    monkeypatch.setattr(protected_paths.subprocess, "run", lambda *a, **k: Done())
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("LABELS", "[]")
    assert protected_paths.main(["base"]) == 1
    assert "uv.lock" in capsys.readouterr().out
    monkeypatch.setenv("LABELS", '["owner-approved"]')
    assert protected_paths.main(["base"]) == 0
    monkeypatch.setenv("GITHUB_EVENT_NAME", "merge_group")
    monkeypatch.setenv("LABELS", "[]")
    assert protected_paths.main(["base"]) == 0
