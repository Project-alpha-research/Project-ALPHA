"""Rule, scan, rate and figure files are published atomically through alpha_core.atomic.

A write whose final replace step fails must raise, leave the old file byte for byte, and leave
no temporary file beside it. A write that succeeds leaves exactly the expected bytes.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import pytest
from typer.testing import CliRunner

import alpha_strategies.rules as rules_lib
from alpha_cli import figures_cmds, scan_cmds
from alpha_cli._estimate import RATES_FILE, write_rate
from alpha_cli.rules_cmds import rules_app


def _refuse(*args: object, **kwargs: object) -> None:
    raise OSError("replace refused by the test")


def _break_replace(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("alpha_core.atomic.os.replace", _refuse)


def _names(folder: Path) -> list[str]:
    return sorted(os.listdir(folder))


@dataclass(frozen=True)
class _Condition:
    label: str


@dataclass(frozen=True)
class _FakeSpec:
    text: str
    name: str = "fake"
    history: int = 1
    warmup: int = 0
    long_when: tuple[_Condition, ...] = ()
    short_when: tuple[_Condition, ...] = ()

    def to_json(self) -> str:
        return self.text


def _canonical(spec: _FakeSpec) -> str:
    return spec.text


def _sha(spec: _FakeSpec) -> str:
    return "0" * 64


def _rules_env(monkeypatch: pytest.MonkeyPatch, data_dir: Path) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(data_dir))
    monkeypatch.setattr(rules_lib, "rule_spec_from_json", _FakeSpec)
    monkeypatch.setattr(rules_lib, "canonical_json", _canonical)
    monkeypatch.setattr(rules_lib, "spec_sha256", _sha)


# --- rules save -------------------------------------------------------------------------------


def test_a_rule_save_writes_the_canonical_text_and_a_newline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _rules_env(monkeypatch, tmp_path)
    result = CliRunner().invoke(rules_app, ["save", "myrule", "--spec", '{"rule":"old"}'])
    assert result.exit_code == 0, result.output
    folder = tmp_path / "rules"
    assert (folder / "myrule.json").read_bytes() == b'{"rule":"old"}\n'
    assert _names(folder) == ["myrule.json"]


def test_a_rule_save_that_fails_half_way_keeps_the_old_rule_and_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _rules_env(monkeypatch, tmp_path)
    runner = CliRunner()
    first = runner.invoke(rules_app, ["save", "myrule", "--spec", '{"rule":"old"}'])
    assert first.exit_code == 0, first.output
    _break_replace(monkeypatch)
    second = runner.invoke(rules_app, ["save", "myrule", "--spec", '{"rule":"new"}'])
    assert second.exit_code != 0
    assert isinstance(second.exception, OSError)
    folder = tmp_path / "rules"
    assert (folder / "myrule.json").read_bytes() == b'{"rule":"old"}\n'
    assert _names(folder) == ["myrule.json"]


# --- scan files -------------------------------------------------------------------------------


def test_a_scan_write_writes_compact_sorted_json_and_a_newline(tmp_path: Path) -> None:
    target = tmp_path / "scans" / "daily.json"
    scan_cmds._write_json(target, {"name": "daily", "a": [1, 2]})
    assert target.read_bytes() == b'{"a":[1,2],"name":"daily"}\n'
    assert _names(target.parent) == ["daily.json"]


def test_a_scan_write_that_fails_half_way_keeps_the_old_scan_and_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "scans" / "daily.json"
    scan_cmds._write_json(target, {"v": "old"})
    old = target.read_bytes()
    _break_replace(monkeypatch)
    with pytest.raises(OSError, match="refused"):
        scan_cmds._write_json(target, {"v": "new"})
    assert target.read_bytes() == old
    assert _names(target.parent) == ["daily.json"]


# --- run-time estimate rates ------------------------------------------------------------------


def test_a_rate_write_writes_sorted_json(tmp_path: Path) -> None:
    write_rate(tmp_path, "zeta", 2.5)
    write_rate(tmp_path, "alpha", 1.5)
    expected = json.dumps({"alpha": 1.5, "zeta": 2.5}, sort_keys=True).encode("utf-8")
    assert (tmp_path / RATES_FILE).read_bytes() == expected
    assert _names(tmp_path) == [RATES_FILE]


def test_a_rate_write_that_fails_half_way_raises_and_keeps_the_old_rates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_rate(tmp_path, "test_asset", 1.0)
    old = (tmp_path / RATES_FILE).read_bytes()
    _break_replace(monkeypatch)
    with pytest.raises(OSError, match="refused"):
        write_rate(tmp_path, "test_asset", 2.0)
    assert (tmp_path / RATES_FILE).read_bytes() == old
    assert _names(tmp_path) == [RATES_FILE]


# --- figures ----------------------------------------------------------------------------------


def test_a_figure_publish_writes_the_exact_bytes(tmp_path: Path) -> None:
    target = tmp_path / "figure.png"
    payload = b"\x89PNG\r\n\x1a\nfigure-bytes"
    figures_cmds._publish(target, payload)
    assert target.read_bytes() == payload
    assert _names(tmp_path) == ["figure.png"]


def test_a_figure_publish_that_fails_half_way_keeps_the_old_figure_and_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "figure.png"
    figures_cmds._publish(target, b"old")
    _break_replace(monkeypatch)
    with pytest.raises(OSError, match="refused"):
        figures_cmds._publish(target, b"new")
    assert target.read_bytes() == b"old"
    assert _names(tmp_path) == ["figure.png"]
