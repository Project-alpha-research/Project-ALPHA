"""Run sidecars: the equity curve, trade log and native tear-sheet Parquet beside a run manifest.

``write_run`` publishes the sidecars and then the ``manifest.json`` completion marker; every
artifact goes through :func:`alpha_cli._artifacts.publish_artifact`.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import polars as pl

from alpha_cli._artifacts import publish_artifact, write_execution_trace, write_manifest
from alpha_cli._execution_trace_schemas import _TRADES_SCHEMA
from alpha_cli._native_tearsheet import native_tearsheet_frames
from alpha_core import DataError
from alpha_validation import FloatArray, to_returns
from alpha_validation.native_tearsheet import TradeObservation

if TYPE_CHECKING:
    from alpha_backtest.results import BacktestResult, Trade


def write_equity_curve(
    rdir: Path,
    *,
    baseline_ts: datetime,
    timestamps: Sequence[datetime],
    returns: Sequence[float],
    periods_per_year: int = 252,
    gross_exposure: Sequence[float] | None = None,
    net_exposure: Sequence[float] | None = None,
    turnover: Sequence[float] | None = None,
) -> None:
    """Write a returns-level ``equity_curve.parquet`` (validate-run schema, base 1.0).

    Convention (see ``_portfolio``): ``returns[i]`` realizes at ``timestamps[i]``, so the stored
    curve is a leading ``(baseline_ts, 1.0)`` point followed by ``equity[i] = prod(1 + r[0..i])``
    at ``timestamps[i]`` — the same length-N+1, leading-1.0 shape as a gauntlet run's OOS curve.
    ``read_equity`` + ``to_returns`` therefore recovers the FULL return stream (``alpha propfirm
    --from-run`` / ``alpha risk scenario``). Deterministic: fixed column order, pinned dtypes,
    strictly-increasing rows by construction. Callers must write this BEFORE the manifest (the
    run-exists marker).
    """
    if len(timestamps) != len(returns):
        raise DataError(
            f"equity curve misaligned: {len(timestamps)} timestamps vs {len(returns)} returns"
        )
    if timestamps and baseline_ts >= timestamps[0]:
        raise DataError(
            f"baseline_ts {baseline_ts} must precede the first realization ts {timestamps[0]}"
        )
    equity = [1.0]
    for r in returns:
        equity.append(equity[-1] * (1.0 + float(r)))
    frame = pl.DataFrame(
        {"ts": [baseline_ts, *timestamps], "equity": equity},
        schema={"ts": pl.Datetime(time_unit="us", time_zone="UTC"), "equity": pl.Float64()},
    )
    rdir.mkdir(parents=True, exist_ok=True)
    publish_artifact(rdir / "equity_curve.parquet", frame.write_parquet)
    write_native_tearsheet(
        rdir,
        equity=list(zip([baseline_ts, *timestamps], equity, strict=True)),
        periods_per_year=periods_per_year,
        gross_exposure=gross_exposure,
        net_exposure=net_exposure,
        turnover=turnover,
    )


def write_native_tearsheet(
    rdir: Path,
    *,
    equity: Sequence[tuple[datetime, float]],
    periods_per_year: int,
    trace_result: BacktestResult | None = None,
    trades: Sequence[Trade] | None = None,
    gross_exposure: Sequence[float] | None = None,
    net_exposure: Sequence[float] | None = None,
    turnover: Sequence[float] | None = None,
) -> None:
    """Publish Python-authoritative analytics consumed by the native workstation report."""
    if trace_result is not None and any(
        value is not None for value in (gross_exposure, net_exposure, turnover)
    ):
        raise DataError("direct portfolio analytics cannot be combined with trace_result")
    benchmark_equity: list[float] | None = None
    benchmark_kind: str | None = None
    if trace_result is not None and trace_result.portfolio_state_trace:
        by_ts = {row.ts: row for row in trace_result.portfolio_state_trace}
        if len(by_ts) != len(trace_result.portfolio_state_trace):
            raise DataError("portfolio state trace has duplicate timestamps")
        starts = [ts for ts, _ in equity[:-1]]
        missing = [ts for ts in starts if ts not in by_ts]
        if missing:
            raise DataError(
                "portfolio state trace does not cover native tear-sheet interval starts: "
                + ", ".join(ts.isoformat() for ts in missing[:3])
            )
        gross_exposure = [by_ts[ts].gross_exposure for ts in starts]
        net_exposure = [by_ts[ts].net_exposure for ts in starts]
        turnover = [by_ts[ts].turnover for ts in starts]
    if trace_result is not None and trace_result.benchmark_curve:
        benchmark_by_ts = dict(trace_result.benchmark_curve)
        if len(benchmark_by_ts) != len(trace_result.benchmark_curve):
            raise DataError("benchmark curve has duplicate timestamps")
        timestamps = [ts for ts, _ in equity]
        missing = [ts for ts in timestamps if ts not in benchmark_by_ts]
        if missing:
            raise DataError(
                "benchmark curve does not cover native tear-sheet equity points: "
                + ", ".join(ts.isoformat() for ts in missing[:3])
            )
        benchmark_equity = [benchmark_by_ts[ts] for ts in timestamps]
        benchmark_kind = trace_result.benchmark_kind
        if benchmark_kind is None:
            raise DataError("benchmark curve requires a benchmark_kind")
    trade_observations = (
        [
            TradeObservation(
                side=trade.side,
                realized_pnl=trade.realized_pnl,
                realized_return=trade.realized_return,
                entry_ts=trade.entry_ts,
                exit_ts=trade.exit_ts,
            )
            for trade in trades
        ]
        if trades is not None
        else None
    )
    for filename, frame in native_tearsheet_frames(
        equity,
        periods_per_year=periods_per_year,
        gross_exposure=gross_exposure,
        net_exposure=net_exposure,
        turnover=turnover,
        benchmark_equity=benchmark_equity,
        benchmark_kind=benchmark_kind,
        trades=trade_observations,
    ).items():
        publish_artifact(rdir / filename, frame.write_parquet)


def write_run(
    rdir: Path,
    *,
    manifest: dict[str, Any],
    equity: Sequence[tuple[datetime, float]],
    trades: Sequence[Trade],
    trace_result: BacktestResult | None = None,
    periods_per_year: int = 252,
) -> None:
    """Write ``equity_curve.parquet`` + ``trades.parquet`` + ``manifest.json`` into ``rdir``.

    The manifest is written LAST (atomically): every reader treats ``manifest.json`` as the
    marker that a run exists, so a crash mid-write leaves an invisible partial directory, never a
    listed run with missing series.
    """
    write_run_sidecars(
        rdir,
        equity=equity,
        trades=trades,
        trace_result=trace_result,
        periods_per_year=periods_per_year,
    )
    write_manifest(rdir, manifest)


def write_run_sidecars(
    rdir: Path,
    *,
    equity: Sequence[tuple[datetime, float]],
    trades: Sequence[Trade],
    trace_result: BacktestResult | None = None,
    periods_per_year: int = 252,
    bar_returns: tuple[FloatArray, FloatArray] | None = None,
) -> None:
    """Atomically publish the standard Parquet sidecars without a completion marker."""
    rdir.mkdir(parents=True, exist_ok=True)
    equity_frame = pl.DataFrame(
        {"ts": [ts for ts, _ in equity], "equity": [v for _, v in equity]},
        schema={"ts": pl.Datetime(time_unit="us", time_zone="UTC"), "equity": pl.Float64()},
    )
    if bar_returns is not None:
        gross, costs = bar_returns
        net = to_returns(equity_frame["equity"].to_numpy())
        if (
            gross.shape != net.shape
            or costs.shape != net.shape
            or not np.isfinite(gross).all()
            or not np.isfinite(costs).all()
            or np.any(costs < 0)
            or not np.allclose(net, gross - costs, rtol=0, atol=1e-12)
        ):
            raise DataError(
                "Scored equity requires net_return = gross_return - cost_return per bar"
            )
        equity_frame = equity_frame.with_columns(
            pl.Series("gross_return", np.r_[0.0, gross]),
            pl.Series("cost_return", np.r_[0.0, costs]),
        )
    publish_artifact(rdir / "equity_curve.parquet", equity_frame.write_parquet)
    rows = [dataclasses.asdict(t) for t in trades]
    frame = (
        pl.DataFrame(rows, schema=_TRADES_SCHEMA) if rows else pl.DataFrame(schema=_TRADES_SCHEMA)
    )
    publish_artifact(rdir / "trades.parquet", frame.write_parquet)
    if len(equity) >= 2:
        write_native_tearsheet(
            rdir,
            equity=equity,
            periods_per_year=periods_per_year,
            trace_result=trace_result,
            trades=trades,
        )
    if trace_result is not None:
        write_execution_trace(rdir, trace_result)
