"""`alpha report` opens every stored run, its file fingerprints checked first."""

import json
from pathlib import Path

import pytest
from click.testing import Result
from typer.testing import CliRunner

from alpha_cli.main import app
from alpha_cli.spine import setup_study
from tests.unit.test_setup_study import make_find
from tests.unit.test_spine_reading_read import (
    CHANGED_TEXT,
    CHECKED_ID,
    OLDER_ID,
    changed,
    fingerprinted,
    older,
)


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))


def _run(*args: str) -> Result:
    return CliRunner().invoke(app, list(args))


def _stored(folder: Path) -> object:
    return json.loads((folder / "manifest.json").read_text(encoding="utf-8"))


def test_report_shows_nothing_when_a_stored_file_changed(tmp_path: Path) -> None:
    changed(tmp_path)
    plain = _run("report", CHECKED_ID)
    assert (plain.exit_code, plain.stdout) == (1, CHANGED_TEXT)
    machine = _run("report", CHECKED_ID, "--json")
    assert machine.exit_code == 1
    assert json.loads(machine.stdout)["error"]["code"] == "STORED_FILES_CHANGED"


def test_report_of_an_older_run_says_it_was_not_checked(tmp_path: Path) -> None:
    older(tmp_path)
    plain = _run("report", OLDER_ID)
    assert plain.exit_code == 0, plain.output
    lines = plain.stdout.splitlines()
    assert lines[0].startswith(f"run {OLDER_ID}  validate")
    assert lines[1] == "older run: no file fingerprints"
    machine = _run("report", OLDER_ID, "--json")
    assert json.loads(machine.stdout) == {"command": "validate"}


def test_report_of_an_unchanged_run_adds_no_words(tmp_path: Path) -> None:
    folder = fingerprinted(tmp_path)
    plain = _run("report", CHECKED_ID)
    assert plain.exit_code == 0, plain.output
    assert "older run: no file fingerprints" not in plain.stdout.splitlines()
    machine = _run("report", CHECKED_ID, "--json")
    assert machine.exit_code == 0, machine.output
    assert json.loads(machine.stdout) == _stored(folder)


def test_report_of_a_setup_study_prints_what_results_show_prints(tmp_path: Path) -> None:
    study = setup_study.run_study(make_find(tmp_path)["find_id"], home=tmp_path)
    study_id = study["study_id"]
    shown = _run("results", "show", study_id)
    assert shown.exit_code == 0, shown.output
    plain = _run("report", study_id)
    assert plain.exit_code == 0, plain.output
    assert plain.stdout == shown.stdout
    machine = _run("report", study_id, "--json")
    assert json.loads(machine.stdout) == _stored(tmp_path / "setup-studies" / study_id)


def test_report_of_a_setup_find_prints_what_results_show_prints(tmp_path: Path) -> None:
    find_id = make_find(tmp_path)["find_id"]
    shown = _run("results", "show", find_id)
    assert shown.exit_code == 0, shown.output
    plain = _run("report", find_id)
    assert plain.exit_code == 0, plain.output
    assert plain.stdout == shown.stdout
    assert plain.stdout.splitlines()[0] == "setup find: no file fingerprints"


def test_report_of_an_unknown_id_gives_the_plain_error() -> None:
    result = _run("report", "ffffffffffffffff")
    assert (result.exit_code, result.stdout) == (
        1,
        "Unknown completed run 'ffffffffffffffff'.\n"
        "Run alpha results --json to list recorded runs.\n",
    )
