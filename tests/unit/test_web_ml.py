"""Safe, bounded projections for the isolated ML worker boundary."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, cast

import polars as pl
import pytest
from fastapi.exceptions import ResponseValidationError
from fastapi.testclient import TestClient

from alpha_cli.artifact_contract import artifact_contract
from alpha_cli.durable_lease import DEFAULT_TERMINATE_GRACE_SECONDS
from alpha_cli.job_store import JobStore
from alpha_cli.ml_contract import SUPPORTED_CONTRACT_SCHEMA_VERSIONS
from alpha_web import (
    _catalog,
    _ml,
    _ml_exchanges,
    _ml_experiment_list,
    _ml_experiment_preflight,
    _ml_job_process,
    _ml_job_runner,
    _ml_json,
    _ml_service_status,
)
from alpha_web.api import ml as ml_api
from alpha_web.app import create_app

EXCHANGE_ID = "a" * 32
INPUT_ID = "b" * 32


def _request() -> dict[str, Any]:
    universe = [f"S{index:02d}" for index in range(20)]
    return {
        "schema_version": 1,
        "snapshot_hash": "c" * 64,
        "universe": universe,
        "universe_membership": "current_membership",
        "survivorship_warning": "Current membership is survivorship-biased.",
        "feature_recipe": {"name": "alpha158", "version": 1, "parameters": {}},
        "label_recipe": {
            "name": "next_session_open_to_open",
            "decision": "close_t",
            "fill": "open_t_plus_1",
            "horizon_sessions": 1,
        },
        "model": {"name": "lightgbm", "parameters": {"num_leaves": 31}},
        "portfolio": {
            "selection": "top_quintile",
            "weighting": "equal",
            "long_only": True,
        },
        "costs": {"fee_bps": 1.0, "slippage_bps": 2.0},
        "folds": [
            {
                "fold": 0,
                "train_start": "2023-01-02T21:00:00+00:00",
                "train_end": "2024-05-19T21:00:00+00:00",
                "validation_start": "2024-05-25T21:00:00+00:00",
                "validation_end": "2024-09-21T21:00:00+00:00",
                "test_start": "2024-09-27T21:00:00+00:00",
                "test_end": "2025-01-26T21:00:00+00:00",
            }
        ],
        "purge_sessions": 5,
        "embargo_sessions": 5,
        "seed": 7,
        "worker_lock_hash": "d" * 64,
        "panel": {"path": "panel.parquet", "sha256": "e" * 64, "rows": 15120},
        "config_hash": "f" * 64,
    }


def _diagnostics() -> dict[str, Any]:
    return {
        "authority": "qlib_diagnostic_only",
        "versions": {"worker": "1.0.0", "pyqlib": "0.9.7", "lightgbm": "4.6.0"},
        "feature_recipe": {
            "name": "Alpha158-style",
            "feature_count": 158,
            "names": ["KMID", "KLEN"],
            "vwap_source": "causal_typical_price_proxy_not_vendor_vwap",
        },
        "label_recipe": {
            "name": "next_session_open_to_open",
            "definition": "open[target+1] / open[target] - 1",
            "decision": "close_t",
            "entry": "open_t_plus_1",
        },
        "score_distribution": {
            "min": -1.0,
            "max": 1.0,
            "mean": 0.0,
            "std": 0.5,
            "q05": -0.8,
            "q25": -0.25,
            "q50": 0.0,
            "q75": 0.25,
            "q95": 0.8,
        },
        "folds": [
            {
                "fold": 0,
                "fit_count": 1,
                "train_rows": 10000,
                "validation_rows": 2400,
                "test_rows": 2500,
                "best_iteration": 42,
                "model_hash": "1" * 64,
                "normalization": {
                    "method": "train_only_median_then_zscore",
                    "statistics_hash": "2" * 64,
                    "all_missing_train_features": 0,
                },
                "training_history": {
                    "train": {"l2": [0.3, 0.2, 0.1]},
                    "valid": {"l2": [0.4, 0.3, 0.25]},
                },
                "boundaries": _request()["folds"][0] | {},
            }
        ],
        "feature_importance": [
            {"feature": "KMID", "mean_gain": 10.0, "mean_split_count": 4.0},
            {"feature": "KLEN", "mean_gain": 5.0, "mean_split_count": 2.0},
        ],
        "signal_analysis": {
            "authority": "qlib_diagnostic_only",
            "ic": {
                "mean": 0.05,
                "rank_mean": 0.07,
                "by_target": [
                    {
                        "target_ts": "2024-09-27T21:00:00+00:00",
                        "ic": 0.04,
                        "rank_ic": 0.06,
                        "sample_count": 20,
                    },
                    {
                        "target_ts": "2024-09-28T21:00:00+00:00",
                        "ic": 0.05,
                        "rank_ic": 0.08,
                        "sample_count": 20,
                    },
                ],
            },
            "quantile_returns": [
                {"quantile": index, "mean_return": index / 1000, "observations": 100}
                for index in range(1, 6)
            ],
            "portfolio": {
                "selection": "long_only_top_quintile_equal_weight",
                "declared_costs": {"fee_bps": 1.0, "slippage_bps": 2.0},
                "periods": 2,
                "gross_total_return": 0.03,
                "costed_total_return": 0.02,
                "benchmark_total_return": 0.01,
                "costed_excess_total_return": 0.01,
                "mean_turnover": 0.8,
                "timeline": [
                    {
                        "target_ts": f"2024-09-{27 + index}T21:00:00+00:00",
                        "gross_return": 0.01 + index / 100,
                        "costed_return": 0.009 + index / 100,
                        "benchmark_return": 0.005,
                        "excess_return": 0.004 + index / 100,
                        "turnover": 1.0 - index / 2,
                        "gross_equity": 1.01 + index / 100,
                        "costed_equity": 1.009 + index / 100,
                        "benchmark_equity": 1.005 + index / 100,
                    }
                    for index in range(2)
                ],
            },
        },
        "portfolio_replay": {
            "status": "pending_canonical_alpha_engine_replay",
            "reason": "canonical replay required",
            "selection": _request()["portfolio"],
            "costs": _request()["costs"],
        },
        "counterfactual_refit": False,
        "label": "OOS prediction contract validated — canonical ALPHA replay pending",
    }


def _write_exchange(data_dir: Path) -> Path:
    exchange = data_dir / "control" / "ml" / "exchanges" / EXCHANGE_ID
    exchange.mkdir(parents=True)
    request = _request()
    (exchange / "request.json").write_text(json.dumps(request), encoding="utf-8")
    result = {
        "schema_version": 1,
        "status": "succeeded",
        "request_sha256": hashlib.sha256((exchange / "request.json").read_bytes()).hexdigest(),
        "snapshot_hash": request["snapshot_hash"],
        "config_hash": request["config_hash"],
        "worker_lock_hash": request["worker_lock_hash"],
        "seed": request["seed"],
        "worker": {"kind": "qlib", "implementation_version": "1.0.0"},
        "predictions": {"path": "predictions.parquet", "sha256": "3" * 64, "rows": 2500},
        "diagnostics": _diagnostics(),
        "diagnostic_only": True,
        "counterfactual_refit": False,
    }
    (exchange / "result.json").write_text(json.dumps(result), encoding="utf-8")
    return exchange


@pytest.fixture
def ml_response_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, Path]:
    exchange = _write_exchange(tmp_path)
    monkeypatch.setattr(ml_api, "data_dir", lambda: tmp_path)

    def run_json(args: list[str], **kwargs: object) -> dict[str, Any]:
        del kwargs
        request = json.loads((exchange / "request.json").read_text())
        membership_status = (
            "declared_unverified"
            if request["universe_membership"] == "point_in_time"
            else "current_membership_warning"
        )
        if args[:2] == ["ml", "import"]:
            return {"status": "validated", "membership_status": membership_status}
        diagnostics = json.loads((exchange / "result.json").read_text())["diagnostics"]
        return {
            # Mirrors `ml evaluate`: the evaluation keeps the request's contract version.
            "schema_version": request["schema_version"],
            "authority": "diagnostic_only",
            "rows": 2500,
            "symbols": 20,
            "targets": 125,
            "folds": [0],
            "score": {"min": -1.0, "max": 1.0, "mean": 0.0, "std": 0.5},
            "config_hash": "f" * 64,
            "worker_lock_hash": "d" * 64,
            "counterfactual_refit": False,
            "diagnostics": diagnostics,
            "label": (
                "OOS predictions validated; point_in_time membership is declared but unverified"
                if membership_status == "declared_unverified"
                else "OOS prediction contract validated — canonical ALPHA replay pending"
            ),
            "next_required_step": "inspection only",
            "membership_status": membership_status,
        }

    monkeypatch.setattr(_ml_exchanges, "_run_json", run_json)
    return TestClient(create_app()), exchange


@pytest.mark.parametrize(
    "schema_version,model,fit_count",
    [(1, "lightgbm", 1), (2, "rank_ensemble_v1", 2)]
    + [
        (3, model, 6 if model == "double_ensemble" else 1)
        for model in ("lightgbm", "linear", "catboost", "xgboost", "double_ensemble")
    ],
)
@pytest.mark.parametrize("suffix", ["", "/tear-sheet"])
def test_ml_responses_preserve_existing_artifact_versions(
    ml_response_client: tuple[TestClient, Path],
    schema_version: int,
    model: str,
    fit_count: int,
    suffix: str,
) -> None:
    client, exchange = ml_response_client
    request = json.loads((exchange / "request.json").read_text())
    request["schema_version"] = schema_version
    request["model"]["name"] = model
    (exchange / "request.json").write_text(json.dumps(request))
    result = json.loads((exchange / "result.json").read_text())
    result["diagnostics"]["folds"][0]["fit_count"] = fit_count
    (exchange / "result.json").write_text(json.dumps(result))

    response = client.get(f"/api/ml/exchanges/{EXCHANGE_ID}{suffix}")

    assert response.status_code == 200
    if not suffix:
        expected = _ml_exchanges.exchange_detail(EXCHANGE_ID, data_dir=exchange.parents[3])
        assert response.json() == expected
        assert response.json()["contract"]["schema_version"] == schema_version
        assert response.json()["contract"]["model"]["name"] == model
    else:
        expected = _ml.exchange_tearsheet(
            EXCHANGE_ID,
            data_dir=exchange.parents[3],
            feature_limit=50,
            timeline_limit=500,
            timeline_offset=0,
            history_limit=200,
        )
        assert response.json() == expected
        assert response.json()["folds"][0]["fit_count"] == fit_count
        assert len(response.json()["ic"]["by_target"]) == 2
        assert len(response.json()["portfolio"]["timeline"]) == 2


@pytest.mark.parametrize("schema_version", sorted(SUPPORTED_CONTRACT_SCHEMA_VERSIONS))
def test_ml_evaluation_preserves_every_supported_contract_version(
    ml_response_client: tuple[TestClient, Path], schema_version: int
) -> None:
    client, exchange = ml_response_client
    request = json.loads((exchange / "request.json").read_text())
    request["schema_version"] = schema_version
    (exchange / "request.json").write_text(json.dumps(request))

    response = client.get(f"/api/ml/exchanges/{EXCHANGE_ID}/evaluation")

    assert response.status_code == 200
    assert response.json()["schema_version"] == schema_version
    assert response.json()["authority"] == "diagnostic_only"


def test_ml_evaluation_rejects_an_unsupported_contract_version(
    ml_response_client: tuple[TestClient, Path],
) -> None:
    client, exchange = ml_response_client
    request = json.loads((exchange / "request.json").read_text())
    request["schema_version"] = max(SUPPORTED_CONTRACT_SCHEMA_VERSIONS) + 1
    (exchange / "request.json").write_text(json.dumps(request))

    with pytest.raises(ResponseValidationError) as error:
        client.get(f"/api/ml/exchanges/{EXCHANGE_ID}/evaluation")

    assert any(
        item["type"] == "literal_error" and item["loc"][:2] == ("response", "schema_version")
        for item in error.value.errors()
    ), error.value.errors()


@pytest.mark.parametrize(
    "field,value,suffix,location,error_type",
    [
        ("schema_version", 4, "", ("response", "contract"), "literal_error"),
        ("model", "unsupported_model", "", ("model", "name"), "literal_error"),
        ("fit_count", 0, "/tear-sheet", ("response", "folds", 0, "fit_count"), "literal_error"),
        ("fit_count", 7, "/tear-sheet", ("response", "folds", 0, "fit_count"), "literal_error"),
    ],
)
def test_ml_responses_reject_unsupported_artifact_values(
    ml_response_client: tuple[TestClient, Path],
    field: str,
    value: int | str,
    suffix: str,
    location: tuple[str | int, ...],
    error_type: str,
) -> None:
    client, exchange = ml_response_client
    filename = "result.json" if field == "fit_count" else "request.json"
    payload = json.loads((exchange / filename).read_text())
    if field == "fit_count":
        payload["diagnostics"]["folds"][0][field] = value
    elif field == "model":
        payload["model"]["name"] = value
    else:
        payload[field] = value
    (exchange / filename).write_text(json.dumps(payload))

    with pytest.raises(ResponseValidationError) as error:
        client.get(f"/api/ml/exchanges/{EXCHANGE_ID}{suffix}")

    assert any(
        item["type"] == error_type
        and (
            item["loc"][: len(location)] == location
            if field == "schema_version"
            else item["loc"][-len(location) :] == location
        )
        for item in error.value.errors()
    ), error.value.errors()


def test_ml_contract_openapi_pairs_schema_version_with_model() -> None:
    schemas = create_app().openapi()["components"]["schemas"]
    contract = schemas["MlExperimentContract"]

    # Numeric wire tags must stay numeric in generated clients. OpenAPI's
    # discriminator mapping is string-valued, so expose the exact numeric
    # variant schemas without that metadata.
    assert "discriminator" not in contract
    assert {item["$ref"] for item in contract["anyOf"]} == {
        "#/components/schemas/MlExperimentContractV1",
        "#/components/schemas/MlExperimentContractV2",
        "#/components/schemas/MlExperimentContractV3",
    }
    expected = {
        "MlExperimentContractV1": (1, "MlLightgbmModelRecipe", "lightgbm"),
        "MlExperimentContractV2": (2, "MlRankEnsembleV1ModelRecipe", "rank_ensemble_v1"),
    }
    v3 = schemas["MlExperimentContractV3"]
    assert v3["properties"]["schema_version"]["const"] == 3
    assert v3["properties"]["model"]["$ref"] == "#/components/schemas/MlTabularModelRecipe"
    assert schemas["MlTabularModelRecipe"]["properties"]["name"]["enum"] == [
        "lightgbm",
        "linear",
        "catboost",
        "xgboost",
        "double_ensemble",
    ]
    for name, (version, model_schema, model_name) in expected.items():
        variant = schemas[name]
        assert variant["properties"]["schema_version"]["const"] == version
        model_ref = variant["properties"]["model"]["$ref"]
        assert model_ref == f"#/components/schemas/{model_schema}"
        assert schemas[model_schema]["properties"]["name"]["const"] == model_name


@pytest.mark.parametrize(
    "schema_version,model",
    [(1, "rank_ensemble_v1"), (2, "lightgbm")],
)
def test_exchange_detail_rejects_model_incompatible_with_schema_for_prepared_exchange(
    ml_response_client: tuple[TestClient, Path], schema_version: int, model: str
) -> None:
    client, exchange = ml_response_client
    request = json.loads((exchange / "request.json").read_text())
    request["schema_version"] = schema_version
    request["model"]["name"] = model
    (exchange / "request.json").write_text(json.dumps(request))
    (exchange / "result.json").unlink()

    with pytest.raises(ResponseValidationError):
        client.get(f"/api/ml/exchanges/{EXCHANGE_ID}")


def test_exchange_projection_omits_raw_paths_and_bounds_diagnostics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_exchange(tmp_path)
    monkeypatch.setattr(
        _ml_exchanges,
        "_run_json",
        lambda args, **kwargs: (
            {"status": "validated", "membership_status": "current_membership_warning"}
            if args[:2] == ["ml", "import"]
            else {
                "diagnostics": _diagnostics(),
                "label": _diagnostics()["label"],
                "membership_status": "current_membership_warning",
            }
        ),
    )

    detail = _ml_exchanges.exchange_detail(EXCHANGE_ID, data_dir=tmp_path)
    tear = _ml.exchange_tearsheet(
        EXCHANGE_ID,
        data_dir=tmp_path,
        feature_limit=1,
        timeline_limit=1,
        timeline_offset=1,
        history_limit=2,
    )

    assert detail["status"] == "trained"
    assert detail["membership_status"] == "current_membership_warning"
    assert detail["result"]["membership_status"] == "current_membership_warning"
    assert detail["contract"]["panel_rows"] == 15120
    assert "path" not in json.dumps(detail).lower()
    assert len(tear["feature_importance"]) == 1
    assert tear["membership_status"] == "current_membership_warning"
    assert tear["feature_importance_truncated"] is True
    assert tear["ic"]["by_target"][0]["target_ts"].startswith("2024-09-28")
    assert tear["portfolio"]["timeline"][0]["target_ts"].startswith("2024-09-28")
    assert tear["timeline_has_more"] is False
    assert tear["folds"][0]["training_history"]["train"]["l2"] == [0.3, 0.1]


def test_legacy_point_in_time_web_inspection_is_explicit_and_read_only(
    ml_response_client: tuple[TestClient, Path],
) -> None:
    client, exchange = ml_response_client
    request_path = exchange / "request.json"
    request = json.loads(request_path.read_text())
    request["universe_membership"] = "point_in_time"
    request["survivorship_warning"] = None
    request_path.write_text(json.dumps(request), encoding="utf-8")
    watched = ("request.json", "result.json")
    hashes_before = {
        name: hashlib.sha256((exchange / name).read_bytes()).hexdigest() for name in watched
    }

    detail = client.get(f"/api/ml/exchanges/{EXCHANGE_ID}")
    result = client.get(f"/api/ml/exchanges/{EXCHANGE_ID}/result")
    evaluation = client.get(f"/api/ml/exchanges/{EXCHANGE_ID}/evaluation")
    tear = client.get(f"/api/ml/exchanges/{EXCHANGE_ID}/tear-sheet")

    assert (
        detail.status_code
        == result.status_code
        == evaluation.status_code
        == tear.status_code
        == 200
    )
    assert detail.json()["result"]["status"] == "succeeded"
    assert detail.json()["result"]["membership_status"] == "declared_unverified"
    assert result.json()["membership_status"] == "declared_unverified"
    assert evaluation.json()["membership_status"] == "declared_unverified"
    assert "declared but unverified" in evaluation.json()["label"]
    assert tear.json()["membership_status"] == "declared_unverified"
    assert "declared but unverified" in tear.json()["label"]
    assert detail.json()["membership_status"] == "declared_unverified"
    assert client.get("/api/ml/exchanges").json()["items"][0]["membership_status"] == (
        "declared_unverified"
    )
    assert {
        name: hashlib.sha256((exchange / name).read_bytes()).hexdigest() for name in watched
    } == hashes_before


def test_prepared_legacy_point_in_time_web_inspection_is_explicit_and_read_only(
    ml_response_client: tuple[TestClient, Path],
) -> None:
    client, exchange = ml_response_client
    request_path = exchange / "request.json"
    request = json.loads(request_path.read_text())
    request["universe_membership"] = "point_in_time"
    request["survivorship_warning"] = None
    request_path.write_text(json.dumps(request), encoding="utf-8")
    (exchange / "result.json").unlink()
    before = hashlib.sha256(request_path.read_bytes()).hexdigest()

    detail = client.get(f"/api/ml/exchanges/{EXCHANGE_ID}")
    listing = client.get("/api/ml/exchanges")
    tear = client.get(f"/api/ml/exchanges/{EXCHANGE_ID}/tear-sheet")

    assert detail.status_code == listing.status_code == tear.status_code == 200
    assert detail.json()["status"] == "prepared"
    assert detail.json()["membership_status"] == "declared_unverified"
    assert detail.json()["result"] is None
    assert listing.json()["items"][0]["membership_status"] == "declared_unverified"
    assert tear.json()["membership_status"] == "declared_unverified"
    assert "declared but unverified" in tear.json()["label"]
    assert hashlib.sha256(request_path.read_bytes()).hexdigest() == before


def test_frontend_service_status_is_honest_when_panel_producer_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        _ml_service_status,
        "readiness",
        lambda **_: {
            "isolation_ready": True,
            "worker_environment_present": True,
            "heavy_job_limit": 1,
            "heavy_job_busy": False,
        },
    )
    monkeypatch.setattr(
        _ml_service_status,
        "_heavy_capacity",
        lambda **_: {"busy": False, "active_jobs": [], "limit": 1},
    )
    monkeypatch.setattr(
        _ml_service_status,
        "_catalog_commands",
        lambda **_: [{"id": "ml prepare"}, {"id": "ml train"}],
    )

    status = _ml_service_status.service_status(data_dir=tmp_path)

    assert status["available"] is True
    assert status["worker_ready"] is False
    assert "producer" in str(status["message"])


def test_existing_exchanges_project_to_frontend_ml_experiments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_exchange(tmp_path)
    monkeypatch.setattr(
        _ml_experiment_list,
        "_durable_jobs",
        lambda **_: [
            {
                "kind": "ml_prepare",
                "status": "succeeded",
                "project_id": "project-1",
                "result_run_id": None,
                "request": {"exchange_id": EXCHANGE_ID},
            },
            {
                "kind": "ml_replay",
                "status": "succeeded",
                "project_id": "project-1",
                "result_run_id": "0123456789abcdef",
                "request": {"exchange_id": EXCHANGE_ID},
            },
        ],
    )

    page = _ml_experiment_list.list_experiments(
        data_dir=tmp_path, project_id="project-1", limit=10, offset=0
    )

    item = page["items"][0]
    assert item["experiment_id"] == EXCHANGE_ID
    assert item["universe_size"] == 20
    assert item["aligned_sessions"] == 756
    assert item["metrics"] == {
        "ic": 0.05,
        "rank_ic": 0.07,
        "turnover": 0.8,
        "costed_return": 0.02,
    }
    assert item["replay_run_id"] == "0123456789abcdef"


def test_ml_experiment_preflight_is_server_authoritative_and_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    experiment_id = "ex_" + "a" * 64
    monkeypatch.setattr(
        _ml_experiment_preflight,
        "service_status",
        lambda **_: {
            "worker_ready": True,
            "active_job_id": None,
        },
    )
    monkeypatch.setattr(_ml_experiment_preflight, "_aligned_history_count", lambda **_: 800)
    spec = {
        "experiment_id": experiment_id,
        "snapshot_id": "snapshot-1",
        "universe": [f"S{index:02d}" for index in range(20)],
        "split_policy": {},
        "stage_config": {},
        "costs": {"fee_bps": 1.0, "slippage_bps": 2.0},
        "seeds": {},
    }

    result = _ml_experiment_preflight.experiment_preflight(spec=spec, data_dir=tmp_path)

    assert result["schema_version"] == 1
    assert result["ready"] is True
    assert result["experiment_id"] == experiment_id
    assert result["snapshot_id"] == "snapshot-1"
    assert result["universe_count"] == 20
    assert result["aligned_sessions"] == 800
    assert [check["check_id"] for check in result["checks"]] == [
        "spec",
        "snapshot",
        "worker",
        "universe",
        "aligned_history",
        "active_job",
    ]
    assert all(check["state"] == "pass" for check in result["checks"])


def test_ml_aligned_history_uses_verified_cli_snapshot_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def run_json(args: list[str], **kwargs: object) -> dict[str, object]:
        del kwargs
        calls.append(args)
        offset = 0 if args[2] == "AAA" else 1
        return {"bars": [{"t": float(value)} for value in range(offset, 4)]}

    monkeypatch.setattr(_ml_experiment_preflight, "_run_json", run_json)

    assert (
        _ml_experiment_preflight._aligned_history_count(
            data_dir=tmp_path,
            snapshot_id="snapshot-1",
            universe=["AAA", "BBB"],
        )
        == 3
    )
    assert calls == [
        ["data", "candles", "AAA", "--snapshot", "snapshot-1", "--json"],
        ["data", "candles", "BBB", "--snapshot", "snapshot-1", "--json"],
    ]


def test_ml_experiment_preflight_returns_actionable_blockers_without_launching(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        _ml_experiment_preflight,
        "service_status",
        lambda **_: {"worker_ready": False, "active_job_id": "job-active"},
    )
    result = _ml_experiment_preflight.experiment_preflight(spec={}, data_dir=tmp_path)

    assert result["ready"] is False
    assert result["experiment_id"] is None
    states = {check["check_id"]: check["state"] for check in result["checks"]}
    assert states == {
        "spec": "blocked",
        "snapshot": "blocked",
        "worker": "blocked",
        "universe": "blocked",
        "aligned_history": "blocked",
        "active_job": "blocked",
    }
    assert all(
        check["recovery_action"] for check in result["checks"] if check["state"] == "blocked"
    )


def test_qlib_suite_projects_managed_exchange_and_canonical_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_exchange(tmp_path)
    monkeypatch.setattr(
        _ml_experiment_list,
        "_durable_jobs",
        lambda **_: [
            {
                "kind": "suite:qlib",
                "status": "succeeded",
                "project_id": "project-1",
                "result_run_id": "0123456789abcdef",
                "request": {
                    "action": "qlib",
                    "governance": {"managed_resource_id": EXCHANGE_ID},
                },
            }
        ],
    )

    page = _ml_experiment_list.list_experiments(
        data_dir=tmp_path, project_id="project-1", limit=10, offset=0
    )

    item = page["items"][0]
    assert item["experiment_id"] == EXCHANGE_ID
    assert item["project_id"] == "project-1"
    assert item["replay_run_id"] == "0123456789abcdef"


def test_exchange_ids_and_input_bundles_are_traversal_safe(tmp_path: Path) -> None:
    with pytest.raises(_ml_json.MlNotFoundError, match="invalid exchange_id"):
        _ml_exchanges.exchange_detail("../secret", data_dir=tmp_path)

    input_dir = tmp_path / "control" / "ml" / "inputs" / INPUT_ID
    input_dir.mkdir(parents=True)
    (input_dir / "spec.json").write_text("{}", encoding="utf-8")
    (input_dir / "panel.parquet").write_bytes(b"PAR1")
    assert _ml.input_bundle(INPUT_ID, data_dir=tmp_path)["ready"] is True

    symlink = tmp_path / "control" / "ml" / "inputs" / ("c" * 32)
    symlink.symlink_to(input_dir, target_is_directory=True)
    with pytest.raises(_ml_json.MlNotFoundError, match="regular directory"):
        _ml.input_bundle("c" * 32, data_dir=tmp_path)


def test_exchange_projection_rejects_duplicate_or_nonfinite_control_json(tmp_path: Path) -> None:
    exchange = tmp_path / "control" / "ml" / "exchanges" / EXCHANGE_ID
    exchange.mkdir(parents=True)
    (exchange / "request.json").write_text('{"schema_version":1,"schema_version":2}')
    with pytest.raises(_ml_json.MlError, match="duplicate key"):
        _ml_exchanges.exchange_detail(EXCHANGE_ID, data_dir=tmp_path)

    (exchange / "request.json").write_text('{"schema_version":NaN}')
    with pytest.raises(_ml_json.MlError, match="non-finite"):
        _ml_exchanges.exchange_detail(EXCHANGE_ID, data_dir=tmp_path)


def test_canonical_replay_tearsheet_reads_only_declared_ml_artifacts(tmp_path: Path) -> None:
    run_id = "0123456789abcdef"
    rdir = tmp_path / "runs" / run_id
    rdir.mkdir(parents=True)
    manifest = {
        "schema_version": 3,
        "run_id": run_id,
        "run_identity_version": 3,
        "artifact_contract_version": 3,
        "execution_fingerprint": "1" * 64,
        "strategy_fingerprint": None,
        "source_fingerprint": "2" * 64,
        "command": "ml_replay",
        "authority": "alpha_canonical_execution_and_validation",
        "label": "OOS replay validated — model not recomputed under counterfactual",
        "config_hash": "f" * 64,
        "snapshot_hash": "c" * 64,
        "worker_lock_hash": "d" * 64,
        "universe": [f"S{index:02d}" for index in range(20)],
        "universe_membership": "point_in_time",
        "survivorship_warning": None,
        "metrics": {"total_return": 0.02, "sharpe": 1.1},
        "validation": {"promotion_eligible": False, "counterfactual_refit": False},
    }
    pl.DataFrame(
        {
            "fold": [0, 0],
            "target_ts": [
                "2024-09-27T21:00:00+00:00",
                "2024-09-28T21:00:00+00:00",
            ],
            "exit_ts": [
                "2024-09-28T21:00:00+00:00",
                "2024-09-29T21:00:00+00:00",
            ],
            "gross_return": [0.01, 0.02],
            "net_return": [0.009, 0.019],
            "benchmark_return": [0.005, 0.006],
            "excess_return": [0.004, 0.013],
            "turnover": [1.0, 0.5],
            "fees": [10.0, 5.0],
            "slippage_cost": [20.0, 10.0],
        }
    ).with_columns(
        pl.col("target_ts").str.to_datetime(time_zone="UTC"),
        pl.col("exit_ts").str.to_datetime(time_zone="UTC"),
    ).write_parquet(rdir / "ml_periods.parquet")
    pl.DataFrame(
        {
            "fold": [0],
            "train_start": ["2023-01-02T21:00:00+00:00"],
            "train_end": ["2024-05-19T21:00:00+00:00"],
            "validation_start": ["2024-05-25T21:00:00+00:00"],
            "validation_end": ["2024-09-21T21:00:00+00:00"],
            "test_start": ["2024-09-27T21:00:00+00:00"],
            "test_end": ["2025-01-26T21:00:00+00:00"],
        }
    ).with_columns(
        [
            pl.col(name).str.to_datetime(time_zone="UTC")
            for name in (
                "train_start",
                "train_end",
                "validation_start",
                "validation_end",
                "test_start",
                "test_end",
            )
        ]
    ).write_parquet(rdir / "folds.parquet")
    pl.DataFrame({"selected": [True, False, True]}).write_parquet(rdir / "ml_signals.parquet")
    pl.DataFrame({"score": [0.1, 0.2, 0.3]}).write_parquet(rdir / "ml_predictions.parquet")
    manifest["artifacts"] = artifact_contract(rdir)
    artifacts = cast(dict[str, dict[str, object]], manifest["artifacts"])
    (rdir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    body = _ml.replay_tearsheet(run_id, data_dir=tmp_path, limit=1, offset=1)

    assert body["authority"] == "alpha_canonical_execution_and_validation"
    assert body["promotion_eligible"] is False
    assert body["selected_signals"] == 2
    assert body["periods"][0]["net_return"] == 0.019
    assert body["periods_total"] == 2
    assert (
        body["artifact_provenance"]["ml_periods.parquet"]
        == artifacts["ml_periods.parquet"]["sha256"]
    )


def test_launch_action_journals_safe_ids_not_internal_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    input_dir = tmp_path / "control" / "ml" / "inputs" / INPUT_ID
    input_dir.mkdir(parents=True)
    (input_dir / "spec.json").write_text("{}", encoding="utf-8")
    (input_dir / "panel.parquet").write_bytes(b"PAR1")
    worker = tmp_path / "worker"
    worker.mkdir()
    (worker / "pyproject.toml").write_text("[project]\nname='worker'\n", encoding="utf-8")
    (worker / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    calls: list[list[str]] = []

    def fake_json(args: list[str], *, data_dir: Path) -> object:
        del data_dir
        calls.append(args)
        if args[:2] == ["project", "job-list"]:
            return []
        if args[:2] == ["project", "job-create"]:
            return {"job_id": "00000000-0000-4000-8000-000000000001", "status": "queued"}
        return {"job_id": "00000000-0000-4000-8000-000000000001", "status": args[3]}

    monkeypatch.setattr(_ml_job_process, "_run_json", fake_json)
    monkeypatch.setattr(_ml, "_worker_project", lambda: worker)
    monkeypatch.setattr(_ml, "_start_job", lambda *args, **kwargs: None)

    accepted = _ml.launch_action(
        "prepare",
        data_dir=tmp_path,
        input_bundle_id=INPUT_ID,
        exchange_id=EXCHANGE_ID,
        project_id=None,
        experiment_id=None,
    )

    assert accepted["job_id"].endswith("0001")
    created = next(args for args in calls if args[:2] == ["project", "job-create"])
    request = json.loads(created[created.index("--request-json") + 1])
    assert request == {
        "action": "prepare",
        "exchange_id": EXCHANGE_ID,
        "input_bundle_id": INPUT_ID,
    }
    assert str(tmp_path) not in json.dumps(request)
    assert accepted["exchange_id"] == EXCHANGE_ID


def test_completed_worker_job_records_progress_before_terminal_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(
        _ml_job_runner,
        "_run_process",
        lambda *args, **kwargs: (
            0,
            '{"status":"validated","rows":20,"config_hash":"' + "a" * 64 + '"}\n',
            "",
        ),
    )

    def journal(args: list[str], **kwargs: object) -> dict[str, object]:
        del kwargs
        calls.append(args)
        return {"status": "ok"}

    monkeypatch.setattr(_ml_job_runner, "_journal", journal)

    _ml_job_runner._execute_job(
        "00000000-0000-4000-8000-000000000001",
        "import",
        ["ml", "import", "/internal/exchange", "--json"],
        data_dir=tmp_path,
        timeout_seconds=600,
    )

    assert calls[0][1:4] == ["job-event", "00000000-0000-4000-8000-000000000001", "progress"]
    assert calls[1][1:5] == [
        "job-status",
        "00000000-0000-4000-8000-000000000001",
        "succeeded",
        "--json",
    ]


def test_silent_ml_child_heartbeats_and_heartbeat_failure_aborts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = "55555555-5555-4555-8555-555555555555"
    calls: list[list[str]] = []

    def journal(args: list[str], **kwargs: object) -> dict[str, object]:
        del kwargs
        calls.append(args)
        if args[1:4] == ["job-event", job_id, "heartbeat"]:
            return {"job_id": job_id, "cancel_requested": False}
        return {"status": "ok"}

    monkeypatch.setattr(_ml_job_runner, "_journal", journal)
    monkeypatch.setattr(_ml_job_process, "_journal", journal)
    monkeypatch.setattr(_ml_job_process, "_DURABLE_HEARTBEAT_INTERVAL_S", 0.02)
    monkeypatch.setattr(
        _ml_job_process,
        "_command",
        lambda args: [
            sys.executable,
            "-c",
            'import time; time.sleep(0.15); print(\'{"status":"validated","rows":20}\')',
        ],
    )

    _ml_job_runner._execute_job(
        job_id, "import", ["ml", "import"], data_dir=tmp_path, timeout_seconds=2
    )

    heartbeats = [args for args in calls if args[1:4] == ["job-event", job_id, "heartbeat"]]
    assert len(heartbeats) >= 2
    assert calls[-2][3] == "progress"
    assert calls[-1][3] == "succeeded"

    calls.clear()

    def failing_journal(args: list[str], **kwargs: object) -> dict[str, object]:
        del kwargs
        calls.append(args)
        if args[1:4] == ["job-event", job_id, "heartbeat"]:
            raise RuntimeError("heartbeat CLI unavailable")
        if args[1] == "job-cancel-requested":
            return {"status": "running", "cancel_requested": False}
        return {"status": "ok"}

    monkeypatch.setattr(_ml_job_runner, "_journal", failing_journal)
    monkeypatch.setattr(_ml_job_process, "_journal", failing_journal)
    monkeypatch.setattr(
        _ml_job_process,
        "_command",
        lambda args: [sys.executable, "-c", "import time; time.sleep(30)"],
    )
    started = time.monotonic()

    _ml_job_runner._execute_job(
        job_id, "train", ["ml", "train"], data_dir=tmp_path, timeout_seconds=60
    )

    assert time.monotonic() - started < 2
    failed = [args for args in calls if args[1:4] == ["job-status", job_id, "failed"]]
    assert len(failed) == 1
    assert not any(args[1:4] == ["job-status", job_id, "succeeded"] for args in calls)


@pytest.mark.parametrize("journal_startup_delay", [0.0, 2.6])
def test_silent_ml_child_honours_audited_cancellation_and_releases_capacity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, journal_startup_delay: float
) -> None:
    job_id = "88888888-8888-4888-8888-888888888888"
    store = JobStore(tmp_path)
    store.create_job(kind="ml_train", request={"test": "cancel"}, job_id=job_id)
    store.set_job_status(job_id, "running")
    monkeypatch.setattr(_ml_job_process, "_DURABLE_HEARTBEAT_INTERVAL_S", 0.03)
    journal_command = _catalog._command
    monkeypatch.setattr(
        _catalog,
        "_command",
        lambda args: [
            sys.executable,
            "-c",
            "import os,sys,time; time.sleep(float(sys.argv[1])); "
            "os.execvp(sys.argv[2], sys.argv[2:])",
            str(journal_startup_delay),
            *journal_command(args),
        ],
    )
    heartbeat_started = threading.Event()
    renew_heartbeat = _ml_job_process._renew_job_heartbeat

    def observed_heartbeat(job_id: str, *, data_dir: Path) -> bool:
        heartbeat_started.set()
        return renew_heartbeat(job_id, data_dir=data_dir)

    monkeypatch.setattr(_ml_job_process, "_renew_job_heartbeat", observed_heartbeat)
    monkeypatch.setattr(
        _ml_job_process,
        "_command",
        lambda args: [sys.executable, "-c", "import time; time.sleep(30)"],
    )
    worker = threading.Thread(
        target=_ml_job_runner._execute_job,
        args=(job_id, "train", ["ml", "train"]),
        kwargs={"data_dir": tmp_path, "timeout_seconds": 60},
    )
    worker.start()
    # An in-flight heartbeat can precede the request: allow it, the observing
    # heartbeat, and the terminal journal call, each with its unchanged RPC limit.
    # Cleanup permits TERM, KILL, and leader reap, each with the existing grace;
    # uncertain terminal writes allow read, one retry, and a verifying read.
    completion_budget = (
        3 * _ml_job_process._DURABLE_HEARTBEAT_TIMEOUT_S
        + 3 * DEFAULT_TERMINATE_GRACE_SECONDS
        + _ml_job_process._DURABLE_HEARTBEAT_INTERVAL_S
        + 3 * _ml_job_process._DURABLE_TERMINAL_RECOVERY_TIMEOUT_S
    )
    try:
        assert heartbeat_started.wait(timeout=5), "ML lease never started"
        assert worker.is_alive()
        store.request_job_cancellation(job_id, actor="owner", reason="stop test worker")
        worker.join(timeout=completion_budget)
        assert not worker.is_alive(), "cancelled ML process was not reaped"
    finally:
        # A failing assertion must not tear down the store/patches under a live
        # worker. The test child naturally exits after 30s; execution is capped at 60s.
        worker.join(timeout=61)
    assert not worker.is_alive(), "ML worker leaked past its execution timeout"
    row = store.get_job(job_id)
    assert row["status"] == "cancelled"
    assert store.heavyweight_job_capacity()["active_count"] == 0
    terminal_events = cast(list[dict[str, Any]], row["events"])
    transitions = [
        event["payload"].get("to") for event in terminal_events if event["event_type"] == "status"
    ]
    assert transitions[-1] == "cancelled"
    assert "failed" not in transitions
    assert "succeeded" not in transitions
    terminal_sequence = row["last_sequence"]
    time.sleep(0.1)
    assert store.get_job(job_id)["last_sequence"] == terminal_sequence


@pytest.mark.parametrize("cancel_requested", [True, False])
def test_lost_heartbeat_response_reconciles_audited_cancellation_after_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cancel_requested: bool
) -> None:
    job_id = "77777777-7777-4777-8777-777777777777"
    store = JobStore(tmp_path)
    store.create_job(kind="ml_train", request={"test": "lost heartbeat"}, job_id=job_id)
    store.set_job_status(job_id, "running")
    children: list[subprocess.Popen[str]] = []
    popen = subprocess.Popen

    def spawn(*args: Any, **kwargs: Any) -> subprocess.Popen[str]:
        child = popen(*args, **kwargs)
        children.append(child)
        return child

    def lost_response(job_id: str, *, data_dir: Path) -> bool:
        del data_dir
        if cancel_requested:
            store.request_job_cancellation(job_id, actor="owner", reason="stop test worker")
        raise _ml_json.MlError("heartbeat response timed out after owner request")

    journal = _ml_job_process._journal

    def after_cleanup(args: list[str], **kwargs: Any) -> dict[str, Any]:
        # Recovery must never prolong a live child's expired lease.
        assert children[0].poll() is not None
        with pytest.raises(ProcessLookupError):
            os.killpg(children[0].pid, 0)
        return journal(args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", spawn)
    monkeypatch.setattr(_ml_job_process, "_renew_job_heartbeat", lost_response)
    monkeypatch.setattr(_ml_job_runner, "_journal", after_cleanup)
    monkeypatch.setattr(_ml_job_process, "_journal", after_cleanup)
    monkeypatch.setattr(_ml_job_process, "_DURABLE_HEARTBEAT_INTERVAL_S", 0.01)
    monkeypatch.setattr(
        _ml_job_process,
        "_command",
        lambda args: [sys.executable, "-c", "import threading; threading.Event().wait()"],
    )
    _ml_job_runner._execute_job(
        job_id, "train", ["ml", "train"], data_dir=tmp_path, timeout_seconds=10
    )

    row = store.get_job(job_id)
    expected = "cancelled" if cancel_requested else "failed"
    assert row["status"] == expected
    transitions = [
        event["payload"].get("to")
        for event in cast(list[dict[str, Any]], row["events"])
        if event["event_type"] == "status"
    ]
    assert transitions == ["running", expected]
    assert store.heavyweight_job_capacity()["active_count"] == 0


@pytest.mark.parametrize(
    "row",
    [
        None,
        {"status": "running"},
        {"status": "running", "cancel_requested": "false"},
        {"cancel_requested": 1},
    ],
)
def test_failed_lease_keeps_capacity_reserved_when_cancellation_state_is_uncertain(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    row: dict[str, object] | None,
) -> None:
    calls: list[list[str]] = []

    def journal(args: list[str], **kwargs: object) -> dict[str, object]:
        del kwargs
        calls.append(args)
        if row is None:
            raise RuntimeError("journal unavailable")
        return row

    monkeypatch.setattr(_ml_job_process, "_journal", journal)
    with pytest.raises(RuntimeError):
        _ml_job_process._finish_failed_lease_journal(
            "job-1", "heartbeat unavailable", data_dir=tmp_path
        )
    assert calls == [["project", "job-cancel-requested", "job-1", "--json"]]
    assert "terminal state remains unverified" in caplog.text


@pytest.mark.parametrize("terminal", ["cancelled", "failed"])
@pytest.mark.parametrize(
    "write_failure",
    [
        "before_commit",
        "after_commit",
        "retry_after_commit",
        "persistent",
        "conflict",
        "read_unavailable",
    ],
)
def test_terminal_journal_recovers_uncertain_writes_without_duplicate_transitions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    terminal: str,
    write_failure: str,
) -> None:
    job_id = "99999999-9999-4999-8999-999999999999"
    status = "running"
    writes = 0
    reads = 0

    def journal(args: list[str], **kwargs: object) -> dict[str, object]:
        nonlocal status, writes, reads
        del kwargs
        if args[1] == "job-event":
            if terminal == "failed":
                raise RuntimeError("heartbeat unavailable")
            return {"cancel_requested": True}
        if args[1] in {"job-show", "job-cancel-requested"}:
            reads += 1
            if write_failure == "read_unavailable":
                raise RuntimeError("journal read unavailable")
            return {"job_id": job_id, "status": status, "cancel_requested": terminal == "cancelled"}
        assert args[1:4] == ["job-status", job_id, terminal]
        assert status == "running", "terminal transitions must never be duplicated"
        writes += 1
        if writes == 1 or write_failure == "persistent":
            if write_failure == "after_commit":
                status = terminal
            if write_failure == "conflict":
                status = "succeeded"
            raise RuntimeError("terminal RPC timed out")
        status = terminal
        if write_failure == "retry_after_commit":
            raise RuntimeError("retry committed before timeout")
        return {"job_id": job_id, "status": status}

    monkeypatch.setattr(_ml_job_runner, "_journal", journal)
    monkeypatch.setattr(_ml_job_process, "_journal", journal)
    monkeypatch.setattr(_ml_job_process, "_DURABLE_HEARTBEAT_INTERVAL_S", 0.01)
    monkeypatch.setattr(
        _ml_job_process,
        "_command",
        lambda args: [sys.executable, "-c", "import threading; threading.Event().wait()"],
    )
    _ml_job_runner._execute_job(
        job_id, "train", ["ml", "train"], data_dir=tmp_path, timeout_seconds=2
    )
    assert reads >= 1
    expected_writes = 1 if write_failure in {"after_commit", "conflict", "read_unavailable"} else 2
    if terminal == "failed" and write_failure == "read_unavailable":
        expected_writes = 0  # Do not guess failure vs cancellation when the read is unavailable.
    assert writes == expected_writes
    if write_failure in {"persistent", "read_unavailable"}:
        assert status == "running"  # Capacity stays reserved until persistence is verified.
        assert "terminal state remains unverified" in caplog.text
    elif write_failure == "conflict":
        assert status == "succeeded"  # Never replace another recorded terminal outcome.
        assert "terminal state remains unverified" in caplog.text
    else:
        assert status == terminal


@pytest.mark.parametrize("read_duration", [10.0, 15.0])
def test_failed_lease_shares_existing_terminal_recovery_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, read_duration: float
) -> None:
    clock = [100.0]
    calls: list[tuple[str, float]] = []

    def journal(args: list[str], **kwargs: Any) -> dict[str, object]:
        timeout = cast(float, kwargs["timeout_seconds"])
        calls.append((args[1], timeout))
        if args[1] == "job-cancel-requested":
            clock[0] += timeout
            return {"cancel_requested": True}
        if args[1] == "job-show":
            clock[0] += min(read_duration, timeout)
            return {"status": "running"}
        clock[0] += timeout
        raise RuntimeError("terminal write unavailable")

    monkeypatch.setattr(_ml_job_process, "monotonic", lambda: clock[0])
    monkeypatch.setattr(_ml_job_process, "_journal", journal)
    with pytest.raises(_ml_json.MlError):
        _ml_job_process._finish_failed_lease_journal(
            "job-1", "heartbeat unavailable", data_dir=tmp_path
        )
    assert clock[0] == 150.0
    assert calls[:4] == [
        ("job-cancel-requested", 15.0),
        ("job-status", 5.0),
        ("job-show", 15.0),
        ("job-status", 15.0),
    ]
    # A partially available final read gets only the remaining budget; with no
    # remaining time, no extra CLI process is launched at all.
    assert calls[4:] == ([("job-show", 5.0)] if read_duration == 10.0 else [])


def test_input_generation_uses_cli_owned_snapshot_producer_and_opaque_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def journal(args: list[str], **kwargs: object) -> dict[str, str]:
        del kwargs
        calls.append(args)
        return {"job_id": "00000000-0000-4000-8000-000000000002", "status": "queued"}

    started: list[list[str]] = []
    monkeypatch.setattr(_ml_job_runner, "_journal", journal)
    monkeypatch.setattr(
        _ml,
        "_start_job",
        lambda job_id, action, args, **kwargs: started.append(args),
    )

    spec = {"snapshot_id": "snapshot-1", "universe": ["AAA"]}
    accepted = _ml.launch_input_generation(
        data_dir=tmp_path,
        spec=spec,
        input_bundle_id=INPUT_ID,
        timeout_seconds=600,
    )

    create = calls[0]
    request = json.loads(create[create.index("--request-json") + 1])
    spec_file = Path(started[0][started[0].index("--spec") + 1])
    assert json.loads(spec_file.read_text(encoding="utf-8")) == spec
    assert request == {
        "action": "export-input",
        "input_bundle_id": INPUT_ID,
        "spec_sha256": spec_file.stem,
    }
    assert started[0][:3] == [
        "ml",
        "export-input",
        str(tmp_path / "control" / "ml" / "inputs" / INPUT_ID),
    ]
    assert accepted["input_bundle_id"] == INPUT_ID
    assert str(tmp_path) not in json.dumps(request)


def test_one_click_experiment_generation_exports_then_prepares(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def journal(args: list[str], **kwargs: object) -> dict[str, str]:
        del kwargs
        calls.append(args)
        return {"job_id": "00000000-0000-4000-8000-000000000003", "status": "queued"}

    monkeypatch.setattr(_ml_job_runner, "_journal", journal)
    pipelines: list[list[tuple[str, list[str], int]]] = []

    def start_pipeline(
        job_id: str, steps: list[tuple[str, list[str], int]], **kwargs: object
    ) -> None:
        del job_id, kwargs
        pipelines.append(steps)

    monkeypatch.setattr(_ml, "_start_pipeline", start_pipeline)
    worker = tmp_path / "worker"
    worker.mkdir()
    (worker / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    monkeypatch.setattr(_ml, "_worker_project", lambda: worker)

    accepted = _ml.launch_experiment_generation(
        data_dir=tmp_path,
        spec={"snapshot_id": "snapshot-1"},
        timeout_seconds=1200,
        model="linear",
        parameters={"alpha": 2.0},
    )

    assert accepted["action"] == "generate-experiment"
    assert accepted["exchange_id"]
    assert [step[0] for step in pipelines[0]] == ["export-input", "prepare"]
    safe_request = json.loads(calls[0][calls[0].index("--request-json") + 1])
    assert safe_request["model"] == "linear"
    assert safe_request["parameters"] == {"alpha": 2.0}
    prepare = pipelines[0][1][1]
    assert prepare[prepare.index("--model") + 1] == "linear"
    assert json.loads(prepare[prepare.index("--parameters-json") + 1]) == {"alpha": 2.0}
    assert str(tmp_path) not in json.dumps(safe_request)


def test_default_experiment_generation_keeps_the_frozen_recipe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def journal(args: list[str], **kwargs: object) -> dict[str, str]:
        del kwargs
        calls.append(args)
        return {"job_id": "00000000-0000-4000-8000-000000000004", "status": "queued"}

    monkeypatch.setattr(_ml_job_runner, "_journal", journal)
    pipelines: list[list[tuple[str, list[str], int]]] = []
    monkeypatch.setattr(
        _ml, "_start_pipeline", lambda job_id, steps, **kwargs: pipelines.append(steps)
    )
    worker = tmp_path / "worker"
    worker.mkdir()
    (worker / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    monkeypatch.setattr(_ml, "_worker_project", lambda: worker)

    _ml.launch_experiment_generation(
        data_dir=tmp_path, spec={"snapshot_id": "snapshot-1"}, timeout_seconds=1200
    )

    prepare = pipelines[0][1][1]
    assert "--model" not in prepare
    assert "--parameters-json" not in prepare
    safe_request = json.loads(calls[0][calls[0].index("--request-json") + 1])
    assert safe_request["model"] is None
    assert safe_request["parameters"] == {}
    with pytest.raises(_ml_json.MlError, match="require an explicit model override"):
        _ml.launch_experiment_generation(
            data_dir=tmp_path,
            spec={"snapshot_id": "snapshot-1"},
            timeout_seconds=1200,
            parameters={"alpha": 2.0},
        )
    assert len(pipelines) == 1


def test_generation_pipeline_journals_each_step_then_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    process_calls: list[list[str]] = []
    journal_calls: list[list[str]] = []

    def run_process(args: list[str], **kwargs: object) -> tuple[int, str, str]:
        del kwargs
        process_calls.append(args)
        return 0, json.dumps({"status": "ok", "rows": 15120}) + "\n", ""

    def journal(args: list[str], **kwargs: object) -> dict[str, str]:
        del kwargs
        journal_calls.append(args)
        return {"status": "ok"}

    monkeypatch.setattr(_ml_job_runner, "_run_process", run_process)
    monkeypatch.setattr(_ml_job_runner, "_journal", journal)
    steps = [
        ("export-input", ["ml", "export-input", "opaque", "--spec", "spec.json"], 600),
        ("prepare", ["ml", "prepare", "spec", "panel", "exchange"], 600),
    ]

    _ml_job_runner._execute_pipeline(
        "00000000-0000-4000-8000-000000000004",
        steps,
        data_dir=tmp_path,
    )

    assert len(process_calls) == 2
    assert [call[3] for call in journal_calls] == ["progress", "progress", "succeeded"]


def test_ml_capabilities_relays_only_cli_worker_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    payload = {
        "schema_version": 1,
        "qlib_version": "0.9.7",
        "backends": [
            {
                "name": "catboost",
                "status": "missing_dependency",
                "reason": "catboost is not installed",
                "versions": {"pyqlib": "0.9.7"},
            }
        ],
    }

    def run_json(args: list[str], **kwargs: object) -> dict[str, object]:
        calls.append(args)
        return payload

    monkeypatch.setattr(_ml, "_run_json", run_json)
    response = TestClient(create_app()).get("/api/ml/capabilities")
    assert response.status_code == 200
    assert response.json() == payload
    assert calls == [["ml", "capabilities", "--json"]]


@pytest.mark.parametrize("model", ["lightgbm", "linear", "catboost", "xgboost", "double_ensemble"])
def test_ml_generate_forwards_selected_model_after_preflight(
    monkeypatch: pytest.MonkeyPatch, model: str
) -> None:
    received: list[dict[str, object]] = []
    monkeypatch.setattr(
        _ml_experiment_preflight, "experiment_preflight", lambda **_: {"ready": True}
    )

    def launch(**kwargs: object) -> dict[str, object]:
        received.append(kwargs)
        return {
            "job_id": "job",
            "status": "queued",
            "action": "generate-experiment",
            "input_bundle_id": INPUT_ID,
            "exchange_id": EXCHANGE_ID,
        }

    monkeypatch.setattr(_ml, "launch_experiment_generation", launch)
    client = TestClient(create_app())
    response = client.post(
        "/api/ml/experiments",
        json={
            "spec": {"snapshot_id": "snapshot-1"},
            "model": model,
            "parameters": {"alpha": 2.0},
        },
    )
    assert response.status_code == 202
    assert received[0]["model"] == model
    assert received[0]["parameters"] == {"alpha": 2.0}
    monkeypatch.setattr(
        _ml_experiment_preflight,
        "experiment_preflight",
        lambda **_: {
            "ready": False,
            "checks": [{"state": "blocked", "message": "spec blocked"}],
        },
    )
    denied = client.post(
        "/api/ml/experiments", json={"spec": {"snapshot_id": "snapshot-1"}, "model": model}
    )
    assert denied.status_code == 422
    assert "spec blocked" in json.dumps(denied.json())
    assert len(received) == 1


@pytest.mark.parametrize(
    "selection",
    [
        {"model": "rank_ensemble_v1"},
        {"model": "unknown"},
        {"parameters": {"alpha": True}},
        {"parameters": {"alpha": "2"}},
        {"parameters": {"alpha": "ols"}},
        {"parameters": {"estimator": "unsupported"}},
    ],
)
def test_ml_generate_rejects_non_tabular_selection(selection: dict[str, object]) -> None:
    response = TestClient(create_app()).post(
        "/api/ml/experiments",
        json={
            "spec": {"snapshot_id": "snapshot-1"},
            **selection,
        },
    )
    assert response.status_code == 422


def test_tabular_tearsheet_keeps_predictive_timeline_without_portfolio(
    ml_response_client: tuple[TestClient, Path],
) -> None:
    client, exchange = ml_response_client
    request = json.loads((exchange / "request.json").read_text())
    request["schema_version"] = 3
    request["model"] = {"name": "linear", "parameters": {"alpha": 1.0}}
    (exchange / "request.json").write_text(json.dumps(request))
    result = json.loads((exchange / "result.json").read_text())
    result["diagnostics"]["signal_analysis"]["portfolio"] = None
    result["diagnostics"]["feature_importance"] = []
    result["diagnostics"]["model_backend"] = "linear"
    result["diagnostics"]["model_parameters"] = {"estimator": "ridge", "alpha": 1.0}
    result["diagnostics"]["backend_versions"] = {"scikit-learn": "1.7.0"}
    result["diagnostics"]["adapter_source_hash"] = "a" * 64
    result["diagnostics"]["folds"][0].update(
        {
            "model_backend": "linear",
            "resolved_parameters": {"estimator": "ridge", "alpha": 1.0},
            "backend_versions": {"scikit-learn": "1.7.0"},
            "importance_kind": None,
        }
    )
    (exchange / "result.json").write_text(json.dumps(result))
    response = client.get(f"/api/ml/exchanges/{EXCHANGE_ID}/tear-sheet")
    assert response.status_code == 200
    payload = response.json()
    assert payload["portfolio"] is None
    assert payload["timeline_total"] == 2
    assert len(payload["ic"]["by_target"]) == 2
    assert payload["feature_importance"] == []
    assert payload["folds"][0]["fit_count"] == 1
    assert payload["model_backend"] == "linear"
    assert payload["model_parameters"] == {"estimator": "ridge", "alpha": 1.0}
    assert payload["folds"][0]["resolved_parameters"] == {"estimator": "ridge", "alpha": 1.0}
    assert payload["adapter_source_hash"] == "a" * 64


@pytest.mark.parametrize("estimator", ["ols", "ridge", "lasso", "nnls"])
def test_ml_generate_accepts_explicit_linear_estimator(estimator: str) -> None:
    request = ml_api.MlExperimentGenerateRequest.model_validate(
        {
            "spec": {"snapshot_id": "snapshot-1"},
            "model": "linear",
            "parameters": {"estimator": estimator},
        }
    )
    assert request.parameters == {"estimator": estimator}


@pytest.mark.parametrize("score_status", ["degenerate", "ties_present", "nondegenerate"])
def test_tabular_tearsheet_projects_worker_diagnostic_state(
    ml_response_client: tuple[TestClient, Path],
    score_status: str,
) -> None:
    client, exchange = ml_response_client
    request = json.loads((exchange / "request.json").read_text())
    request["schema_version"] = 3
    (exchange / "request.json").write_text(json.dumps(request))
    result = json.loads((exchange / "result.json").read_text())
    state = {
        "score_status": score_status,
        "reason": "Tied scores omitted from quantile grouping.",
        "degenerate_cross_sections": 1,
        "tied_cross_sections": 2,
        "quantile_cross_sections": 0,
    }
    result["diagnostics"]["signal_analysis"]["diagnostic_state"] = state
    result["diagnostics"]["signal_analysis"]["quantile_returns"] = []
    (exchange / "result.json").write_text(json.dumps(result))
    response = client.get(f"/api/ml/exchanges/{EXCHANGE_ID}/tear-sheet")
    assert response.status_code == 200
    assert response.json()["diagnostic_state"] == state
    assert response.json()["quantile_returns"] == []
