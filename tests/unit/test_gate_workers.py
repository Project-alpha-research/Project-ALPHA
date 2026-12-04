"""`gate.py check` takes its pytest worker count from `ALPHA_GATE_WORKERS`."""

import os
from pathlib import Path

import gate
import pytest


def _workers(root: Path) -> str:
    command = dict(gate.check_steps(root, ["tests/unit/test_x.py"], tests_only=True))["pytest"]
    return command[command.index("-n") + 1]


def test_unset_keeps_the_default_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ALPHA_GATE_WORKERS", raising=False)
    assert _workers(tmp_path) == str(max(1, min(3, (os.cpu_count() or 2) // 2)))


@pytest.mark.parametrize("value", ["2", "1"])
def test_a_set_count_is_used(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    # Six CPUs make the default 3, so neither value can pass by matching it.
    monkeypatch.setattr(os, "cpu_count", lambda: 6)
    monkeypatch.setenv("ALPHA_GATE_WORKERS", value)
    assert _workers(tmp_path) == value


@pytest.mark.parametrize("value", ["0", "-1", "two", ""])
def test_a_bad_value_fails_loud(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("ALPHA_GATE_WORKERS", value)
    with pytest.raises(ValueError, match="ALPHA_GATE_WORKERS") as raised:
        _workers(tmp_path)
    assert repr(value) in str(raised.value)
