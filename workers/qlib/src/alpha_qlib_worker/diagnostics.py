"""Qlib-style OOS diagnostics for the real worker; diagnostic only, never canonical."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, cast

import numpy as np
import pandas as pd
import polars as pl

from alpha_qlib_worker import __version__
from alpha_qlib_worker.contract import PREDICTION_COLUMNS, WorkerRequest
from alpha_qlib_worker.feature_recipes import feature_recipe_diagnostics
from alpha_qlib_worker.features import alpha158_feature_names


def _finite_float(value: Any, label: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise RuntimeError(f"{label} is non-finite")
    return result


def _member_signal_summary(
    request: WorkerRequest,
    ensemble_diagnostics: pl.DataFrame,
    *,
    score_column: str,
    model_hash_column: str,
) -> dict[str, Any]:
    member = ensemble_diagnostics.select(
        "symbol",
        "origin_ts",
        "available_at",
        "target_ts",
        pl.col(score_column).alias("score"),
        "fold",
        "split",
        pl.col(model_hash_column).alias("model_hash"),
        "config_hash",
        "worker_lock_hash",
        "seed",
    ).select(PREDICTION_COLUMNS)
    analysis = _diagnostic_signal_analysis(request, member)
    ic = cast(dict[str, Any], analysis["ic"])
    portfolio = cast(dict[str, Any], analysis["portfolio"])
    return {
        "ic_mean": ic["mean"],
        "rank_ic_mean": ic["rank_mean"],
        "costed_total_return": portfolio["costed_total_return"],
        "costed_excess_total_return": portfolio["costed_excess_total_return"],
        "mean_turnover": portfolio["mean_turnover"],
        "periods": portfolio["periods"],
    }


def _portable_diagnostics(
    request: WorkerRequest,
    predictions: pl.DataFrame,
    fold_diagnostics: list[dict[str, Any]],
    importances: list[list[tuple[str, float, int]]],
    *,
    qlib_version: str,
    lightgbm_version: str,
    ensemble_diagnostics: pl.DataFrame | None = None,
    adapter_source_hash: str | None = None,
) -> dict[str, Any]:
    score = predictions.get_column("score")
    importance_rows: list[dict[str, str | float]] = []
    importance_features = alpha158_feature_names() if all(importances) else ()
    for index, name in enumerate(importance_features):
        gains = [fold[index][1] for fold in importances]
        splits = [fold[index][2] for fold in importances]
        importance_rows.append(
            {
                "feature": name,
                "mean_gain": float(np.mean(gains)),
                "mean_split_count": float(np.mean(splits)),
            }
        )
    importance_rows.sort(
        key=lambda row: (
            -_finite_float(row["mean_gain"], "mean feature gain"),
            str(row["feature"]),
        )
    )
    signal_analysis = _diagnostic_signal_analysis(request, predictions)
    result: dict[str, Any] = {
        "authority": "qlib_diagnostic_only",
        "versions": {
            "worker": __version__,
            "pyqlib": qlib_version,
            "lightgbm": lightgbm_version,
        },
        "feature_recipe": feature_recipe_diagnostics(request.payload["feature_recipe"]["version"]),
        "label_recipe": {
            "name": "next_session_open_to_open",
            "definition": "open[target+1] / open[target] - 1",
            "decision": "close_t",
            "entry": "open_t_plus_1",
        },
        "score_distribution": {
            "min": _finite_float(score.min(), "score minimum"),
            "max": _finite_float(score.max(), "score maximum"),
            "mean": _finite_float(score.mean(), "score mean"),
            "std": _finite_float(score.std(ddof=0), "score standard deviation"),
            "q05": _finite_float(score.quantile(0.05, interpolation="linear"), "score q05"),
            "q25": _finite_float(score.quantile(0.25, interpolation="linear"), "score q25"),
            "q50": _finite_float(score.quantile(0.50, interpolation="linear"), "score q50"),
            "q75": _finite_float(score.quantile(0.75, interpolation="linear"), "score q75"),
            "q95": _finite_float(score.quantile(0.95, interpolation="linear"), "score q95"),
        },
        "folds": fold_diagnostics,
        "feature_importance": importance_rows,
        "signal_analysis": signal_analysis,
        "portfolio_replay": {
            "status": "pending_canonical_alpha_engine_replay",
            "reason": (
                "the current canonical BacktestEngine run seam is single-instrument; "
                "portable OOS predictions are ready for the governed multi-asset replay composer"
            ),
            "selection": request.payload["portfolio"],
            "costs": request.payload["costs"],
        },
        "counterfactual_refit": False,
        "label": "OOS prediction contract validated — canonical ALPHA replay pending",
    }
    if request.payload["schema_version"] == 3:
        result["portfolio_replay"]["reason"] = (
            "run alpha ml replay for canonical synchronized multi-asset execution "
            "with declared costs"
        )
        if adapter_source_hash is None:
            raise RuntimeError(
                "schema 3 diagnostics require the captured adapter source fingerprint"
            )
        result.update(
            {
                "model_backend": request.payload["model"]["name"],
                "model_parameters": fold_diagnostics[0]["resolved_parameters"],
                "backend_versions": fold_diagnostics[0]["backend_versions"],
                "upstream_source_hash": fold_diagnostics[0]["upstream_source_hash"],
                "adapter_source_hash": adapter_source_hash,
            }
        )
    if ensemble_diagnostics is not None:
        disagreement = ensemble_diagnostics.get_column("disagreement")
        result["rank_ensemble_v1"] = {
            "recipe": "equal_weight_percentile_rank",
            "weights": {"lightgbm": 0.5, "ridge": 0.5},
            "ridge_alpha": 1.0,
            "members": {
                "lightgbm": _member_signal_summary(
                    request,
                    ensemble_diagnostics,
                    score_column="lightgbm_score",
                    model_hash_column="lightgbm_model_hash",
                ),
                "ridge": _member_signal_summary(
                    request,
                    ensemble_diagnostics,
                    score_column="ridge_score",
                    model_hash_column="ridge_model_hash",
                ),
            },
            "ensemble": {
                "ic_mean": signal_analysis["ic"]["mean"],
                "rank_ic_mean": signal_analysis["ic"]["rank_mean"],
                "costed_total_return": signal_analysis["portfolio"]["costed_total_return"],
                "costed_excess_total_return": signal_analysis["portfolio"][
                    "costed_excess_total_return"
                ],
                "mean_turnover": signal_analysis["portfolio"]["mean_turnover"],
                "periods": signal_analysis["portfolio"]["periods"],
            },
            "disagreement": {
                "mean": _finite_float(disagreement.mean(), "mean ensemble disagreement"),
                "q95": _finite_float(
                    disagreement.quantile(0.95, interpolation="linear"),
                    "ensemble disagreement q95",
                ),
                "max": _finite_float(disagreement.max(), "maximum ensemble disagreement"),
            },
        }
    return result


def _mean_or_none(values: Sequence[float]) -> float | None:
    return float(np.mean(values)) if values else None


def _cross_section_ic(resolved: pd.DataFrame) -> tuple[float | None, float | None]:
    """Pearson and rank IC of one cross-section; None when degenerate or non-finite."""
    score_values = resolved["score"].to_numpy(dtype="float64")
    return_values = resolved["realized_return"].to_numpy(dtype="float64")
    ic: float | None = None
    rank_ic: float | None = None
    if float(np.std(score_values)) > 0.0 and float(np.std(return_values)) > 0.0:
        ic = float(np.corrcoef(score_values, return_values)[0, 1])
        score_rank = resolved["score"].rank(method="average").to_numpy(dtype="float64")
        return_rank = resolved["realized_return"].rank(method="average").to_numpy(dtype="float64")
        if float(np.std(score_rank)) > 0.0 and float(np.std(return_rank)) > 0.0:
            rank_ic = float(np.corrcoef(score_rank, return_rank)[0, 1])
    if ic is not None and not math.isfinite(ic):
        ic = None
    if rank_ic is not None and not math.isfinite(rank_ic):
        rank_ic = None
    return ic, rank_ic


def _add_quantile_returns(resolved: pd.DataFrame, quantile_values: dict[int, list[float]]) -> None:
    """Append each realized return to its score quintile, lowest score first."""
    ascending = resolved.sort_values(["score", "symbol"], ascending=[True, True], kind="mergesort")
    for position, value in enumerate(ascending["realized_return"]):
        quantile = min(5, position * 5 // len(ascending) + 1)
        quantile_values[quantile].append(float(value))


def _diagnostic_signal_analysis(
    request: WorkerRequest, predictions: pl.DataFrame
) -> dict[str, Any]:
    """Compute Qlib-style OOS diagnostics without claiming canonical ALPHA authority."""
    frame = predictions.to_pandas().sort_values(
        ["target_ts", "score", "symbol"],
        ascending=[True, False, True],
        kind="mergesort",
    )
    panel = request.panel.to_pandas()
    opens = panel.pivot(index="session_ts", columns="symbol", values="open").sort_index()
    realized = opens.shift(-1) / opens - 1.0
    costs = request.payload["costs"]
    cost_rate = (float(costs["fee_bps"]) + float(costs["slippage_bps"])) / 10_000.0
    previous_weights: dict[str, float] = {}
    gross_equity = 1.0
    costed_equity = 1.0
    benchmark_equity = 1.0
    ic_values: list[float] = []
    rank_ic_values: list[float] = []
    quantile_values: dict[int, list[float]] = {value: [] for value in range(1, 6)}
    timeline: list[dict[str, Any]] = []
    ic_timeline: list[dict[str, Any]] = []
    degenerate_cross_sections = 0
    tied_cross_sections = 0
    quantile_cross_sections = 0
    for target, cross_section in frame.groupby("target_ts", sort=True, observed=True):
        target_timestamp = pd.Timestamp(cast(Any, target))
        if target_timestamp not in realized.index:
            continue
        returns = realized.loc[target_timestamp]
        resolved = cross_section.copy()
        resolved["realized_return"] = [
            returns.get(symbol, float("nan")) for symbol in resolved["symbol"]
        ]
        if not np.isfinite(resolved["realized_return"].to_numpy(dtype="float64")).all():
            continue
        ic, rank_ic = _cross_section_ic(resolved)
        if ic is not None:
            ic_values.append(ic)
        if rank_ic is not None:
            rank_ic_values.append(rank_ic)
        ic_timeline.append(
            {
                "target_ts": target_timestamp.isoformat(),
                "ic": ic,
                "rank_ic": rank_ic,
                "sample_count": len(resolved),
            }
        )

        if request.payload["schema_version"] == 3:
            distinct_scores = resolved["score"].nunique()
            if distinct_scores <= 1:
                degenerate_cross_sections += 1
            if distinct_scores < len(resolved):
                tied_cross_sections += 1
            else:
                quantile_cross_sections += 1
                _add_quantile_returns(resolved, quantile_values)

        else:
            _add_quantile_returns(resolved, quantile_values)

        if request.payload["schema_version"] == 3:
            continue
        top_count = max(1, math.ceil(len(resolved) * 0.2))
        selected = resolved.head(top_count)
        weight = 1.0 / top_count
        current_weights = {str(symbol): weight for symbol in selected["symbol"]}
        turnover = sum(
            abs(current_weights.get(symbol, 0.0) - previous_weights.get(symbol, 0.0))
            for symbol in set(current_weights) | set(previous_weights)
        )
        previous_weights = current_weights
        gross_return = float(selected["realized_return"].mean())
        costed_return = gross_return - turnover * cost_rate
        benchmark_return = float(resolved["realized_return"].mean())
        gross_equity *= 1.0 + gross_return
        costed_equity *= 1.0 + costed_return
        benchmark_equity *= 1.0 + benchmark_return
        timeline.append(
            {
                "target_ts": target_timestamp.isoformat(),
                "gross_return": gross_return,
                "costed_return": costed_return,
                "benchmark_return": benchmark_return,
                "excess_return": costed_return - benchmark_return,
                "turnover": turnover,
                "gross_equity": gross_equity,
                "costed_equity": costed_equity,
                "benchmark_equity": benchmark_equity,
            }
        )
    turnovers = [float(row["turnover"]) for row in timeline]
    analysis: dict[str, Any] = {
        "authority": "qlib_diagnostic_only",
        "ic": {
            "mean": _mean_or_none(ic_values),
            "rank_mean": _mean_or_none(rank_ic_values),
            "by_target": ic_timeline,
        },
        "quantile_returns": [
            {
                "quantile": quantile,
                "mean_return": _mean_or_none(values),
                "observations": len(values),
            }
            for quantile, values in quantile_values.items()
        ],
        "portfolio": None
        if request.payload["schema_version"] == 3
        else {
            "selection": "long_only_top_quintile_equal_weight",
            "declared_costs": costs,
            "periods": len(timeline),
            "gross_total_return": gross_equity - 1.0,
            "costed_total_return": costed_equity - 1.0,
            "benchmark_total_return": benchmark_equity - 1.0,
            "costed_excess_total_return": costed_equity - benchmark_equity,
            "mean_turnover": _mean_or_none(turnovers),
            "timeline": timeline,
        },
    }

    if request.payload["schema_version"] == 3:
        analysis["quantile_returns"] = [
            row for row in analysis["quantile_returns"] if row["observations"]
        ]
        analysis["diagnostic_state"] = {
            "score_status": "degenerate"
            if degenerate_cross_sections == len(ic_timeline)
            else "ties_present"
            if tied_cross_sections
            else "nondegenerate",
            "reason": "tied score cross-sections are excluded from quantile groups"
            if tied_cross_sections
            else "all cross-sections have distinct scores",
            "degenerate_cross_sections": degenerate_cross_sections,
            "tied_cross_sections": tied_cross_sections,
            "quantile_cross_sections": quantile_cross_sections,
        }
    return analysis
