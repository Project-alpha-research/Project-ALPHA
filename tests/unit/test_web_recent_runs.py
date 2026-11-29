"""`/api/recent-runs` relays stored run facts and a thinned equity curve."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest
from fastapi.testclient import TestClient

from alpha_web import _recent_runs
from alpha_web.app import create_app


def _run(home: Path, run_id: str, *, sharpe: float, word: str, mtime: float, bars: int) -> None:
    folder = home / "runs" / run_id
    folder.mkdir(parents=True)
    manifest = {
        "command": "validate",
        "metadata": {"symbol": "SPY"},
        "oos_metrics": {"sharpe": sharpe},
        "reading": {"evidence": {"word": word}, "counts": {"family_trials": 4}},
    }
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    start = datetime(2020, 1, 1, tzinfo=UTC)
    frame = pl.DataFrame(
        {
            "ts": [start + timedelta(days=i) for i in range(bars)],
            "equity": [1.0 + i for i in range(bars)],
        }
    )
    frame.write_parquet(folder / "equity_curve.parquet")
    os.utime(folder / "manifest.json", (mtime, mtime))


def _client(home: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(home))
    return TestClient(create_app())


def test_recent_runs_are_newest_first_with_stored_facts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(tmp_path, "a" * 16, sharpe=0.5, word="some evidence", mtime=1_000, bars=200)
    _run(tmp_path, "b" * 16, sharpe=-0.2, word="too little to read", mtime=2_000, bars=10)
    body = _client(tmp_path, monkeypatch).get("/api/recent-runs?limit=10").json()
    assert body["total"] == 2
    first, second = body["items"]
    assert first["run_id"] == "b" * 16 and first["oos_sharpe"] == -0.2
    assert first["evidence"] == "too little to read" and first["tries"] == 4
    assert first["symbol"] == "SPY" and first["spark"] == [float(1 + i) for i in range(10)]
    assert len(second["spark"]) == _recent_runs.SPARK_POINTS
    assert second["spark"][0] == 1.0 and second["spark"][-1] == 200.0


def test_recent_runs_can_skip_the_sparkline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(tmp_path, "c" * 16, sharpe=0.1, word="some evidence", mtime=1_000, bars=5)
    body = _client(tmp_path, monkeypatch).get("/api/recent-runs?spark=false").json()
    assert body["items"][0]["spark"] == []


def _old_run(home: Path, run_id: str, metrics: object) -> None:
    folder = home / "runs" / run_id
    folder.mkdir(parents=True)
    manifest = {"command": "validate", "metadata": {"symbol": "SPY"}, "oos_metrics": metrics}
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    os.utime(folder / "manifest.json", (500, 500))


def test_an_older_run_gets_its_reading_word_from_the_report_function(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from alpha_cli.spine.reading import build_reading, reading_word

    metrics = {"sharpe": 0.4, "max_drawdown": -0.1, "risk_of_ruin": 0.0}
    _old_run(tmp_path, "d" * 16, metrics)
    manifest = {"command": "validate", "metadata": {"symbol": "SPY"}, "oos_metrics": metrics}
    item = _client(tmp_path, monkeypatch).get("/api/recent-runs").json()["items"][0]
    assert item["evidence"] == reading_word(build_reading(manifest))
    assert item["evidence"] is not None


def test_a_run_without_numbers_has_no_word_so_the_table_links_to_the_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "runs" / ("e" * 16)
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(
        json.dumps({"command": "validate", "metadata": {"symbol": "SPY"}}), encoding="utf-8"
    )
    item = _client(tmp_path, monkeypatch).get("/api/recent-runs").json()["items"][0]
    assert item["evidence"] is None


def test_an_unreadable_run_is_counted_as_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    good, bad = tmp_path / "good", tmp_path / "bad"
    for home in (good, bad):
        _run(home, "1" * 16, sharpe=0.3, word="some evidence", mtime=1_000, bars=5)
        _run(home, "2" * 16, sharpe=0.1, word="some evidence", mtime=2_000, bars=5)
    # The index still lists the run, but its stored equity curve cannot be read as numbers.
    pl.DataFrame(
        {"ts": [datetime(2020, 1, 1, tzinfo=UTC)], "equity": ["not a number"]}
    ).write_parquet(bad / "runs" / ("2" * 16) / "equity_curve.parquet")
    body = _client(good, monkeypatch).get("/api/recent-runs").json()
    assert body["skipped"] == 0 and len(body["items"]) == 2
    body = _client(bad, monkeypatch).get("/api/recent-runs").json()
    assert body["total"] == 2 and body["skipped"] == 1
    assert [item["run_id"] for item in body["items"]] == ["1" * 16]
