"""`alpha results` and `alpha next` check every listed run and keep a changed run's row."""

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from alpha_cli.artifact_contract import artifact_contract, verify_manifest_artifacts
from alpha_cli.main import app
from alpha_cli.spine.ledger import append_trial
from alpha_cli.spine.reading import reading_word
from alpha_cli.spine.reading_read import StoredRuns
from tests.unit.test_spine_reading_read import CHECKED_ID, OLDER_ID, changed, fingerprinted, older

UNREADABLE_ID = "1111111111111111"
UNKNOWN_ID = "ffffffffffffffff"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    return tmp_path


def _row(home: Path, run_id: str, name: str) -> None:
    append_trial(
        home,
        {
            "run_id": run_id,
            "rule": "ma_cross",
            "name": name,
            "symbol": "SPY",
            "labels": [],
            "verdict": "C",
        },
    )


def _changed_and_older(home: Path) -> None:
    changed(home)
    older(home)
    _row(home, CHECKED_ID, "rule-f")
    _row(home, OLDER_ID, "rule-o")


def _run(*args: str) -> str:
    result = CliRunner().invoke(app, list(args))
    assert result.exit_code == 0, result.output
    return result.stdout


def _items() -> dict[str, dict[str, Any]]:
    return {item["run_id"]: item for item in json.loads(_run("results", "--json"))["items"]}


def _line(out: str, name: str) -> str:
    return next(line for line in out.splitlines() if name in line)


def test_results_keeps_the_row_of_a_changed_run(home: Path) -> None:
    _changed_and_older(home)
    items = _items()
    assert items[CHECKED_ID]["reading"] is None
    assert items[CHECKED_ID]["reasons"]["reading"] == "stored files changed"
    assert isinstance(items[OLDER_ID]["reading"], dict)
    assert "reading" not in items[OLDER_ID]["reasons"]
    assert "stored files changed" in _line(_run("results"), "rule-f")


def test_next_says_the_stored_files_changed(home: Path) -> None:
    _changed_and_older(home)
    recent = json.loads(_run("next", "--json"))["recent_trials"]
    trial = next(t for t in recent if t["name"] == "rule-f")
    assert (trial["outcome"], trial["reading"]) == ("stored files changed", None)
    assert sorted(trial) == ["date", "kind", "name", "outcome", "reading"]
    assert "rule-f  (stored files changed)" in _run("next")


def test_one_unreadable_run_leaves_the_list_readable(home: Path) -> None:
    folder = home / "runs" / UNREADABLE_ID
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text("{not json")
    _row(home, UNREADABLE_ID, "rule-u")
    item = _items()[UNREADABLE_ID]
    assert item["reading"] is None
    assert item["reasons"]["reading"] == "stored run unreadable"


def test_the_list_question_answers_without_raising(home: Path) -> None:
    changed(home)
    older(home)
    runs = StoredRuns(home)
    unknown = runs.listed(UNKNOWN_ID)
    assert (unknown.run, unknown.problem) == (None, None)
    assert unknown.word(None, "C") == "graded C under the old rules"
    refused = runs.listed(CHECKED_ID)
    assert (refused.run, refused.problem) == (None, "stored files changed")
    assert refused.word("clear of chance", "C") == "stored files changed"
    reading = StoredRuns(home).open(OLDER_ID).reading
    assert reading is not None
    assert runs.listed(OLDER_ID).word(None, "C") == reading_word(reading)


def test_results_checks_each_run_once(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fingerprinted(home)
    _row(home, CHECKED_ID, "rule-f")
    calls: list[Path] = []

    def counted(folder: Path, manifest: dict[str, object]) -> None:
        calls.append(folder)
        verify_manifest_artifacts(folder, manifest)

    monkeypatch.setattr("alpha_cli.spine.reading_read.verify_manifest_artifacts", counted)
    _run("results", "--json")
    assert len(calls) == 1


def test_a_changed_forecast_run_keeps_its_folder_row(home: Path) -> None:
    run_id = "b" * 16
    folder = home / "forecast" / run_id
    folder.mkdir(parents=True)
    (folder / "paths.json").write_text("{}")
    manifest = {
        "schema_version": 3,
        "artifact_contract_version": 3,
        "run_identity_version": 3,
        "run_id": run_id,
        "execution_fingerprint": "a" * 64,
        "source_fingerprint": "b" * 64,
        "strategy_fingerprint": None,
        "snapshot_hash": None,
        "command": "forecast_run",
        "symbol": "SPY",
        "artifacts": artifact_contract(folder),
    }
    (folder / "manifest.json").write_text(json.dumps(manifest))
    (folder / "paths.json").write_text("{} ")
    _row(home, UNKNOWN_ID, "rule-x")  # an empty ledger is refused before any folder is read
    item = _items()[run_id]
    assert (item["evidence"], item["reading"]) == ("stored files changed", None)
    assert item["reasons"]["reading"] == "stored files changed"
