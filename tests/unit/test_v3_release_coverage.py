"""Focused release coverage for Workstation v3 job-list and run-projection contracts."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from alpha_cli import run_projection
from alpha_cli.main import app


def test_project_cli_plain_and_error_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    runner = CliRunner()
    empty_jobs = runner.invoke(app, ["project", "job-list"])
    empty_jobs_json = runner.invoke(app, ["project", "job-list", "--json"])
    assert "no development jobs" in empty_jobs.output
    assert json.loads(empty_jobs_json.output) == []


def test_legacy_rule_fold_projection_is_typed_and_skips_malformed_entries(
    tmp_path: Path,
) -> None:
    manifest: dict[str, object] = {
        "folds": [
            {
                "index": 3,
                "train_start": datetime(2025, 1, 1, tzinfo=UTC).timestamp(),
                "train_end": datetime(2025, 3, 31, tzinfo=UTC).timestamp(),
                "test_start": datetime(2025, 4, 1, tzinfo=UTC).timestamp(),
                "test_end": datetime(2025, 4, 30, tzinfo=UTC).timestamp(),
            },
            "not-an-object",
            {"index": "invalid", "train_start": "missing required boundaries"},
        ]
    }

    assert run_projection._folds(tmp_path, manifest, 10) == [
        {
            "fold": 3,
            "semantics": "fixed_rule_evaluation_no_refit",
            "train_start": datetime(2025, 1, 1, tzinfo=UTC).timestamp(),
            "train_end": datetime(2025, 3, 31, tzinfo=UTC).timestamp(),
            "validation_start": None,
            "validation_end": None,
            "test_start": datetime(2025, 4, 1, tzinfo=UTC).timestamp(),
            "test_end": datetime(2025, 4, 30, tzinfo=UTC).timestamp(),
        }
    ]
