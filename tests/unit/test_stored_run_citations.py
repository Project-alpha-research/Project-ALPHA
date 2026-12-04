"""Citations, draft checks and comparisons read stored runs whose files were checked."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from alpha_cli.main import app
from alpha_cli.spine.errors import SpineError
from alpha_cli.spine.reading_read import StoredRuns
from tests.unit.test_spine_reading_read import CHECKED_ID, OLDER_ID, changed, older


def _refusal(home: Path, ref: str, citation: str) -> tuple[str, str]:
    with pytest.raises(SpineError) as caught:
        StoredRuns(home).fact(ref, citation)
    return caught.value.payload["code"], str(caught.value)


def test_a_fact_of_a_changed_run_is_refused(tmp_path: Path) -> None:
    changed(tmp_path)
    assert _refusal(tmp_path, "01234567", "oos_sharpe") == (
        "STORED_FILES_CHANGED",
        "Stored files changed in run 0123456789abcdef: artifact diagnostics.json size mismatch. "
        "No reading is shown.",
    )


def test_a_draft_check_reports_a_changed_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    changed(tmp_path)
    draft = tmp_path / "draft.md"
    draft.write_text("The Sharpe was 0.75 [0123456789abcdef:oos_sharpe].\n")
    result = CliRunner().invoke(app, ["results", "check", str(draft), "--json"])
    assert result.exit_code == 1, result.output
    output = json.loads(result.stdout)
    assert output["ok"] is False
    assert output["problems"][0]["kind"] == "STORED_FILES_CHANGED"


def test_a_comparison_refuses_a_changed_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    changed(tmp_path)
    older(tmp_path)
    result = CliRunner().invoke(app, ["results", "compare", CHECKED_ID, OLDER_ID, "--json"])
    assert result.exit_code == 1, result.output
    assert json.loads(result.stdout)["error"]["code"] == "STORED_FILES_CHANGED"


def test_an_unknown_metric_wins_over_an_unknown_run(tmp_path: Path) -> None:
    assert _refusal(tmp_path, "ffffffffffffffff", "no_such_metric")[0] == "UNKNOWN_METRIC"


def test_a_short_prefix_matches_no_run(tmp_path: Path) -> None:
    older(tmp_path)
    assert _refusal(tmp_path, "0123", "oos_sharpe") == (
        "UNKNOWN_RUN",
        "Run '0123' matches 0 completed runs.",
    )
