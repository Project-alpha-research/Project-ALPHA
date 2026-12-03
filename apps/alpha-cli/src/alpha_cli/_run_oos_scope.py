"""Cut a fresh execution down to the evidence of its explicitly scored sessions."""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Sequence
from datetime import date, datetime
from typing import TYPE_CHECKING

from alpha_core import DataError

if TYPE_CHECKING:
    from alpha_backtest.results import BacktestResult


def _normalized_curve(
    rows: Sequence[tuple[datetime, float]], *, label: str
) -> list[tuple[datetime, float]]:
    if len(rows) < 2:
        raise DataError(f"{label} contains fewer than two scored sessions")
    first = float(rows[0][1])
    if not math.isfinite(first) or first <= 0.0:
        raise DataError(f"{label} begins with invalid equity {first!r}")
    return [(ts, float(value) / first) for ts, value in rows]


def _scope_execution(
    result: BacktestResult,
    *,
    equity: Sequence[tuple[datetime, float]],
    execution_dates: set[date],
    decision_dates: set[date],
) -> BacktestResult:
    """Keep only evidence which can affect the explicitly scored execution sessions."""
    orders = [row for row in result.order_trace if row.ts.date() in execution_dates]
    order_ids = {row.sequence_id: index for index, row in enumerate(orders, start=1)}
    scoped_orders = tuple(
        dataclasses.replace(row, sequence_id=order_ids[row.sequence_id]) for row in orders
    )
    scoped_fills = tuple(
        dataclasses.replace(
            row,
            sequence_id=index,
            order_sequence_id=order_ids[row.order_sequence_id],
        )
        for index, row in enumerate(
            (fill for fill in result.fill_trace if fill.order_sequence_id in order_ids),
            start=1,
        )
    )
    scoped_rejections = tuple(
        row for row in result.execution_rejections if row.ts.date() in execution_dates
    )
    trades = [
        trade
        for trade in result.trades
        if trade.entry_ts.date() in execution_dates and trade.exit_ts.date() in execution_dates
    ]
    benchmark = [row for row in result.benchmark_curve if row[0].date() in execution_dates]
    if benchmark:
        baseline = benchmark[0][1]
        benchmark = [(ts, value / baseline) for ts, value in benchmark]
    return dataclasses.replace(
        result,
        orders=len(scoped_orders),
        fills=len(scoped_fills),
        rejected=sum(row.status.upper() in {"DENIED", "REJECTED"} for row in scoped_orders)
        + len(scoped_rejections),
        trades=trades,
        equity_curve=list(equity),
        decision_trace=tuple(
            row for row in result.decision_trace if row.ts.date() in decision_dates
        ),
        indicator_trace=tuple(
            row for row in result.indicator_trace if row.ts.date() in decision_dates
        ),
        chart_annotations=tuple(
            row for row in result.chart_annotations if row.decision_ts.date() in decision_dates
        ),
        order_trace=scoped_orders,
        fill_trace=scoped_fills,
        execution_rejections=scoped_rejections,
        portfolio_state_trace=tuple(
            row for row in result.portfolio_state_trace if row.ts.date() in execution_dates
        ),
        benchmark_curve=tuple(benchmark),
    )
