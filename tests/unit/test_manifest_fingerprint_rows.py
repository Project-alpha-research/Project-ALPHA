"""A run's ledger row keeps the SHA-256 of the run's manifest.json."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest

from alpha_cli import run_store
from alpha_cli.spine import setup_study, setup_trade
from alpha_cli.spine.confirm_run import confirm_run
from alpha_cli.spine.ledger import read_trials
from alpha_cli.spine.run import run_idea
from alpha_cli.spine.spec import IdeaSpec, load_spec
from alpha_data.store import ParquetStore
from tests.fixtures.cli_fixtures import seed_store
from tests.unit.test_confirm_no_trades import _home as confirmable_home
from tests.unit.test_setup_study import make_find
from tests.unit.test_setup_trade import make_trade_find


def digest(folder: Path) -> str:
    return hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def tested(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, IdeaSpec, dict[str, Any], list[dict[str, Any]]]:
    """One rule test: its home, spec, result and the ledger as that test left it."""
    home = tmp_path_factory.mktemp("tested")
    seed_store(home, symbol="SPY", n=1100)
    ParquetStore(home / "store").write_provenance(
        "SPY", source="alpaca", adapter_version="1", parser_version="1"
    )
    spec = load_spec(None, rule="ma_cross", param=["fast=5", "slow=20"], asset=["SPY"])
    result = run_idea(spec, home=home, quick=True)["results"][0]
    return home, spec, result, read_trials(home)


def test_the_row_of_a_rule_test_records_its_manifest(
    tested: tuple[Path, IdeaSpec, dict[str, Any], list[dict[str, Any]]],
) -> None:
    _, _, result, rows = tested
    (row,) = rows
    assert row["manifest_sha256"] == digest(Path(result["run_dir"]))
    assert "manifest_sha256" not in result


def test_the_late_row_of_a_stored_run_records_its_manifest(
    tested: tuple[Path, IdeaSpec, dict[str, Any], list[dict[str, Any]]],
) -> None:
    home, spec, first, _ = tested
    (home / "ledger" / "trials.jsonl").unlink()  # a stop between the two writes
    again = run_idea(spec, home=home, quick=True)["results"][0]
    assert again["executed"] is False
    assert "manifest_sha256" not in again
    (row,) = read_trials(home)
    assert "repeat" not in row["labels"]
    assert row["manifest_sha256"] == digest(Path(first["run_dir"]))


def test_only_the_setup_study_that_ran_records_its_manifest(tmp_path: Path) -> None:
    find_id = make_find(tmp_path)["find_id"]
    study_id = setup_study.run_study(find_id, home=tmp_path)["study_id"]
    setup_study.run_study(find_id, home=tmp_path)
    rows = [row for row in read_trials(tmp_path) if row["kind"] == "setup_study"]
    assert ["manifest_sha256" in row for row in rows] == [True, False]
    assert rows[0]["manifest_sha256"] == digest(tmp_path / "setup-studies" / study_id)


def test_only_the_setup_trade_that_ran_records_its_manifest(tmp_path: Path) -> None:
    find_id = make_trade_find(tmp_path)["find_id"]
    trade_id = setup_trade.run_trade(find_id, home=tmp_path)["trade_id"]
    setup_trade.run_trade(find_id, home=tmp_path)
    rows = [row for row in read_trials(tmp_path) if row["kind"] == "setup_trade"]
    assert ["manifest_sha256" in row for row in rows] == [True, False]
    assert rows[0]["manifest_sha256"] == digest(tmp_path / "setup-trades" / trade_id)


def test_a_reserved_confirmation_records_its_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    run_id = confirmable_home(tmp_path, 1400, 200)
    confirm_run(tmp_path, run_id)
    (row,) = [r for r in read_trials(tmp_path) if r["kind"] == "reserved_confirmation"]
    assert row["manifest_sha256"] == digest(tmp_path / "runs" / row["run_id"])


def test_a_manifest_is_read_with_the_hash_of_its_bytes(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_bytes(b'{"command": "validate"}')
    assert run_store.read_manifest_with_sha256(tmp_path) == (
        {"command": "validate"},
        hashlib.sha256(b'{"command": "validate"}').hexdigest(),
    )
