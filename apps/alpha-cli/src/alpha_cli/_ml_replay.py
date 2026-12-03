"""Compose validated worker predictions with ALPHA's synchronized portfolio execution seam."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from alpha_backtest.portfolio_replay import PortfolioReplayResult, WeightTarget, run_weight_replay
from alpha_cli import _artifacts, _run_sidecars, _runner
from alpha_cli._identity import RunIdentity
from alpha_cli.ml_contract import (
    RESERVE_FILENAME,
    ValidatedResult,
    sha256_file,
)
from alpha_cli.ml_replay_signal import replay_signal_frame
from alpha_cli.ml_result_validation import validate_result_bundle
from alpha_cli.spine import reserve
from alpha_core import Bar, DataError
from alpha_validation import (
    annualized_volatility,
    cagr,
    deflated_sharpe,
    max_drawdown,
    sharpe_ratio,
)

REPLAY_LABEL = "OOS replay validated — model not recomputed under counterfactual"
# The stored buy-and-hold line of a model run: the equal-weight basket of its assets, rebalanced
# at each period's open (the same open-to-open basis the replay scores), price only.
BASKET_KIND = "equal_weight_basket_open_to_open_price_only"


@dataclass(frozen=True, slots=True)
class MlReplayRun:
    """One immutable canonical ML replay and its authoritative manifest."""

    run_id: str
    run_dir: Path
    manifest: dict[str, Any]


def _bars(validated: ValidatedResult) -> dict[str, list[Bar]]:
    result: dict[str, list[Bar]] = {symbol: [] for symbol in validated.request.universe}
    for row in validated.request.panel.iter_rows(named=True):
        result[row["symbol"]].append(
            Bar(
                symbol=row["symbol"],
                ts=row["session_ts"],
                open=row["open"],
                high=row["high"],
                low=row["low"],
                close=row["close"],
                volume=row["volume"],
            )
        )
    return result


def _targets(signals: pl.DataFrame) -> list[WeightTarget]:
    return [
        WeightTarget(
            symbol=row["symbol"],
            origin_ts=row["origin_ts"],
            available_at=row["available_at"],
            target_ts=row["entry_ts"],
            target_weight=row["target_weight"],
            score=row["score"],
            fold=row["fold"],
        )
        for row in signals.iter_rows(named=True)
    ]


def _metrics(result: PortfolioReplayResult, *, periods_per_year: int) -> dict[str, float | None]:
    returns = np.array([period.net_return for period in result.periods], dtype=np.float64)
    equity = np.array([value for _, value in result.backtest.equity_curve], dtype=np.float64)
    gross_equity = float(np.prod([1.0 + period.gross_return for period in result.periods]))
    benchmark_equity = float(np.prod([1.0 + period.benchmark_return for period in result.periods]))
    metrics: dict[str, float | None] = {
        "total_return": float(equity[-1] / equity[0] - 1.0),
        "gross_total_return": gross_equity - 1.0,
        "benchmark_total_return": benchmark_equity - 1.0,
        "costed_excess_total_return": float(equity[-1] / equity[0] - benchmark_equity),
        "max_drawdown": max_drawdown(equity),
        "mean_turnover": float(np.mean([period.turnover for period in result.periods])),
        "total_fees": float(sum(period.fees for period in result.periods)),
        "total_slippage_cost": float(sum(period.slippage_cost for period in result.periods)),
        "sharpe": None,
        "annualized_volatility": None,
        "cagr": cagr(equity, periods_per_year=periods_per_year),
        "psr": None,
        "dsr": None,
    }
    if returns.size >= 2 and float(np.std(returns, ddof=1)) > 0.0:
        metrics["sharpe"] = sharpe_ratio(returns, periods_per_year=periods_per_year)
        metrics["annualized_volatility"] = annualized_volatility(
            returns, periods_per_year=periods_per_year
        )
        dsr = deflated_sharpe(returns)
        metrics["psr"] = dsr.psr
        metrics["dsr"] = dsr.dsr
    return metrics


def _period_frame(result: PortfolioReplayResult) -> pl.DataFrame:
    return pl.DataFrame(
        [dataclasses.asdict(period) for period in result.periods],
        schema={
            "fold": pl.Int64,
            "target_ts": pl.Datetime("us", "UTC"),
            "exit_ts": pl.Datetime("us", "UTC"),
            "gross_return": pl.Float64,
            "net_return": pl.Float64,
            "benchmark_return": pl.Float64,
            "excess_return": pl.Float64,
            "turnover": pl.Float64,
            "fees": pl.Float64,
            "slippage_cost": pl.Float64,
        },
    )


def _basket_and_costs(
    result: PortfolioReplayResult,
) -> tuple[tuple[tuple[datetime, float], ...], tuple[np.ndarray, np.ndarray]]:
    """The basket value and the per-period (gross, cost) returns, one per stored equity point.

    Cost is the period's fees plus slippage over the equity it started with; gross is the
    after-cost return plus that cost, so net = gross - cost holds on every period.
    """
    curve = result.backtest.equity_curve
    value = curve[0][1]
    basket = [(curve[0][0], value)]
    for period in result.periods:
        value *= 1.0 + period.benchmark_return
        basket.append((period.exit_ts, value))
    equity = np.array([v for _, v in curve], dtype=np.float64)
    net = equity[1:] / equity[:-1] - 1.0
    costs = np.array([p.fees + p.slippage_cost for p in result.periods]) / equity[:-1]
    return tuple(basket), (net + costs, costs)


def _write_sidecars(rdir: Path, replay: PortfolioReplayResult, periods_per_year: int) -> None:
    """The standard sidecars, with the basket as the passive line and per-period costs."""
    basket, bar_returns = _basket_and_costs(replay)
    _run_sidecars.write_run_sidecars(
        rdir,
        equity=replay.backtest.equity_curve,
        trades=replay.backtest.trades,
        trace_result=dataclasses.replace(
            replay.backtest, benchmark_curve=basket, benchmark_kind=BASKET_KIND
        ),
        periods_per_year=periods_per_year,
        bar_returns=bar_returns,
    )


def _fold_frame(validated: ValidatedResult) -> pl.DataFrame:
    rows = [
        {
            "fold": fold["fold"],
            "train_start": datetime.fromisoformat(fold["train_start"]),
            "train_end": datetime.fromisoformat(fold["train_end"]),
            "validation_start": datetime.fromisoformat(fold["validation_start"]),
            "validation_end": datetime.fromisoformat(fold["validation_end"]),
            "test_start": datetime.fromisoformat(fold["test_start"]),
            "test_end": datetime.fromisoformat(fold["test_end"]),
        }
        for fold in validated.request.request["folds"]
    ]
    utc = pl.Datetime("us", "UTC")
    return pl.DataFrame(
        rows,
        schema={
            "fold": pl.Int64,
            "train_start": utc,
            "train_end": utc,
            "validation_start": utc,
            "validation_end": utc,
            "test_start": utc,
            "test_end": utc,
        },
    )


def _source_fingerprint(validated: ValidatedResult, exchange_dir: Path) -> str:
    payload = {
        "snapshot_hash": validated.request.request["snapshot_hash"],
        "panel_sha256": validated.request.request["panel"]["sha256"],
        "predictions_sha256": sha256_file(exchange_dir / "predictions.parquet"),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(
        b"project-alpha-ml-replay-source-v1\0" + canonical.encode("utf-8")
    ).hexdigest()


def _held_back(exchange_dir: Path, research_cutoff: datetime | None) -> reserve.Hold:
    """The hold-back the exported bundle recorded; nothing held when it recorded none.

    A held bundle's panel stops before the reserved day, so a later replay cut-off is capped.
    """
    text = None if research_cutoff is None else research_cutoff.date().isoformat()
    path = exchange_dir / RESERVE_FILENAME
    if not path.is_file():
        return reserve.Hold(None, text, 0)
    block = json.loads(path.read_text(encoding="utf-8")).get("reserve")
    count = block.get("held_back_bars") if isinstance(block, dict) else None
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise DataError(f"{RESERVE_FILENAME} in the exchange is not a hold-back record")
    capped = reserve.CUTOFF_DATE if text is None else min(text, reserve.CUTOFF_DATE)
    return reserve.Hold(None, capped, count)


def _check_cutoff(validated: ValidatedResult, research_cutoff: datetime) -> None:
    offset = research_cutoff.utcoffset()
    if research_cutoff.tzinfo is None or offset is None or offset.total_seconds() != 0:
        raise DataError("ML research cutoff must be timezone-aware UTC")
    if validated.request.sessions[-1] > research_cutoff:
        raise DataError("ML input panel contains sessions after the research cutoff")


def _identity(
    validated: ValidatedResult,
    exchange_dir: Path,
    held: reserve.Hold,
    *,
    starting_cash: float,
    periods_per_year: int,
    predictions_sha: str,
    result_sha: str,
) -> RunIdentity:
    request = validated.request.request
    return _runner.run_identity_for(
        {
            "command": "ml_replay",
            "snapshot_hash": request["snapshot_hash"],
            "config_hash": request["config_hash"],
            "worker_lock_hash": request["worker_lock_hash"],
            "predictions_sha256": predictions_sha,
            "worker_result_sha256": result_sha,
            "starting_cash": starting_cash,
            "periods_per_year": periods_per_year,
            "seed": request["seed"],
            "costs": request["costs"],
            **held.identity(),
        },
        source_fingerprint=_source_fingerprint(validated, exchange_dir),
    )


def _cost_sensitivity_frame(
    replay_bars: dict[str, list[Bar]],
    replay_targets: list[WeightTarget],
    costs: dict[str, Any],
    starting_cash: float,
) -> pl.DataFrame:
    """The same targets replayed at multiples of the request's fee and slippage."""
    cost_rows: list[dict[str, float]] = []
    for multiplier in (0.0, 0.5, 1.0, 2.0):
        scenario = run_weight_replay(
            replay_bars,
            replay_targets,
            starting_cash=starting_cash,
            fee_bps=float(costs["fee_bps"]) * multiplier,
            slippage_bps=float(costs["slippage_bps"]) * multiplier,
        )
        cost_rows.append(
            {
                "cost_multiplier": multiplier,
                "fee_bps": float(costs["fee_bps"]) * multiplier,
                "slippage_bps": float(costs["slippage_bps"]) * multiplier,
                "final_equity": scenario.backtest.final_equity,
                "total_return": scenario.backtest.final_equity / starting_cash - 1.0,
                "mean_turnover": float(np.mean([period.turnover for period in scenario.periods])),
            }
        )
    return pl.DataFrame(cost_rows)


def _feature_rows(validated: ValidatedResult) -> list[dict[str, object]]:
    """Per-fold feature importance from the worker diagnostics; empty when it reported none."""
    diagnostics = validated.result.get("diagnostics")
    folds = diagnostics.get("folds") if isinstance(diagnostics, dict) else None
    feature_rows: list[dict[str, object]] = []
    if isinstance(folds, list):
        for fold in folds:
            if not isinstance(fold, dict) or not isinstance(fold.get("feature_importance"), list):
                continue
            for feature in fold["feature_importance"]:
                if isinstance(feature, dict):
                    feature_rows.append(
                        {
                            "fold": fold.get("fold"),
                            "feature": feature.get("feature"),
                            "gain": feature.get("gain"),
                            "split_count": feature.get("split_count"),
                        }
                    )
    return feature_rows


def _publish_ensemble_artifacts(
    rdir: Path,
    validated: ValidatedResult,
    replay_bars: dict[str, list[Bar]],
    replay_targets: list[WeightTarget],
    costs: dict[str, Any],
    starting_cash: float,
) -> None:
    """Ensemble diagnostics, cost sensitivity and feature stability of an ensemble result."""
    ensemble = validated.ensemble_diagnostics
    if ensemble is None:
        return
    _artifacts.publish_artifact(rdir / "ensemble_diagnostics.parquet", ensemble.write_parquet)
    _artifacts.publish_artifact(
        rdir / "ml_cost_sensitivity.parquet",
        _cost_sensitivity_frame(replay_bars, replay_targets, costs, starting_cash).write_parquet,
    )
    feature_rows = _feature_rows(validated)
    if feature_rows:
        _artifacts.publish_artifact(
            rdir / "ml_feature_stability.parquet",
            pl.DataFrame(feature_rows).sort(["feature", "fold"]).write_parquet,
        )


def _manifest(
    validated: ValidatedResult,
    exchange_dir: Path,
    replay: PortfolioReplayResult,
    *,
    run_id: str,
    research_cutoff: str | None,
    metrics: dict[str, float | None],
    starting_cash: float,
    periods_per_year: int,
    predictions_sha: str,
    result_sha: str,
) -> dict[str, Any]:
    """The run's manifest, before the identity fields and the hold-back stamp."""
    request = validated.request.request
    reconciliation = replay.reconciled_order_fills()
    return {
        "schema_version": 3,
        "run_id": run_id,
        "command": "ml_replay",
        "authority": "alpha_canonical_execution_and_validation",
        "label": REPLAY_LABEL,
        "snapshot_hash": request["snapshot_hash"],
        "config_hash": request["config_hash"],
        "worker_lock_hash": request["worker_lock_hash"],
        "seed": request["seed"],
        "universe": list(validated.request.universe),
        "universe_membership": request["universe_membership"],
        "survivorship_warning": request["survivorship_warning"],
        "portfolio": request["portfolio"],
        "costs": request["costs"],
        "research_cutoff": research_cutoff,
        "starting_cash": starting_cash,
        "periods_per_year": periods_per_year,
        "n_oos_periods": len(replay.periods),
        "orders": replay.backtest.orders,
        "fills": replay.backtest.fills,
        "rejected": replay.backtest.rejected,
        "pretrade_rejections": len(replay.backtest.execution_rejections),
        "n_trades": len(replay.backtest.trades),
        "starting_equity": replay.backtest.starting_equity,
        "final_equity": replay.backtest.final_equity,
        "metrics": metrics,
        "worker": validated.result["worker"],
        "model_hashes": sorted(validated.predictions.get_column("model_hash").unique().to_list()),
        "source_artifacts": {
            "request_sha256": sha256_file(exchange_dir / "request.json"),
            "worker_result_sha256": result_sha,
            "predictions_sha256": predictions_sha,
            "panel_sha256": request["panel"]["sha256"],
            "ensemble_diagnostics_sha256": (
                sha256_file(exchange_dir / "ensemble_diagnostics.parquet")
                if validated.ensemble_diagnostics is not None
                else None
            ),
        },
        "validation": {
            "status": "warning",
            "execution_reconciled": len(reconciliation) == replay.backtest.fills,
            "close_t_open_t_plus_1": all(order.ts < fill.ts for order, fill in reconciliation),
            "finite_oos_returns": all(
                math.isfinite(period.net_return) for period in replay.periods
            ),
            "counterfactual_refit": False,
            "null_validation": "not_run_model_not_recomputed_under_counterfactual",
            "promotion_eligible": False,
        },
    }


def run_ml_replay(
    exchange_dir: Path,
    *,
    data_dir: Path,
    starting_cash: float = 1_000_000.0,
    periods_per_year: int = 252,
    research_cutoff: datetime | None = None,
) -> MlReplayRun:
    """Validate, execute, score, and immutably publish one OOS ML replay."""
    if periods_per_year < 1:
        raise DataError(f"periods_per_year must be >= 1, got {periods_per_year}")
    exchange_dir = Path(exchange_dir)
    validated = validate_result_bundle(exchange_dir)
    held = _held_back(exchange_dir, research_cutoff)
    if research_cutoff is not None:
        _check_cutoff(validated, research_cutoff)
    signals = replay_signal_frame(exchange_dir)
    if signals.is_empty():
        raise DataError("validated worker result contains no test predictions to replay")
    costs = validated.request.request["costs"]
    replay_bars = _bars(validated)
    replay_targets = _targets(signals)
    replay = run_weight_replay(
        replay_bars,
        replay_targets,
        starting_cash=starting_cash,
        fee_bps=float(costs["fee_bps"]),
        slippage_bps=float(costs["slippage_bps"]),
    )
    metrics = _metrics(replay, periods_per_year=periods_per_year)
    predictions_sha = sha256_file(exchange_dir / "predictions.parquet")
    result_sha = sha256_file(exchange_dir / "result.json")
    identity = _identity(
        validated,
        exchange_dir,
        held,
        starting_cash=starting_cash,
        periods_per_year=periods_per_year,
        predictions_sha=predictions_sha,
        result_sha=result_sha,
    )
    run_id = identity.run_id
    rdir = _artifacts.run_dir(data_dir, run_id)
    _write_sidecars(rdir, replay, periods_per_year)
    _artifacts.publish_artifact(
        rdir / "ml_predictions.parquet", validated.predictions.write_parquet
    )
    _artifacts.publish_artifact(rdir / "ml_signals.parquet", signals.write_parquet)
    _artifacts.publish_artifact(rdir / "ml_periods.parquet", _period_frame(replay).write_parquet)
    _artifacts.publish_artifact(rdir / "folds.parquet", _fold_frame(validated).write_parquet)
    _publish_ensemble_artifacts(rdir, validated, replay_bars, replay_targets, costs, starting_cash)
    manifest = _manifest(
        validated,
        exchange_dir,
        replay,
        run_id=run_id,
        research_cutoff=held.research_cutoff,
        metrics=metrics,
        starting_cash=starting_cash,
        periods_per_year=periods_per_year,
        predictions_sha=predictions_sha,
        result_sha=result_sha,
    )
    manifest.update(identity.manifest_fields())
    held.stamp(manifest)
    _artifacts.write_manifest(rdir, _artifacts.sanitize(manifest))
    return MlReplayRun(run_id=run_id, run_dir=rdir, manifest=_artifacts.read_manifest(rdir))
