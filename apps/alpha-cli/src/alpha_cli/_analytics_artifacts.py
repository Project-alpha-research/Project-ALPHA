"""Analytics Parquet artifacts: portfolio, null, trial, prop-firm and tradable-comparison series.

Each writer publishes one immutable sidecar through :func:`alpha_cli._artifacts.publish_artifact`;
callers must write these BEFORE the run manifest (the run-exists marker).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import polars as pl

from alpha_cli._artifacts import publish_artifact
from alpha_core import DataError
from alpha_validation import FloatArray

if TYPE_CHECKING:
    from alpha_cli._portfolio import PortfolioAllocation, PortfolioCorrelation


def write_portfolio_analytics(
    rdir: Path,
    *,
    source_run_id: str,
    snapshot_id: str | None,
    snapshot_hash: str | None,
    research_cutoff: str | None,
    allocations: Sequence[PortfolioAllocation],
    correlations: Sequence[PortfolioCorrelation],
) -> None:
    """Publish exact causal sleeve allocations and aligned-OOS correlation evidence."""
    allocation_frame = pl.DataFrame(
        [
            {
                "source_run_id": source_run_id,
                "snapshot_id": snapshot_id,
                "snapshot_hash": snapshot_hash,
                "research_cutoff": research_cutoff,
                "frequency": "1d",
                "start_ts": row.start_ts,
                "ts": row.ts,
                "symbol": row.symbol,
                "weight": row.weight,
                "leg_return": row.leg_return,
                "contribution": row.contribution,
                "leg_gross_exposure": row.leg_gross_exposure,
                "leg_net_exposure": row.leg_net_exposure,
                "weighted_gross_exposure": row.weighted_gross_exposure,
                "weighted_net_exposure": row.weighted_net_exposure,
            }
            for row in allocations
        ],
        schema={
            "source_run_id": pl.String(),
            "snapshot_id": pl.String(),
            "snapshot_hash": pl.String(),
            "research_cutoff": pl.String(),
            "frequency": pl.String(),
            "start_ts": pl.Datetime(time_unit="us", time_zone="UTC"),
            "ts": pl.Datetime(time_unit="us", time_zone="UTC"),
            "symbol": pl.String(),
            "weight": pl.Float64(),
            "leg_return": pl.Float64(),
            "contribution": pl.Float64(),
            "leg_gross_exposure": pl.Float64(),
            "leg_net_exposure": pl.Float64(),
            "weighted_gross_exposure": pl.Float64(),
            "weighted_net_exposure": pl.Float64(),
        },
    ).sort("ts", "symbol")
    correlation_frame = pl.DataFrame(
        [
            {
                "source_run_id": source_run_id,
                "snapshot_id": snapshot_id,
                "snapshot_hash": snapshot_hash,
                "research_cutoff": research_cutoff,
                "asset_a": row.asset_a,
                "asset_b": row.asset_b,
                "metric_name": row.metric_name,
                "metric_unit": row.metric_unit,
                "correlation": row.correlation,
                "sample_count": row.sample_count,
                "aligned_oos": row.aligned_oos,
                "frequency": row.frequency,
                "oos_start": row.oos_start,
                "oos_end": row.oos_end,
                "association_not_causation": row.association_not_causation,
            }
            for row in correlations
        ],
        schema={
            "source_run_id": pl.String(),
            "snapshot_id": pl.String(),
            "snapshot_hash": pl.String(),
            "research_cutoff": pl.String(),
            "asset_a": pl.String(),
            "asset_b": pl.String(),
            "metric_name": pl.String(),
            "metric_unit": pl.String(),
            "correlation": pl.Float64(),
            "sample_count": pl.Int64(),
            "aligned_oos": pl.Boolean(),
            "frequency": pl.String(),
            "oos_start": pl.String(),
            "oos_end": pl.String(),
            "association_not_causation": pl.Boolean(),
        },
    ).sort("asset_a", "asset_b")
    rdir.mkdir(parents=True, exist_ok=True)
    publish_artifact(rdir / "portfolio_allocations.parquet", allocation_frame.write_parquet)
    publish_artifact(rdir / "correlations.parquet", correlation_frame.write_parquet)


def write_nulls(rdir: Path, *, tiers: Sequence[tuple[str, Sequence[float]]]) -> None:
    """Write ``nulls.parquet`` — the raw per-tier null distributions behind a gauntlet run.

    One row per (tier, path): ``tier`` String, ``path_index`` Int64, ``statistic`` Float64,
    sorted by (tier, path_index) regardless of caller order. Statistics are finite by construction
    (the null generators fail loud on non-finite paths). Deterministic: fixed column order, pinned
    dtypes, no wall-clock. Callers must write this BEFORE the manifest (the run-exists marker).
    """
    names = [name for name, _ in tiers]
    if len(set(names)) != len(names):
        raise DataError(f"duplicate null tiers: {names}")
    tier_col: list[str] = []
    idx_col: list[int] = []
    stat_col: list[float] = []
    for name, stats in sorted(tiers, key=lambda pair: pair[0]):
        tier_col.extend([name] * len(stats))
        idx_col.extend(range(len(stats)))
        stat_col.extend(float(v) for v in stats)
    frame = pl.DataFrame(
        {"tier": tier_col, "path_index": idx_col, "statistic": stat_col},
        schema={"tier": pl.String(), "path_index": pl.Int64(), "statistic": pl.Float64()},
    )
    rdir.mkdir(parents=True, exist_ok=True)
    publish_artifact(rdir / "nulls.parquet", frame.write_parquet)


def write_trials(
    rdir: Path,
    *,
    matrix: FloatArray,
    trial_indices: Sequence[int] | None = None,
) -> None:
    """Write ``trials.parquet`` — the ``(n_oos × n_configs)`` OOS return matrix behind a sweep.

    One row per (trial, step): ``trial`` Int64 (config index, aligned with the manifest's
    ``configs``/``sharpes``), ``step`` Int64 (position in the concatenated walk-forward OOS
    stream), ``oos_return`` Float64, sorted by (trial, step). Deterministic: fixed column order,
    pinned dtypes, no wall-clock. Callers must write this BEFORE the manifest (the run-exists
    marker).
    """
    if matrix.ndim != 2:
        raise DataError(f"trials matrix must be 2-D (n_oos × n_configs), got shape {matrix.shape}")
    n_oos, n_configs = matrix.shape
    indices = list(range(n_configs)) if trial_indices is None else list(trial_indices)
    if len(indices) != n_configs:
        raise DataError(
            f"trial index count {len(indices)} does not match matrix columns {n_configs}"
        )
    if len(set(indices)) != len(indices) or any(index < 0 for index in indices):
        raise DataError("trial indices must be unique non-negative integers")
    frame = pl.DataFrame(
        {
            "trial": np.repeat(np.asarray(indices, dtype=np.int64), n_oos),
            "step": np.tile(np.arange(n_oos, dtype=np.int64), n_configs),
            "oos_return": np.ascontiguousarray(matrix.T).reshape(-1),
        },
        schema={"trial": pl.Int64(), "step": pl.Int64(), "oos_return": pl.Float64()},
    )
    rdir.mkdir(parents=True, exist_ok=True)
    publish_artifact(rdir / "trials.parquet", frame.write_parquet)


def write_propfirm_paths(
    rdir: Path,
    *,
    passed: Sequence[bool],
    busted: Sequence[bool],
    days_to_pass: Sequence[float],
    payout: Sequence[float],
) -> None:
    """Write ``propfirm_paths.parquet`` — a prop-firm run's per-path Monte-Carlo outcomes.

    One row per path, sorted by ``path_index`` Int64 (0..n-1): ``passed``/``busted`` Boolean,
    ``days_to_pass`` Float64 (NaN when the path never passed — this is Parquet, not the manifest,
    so NaN is representable) and ``payout`` Float64. Deterministic: fixed column order, pinned
    dtypes, no wall-clock. Callers must write this BEFORE the manifest (the run-exists marker).
    """
    n = len(passed)
    if not len(busted) == len(days_to_pass) == len(payout) == n:
        raise DataError(
            f"propfirm path arrays misaligned: {n}/{len(busted)}/{len(days_to_pass)}/{len(payout)}"
        )
    frame = pl.DataFrame(
        {
            "path_index": list(range(n)),
            "passed": list(passed),
            "busted": list(busted),
            "days_to_pass": [float(v) for v in days_to_pass],
            "payout": [float(v) for v in payout],
        },
        schema={
            "path_index": pl.Int64(),
            "passed": pl.Boolean(),
            "busted": pl.Boolean(),
            "days_to_pass": pl.Float64(),
            "payout": pl.Float64(),
        },
    )
    rdir.mkdir(parents=True, exist_ok=True)
    publish_artifact(rdir / "propfirm_paths.parquet", frame.write_parquet)


def write_tradable_comparison(
    rdir: Path, dates: Sequence[datetime], equity: Sequence[float], market: Sequence[float]
) -> None:
    """Keep the exact post-warm-up samples for both tradable-period figures."""
    frame = pl.DataFrame({"ts": dates, "strategy_equity": equity, "benchmark_equity": market})
    publish_artifact(rdir / "tradable_comparison.parquet", frame.write_parquet)
