"""Immutable scenario/path-risk Monte Carlo commands.

The classical command consumes a completed validation run's canonical out-of-sample account
equity.  It does not rerun or reinterpret the existing randomized-price null tests.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import typer

from alpha_cli import _artifacts, _forecast, _forecast_cache, _mc_reading, _runner
from alpha_cli import _monte_carlo_steps as _steps
from alpha_cli._identity import RunIdentity
from alpha_cli._monte_carlo_kronos_report import (
    _calibration_assessment,
    _kronos_caveats,
    _kronos_report,
    _same_model,
)
from alpha_cli._monte_carlo_sources import _resolve_eval, _verified_validation_source
from alpha_cli._progress import with_heartbeat
from alpha_cli._seeds import semantic_seed
from alpha_cli.spine import reserve
from alpha_core import Bar, DataError
from alpha_core.config import AlphaSettings
from alpha_forecast import ForecastResult
from alpha_validation import to_returns

monte_carlo_app = typer.Typer(
    help="Required scenario/path-risk Monte Carlo evidence from a completed validation run."
)

# Monkeypatchable seam for offline integration tests. Real runs resolve the pinned Kronos facade.
_forecaster_factory = _forecast._forecaster_factory


def _source_as_of(cutoff: object) -> datetime:
    """The source run's cut-off, and never later than the held-back boundary.

    A source run that held nothing back records the user's cut-off, often none. Bars pulled
    after it must not become readable here, so an absent cut-off means the boundary. A run that
    read past the boundary then fails loud later (its dates are absent), never silently.
    """
    parsed = _runner.parse_as_of(str(cutoff) if cutoff is not None else None)
    return reserve.CUTOFF if parsed is None else min(parsed, reserve.CUTOFF)


def _project_forecast_path(
    *, symbol: str, timestamps: Sequence[datetime], sample: Any, path_index: int
) -> tuple[list[Bar], list[dict[str, object]], int]:
    horizon = len(timestamps)
    components: dict[str, Any] = {}
    for name in ("open", "high", "low", "close", "volume"):
        try:
            values = getattr(sample, name)
            count = len(values)
        except (AttributeError, TypeError) as exc:
            raise DataError(f"Kronos path {path_index} has no valid {name} sequence") from exc
        if count != horizon:
            raise DataError(
                f"Kronos path {path_index} {name} length {count} differs from horizon {horizon}"
            )
        components[name] = values
    bars: list[Bar] = []
    rows: list[dict[str, object]] = []
    adjustments = 0
    for step, timestamp in enumerate(timestamps):
        try:
            raw = {name: float(values[step]) for name, values in components.items()}
        except (IndexError, OverflowError, TypeError, ValueError) as exc:
            raise DataError(
                f"Kronos path {path_index} step {step} contains a non-numeric OHLCV value"
            ) from exc
        if any(
            not math.isfinite(raw[name]) or raw[name] <= 0.0
            for name in ("open", "high", "low", "close")
        ):
            raise DataError(f"Kronos path {path_index} step {step} contains an invalid price")
        if not math.isfinite(raw["volume"]):
            raise DataError(f"Kronos path {path_index} step {step} contains invalid volume")
        volume_adjusted = raw["volume"] < 0.0
        projected_high = max(raw["high"], raw["open"], raw["close"])
        projected_low = min(raw["low"], raw["open"], raw["close"])
        high_adjusted = projected_high != raw["high"]
        low_adjusted = projected_low != raw["low"]
        adjustments += int(high_adjusted) + int(low_adjusted)
        bar = Bar(
            symbol=symbol,
            ts=timestamp,
            open=raw["open"],
            high=projected_high,
            low=projected_low,
            close=raw["close"],
            volume=0.0 if volume_adjusted else raw["volume"],
        )
        bars.append(bar)
        rows.append(
            {
                "path_index": path_index,
                "step": step,
                "ts": timestamp,
                **{f"raw_{name}": value for name, value in raw.items()},
                "projected_open": bar.open,
                "projected_high": bar.high,
                "projected_low": bar.low,
                "projected_close": bar.close,
                "projected_volume": bar.volume,
                "high_adjusted": high_adjusted,
                "low_adjusted": low_adjusted,
                "volume_adjusted": volume_adjusted,
            }
        )
    return bars, rows, adjustments


def _causal_regime_states(
    bars: Sequence[Bar],
    return_timestamps: Sequence[datetime],
    *,
    train_size: int,
    window: int,
) -> tuple[np.ndarray, float, np.ndarray]:
    """Label OOS returns using only trailing volatility known before each realization."""
    if window < 2:
        raise DataError(f"regime_window must be >= 2, got {window}")
    if train_size <= window + 1 or train_size > len(bars):
        raise DataError(
            f"training prefix {train_size} cannot freeze a {window}-session volatility boundary"
        )
    closes = np.asarray([bar.close for bar in bars], dtype=np.float64)
    market_returns = closes[1:] / closes[:-1] - 1.0

    # volatility assigned to bar i uses market returns ending at bar i-1, so the bar-i outcome
    # cannot affect its own state.  The threshold is frozen wholly inside the training prefix.
    trailing = np.full(len(bars), np.nan, dtype=np.float64)
    for bar_index in range(window + 1, len(bars)):
        trailing[bar_index] = float(
            np.std(market_returns[bar_index - 1 - window : bar_index - 1], ddof=1)
        )
    training_values = trailing[window + 1 : train_size]
    training_values = training_values[np.isfinite(training_values)]
    if training_values.size < 2:
        raise DataError("training prefix has insufficient causal volatility observations")
    threshold = float(np.median(training_values))

    by_timestamp = {bar.ts: index for index, bar in enumerate(bars)}
    states: list[int] = []
    oos_volatility: list[float] = []
    for timestamp in return_timestamps:
        oos_index = by_timestamp.get(timestamp)
        if oos_index is None:
            raise DataError(
                f"OOS account return timestamp {timestamp.isoformat()} is absent from source"
            )
        volatility = trailing[oos_index]
        if not np.isfinite(volatility):
            raise DataError(
                f"OOS timestamp {timestamp.isoformat()} lacks {window} prior volatility sessions"
            )
        oos_volatility.append(float(volatility))
        states.append(int(volatility > threshold))
    return np.asarray(states, dtype=np.int8), threshold, np.asarray(oos_volatility)


def _load_source_bars(source: _steps.SourceRun, data_dir: Path) -> Sequence[Bar]:
    bars, _ = _runner.load_bars(
        source.symbol,
        data_dir=data_dir,
        snapshot_id=str(source.snapshot_id) if source.snapshot_id is not None else None,
        as_of=_source_as_of(source.cutoff),
    )
    return bars


def _load_classical_inputs(data_dir: Path, from_run: str) -> _steps.ClassicalInputs:
    source_dir, source_manifest = _verified_validation_source(data_dir, from_run)
    equity = _artifacts.read_equity(source_dir)
    account_returns = to_returns([value for _, value in equity])
    if account_returns.size < 20:
        raise DataError(
            f"Monte Carlo requires at least 20 OOS account returns; run {from_run} has "
            f"{account_returns.size}"
        )
    built = _mc_reading.built_from(from_run, source_dir, equity, "classical")
    source = _steps.source_run(from_run, source_dir, source_manifest)
    return _steps.ClassicalInputs(
        source=source,
        equity=equity,
        account_returns=account_returns,
        built_from=built,
        bars=_load_source_bars(source, data_dir),
    )


def _label_regimes(inputs: _steps.ClassicalInputs, regime_window: int) -> _steps.CausalRegime:
    train_size = int(inputs.source.manifest["metadata"]["train_size"])
    fit = _mc_reading.fit_regime_window(regime_window, train_size)
    states, state_threshold, oos_volatility = _causal_regime_states(
        inputs.bars,
        [timestamp for timestamp, _ in inputs.equity][1:],
        train_size=train_size,
        window=int(fit["causal_window"]),
    )
    return _steps.CausalRegime(
        fit=fit, states=states, threshold=state_threshold, oos_volatility=oos_volatility
    )


@monte_carlo_app.command("classical")
@with_heartbeat("Monte Carlo (classical)")
def classical(
    from_run: str = typer.Option(..., "--from-run", help="completed validation run id"),
    paths: int = typer.Option(
        2000,
        "--paths",
        min=1,
        help="paths per family; 10000 is available and takes about 7 minutes",
    ),
    regime_window: int = typer.Option(63, "--regime-window", min=2),
    min_state_observations: int = typer.Option(20, min=1),
    min_state_transitions: int = typer.Option(10, min=1),
    confidence: float = typer.Option(0.95, min=0.5, max=0.999),
    seed: int | None = None,
) -> None:
    """Publish IID, causal regime-Markov, and Student-t OOS account-return paths."""
    settings = AlphaSettings()
    options = _steps.ClassicalOptions(
        paths=paths,
        regime_window=regime_window,
        min_state_observations=min_state_observations,
        min_state_transitions=min_state_transitions,
        confidence=confidence,
        master_seed=settings.random_seed if seed is None else seed,
    )
    typer.echo(_mc_reading.time_estimate(paths))
    try:
        inputs = _load_classical_inputs(settings.data_dir, from_run)
        causal = _label_regimes(inputs, regime_window)
        simulation = _steps.simulate_classical(inputs.account_returns, causal.states, options)
        payload, identity = _steps.classical_identity(inputs, options, simulation.seeds)
        rdir = _artifacts.run_dir(settings.data_dir, identity.run_id)
        _steps.publish_classical(
            rdir, inputs, causal, simulation, n_paths=paths, payload=payload, identity=identity
        )
    except (DataError, KeyError, TypeError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    typer.echo(
        f"monte-carlo classical -> run {identity.run_id}: manifest at {rdir / 'manifest.json'}"
    )
    _mc_reading.echo_family_lines(
        inputs.built_from,
        simulation.summaries,
        simulation.regime_caveats,
        causal.fit["window_note"],
    )


def _load_kronos_inputs(
    data_dir: Path, from_run: str, forecast_eval_run: str | None
) -> _steps.KronosInputs:
    """The source run, its forecast evaluation and the same bars the evaluation scored."""
    source_dir, source_manifest = _verified_validation_source(data_dir, from_run)
    eval_run_id, eval_dir, eval_manifest = _resolve_eval(
        data_dir, source_manifest, forecast_eval_run
    )
    source = _steps.source_run(from_run, source_dir, source_manifest)
    bars = _load_source_bars(source, data_dir)
    dividends = _runner.load_dividends(
        source.symbol,
        data_dir=data_dir,
        snapshot_id=str(source.snapshot_id) if source.snapshot_id is not None else None,
        as_of=_source_as_of(source.cutoff),
    )
    if _runner.source_fingerprint(bars) != eval_manifest.get("source_fingerprint"):
        raise DataError(
            f"The forecast evaluation read different bars from run {from_run}. Make a new "
            f"one with: alpha forecast eval {source.symbol} --as-of "
            f"{source.cutoff or reserve.CUTOFF_DATE}"
        )
    return _steps.KronosInputs(
        source=source,
        eval_run_id=eval_run_id,
        eval_dir=eval_dir,
        eval_manifest=eval_manifest,
        bars=bars,
        dividends=dividends,
    )


def _generate_with_evaluated_model(
    settings: AlphaSettings,
    pins: tuple[str, str, str, str],
    device: str,
    inputs: _steps.KronosInputs,
    tail: _steps.KronosTail,
    sampling: _steps.Sampling,
) -> _steps.Generation:
    """Build the pinned forecaster, refuse another model than the scored one, make the tails."""
    model, model_revision, tokenizer, tokenizer_revision = pins
    forecaster = _forecaster_factory(
        model=model,
        model_revision=model_revision,
        tokenizer=tokenizer,
        tokenizer_revision=tokenizer_revision,
        device=device,
        hub_cache=settings.forecast_hub_cache,
        local_files_only=settings.forecast_local_only,
    )
    provenance = _forecast._provenance(forecaster, model=model)
    _same_model(inputs.eval_manifest, provenance)
    return _steps.generate_tails(forecaster, tail, sampling, model=model, provenance=provenance)


def _replay_paths(
    inputs: _steps.KronosInputs,
    tail: _steps.KronosTail,
    generated: ForecastResult,
    *,
    data_dir: Path,
    seed: int,
) -> _steps.Replay:
    """Project each synthetic tail and replay the unchanged strategy on it in a fresh engine."""
    synthetic_rows: list[dict[str, object]] = []
    engine_paths: list[np.ndarray] = []
    adjustment_count = 0
    volume_zeroed = 0
    scored_ts: list[datetime] = []
    for path_index, sample in enumerate(generated.samples):
        projected, rows, adjusted = _project_forecast_path(
            symbol=inputs.source.symbol,
            timestamps=tail.future_timestamps,
            sample=sample,
            path_index=path_index,
        )
        synthetic_rows.extend(rows)
        adjustment_count += adjusted
        volume_zeroed += sum(bool(row["volume_adjusted"]) for row in rows)
        scenario_bars = [*tail.training_prefix, *projected]
        scenario_spec, _ = _forecast_cache.prepare_spec_for_engine(
            scenario_bars,
            tail.spec,
            data_dir=data_dir,
            seed=seed,
        )
        oos, _ = _runner.fresh_oos_execution(
            scenario_bars,
            scenario_spec,
            dividends=inputs.dividends,
        )
        engine_paths.append(oos.oos_returns)
        scored_ts = list(oos.oos_timestamps)
    return _steps.Replay(
        path_matrix=np.asarray(engine_paths, dtype=np.float64),
        synthetic_rows=synthetic_rows,
        adjustment_count=adjustment_count,
        volume_zeroed=volume_zeroed,
        scored_ts=scored_ts,
    )


def _read_kronos_paths(
    settings: AlphaSettings,
    inputs: _steps.KronosInputs,
    tail: _steps.KronosTail,
    replay: _steps.Replay,
    provenance: dict[str, Any],
    source_info: dict[str, Any],
) -> _steps.KronosReading:
    """Grade the replayed paths with the calibration and pretraining caveats."""
    calibration = _calibration_assessment(inputs.eval_manifest)
    pretrain = _forecast.pretrain_overlap(tail.model_input, settings.forecast_pretrain_cutoff)
    caveats, warning = _kronos_caveats(provenance, pretrain, calibration)
    return _steps.KronosReading(
        source_info=source_info,
        calibration=calibration,
        pretrain=pretrain,
        summary=_steps.kronos_summary(replay.path_matrix, caveats=caveats, warning=warning),
    )


def _publish_kronos(
    data_dir: Path,
    inputs: _steps.KronosInputs,
    tail: _steps.KronosTail,
    sampling: _steps.Sampling,
    replay: _steps.Replay,
    source_equity: Sequence[tuple[datetime, float]],
    reading: _steps.KronosReading,
    provenance: dict[str, Any],
) -> tuple[RunIdentity, Path]:
    """Publish the tables, then the report, then the manifest of a Kronos run."""
    payload, identity = _steps.kronos_identity(
        inputs, tail, sampling, provenance, reading.source_info
    )
    rdir = _artifacts.run_dir(data_dir, identity.run_id)
    _steps.publish_kronos_data(rdir, inputs, source_equity, replay, reading, payload)
    report = _kronos_report(
        reading.source_info,
        inputs.eval_run_id,
        sampling.paths,
        reading.summary,
        (replay.adjustment_count, replay.volume_zeroed),
    )
    _artifacts.publish_artifact(
        rdir / "report.md", lambda path: path.write_text(report, encoding="utf-8")
    )
    manifest = _steps.kronos_manifest(inputs, replay, reading, payload=payload, identity=identity)
    _artifacts.write_manifest(rdir, manifest)
    return identity, rdir


def _replay_and_publish(
    settings: AlphaSettings,
    inputs: _steps.KronosInputs,
    tail: _steps.KronosTail,
    sampling: _steps.Sampling,
    generation: _steps.Generation,
) -> tuple[RunIdentity, Path, _steps.Replay, dict[str, Any]]:
    """Replay the tails, compare them with the observed window and publish the run."""
    replay = _replay_paths(
        inputs, tail, generation.result, data_dir=settings.data_dir, seed=sampling.generator_seed
    )
    # Compare with the same sessions of the observed out-of-sample equity.
    source_equity = _artifacts.read_equity(inputs.source.rdir)[: len(replay.scored_ts)]
    source_info = _steps.observed_window(inputs, source_equity, replay, paths=sampling.paths)
    reading = _read_kronos_paths(settings, inputs, tail, replay, generation.provenance, source_info)
    identity, rdir = _publish_kronos(
        settings.data_dir,
        inputs,
        tail,
        sampling,
        replay,
        source_equity,
        reading,
        generation.provenance,
    )
    return identity, rdir, replay, source_info


@monte_carlo_app.command("kronos")
def kronos(
    from_run: str = typer.Option(..., "--from-run", help="completed validation run id"),
    forecast_eval_run: str | None = typer.Option(
        None,
        "--forecast-eval-run",
        help=(
            "matching rolling-origin Kronos evaluation run id: run `alpha forecast eval "
            "<SYMBOL>` first (a few minutes); it prints the id. Left out, the one stored "
            "evaluation of the same symbol and bars is used"
        ),
    ),
    paths: int = typer.Option(8, "--paths", min=1, help="synthetic paths, made in one batch"),
    horizon: int | None = typer.Option(
        None,
        min=1,
        help="future sessions Kronos makes per path (default: the first test window; at most 512)",
    ),
    context: int | None = typer.Option(
        None, help="real training-prefix bars supplied to Kronos (default: settings value)"
    ),
    temperature: float = typer.Option(1.0, min=0.01),
    top_p: float = typer.Option(0.9, min=0.01, max=1.0),
    top_k: int = typer.Option(0, min=0),
    model: str | None = typer.Option(None, help="pinned model id/path or 'fake'"),
    model_revision: str | None = None,
    tokenizer: str | None = None,
    tokenizer_revision: str | None = None,
    device: str | None = None,
    seed: int | None = None,
) -> None:
    """Generate synthetic OHLCV tails and fully replay the unchanged canonical strategy."""
    settings = AlphaSettings()
    pins = _forecast.resolved_model(settings, model, model_revision, tokenizer, tokenizer_revision)
    resolved_device = device if device is not None else settings.forecast_device
    resolved_seed = settings.random_seed if seed is None else seed

    try:
        inputs = _load_kronos_inputs(settings.data_dir, from_run, forecast_eval_run)
        tail = _steps.plan_tail(
            inputs, horizon=horizon, context=context, default_context=settings.forecast_context
        )
        sampling = _steps.Sampling(
            paths=paths,
            temperature=temperature,
            top_p=top_p,
            top_k=top_k,
            master_seed=resolved_seed,
            generator_seed=semantic_seed(resolved_seed, "monte_carlo.kronos.paths"),
        )
        generation = _generate_with_evaluated_model(
            settings, pins, resolved_device, inputs, tail, sampling
        )
        identity, rdir, replay, source_info = _replay_and_publish(
            settings, inputs, tail, sampling, generation
        )
    except (DataError, KeyError, TypeError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    _steps.echo_kronos(
        identity.run_id,
        rdir,
        replay,
        source_info,
        generation.timing,
        paths=paths,
        steps=tail.steps,
    )
