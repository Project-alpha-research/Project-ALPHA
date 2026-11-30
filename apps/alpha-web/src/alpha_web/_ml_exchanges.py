"""Bounded exchange listings, details, worker results and evaluations for the ML Workstation."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from alpha_web._catalog import _run_json
from alpha_web._ml_json import MlError, MlNotFoundError, _json_object, _object, _page
from alpha_web._ml_paths import _ID, _exchange_dir, _ml_root


def _contract(request: Mapping[str, Any]) -> dict[str, Any]:
    panel = _object(request.get("panel"), "ML panel contract")
    return {
        "schema_version": request.get("schema_version"),
        "snapshot_hash": request.get("snapshot_hash"),
        "config_hash": request.get("config_hash"),
        "worker_lock_hash": request.get("worker_lock_hash"),
        "universe": request.get("universe"),
        "universe_count": len(request.get("universe", [])),
        "universe_membership": request.get("universe_membership"),
        "survivorship_warning": request.get("survivorship_warning"),
        "feature_recipe": request.get("feature_recipe"),
        "label_recipe": request.get("label_recipe"),
        "model": request.get("model"),
        "portfolio": request.get("portfolio"),
        "costs": request.get("costs"),
        "folds": request.get("folds"),
        "purge_sessions": request.get("purge_sessions"),
        "embargo_sessions": request.get("embargo_sessions"),
        "seed": request.get("seed"),
        "panel_sha256": panel.get("sha256"),
        "panel_rows": panel.get("rows"),
    }


def _declared_membership_status(request: dict[str, Any] | None) -> str | None:
    """Describe the saved membership claim without treating it as schedule evidence."""
    if request is None:
        return None
    membership = request.get("universe_membership")
    if membership == "point_in_time":
        return "declared_unverified"
    warning = request.get("survivorship_warning")
    if membership == "current_membership" and isinstance(warning, str) and warning.strip():
        return "current_membership_warning"
    return None


def _exchange_summary(exchange_id: str, path: Path) -> dict[str, Any]:
    request_path = path / "request.json"
    result_path = path / "result.json"
    request = _json_object(request_path, "ML request") if request_path.is_file() else None
    result = _json_object(result_path, "ML result") if result_path.is_file() else None
    status = "empty"
    if request is not None:
        status = "prepared"
    if result is not None:
        status = "trained"
    if (path / "replay_signals.parquet").is_file():
        status = "replay_handoff_prepared"
    return {
        "exchange_id": exchange_id,
        "status": status,
        "membership_status": _declared_membership_status(request),
        "config_hash": None if request is None else request.get("config_hash"),
        "snapshot_hash": None if request is None else request.get("snapshot_hash"),
        "worker_kind": (
            None if result is None else _object(result.get("worker"), "worker").get("kind")
        ),
        "prediction_rows": (
            None
            if result is None
            else _object(result.get("predictions"), "predictions").get("rows")
        ),
        "diagnostic_only": None if result is None else result.get("diagnostic_only"),
        "counterfactual_refit": None if result is None else result.get("counterfactual_refit"),
    }


def list_exchanges(*, data_dir: Path, limit: int, offset: int) -> dict[str, Any]:
    root = _ml_root(data_dir) / "exchanges"
    if not root.is_dir():
        return _page([], limit=limit, offset=offset)
    items = [
        _exchange_summary(path.name, path)
        for path in sorted(root.iterdir(), key=lambda item: item.name, reverse=True)
        if _ID.fullmatch(path.name) is not None and path.is_dir() and not path.is_symlink()
    ]
    return _page(items, limit=limit, offset=offset)


def exchange_detail(exchange_id: str, *, data_dir: Path) -> dict[str, Any]:
    path = _exchange_dir(exchange_id, data_dir=data_dir)
    summary = _exchange_summary(exchange_id, path)
    request = _json_object(path / "request.json", "ML request")
    result_path = path / "result.json"
    result_summary: dict[str, Any] | None = None
    if result_path.is_file():
        imported = _object(
            _run_json(["ml", "import", str(path), "--json"], data_dir=data_dir),
            "ML import",
        )
        membership_status = imported.get("membership_status")
        if membership_status not in {"current_membership_warning", "declared_unverified"}:
            raise MlError("ML import omitted a valid membership status")
        result = _json_object(result_path, "ML result")
        worker = _object(result.get("worker"), "worker")
        predictions = _object(result.get("predictions"), "predictions")
        result_summary = {
            "status": result.get("status"),
            "membership_status": membership_status,
            "worker_kind": worker.get("kind"),
            "worker_implementation_version": worker.get("implementation_version"),
            "prediction_rows": predictions.get("rows"),
            "prediction_sha256": predictions.get("sha256"),
            "diagnostic_only": result.get("diagnostic_only"),
            "counterfactual_refit": result.get("counterfactual_refit"),
        }
    return {**summary, "contract": _contract(request), "result": result_summary}


def exchange_result(exchange_id: str, *, data_dir: Path) -> dict[str, Any]:
    """One validated worker completion summary, without executable model material."""
    result = exchange_detail(exchange_id, data_dir=data_dir)["result"]
    if not isinstance(result, dict):
        raise MlNotFoundError("worker result is not available")
    return cast(dict[str, Any], result)


def evaluate_exchange(exchange_id: str, *, data_dir: Path) -> dict[str, Any]:
    path = _exchange_dir(exchange_id, data_dir=data_dir)
    result = _run_json(["ml", "evaluate", str(path), "--json"], data_dir=data_dir)
    body = _object(result, "ML evaluation")
    body.pop("exchange", None)
    return body


__all__ = ["evaluate_exchange", "exchange_detail", "exchange_result", "list_exchanges"]
