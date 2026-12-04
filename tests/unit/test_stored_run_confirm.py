"""Confirm, recheck and the idea file refuse or mark a stored run whose files changed."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from alpha_cli import reserved_slots
from alpha_cli.spine import idea_card as cards
from alpha_cli.spine.confirm import plan
from alpha_cli.spine.confirm_run import confirm_run
from alpha_cli.spine.errors import SpineError
from alpha_cli.spine.recheck import recheck_idea
from alpha_cli.spine.run import run_idea
from alpha_cli.spine.spec import load_spec
from alpha_data.store import ParquetStore
from tests.fixtures.cli_fixtures import seed_store
from tests.unit.test_confirm_no_trades import _home as confirmable_home
from tests.unit.test_idea_file import _file, synthetic_home
from tests.unit.test_spine_reading_read import CHECKED_ID, changed


def _change(home: Path, run_id: str) -> None:
    with (home / "runs" / run_id / "tearsheet.html").open("a") as page:
        page.write(" ")


def test_confirm_refuses_a_run_whose_files_changed_and_spends_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    run_id = confirmable_home(tmp_path, 1400, 200)
    _change(tmp_path, run_id)
    for act in (plan, confirm_run):
        with pytest.raises(SpineError) as caught:
            act(tmp_path, run_id)
        assert caught.value.payload["code"] == "STORED_FILES_CHANGED"
        assert str(caught.value) == (
            f"Stored files changed in run {run_id}: artifact tearsheet.html size mismatch. "
            "No reading is shown."
        )
    assert reserved_slots.receipts(tmp_path) == []


def test_recheck_reports_a_changed_run_for_its_asset_and_rechecks_the_other(
    tmp_path: Path,
) -> None:
    for symbol in ("SPY", "QQQ"):
        seed_store(tmp_path, symbol=symbol, n=1100)
        ParquetStore(tmp_path / "store").write_provenance(
            symbol, source="alpaca", adapter_version="1", parser_version="1"
        )
    spec = load_spec(None, rule="ma_cross", param=["fast=5", "slow=20"], asset=["SPY", "QQQ"])
    first = run_idea(spec, home=tmp_path, quick=True, no_diagnose=True)["results"]
    assert [row["error"] for row in first] == [None, None]
    _change(tmp_path, str(first[0]["run_id"]))
    spy, qqq = recheck_idea(spec, home=tmp_path, quick=True, no_diagnose=True)["results"]
    assert spy["error"].startswith("SpineError: Stored files changed in run ")
    assert spy["executed"] is False
    assert qqq["error"] is None and qqq["executed"] is True


def test_the_idea_file_gives_no_reading_for_a_run_whose_files_changed(tmp_path: Path) -> None:
    card = synthetic_home(tmp_path, with_runs=False)
    changed(tmp_path)
    cards.note_link(tmp_path, card, "rule_test", CHECKED_ID)
    code, output = _file(tmp_path, card, "--json")
    assert code == 0, output
    (entry,) = json.loads(output)["readings"]
    assert entry["reading"] is None and entry["problem"] == "stored files changed"
    assert "Fault: stored files changed. The reading is not available." in _file(tmp_path, card)[1]
