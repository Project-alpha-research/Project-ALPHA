"""The tearsheet of ``alpha backtest portfolio``."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from alpha_cli import _artifacts


def _portfolio_tearsheet(rdir: Path, result: Any, weighting: str) -> None:
    """Publish the basket tearsheet under the run directory."""
    from alpha_validation import render_returns_tearsheet

    _artifacts.publish_artifact(
        rdir / "tearsheet.html",
        lambda path: render_returns_tearsheet(
            result.portfolio_returns,
            result.portfolio_timestamps,
            title=f"ALPHA Portfolio — {', '.join(result.symbols)} ({weighting})",
            summary_rows=[
                ("OOS Sharpe", f"{result.metrics['sharpe']:.3f}"),
                (
                    "Sharpe 95% CI",
                    f"[{result.sharpe_ci.lower:.2f}, {result.sharpe_ci.upper:.2f}]",
                ),
                ("CAGR", f"{result.metrics['cagr']:.3f}"),
                ("Max drawdown", f"{result.metrics['max_drawdown']:.3f}"),
                ("Probabilistic Sharpe", f"{result.psr:.3f}"),
                ("Periods", str(result.n_periods)),
                ("Legs", ", ".join(f"{leg.symbol}={leg.weight:.2f}" for leg in result.legs)),
            ],
            output_path=path,
        ),
    )
