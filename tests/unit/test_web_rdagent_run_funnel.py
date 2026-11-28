"""Behaviour of the web RD-Agent run factor status, the deflation funnel and the run list."""

from __future__ import annotations

from pathlib import Path


def test_derived_status_and_deflation_follow_the_deflated_sharpe() -> None:
    from alpha_web._rdagent_run_factor import _derived_status, _honesty_sentence
    from alpha_web._rdagent_run_funnel import _passed_deflation

    failing = {
        "status": "CANDIDATE",
        "replay": {"deflated_sharpe": {"dsr": 0.5, "threshold": 0.95, "passed": False}},
    }
    passing = {
        "status": "CANDIDATE",
        "replay": {"deflated_sharpe": {"dsr": 0.99, "threshold": 0.95, "passed": True}},
    }
    assert _derived_status(failing) == "DEFLATION_FAIL"
    assert _derived_status(passing) == "CANDIDATE"
    assert _passed_deflation(passing) is True
    assert _passed_deflation(failing) is False
    assert _honesty_sentence({"status": "OK"}) == ""
    assert "old rule" in _honesty_sentence(passing)


def test_ledger_rows_keep_this_run_and_its_old_folder_name(tmp_path: Path) -> None:
    from alpha_web._rdagent_run_files import FACTOR_SCHEMAS
    from alpha_web._rdagent_run_funnel import _ledger_factor_rows

    schema = sorted(FACTOR_SCHEMAS)[0]
    folder = tmp_path / "old-folder"
    rows = [
        {"run_id": "run-1", "schema": schema},
        {"run_id": "old-folder", "schema": schema},
        {"run_id": "run-1", "schema": "AlphaRuleTrialV1"},
        {"run_id": "other", "schema": schema},
    ]
    assert _ledger_factor_rows(rows, "run-1", folder) == rows[:2]


def test_list_runs_on_an_empty_store_says_how_to_start(tmp_path: Path) -> None:
    from alpha_web._rdagent_runs import list_runs

    root = tmp_path / "runs"
    root.mkdir()
    result = list_runs(root, tmp_path / "ledger.jsonl")
    assert result.items == []
    assert result.reason == "No RD-Agent run is stored yet. Start one with: alpha rdagent run"
