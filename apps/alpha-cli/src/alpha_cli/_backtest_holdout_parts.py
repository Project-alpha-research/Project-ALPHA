"""The helpers of ``alpha backtest holdout``: its dates, statistics, manifest and line."""

from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np

from alpha_cli import _artifacts, _runner
from alpha_core import DataError
from alpha_validation import annualized_volatility, cagr, max_drawdown, sharpe_ratio


def _holdout_date(value: str, label: str) -> date:
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise DataError(f"{label} must be canonical YYYY-MM-DD") from exc
    if parsed.isoformat() != value:
        raise DataError(f"{label} must be canonical YYYY-MM-DD")
    return parsed


def _holdout_line(
    symbol: str, run_id: str, sharpe: float | None, sessions: int, min_sharpe: float
) -> str:
    """The locked-holdout line: the number, the plain comparison and the level of the old grade."""
    if sharpe is None:
        found = f"Sharpe unavailable over {sessions} sessions."
    else:
        side = "at or above" if sharpe >= min_sharpe else "below"
        found = (
            f"Sharpe {sharpe:.3f} over {sessions} sessions is {side} {min_sharpe:g}, "
            "the minimum Sharpe set for this run."
        )
    old = f"The level used by the old grade: Sharpe at least {min_sharpe:g}."
    return f"locked holdout {symbol} -> run {run_id}: {found} {old}"


def _holdout_stats(
    equity: Any, periods_per_year: int, min_sharpe: float
) -> tuple[Any, float, float | None, bool]:
    """The base-1 equity, its volatility, its Sharpe and whether that clears ``min_sharpe``."""
    values = np.asarray([value for _, value in equity], dtype=np.float64)
    normalized = values / values[0]
    returns = normalized[1:] / normalized[:-1] - 1.0
    volatility = annualized_volatility(returns, periods_per_year=periods_per_year)
    sharpe = (
        sharpe_ratio(returns, periods_per_year=periods_per_year)
        if returns.size >= 2 and float(np.std(returns, ddof=1)) > 0.0
        else None
    )
    passed = sharpe is not None and sharpe >= min_sharpe
    return normalized, volatility, sharpe, passed


def _holdout_manifest(
    identity: Any,
    symbol: str,
    snapshot_id: str | None,
    spec: _runner.RunSpec,
    scoped: Any,
    holdout: tuple[str, str, str],
    stats: tuple[Any, float, float | None, bool],
    min_sharpe: float,
    research_gate_override: bool,
) -> dict[str, Any]:
    """The ``backtest holdout`` manifest.

    ``holdout`` is (start, end, spec hash) as revealed; ``stats`` is ``_holdout_stats``.
    """
    holdout_start, holdout_end, holdout_spec_hash = holdout
    normalized, volatility, sharpe, passed = stats
    periods_per_year = spec.periods_per_year
    manifest: dict[str, Any] = _artifacts.sanitize(
        {
            "schema_version": 1,
            "run_id": identity.run_id,
            "command": "backtest_holdout",
            "symbol": symbol,
            "snapshot_id": snapshot_id,
            "params": vars(spec),
            "holdout_start": holdout_start,
            "holdout_end": holdout_end,
            "holdout_spec_hash": holdout_spec_hash,
            "holdout_policy": "fixed_candidate_one_shot_after_owner_reveal",
            "warmup_history_included": True,
            "holdout_execution_boundary": "fresh_portfolio_after_causal_indicator_priming",
            "holdout_trace_scope": (
                "scored_holdout_sessions_plus_originating_prior_close_decision"
            ),
            "min_sharpe": min_sharpe,
            "passed": passed,
            "metrics": {
                "total_return": float(normalized[-1] - 1.0),
                "cagr": cagr(normalized, periods_per_year=periods_per_year),
                "annual_volatility": volatility,
                "sharpe": sharpe,
                "max_drawdown": max_drawdown(normalized),
            },
            "n_scored_sessions": len(scoped.equity_curve),
            "n_trades": len(scoped.trades),
            "rejected": scoped.rejected,
            "pretrade_rejections": len(scoped.execution_rejections),
            **_artifacts.research_gate_override_fields(research_gate_override),
            **identity.manifest_fields(),
        }
    )
    return manifest
