"""A stored run is opened by its id, its file fingerprints checked first."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from alpha_cli.artifact_contract import artifact_contract, verify_manifest_artifacts
from alpha_cli.main import app
from alpha_cli.spine import setup_study
from alpha_cli.spine.errors import SpineError
from alpha_cli.spine.facts import read_study
from alpha_cli.spine.ledger import append_trial
from alpha_cli.spine.reading_read import StoredRuns
from tests.unit.test_setup_study import make_find

CHECKED_ID = "0123456789abcdef"
OLDER_ID = "fedcba9876543210"
CHANGED_TEXT = (
    f"Stored files changed in run {CHECKED_ID}: artifact diagnostics.json size mismatch. "
    "No reading is shown.\n"
    "Do not use this run. Restore its folder from a backup (alpha home restore).\n"
)


def _folder(home: Path, run_id: str) -> Path:
    folder = home / "runs" / run_id
    folder.mkdir(parents=True)
    (folder / "diagnostics.json").write_text('{"flags": [], "audit": []}')
    return folder


def fingerprinted(home: Path) -> Path:
    folder = _folder(home, CHECKED_ID)
    manifest = {
        "schema_version": 3,
        "artifact_contract_version": 3,
        "run_identity_version": 3,
        "run_id": CHECKED_ID,
        "execution_fingerprint": "a" * 64,
        "source_fingerprint": "b" * 64,
        "strategy_fingerprint": None,
        "snapshot_hash": None,
        "command": "validate",
        "artifacts": artifact_contract(folder),
    }
    (folder / "manifest.json").write_text(json.dumps(manifest))
    return folder


def changed(home: Path) -> Path:
    folder = fingerprinted(home)
    path = folder / "diagnostics.json"
    path.write_text(path.read_text() + " ")
    return folder


def test_diagnose_shows_no_reading_when_a_stored_file_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    changed(tmp_path)
    plain = CliRunner().invoke(app, ["diagnose", CHECKED_ID])
    assert (plain.exit_code, plain.stdout) == (1, CHANGED_TEXT)
    machine = CliRunner().invoke(app, ["diagnose", CHECKED_ID, "--json"])
    assert machine.exit_code == 1
    assert json.loads(machine.stdout)["error"]["code"] == "STORED_FILES_CHANGED"


def older(home: Path, **extra: object) -> Path:
    folder = _folder(home, OLDER_ID)
    (folder / "manifest.json").write_text(json.dumps({"command": "validate", **extra}))
    return folder


def _refusal(home: Path, run_id: str) -> tuple[str, str]:
    with pytest.raises(SpineError) as caught:
        StoredRuns(home).open(run_id)
    return caught.value.payload["code"], str(caught.value)


def test_a_deleted_file_is_a_changed_run(tmp_path: Path) -> None:
    (fingerprinted(tmp_path) / "diagnostics.json").unlink()
    assert _refusal(tmp_path, CHECKED_ID) == (
        "STORED_FILES_CHANGED",
        f"Stored files changed in run {CHECKED_ID}: artifact set mismatch: "
        "declared ['diagnostics.json'], actual []. No reading is shown.",
    )


def test_diagnose_of_an_unchanged_run_says_it_was_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    fingerprinted(tmp_path)
    machine = CliRunner().invoke(app, ["diagnose", CHECKED_ID, "--json"])
    assert machine.exit_code == 0, machine.output
    assert json.loads(machine.stdout)["file_check"] == "checked"
    plain = CliRunner().invoke(app, ["diagnose", CHECKED_ID])
    assert plain.exit_code == 0, plain.output
    assert "older run: no file fingerprints" not in plain.stdout.splitlines()


def test_an_older_run_is_shown_and_says_it_was_not_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    older(tmp_path)
    plain = CliRunner().invoke(app, ["diagnose", OLDER_ID])
    assert plain.exit_code == 0, plain.output
    assert plain.stdout.splitlines()[0] == "older run: no file fingerprints"
    machine = CliRunner().invoke(app, ["diagnose", OLDER_ID, "--json"])
    assert json.loads(machine.stdout)["file_check"] == "older run: no file fingerprints"
    run = StoredRuns(tmp_path).open(OLDER_ID)
    assert run.diagnostics == {"flags": [], "audit": []}
    assert isinstance(run.reading, dict)


def test_a_run_without_diagnostics_has_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    (older(tmp_path) / "diagnostics.json").unlink()
    assert StoredRuns(tmp_path).open(OLDER_ID).diagnostics is None
    result = CliRunner().invoke(app, ["diagnose", OLDER_ID, "--json"])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["error"]["code"] == "NO_DIAGNOSTICS"


@pytest.mark.parametrize("run_id", ["ffffffffffffffff", "missing"])
def test_an_unknown_id_is_refused(tmp_path: Path, run_id: str) -> None:
    assert _refusal(tmp_path, run_id) == ("UNKNOWN_RUN", f"Unknown completed run '{run_id}'.")


def test_one_command_checks_a_run_once_and_the_next_checks_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fingerprinted(tmp_path)
    calls: list[Path] = []

    def counted(folder: Path, manifest: dict[str, object]) -> None:
        calls.append(folder)
        verify_manifest_artifacts(folder, manifest)

    monkeypatch.setattr("alpha_cli.spine.reading_read.verify_manifest_artifacts", counted)
    runs = StoredRuns(tmp_path)
    assert runs.open(CHECKED_ID) is runs.open(CHECKED_ID)
    assert len(calls) == 1
    StoredRuns(tmp_path).open(CHECKED_ID)
    assert len(calls) == 2


def test_one_command_remembers_a_refusal(tmp_path: Path) -> None:
    folder = changed(tmp_path)
    runs = StoredRuns(tmp_path)
    with pytest.raises(SpineError) as first:
        runs.open(CHECKED_ID)
    (folder / "diagnostics.json").write_text('{"flags": [], "audit": []}')
    with pytest.raises(SpineError) as second:
        runs.open(CHECKED_ID)
    assert second.value is first.value
    assert StoredRuns(tmp_path).open(CHECKED_ID).file_check == "checked"


def test_an_unknown_manifest_version_is_unreadable(tmp_path: Path) -> None:
    older(tmp_path, schema_version=4)
    assert _refusal(tmp_path, OLDER_ID) == (
        "INVALID_ARTIFACT",
        f"Run {OLDER_ID}: manifest schema_version 4 is not one this ALPHA reads.",
    )


def test_a_setup_study_is_checked_against_its_own_file_record(tmp_path: Path) -> None:
    out = setup_study.run_study(make_find(tmp_path)["find_id"], home=tmp_path)
    study_id, folder = out["study_id"], Path(out["folder"])
    run = StoredRuns(tmp_path).open(study_id)
    assert run.file_check == "checked"
    assert run.summary is not None and run.reading is None
    assert run.summary["facts"] == read_study(folder)["facts"]
    summary = folder / "summary.json"
    summary.write_text(summary.read_text() + " ")
    changed_run = (
        "STORED_FILES_CHANGED",
        f"Stored files changed in run {study_id}: artifact summary.json hash or size mismatch. "
        "No reading is shown.",
    )
    assert _refusal(tmp_path, study_id) == changed_run
    summary.unlink()
    assert _refusal(tmp_path, study_id) == changed_run


def test_a_setup_find_says_it_has_no_fingerprints(tmp_path: Path) -> None:
    found = make_find(tmp_path)
    run = StoredRuns(tmp_path).open(found["find_id"])
    assert run.file_check == "setup find: no file fingerprints"
    assert run.summary is not None and run.summary["find_id"] == found["find_id"]


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("schema", "Other", "invalid setup find manifest"),
        ("find_id", OLDER_ID, "setup find summary or manifest identity mismatch"),
    ],
)
def test_a_setup_find_must_be_the_one_asked_for(
    tmp_path: Path, key: str, value: str, message: str
) -> None:
    found = make_find(tmp_path)
    path = Path(found["folder"]) / "manifest.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), key: value}))
    assert _refusal(tmp_path, found["find_id"]) == ("INVALID_ARTIFACT", message)


def test_results_show_gives_no_reading_when_a_stored_file_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    changed(tmp_path)
    plain = CliRunner().invoke(app, ["results", "show", CHECKED_ID])
    assert (plain.exit_code, plain.stdout) == (1, CHANGED_TEXT)
    machine = CliRunner().invoke(app, ["results", "show", CHECKED_ID, "--json"])
    assert machine.exit_code == 1
    assert json.loads(machine.stdout)["error"]["code"] == "STORED_FILES_CHANGED"


def test_results_show_of_an_unchanged_run_says_it_was_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    fingerprinted(tmp_path)
    machine = CliRunner().invoke(app, ["results", "show", CHECKED_ID, "--json"])
    assert machine.exit_code == 0, machine.output
    assert json.loads(machine.stdout)["runs"][0]["file_check"] == "checked"
    plain = CliRunner().invoke(app, ["results", "show", CHECKED_ID])
    assert plain.exit_code == 0, plain.output
    assert "older run: no file fingerprints" not in plain.stdout


def test_results_show_of_an_older_run_says_first_that_it_was_not_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    older(tmp_path)
    plain = CliRunner().invoke(app, ["results", "show", OLDER_ID])
    assert plain.exit_code == 0, plain.output
    assert plain.stdout.splitlines()[0] == "older run: no file fingerprints"
    machine = CliRunner().invoke(app, ["results", "show", OLDER_ID, "--json"])
    run = json.loads(machine.stdout)["runs"][0]
    assert run["file_check"] == "older run: no file fingerprints"


def test_results_show_of_a_test_id_lists_a_changed_asset_as_not_completed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    changed(tmp_path)
    older(tmp_path)
    for run_id, symbol in ((CHECKED_ID, "SPY"), (OLDER_ID, "QQQ")):
        append_trial(tmp_path, {"run_id": run_id, "test_id": "t9", "symbol": symbol, "labels": []})
    machine = CliRunner().invoke(app, ["results", "show", "t9", "--json"])
    assert machine.exit_code == 0, machine.output
    output = json.loads(machine.stdout)
    assert [run["run_id"] for run in output["runs"]] == [OLDER_ID]
    assert output["failed"] == [
        {
            "symbol": "SPY",
            "run_id": CHECKED_ID,
            "trial_index": 1,
            "reason": "stored files changed",
        }
    ]
    plain = CliRunner().invoke(app, ["results", "show", "t9"])
    assert "Not completed: SPY: stored files changed" in plain.stdout.splitlines()


def test_results_cite_refuses_a_changed_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    changed(tmp_path)
    result = CliRunner().invoke(app, ["results", "cite", CHECKED_ID, "oos_sharpe"])
    assert (result.exit_code, result.stdout) == (1, CHANGED_TEXT)
