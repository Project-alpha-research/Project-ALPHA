"""Bounded, cited run comparison at ``POST /api/runs/compare``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha_web.app import create_app


def _client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    return TestClient(create_app())


def _write_manifest(data_dir: Path, run_id: str, manifest: dict[str, object]) -> None:
    run_dir = data_dir / "runs" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_openapi_publishes_run_comparison_and_no_v3_alias() -> None:
    paths = create_app().openapi()["paths"]

    comparison = paths["/api/runs/compare"]["post"]
    assert comparison["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/RunComparisonRequest"
    )
    assert comparison["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/RunComparisonResponse"
    )
    assert not [path for path in paths if path.startswith("/api/v3")]


def test_run_comparison_of_a_missing_run_is_a_422(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch)

    response = client.post(
        "/api/runs/compare", json={"run_ids": ["1111111111111111", "2222222222222222"]}
    )

    assert response.status_code == 422


def test_run_comparison_is_strict_bounded_and_cited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = "1111111111111111"
    second = "2222222222222222"
    snapshot_hash = "a" * 64
    _write_manifest(
        tmp_path,
        first,
        {
            "command": "backtest_run",
            "symbol": "SPY",
            "snapshot_id": "snap-1",
            "snapshot_hash": snapshot_hash,
            "passed": True,
            "metrics": {"sharpe": 1.25},
        },
    )
    _write_manifest(
        tmp_path,
        second,
        {
            "command": "backtest_run",
            "symbol": "QQQ",
            "snapshot_id": "snap-1",
            "snapshot_hash": snapshot_hash,
            "passed": False,
            "oos_metrics": {"sharpe": 0.75},
        },
    )
    client = _client(tmp_path, monkeypatch)

    response = client.post("/api/runs/compare", json={"run_ids": [first, second]})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["run_ids"] == [first, second]
    assert body["same_snapshot_hash"] is True
    assert [row["run_id"] for row in body["rows"]] == [first, second]
    assert body["rows"][0]["metrics"] == [
        {
            "name": "sharpe",
            "value": 1.25,
            "unit": "ratio",
            "source_artifact": "manifest.json",
            "source_field": "metrics.sharpe",
        }
    ]

    rejected_payloads = (
        {"run_ids": [first]},
        {"run_ids": [first, first]},
        {"run_ids": [first, second], "raw_sql": "select *"},
        {"run_ids": [first, "NOT-A-RUN-ID"]},
        {"run_ids": [f"{index:016x}" for index in range(9)]},
    )
    for payload in rejected_payloads:
        assert client.post("/api/runs/compare", json=payload).status_code == 422
