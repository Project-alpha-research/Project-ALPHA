"""``alpha optim grid``: sweep a strategy's parameters and judge the winner for overfitting.

Unlike a naive sweep that reports the best Sharpe, this reports the *selected* config together with
its Deflated Sharpe, PBO, and Hansen-SPA verdict — so a config that only won the in-sample lottery
is flagged rather than trusted. Artifacts land under ``data_dir/optim/<run_id>/manifest.json``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

import typer

from alpha_cli import _analytics_artifacts, _artifacts, _mcpt, _optim, _runner, _seeds
from alpha_cli._artifacts import sanitize
from alpha_cli._identity import RunIdentity
from alpha_cli.spine import reserve
from alpha_core import Bar, CorporateAction, DataError
from alpha_core.config import AlphaSettings

optim_app = typer.Typer(
    help="Parameter sweeps judged for overfitting (Deflated Sharpe + PBO + SPA)."
)

# monkeypatchable bar-load seam (mirrors validate_cmds); tests point it at a fixture store
_load_bars = _runner.load_bars
_load_dividends = _runner.load_dividends


def _parse_axes(axes: list[str] | None) -> dict[str, list[float]]:
    """Parse repeatable ``--grid name=v1,v2,...`` options into a ``{name: [values]}`` grid."""
    grid: dict[str, list[float]] = {}
    for item in axes or []:
        if "=" not in item:
            raise typer.BadParameter(f"--grid must be name=v1,v2,..., got {item!r}")
        name, _, raw = item.partition("=")
        # Accept CLI-conventional hyphens (e.g. `vol-window`) and map to the canonical snake_case
        # RunSpec field (`vol_window`); else the axis silently becomes an ignored strategy param.
        name = name.strip().replace("-", "_")
        if name in grid:
            raise typer.BadParameter(f"duplicate --grid axis {name!r}")
        try:
            values = [float(v) for v in raw.split(",") if v != ""]
        except ValueError as exc:
            raise typer.BadParameter(f"--grid {name!r} values must be numeric: {raw!r}") from exc
        if not name or not values:
            raise typer.BadParameter(f"--grid axis is empty: {item!r}")
        grid[name] = values
    if not grid:
        raise typer.BadParameter("provide at least one --grid name=v1,v2,... axis")
    return grid


def _selection_line(result: _optim.OptimResult, dsr_threshold: float, alpha: float) -> str:
    """Selection numbers with the plain comparison, then the levels of the old grade."""
    assert result.dsr is not None and result.pbo is not None  # noqa: S101
    assert result.spa is not None and result.reality_check is not None  # noqa: S101
    side = "at least" if result.dsr.dsr >= dsr_threshold else "below"
    return (
        f"  deflated Sharpe {result.dsr.dsr:.3f} is {side} {dsr_threshold:g}; "
        f"PBO {result.pbo.pbo:.3f}; SPA p {result.spa.p_value:.3f}; "
        f"RC p {result.reality_check.p_value:.3f}. The level used by the old grade: "
        f"deflated Sharpe at least {dsr_threshold:g}, PBO at most 0.5, SPA p at most {alpha:g}."
    )


@optim_app.command()
def grid(
    symbol: str,
    axis: Annotated[
        list[str] | None, typer.Option("--grid", help="sweep axis: name=v1,v2,...")
    ] = None,
    strategy: str = "ts_momentum",
    lookback: int = 252,
    skip: int = 21,
    vol_window: int = 63,
    target_vol: float = 0.15,
    rebalance_every: int = 21,
    max_leverage: float = 1.0,
    allow_short: bool | None = None,  # default: MARGIN->True, CASH->False
    fee_bps: float = 1.0,
    slippage_bps: float = 2.0,
    starting_cash: float = 1_000_000.0,
    account_type: str = "CASH",
    periods_per_year: int = 252,
    train_size: int = 504,
    test_size: int = 63,
    embargo: int = 5,
    anchored: bool = False,
    param: list[str] | None = None,
    pbo_blocks: int = 10,
    n_resamples: int = 2000,
    mean_block: float = 5.0,
    dsr_threshold: float = 0.95,
    alpha: float = 0.05,
    seed: int | None = None,
    max_workers: int | None = None,
    snapshot: str | None = None,
    as_of: str | None = typer.Option(None, "--as-of", help="inclusive research cutoff YYYY-MM-DD"),
    research_gate_override: bool = typer.Option(
        False,
        "--research-gate-override",
        help="watermark this run EXPLORATORY / RESEARCH GATE NOT COMPLETED "
        "(launched under an owner research-gate override)",
    ),
) -> None:
    """Sweep SYMBOL over the ``--grid`` axes and report the overfitting-aware best config."""
    settings = AlphaSettings()
    resolved_seed = seed if seed is not None else settings.random_seed
    grid_axes = _parse_axes(axis)
    base = _runner.RunSpec(
        lookback=lookback,
        skip=skip,
        vol_window=vol_window,
        target_vol=target_vol,
        rebalance_every=rebalance_every,
        max_leverage=max_leverage,
        allow_short=_runner.resolve_allow_short(allow_short, account_type),
        periods_per_year=periods_per_year,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
        starting_cash=starting_cash,
        account_type=account_type,
        train_size=train_size,
        test_size=test_size,
        embargo=embargo,
        anchored=anchored,
        strategy_name=strategy,
        strategy_params=_runner.parse_strategy_params(strategy, param),
    )
    try:
        held = reserve.hold(symbol, data_dir=settings.data_dir, as_of=as_of, snapshot_id=snapshot)
        bars, snapshot_id = _load_bars(
            symbol, data_dir=settings.data_dir, snapshot_id=snapshot, as_of=held.as_of
        )
        dividends = _load_dividends(
            symbol,
            data_dir=settings.data_dir,
            snapshot_id=snapshot,
            as_of=held.as_of,
        )
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _sweep_grid(
        symbol,
        base,
        grid_axes,
        settings=settings,
        held=held,
        bars=bars,
        dividends=dividends,
        snapshot_id=snapshot_id,
        pbo_blocks=pbo_blocks,
        n_resamples=n_resamples,
        mean_block=mean_block,
        dsr_threshold=dsr_threshold,
        alpha=alpha,
        resolved_seed=resolved_seed,
        max_workers=max_workers,
        research_gate_override=research_gate_override,
    )


def _sweep_grid(
    symbol: str,
    base: _runner.RunSpec,
    grid_axes: dict[str, list[float]],
    *,
    settings: AlphaSettings,
    held: reserve.Hold,
    bars: list[Bar],
    dividends: list[CorporateAction],
    snapshot_id: str | None,
    pbo_blocks: int,
    n_resamples: int,
    mean_block: float,
    dsr_threshold: float,
    alpha: float,
    resolved_seed: int,
    max_workers: int | None,
    research_gate_override: bool,
) -> None:
    """Identify and run the sweep on the loaded data, then publish and report it."""
    identity = _runner.run_identity_for(
        {
            "command": "optim_grid",
            "symbol": symbol,
            "snapshot_id": snapshot_id,
            "grid": {k: list(v) for k, v in grid_axes.items()},
            "pbo_blocks": pbo_blocks,
            "n_resamples": n_resamples,
            "mean_block": mean_block,
            "dsr_threshold": dsr_threshold,
            "alpha": alpha,
            "seed": resolved_seed,
            **held.identity(),
            **_artifacts.research_gate_override_identity(research_gate_override),
            **vars(base),
        },
        source_fingerprint=_runner.source_fingerprint(bars, dividends=dividends),
        snapshot_hash=_runner.verified_snapshot_hash(settings.data_dir, snapshot_id),
    )
    run_id = identity.run_id
    try:
        result = _optim.run_optimization(
            bars,
            base,
            grid_axes,
            pbo_blocks=pbo_blocks,
            n_resamples=n_resamples,
            mean_block=mean_block,
            dsr_threshold=dsr_threshold,
            alpha=alpha,
            seed=resolved_seed,
            max_workers=max_workers,
            dividends=dividends,
            data_dir=settings.data_dir,
        )
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc

    rdir = settings.data_dir / "optim" / run_id
    _publish_grid(
        rdir,
        result,
        identity=identity,
        held=held,
        symbol=symbol,
        snapshot_id=snapshot_id,
        research_gate_override=research_gate_override,
    )
    _echo_report(
        result,
        held=held,
        symbol=symbol,
        rdir=rdir,
        dsr_threshold=dsr_threshold,
        alpha=alpha,
    )


def _publish_grid(
    rdir: Path,
    result: _optim.OptimResult,
    *,
    identity: RunIdentity,
    held: reserve.Hold,
    symbol: str,
    snapshot_id: str | None,
    research_gate_override: bool,
) -> None:
    """Write the sweep's artifacts under ``rdir``, the manifest last."""
    rdir.mkdir(parents=True, exist_ok=True)
    # Publish every declared outcome and the aligned successful matrix before the manifest marker.
    _optim.write_trial_ledger(rdir, result.outcomes)
    matrix_trial_indices = (
        result.successful_trial_indices
        if result.oos_matrix.shape[1] == len(result.successful_trial_indices)
        else ()
    )
    _analytics_artifacts.write_trials(
        rdir,
        matrix=result.oos_matrix,
        trial_indices=matrix_trial_indices,
    )
    manifest = _manifest(
        result,
        run_id=identity.run_id,
        symbol=symbol,
        snapshot_id=snapshot_id,
        research_cutoff=held.research_cutoff,
    )
    held.stamp(manifest)
    manifest.update(_artifacts.research_gate_override_fields(research_gate_override))
    manifest.update(identity.manifest_fields())
    _artifacts.write_manifest(rdir, manifest)


def _echo_report(
    result: _optim.OptimResult,
    *,
    held: reserve.Hold,
    symbol: str,
    rdir: Path,
    dsr_threshold: float,
    alpha: float,
) -> None:
    """Print the summary of a published sweep; ``rdir`` is named by its run id."""
    lines = [
        f"optim {symbol} -> run {rdir.name}: {result.n_configs} declared configs "
        f"({result.n_successful_configs} successful)",
    ]
    if result.best_config is not None and result.best_sharpe is not None:
        best = ", ".join(f"{key}={value:g}" for key, value in result.best_config)
        lines.append(f"  best: {best} (OOS Sharpe {result.best_sharpe:.3f})")
    if (
        result.dsr is not None
        and result.pbo is not None
        and result.spa is not None
        and result.reality_check is not None
    ):
        lines.append(
            _selection_line(result, dsr_threshold, alpha),
        )
    if result.analysis_error is not None:
        lines.append(f"  analysis failure: {result.analysis_error}")
    lines.append(f"  manifest at {rdir / 'manifest.json'}")
    if held.say():
        lines.append(f"  {held.say()}")
    typer.echo("\n".join(lines))


def _manifest(
    result: _optim.OptimResult,
    *,
    run_id: str,
    symbol: str,
    snapshot_id: str | None,
    research_cutoff: str | None = None,
) -> dict[str, Any]:
    """Byte-stable summary manifest for a sweep (configs, per-config Sharpe, the four verdicts)."""
    status_counts = {
        status: sum(outcome.status == status for outcome in result.outcomes)
        for status in ("passed", "failed", "pruned", "rejected")
    }
    manifest = {
        "schema_version": 1,
        "run_id": run_id,
        "command": "optim_grid",
        "symbol": symbol,
        "snapshot_id": snapshot_id,
        "research_cutoff": research_cutoff,
        "n_configs": result.n_configs,
        "n_successful_configs": result.n_successful_configs,
        "n_oos": result.n_oos,
        "best_config": (
            [list(pair) for pair in result.best_config] if result.best_config is not None else []
        ),
        "best_sharpe": result.best_sharpe,
        "dsr": (
            {
                "psr": result.dsr.psr,
                "dsr": result.dsr.dsr,
                "expected_max_sharpe": result.dsr.expected_max_sharpe,
                "n_trials": result.dsr.n_trials,
                "passed": result.dsr.passed,
            }
            if result.dsr is not None
            else None
        ),
        "pbo": (
            {
                "pbo": result.pbo.pbo,
                "n_splits": result.pbo.n_splits,
                "passed": result.pbo.passed,
            }
            if result.pbo is not None
            else None
        ),
        "reality_check": (
            {
                "p_value": result.reality_check.p_value,
                "passed": result.reality_check.passed,
            }
            if result.reality_check is not None
            else None
        ),
        "spa": (
            {"p_value": result.spa.p_value, "passed": result.spa.passed}
            if result.spa is not None
            else None
        ),
        "configs": [[list(pair) for pair in c] for c in result.configs],
        "sharpes": result.sharpes.tolist(),
        "successful_trial_indices": list(result.successful_trial_indices),
        "analysis_trial_indices": (
            list(result.successful_trial_indices)
            if result.oos_matrix.shape[1] == len(result.successful_trial_indices)
            else []
        ),
        "trial_status_counts": status_counts,
        "trial_outcomes": [
            {
                "trial": outcome.trial_index,
                "status": outcome.status,
                "config_fingerprint": outcome.config_fingerprint,
                "error": outcome.error,
                "n_oos": len(outcome.oos_returns),
                "annualized_sharpe": outcome.annualized_sharpe,
            }
            for outcome in result.outcomes
        ],
        "analysis_error": result.analysis_error,
        "analysis_status": "failed" if result.analysis_error is not None else "completed",
        "passed": result.passed,
    }
    return {k: sanitize(v) for k, v in manifest.items()}


@optim_app.command()
def mcpt(
    symbol: str,
    axis: Annotated[
        list[str] | None, typer.Option("--grid", help="sweep axis: name=v1,v2,...")
    ] = None,
    strategy: str = "ts_momentum",
    lookback: int = 252,
    skip: int = 21,
    vol_window: int = 63,
    target_vol: float = 0.15,
    rebalance_every: int = 21,
    max_leverage: float = 1.0,
    allow_short: bool | None = None,  # default: MARGIN->True, CASH->False
    fee_bps: float = 1.0,
    slippage_bps: float = 2.0,
    starting_cash: float = 1_000_000.0,
    account_type: str = "CASH",
    periods_per_year: int = 252,
    train_size: int = 504,
    test_size: int = 63,
    embargo: int = 5,
    anchored: bool = False,
    param: list[str] | None = None,
    perms: int = typer.Option(100, "--perms", help="bar permutations to re-optimise on"),
    threshold: float = 0.95,
    seed: int | None = None,
    snapshot: str | None = None,
    as_of: str | None = typer.Option(None, "--as-of", help="inclusive research cutoff YYYY-MM-DD"),
    research_gate_override: bool = typer.Option(
        False,
        "--research-gate-override",
        help="watermark this run EXPLORATORY / RESEARCH GATE NOT COMPLETED "
        "(launched under an owner research-gate override)",
    ),
) -> None:
    """In-sample Monte Carlo permutation test of the ``--grid`` sweep (overfit test, not OOS)."""
    settings = AlphaSettings()
    resolved_seed = seed if seed is not None else settings.random_seed
    permutation_seed = _seeds.semantic_seed(resolved_seed, "validation.bar_permutation_is")
    grid_axes = _parse_axes(axis)
    if perms < 1:
        raise typer.BadParameter(f"--perms must be >= 1, got {perms}")
    base = _runner.RunSpec(
        lookback=lookback,
        skip=skip,
        vol_window=vol_window,
        target_vol=target_vol,
        rebalance_every=rebalance_every,
        max_leverage=max_leverage,
        allow_short=_runner.resolve_allow_short(allow_short, account_type),
        periods_per_year=periods_per_year,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
        starting_cash=starting_cash,
        account_type=account_type,
        train_size=train_size,
        test_size=test_size,
        embargo=embargo,
        anchored=anchored,
        strategy_name=strategy,
        strategy_params=_runner.parse_strategy_params(strategy, param),
    )
    try:
        held = reserve.hold(symbol, data_dir=settings.data_dir, as_of=as_of, snapshot_id=snapshot)
        bars, snapshot_id = _load_bars(
            symbol, data_dir=settings.data_dir, snapshot_id=snapshot, as_of=held.as_of
        )
        dividends = _load_dividends(
            symbol, data_dir=settings.data_dir, snapshot_id=snapshot, as_of=held.as_of
        )
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    identity = _runner.run_identity_for(
        {
            "command": "optim_mcpt",
            "symbol": symbol,
            "snapshot_id": snapshot_id,
            "grid": {k: list(v) for k, v in grid_axes.items()},
            "perms": perms,
            "threshold": threshold,
            "seed": resolved_seed,
            **held.identity(),
            **_artifacts.research_gate_override_identity(research_gate_override),
            **vars(base),
        },
        source_fingerprint=_runner.source_fingerprint(bars, dividends=dividends),
        snapshot_hash=_runner.verified_snapshot_hash(settings.data_dir, snapshot_id),
    )
    run_id = identity.run_id
    try:
        result = _mcpt.run_mcpt(
            bars,
            base,
            grid_axes,
            n_perms=perms,
            seed=permutation_seed,
            threshold=threshold,
            dividends=dividends,
        )
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc

    rdir = settings.data_dir / "optim" / run_id
    rdir.mkdir(parents=True, exist_ok=True)
    _mcpt.write_mcpt_null(rdir, result)  # the null BEFORE the manifest (run-exists marker)
    null = result.null
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "run_id": run_id,
        "command": "optim_mcpt",
        "symbol": symbol,
        "snapshot_id": snapshot_id,
        "research_cutoff": held.research_cutoff,
        "grid": {k: list(v) for k, v in grid_axes.items()},
        "n_configs": len(result.configs),
        "configs": [dict(c) for c in result.configs],
        "n_perms": perms,
        "seed": resolved_seed,
        "permutation_seed": permutation_seed,
        "threshold": threshold,
        "statistic": _mcpt.STATISTIC,
        "observed": {"config": dict(result.observed_config), "statistic": null.observed},
        "percentile": null.percentile,
        "p_value": null.p_value,
        "passed": null.passed,
        "caveat": _mcpt.CAVEAT,
    }
    held.stamp(manifest)
    manifest = sanitize(manifest)
    manifest.update(_artifacts.research_gate_override_fields(research_gate_override))
    manifest.update(identity.manifest_fields())
    _artifacts.write_manifest(rdir, manifest)

    best = ", ".join(f"{key}={value:g}" for key, value in result.observed_config)
    side = "at least" if null.percentile >= threshold else "below"
    typer.echo(
        f"optim {symbol} -> run {run_id}: in-sample MCPT p {null.p_value:.3f}, percentile "
        f"{null.percentile:.2f} is {side} {threshold:g} over {perms} permutations; best {best}, "
        f"in-sample Sharpe {null.observed:.3f}. The level used by the old grade: percentile at "
        f"least {threshold:g}. Overfit test only, not OOS evidence; "
        f"manifest at {rdir / 'manifest.json'}"
    )
    if held.say():
        typer.echo(held.say())
