"""Project-aware ML experiment summaries joined from exchanges and the durable job journal."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from alpha_web._ml_exchanges import _exchange_summary
from alpha_web._ml_json import _json_object, _object, _optional_finite
from alpha_web._ml_paths import _ID, _ml_root
from alpha_web._ml_service_status import _durable_jobs


def _job_exchange(row: Mapping[str, Any]) -> str | None:
    request = row.get("request")
    if not isinstance(request, dict):
        return None
    value = request.get("exchange_id")
    if value is None and row.get("kind") == "suite:qlib":
        governance = request.get("governance")
        if isinstance(governance, dict):
            value = governance.get("managed_resource_id")
    return value if isinstance(value, str) and _ID.fullmatch(value) is not None else None


def _diagnostic_metrics(result: Mapping[str, Any] | None) -> dict[str, float | None]:
    empty: dict[str, float | None] = {
        "ic": None,
        "rank_ic": None,
        "turnover": None,
        "costed_return": None,
    }
    if result is None:
        return empty
    diagnostics = result.get("diagnostics")
    if not isinstance(diagnostics, dict):
        return empty
    signal = diagnostics.get("signal_analysis")
    if not isinstance(signal, dict):
        return empty
    ic = signal.get("ic")
    portfolio = signal.get("portfolio")
    if not isinstance(ic, dict) or not isinstance(portfolio, dict):
        return empty
    return {
        "ic": _optional_finite(ic.get("mean"), "IC mean"),
        "rank_ic": _optional_finite(ic.get("rank_mean"), "RankIC mean"),
        "turnover": _optional_finite(portfolio.get("mean_turnover"), "turnover"),
        "costed_return": _optional_finite(
            portfolio.get("costed_total_return"), "costed total return"
        ),
    }


def list_experiments(
    *,
    data_dir: Path,
    project_id: str | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    """Project-aware summaries of portable exchange experiments for the ML Research panel."""
    jobs = _durable_jobs(data_dir=data_dir)
    project_by_exchange: dict[str, str | None] = {}
    replay_by_exchange: dict[str, str] = {}
    for job in jobs:
        exchange_id = _job_exchange(job)
        if exchange_id is None:
            continue
        if exchange_id not in project_by_exchange:
            linked_project = job.get("project_id")
            project_by_exchange[exchange_id] = (
                linked_project if isinstance(linked_project, str) else None
            )
        result_run_id = job.get("result_run_id")
        if (
            job.get("kind") in {"ml_replay", "suite:qlib"}
            and job.get("status") == "succeeded"
            and isinstance(result_run_id, str)
        ):
            replay_by_exchange.setdefault(exchange_id, result_run_id)

    root = _ml_root(data_dir) / "exchanges"
    items: list[dict[str, Any]] = []
    if root.is_dir():
        for path in sorted(root.iterdir(), key=lambda item: item.name, reverse=True):
            if (
                _ID.fullmatch(path.name) is None
                or path.is_symlink()
                or not path.is_dir()
                or not (path / "request.json").is_file()
            ):
                continue
            linked_project = project_by_exchange.get(path.name)
            if project_id is not None and linked_project != project_id:
                continue
            request = _json_object(path / "request.json", "ML request")
            result_path = path / "result.json"
            result = _json_object(result_path, "ML result") if result_path.is_file() else None
            universe = request.get("universe")
            folds = request.get("folds")
            panel = _object(request.get("panel"), "ML panel contract")
            feature = _object(request.get("feature_recipe"), "feature recipe")
            model = _object(request.get("model"), "model recipe")
            universe_size = len(universe) if isinstance(universe, list) else 0
            panel_rows = panel.get("rows")
            aligned_sessions = (
                int(panel_rows) // universe_size
                if isinstance(panel_rows, int) and universe_size > 0
                else 0
            )
            summary = _exchange_summary(path.name, path)
            items.append(
                {
                    "experiment_id": path.name,
                    "project_id": linked_project,
                    "status": summary["status"],
                    "universe_size": universe_size,
                    "aligned_sessions": aligned_sessions,
                    "feature_recipe": (
                        "alpha158 v2 (40-column correction)"
                        if feature.get("version") == 2
                        else "alpha158 v3 (upstream Qlib)"
                        if feature.get("version") == 3
                        else feature.get("name")
                    ),
                    "model": model.get("name"),
                    "folds": len(folds) if isinstance(folds, list) else 0,
                    "snapshot_hash": request.get("snapshot_hash"),
                    "config_hash": request.get("config_hash"),
                    "replay_run_id": replay_by_exchange.get(path.name),
                    "diagnostic_only": (
                        True if result is None else bool(result.get("diagnostic_only", True))
                    ),
                    "counterfactual_refit": (
                        False if result is None else bool(result.get("counterfactual_refit", False))
                    ),
                    "metrics": _diagnostic_metrics(result),
                }
            )
    return {
        "items": items[offset : offset + limit],
        "limit": limit,
        "offset": offset,
        "has_more": offset + limit < len(items),
    }


__all__ = ["list_experiments"]
