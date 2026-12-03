"""The named steps of the ``alpha monte-carlo`` commands in ``monte_carlo_cmds``.

The commands keep the source data loads, the forecaster, the causal regime labels and the Kronos
path projection and replay; these functions simulate, summarize, publish and print what the
commands hand them.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import typer

from alpha_cli import _artifacts, _forecast, _mc_reading, _runner
from alpha_cli._identity import RunIdentity
from alpha_cli._monte_carlo_frames import (
    _metric_frame,
    _observed_frame,
    _path_frame,
    _summarize_families,
)
from alpha_cli._monte_carlo_sources import _horizon_steps, _spec_from_validation
from alpha_cli._progress import heartbeat
from alpha_cli._seeds import semantic_seeds
from alpha_cli.artifact_contract import sha256_file
from alpha_core import Bar, DataError
from alpha_core.fingerprint import canonical_json
from alpha_forecast import Forecaster, ForecastResult
from alpha_validation import (
    MonteCarloFamilySummaryV1,
    ProportionInterval,
    RegimePathResult,
    empirical_return_paths,
    regime_switching_return_paths,
    student_t_return_paths,
    summarize_path_family,
)


@dataclasses.dataclass(frozen=True)
class SourceRun:
    """The completed validation run the paths are built from."""

    run_id: str
    rdir: Path
    manifest: dict[str, Any]
    symbol: str
    snapshot_id: Any
    cutoff: Any


def source_run(run_id: str, rdir: Path, manifest: dict[str, Any]) -> SourceRun:
    metadata = manifest["metadata"]
    return SourceRun(
        run_id=run_id,
        rdir=rdir,
        manifest=manifest,
        symbol=str(metadata["symbol"]),
        snapshot_id=metadata.get("snapshot_id"),
        cutoff=manifest.get("research_cutoff"),
    )


@dataclasses.dataclass(frozen=True)
class ClassicalInputs:
    """The source run's observed out-of-sample account and the bars it read."""

    source: SourceRun
    equity: Sequence[tuple[datetime, float]]
    account_returns: np.ndarray
    built_from: dict[str, Any]
    bars: Sequence[Bar]


@dataclasses.dataclass(frozen=True)
class ClassicalOptions:
    paths: int
    regime_window: int
    min_state_observations: int
    min_state_transitions: int
    confidence: float
    master_seed: int


@dataclasses.dataclass(frozen=True)
class CausalRegime:
    """The causal state labels of the out-of-sample returns and how their window was fitted."""

    fit: dict[str, Any]
    states: np.ndarray
    threshold: float
    oos_volatility: np.ndarray


@dataclasses.dataclass(frozen=True)
class ClassicalSimulation:
    seeds: dict[str, int]
    families: list[tuple[str, np.ndarray]]
    regime: RegimePathResult | None
    regime_failure: str | None
    state_observations: tuple[int, int]
    regime_caveats: tuple[str, ...]
    summaries: tuple[MonteCarloFamilySummaryV1, ...]


def _not_estimable_regime(
    horizon: int, *, confidence: float, caveats: tuple[str, ...]
) -> MonteCarloFamilySummaryV1:
    unavailable_interval = ProportionInterval(
        point=math.nan,
        lower=math.nan,
        upper=math.nan,
        confidence=confidence,
        successes=0,
        trials=0,
    )
    return MonteCarloFamilySummaryV1(
        schema_version=1,
        family="regime_switching",
        status="not_estimable",
        n_paths=0,
        horizon=horizon,
        terminal_return_q05=math.nan,
        terminal_return_q50=math.nan,
        terminal_return_q95=math.nan,
        maximum_drawdown_q50=math.nan,
        maximum_drawdown_q95=math.nan,
        longest_loss_streak_q95=math.nan,
        loss_probability=unavailable_interval,
        ruin_probability=unavailable_interval,
        risk_grade="F",
        explanation="The declared causal two-state support floor was not met.",
        caveats=caveats,
    )


def simulate_classical(
    account_returns: np.ndarray, states: np.ndarray, options: ClassicalOptions
) -> ClassicalSimulation:
    """Simulate and summarize the three families; an unsupported regime family says so."""
    seeds = semantic_seeds(
        options.master_seed,
        ("monte_carlo.iid", "monte_carlo.regime", "monte_carlo.student_t"),
    )
    iid_paths = empirical_return_paths(
        account_returns, n_paths=options.paths, seed=seeds["monte_carlo.iid"]
    )
    regime_failure: str | None = None
    try:
        regime = regime_switching_return_paths(
            account_returns,
            states,
            n_paths=options.paths,
            min_state_observations=options.min_state_observations,
            min_state_transitions=options.min_state_transitions,
            seed=seeds["monte_carlo.regime"],
        )
    except DataError as exc:
        regime = None
        regime_failure = str(exc)
    t_paths = student_t_return_paths(
        account_returns, n_paths=options.paths, seed=seeds["monte_carlo.student_t"]
    )
    families: list[tuple[str, np.ndarray]] = [("iid_empirical", iid_paths)]
    if regime is not None:
        families.append(("regime_switching", regime.paths))
    families.append(("student_t", t_paths))
    state_observations, regime_caveats, summaries_by_family = _summarize_families(
        families, states, confidence=options.confidence
    )
    if regime is None:
        summaries_by_family["regime_switching"] = _not_estimable_regime(
            int(account_returns.size),
            confidence=options.confidence,
            caveats=(str(regime_failure), *regime_caveats),
        )
    summaries = tuple(
        summaries_by_family[name] for name in ("iid_empirical", "regime_switching", "student_t")
    )
    return ClassicalSimulation(
        seeds=seeds,
        families=families,
        regime=regime,
        regime_failure=regime_failure,
        state_observations=state_observations,
        regime_caveats=regime_caveats,
        summaries=summaries,
    )


def classical_identity(
    inputs: ClassicalInputs, options: ClassicalOptions, seeds: dict[str, int]
) -> tuple[dict[str, object], RunIdentity]:
    """The identity payload of a classical run, bound to the source run and its equity bytes."""
    source = inputs.source
    source_equity_hash = sha256_file(source.rdir / "equity_curve.parquet")
    source_fingerprint = _runner.combine_source_fingerprints(
        {
            "source_run": str(source.manifest["source_fingerprint"]),
            "source_oos_equity": source_equity_hash,
        }
    )
    payload: dict[str, object] = {
        "command": "monte_carlo_classical",
        "source_run_id": source.run_id,
        "built_from": inputs.built_from,
        "source_equity_hash": source_equity_hash,
        "symbol": source.symbol,
        "strategy_name": str(source.manifest["metadata"]["strategy_name"]),
        "paths": options.paths,
        "horizon": int(inputs.account_returns.size),
        "regime_window": options.regime_window,
        "min_state_observations": options.min_state_observations,
        "min_state_transitions": options.min_state_transitions,
        "confidence": options.confidence,
        "master_seed": options.master_seed,
        "semantic_seeds": seeds,
        "generator_version": 1,
    }
    identity = _runner.run_identity_for(
        payload,
        source_fingerprint=source_fingerprint,
        snapshot_hash=source.manifest.get("snapshot_hash"),
    )
    return payload, identity


def _transition_diagnostics(
    causal: CausalRegime, simulation: ClassicalSimulation
) -> tuple[pl.DataFrame, tuple[int, int]]:
    """The observed state transitions, one row per pair, and each state's outbound count."""
    states, regime = causal.states, simulation.regime
    transition_counts = np.zeros((2, 2), dtype=np.int64)
    for current, following in zip(states[:-1], states[1:], strict=True):
        transition_counts[int(current), int(following)] += 1
    state_outbound = (
        int(np.sum(transition_counts[0])),
        int(np.sum(transition_counts[1])),
    )
    transition_rows: list[dict[str, object]] = []
    for from_state in (0, 1):
        state_volatility = causal.oos_volatility[states == from_state]
        mean_state_volatility = (
            None if state_volatility.size == 0 else float(np.mean(state_volatility))
        )
        for to_state in (0, 1):
            transition_rows.append(
                {
                    "from_state": from_state,
                    "to_state": to_state,
                    "transition_count": int(transition_counts[from_state, to_state]),
                    "transition_probability": (
                        None
                        if regime is None
                        else float(regime.transition_matrix[from_state, to_state])
                    ),
                    "state_observations": simulation.state_observations[from_state],
                    "state_outbound_transitions": state_outbound[from_state],
                    "frozen_volatility_threshold": causal.threshold,
                    "mean_oos_trailing_volatility": mean_state_volatility,
                }
            )
    return pl.DataFrame(transition_rows), state_outbound


def _publish_classical_tables(
    rdir: Path, inputs: ClassicalInputs, causal: CausalRegime, simulation: ClassicalSimulation
) -> tuple[int, int]:
    """Publish the observed, path, metric and regime tables; return the outbound counts."""
    account_returns = inputs.account_returns
    paths_frame = _path_frame(simulation.families)
    metric_frame = _metric_frame(simulation.families)
    diagnostics, state_outbound = _transition_diagnostics(causal, simulation)
    emissions = pl.DataFrame(
        {
            "step": range(account_returns.size),
            "state": causal.states,
            "account_return": account_returns,
            "trailing_volatility": causal.oos_volatility,
        },
        schema={
            "step": pl.Int64,
            "state": pl.Int8,
            "account_return": pl.Float64,
            "trailing_volatility": pl.Float64,
        },
    )
    observed_oos = _observed_frame(inputs.equity)
    _artifacts.publish_artifact(rdir / "observed_oos.parquet", observed_oos.write_parquet)
    _artifacts.publish_artifact(rdir / "paths.parquet", paths_frame.write_parquet)
    _artifacts.publish_artifact(rdir / "path_metrics.parquet", metric_frame.write_parquet)
    _artifacts.publish_artifact(rdir / "regime_diagnostics.parquet", diagnostics.write_parquet)
    _artifacts.publish_artifact(rdir / "regime_emissions.parquet", emissions.write_parquet)
    return state_outbound


def _source_manifest_fields(source: SourceRun) -> dict[str, Any]:
    return {
        "source_run_hash": sha256_file(source.rdir / "manifest.json"),
        "source_snapshot_id": source.snapshot_id,
        "source_research_cutoff": source.cutoff,
        "snapshot_id": source.snapshot_id,
        "research_cutoff": source.cutoff,
    }


def _regime_block(
    causal: CausalRegime,
    simulation: ClassicalSimulation,
    *,
    horizon: int,
    state_outbound: tuple[int, int],
) -> dict[str, Any]:
    regime = simulation.regime
    return {
        "state_boundary": "median trailing volatility frozen from training prefix",
        "state_threshold": causal.threshold,
        "status": "not_estimable" if regime is None else "estimable",
        "failure": simulation.regime_failure,
        "state_observations": simulation.state_observations,
        "state_shares": [count / horizon for count in simulation.state_observations],
        "state_outbound_transitions": state_outbound,
        "transition_matrix": None if regime is None else regime.transition_matrix.tolist(),
        **causal.fit,
    }


def publish_classical(
    rdir: Path,
    inputs: ClassicalInputs,
    causal: CausalRegime,
    simulation: ClassicalSimulation,
    *,
    n_paths: int,
    payload: dict[str, object],
    identity: RunIdentity,
) -> None:
    """Publish the tables, then the report, then the manifest of a classical run."""
    state_outbound = _publish_classical_tables(rdir, inputs, causal, simulation)
    summaries = simulation.summaries
    report = _mc_reading.classical_report(
        source=inputs.built_from,
        summaries=summaries,
        n_paths=n_paths,
        window_note=causal.fit["window_note"],
    )
    _artifacts.publish_artifact(
        rdir / "report.md", lambda path: path.write_text(report, encoding="utf-8")
    )
    manifest: dict[str, Any] = {
        **payload,
        "run_id": identity.run_id,
        **_source_manifest_fields(inputs.source),
        "families": [dataclasses.asdict(summary) for summary in summaries],
        "status": (
            "fail"
            if simulation.regime is None
            else (
                "warning" if any(summary.status == "warning" for summary in summaries) else "clear"
            )
        ),
        "regime_diagnostics": _regime_block(
            causal,
            simulation,
            horizon=int(inputs.account_returns.size),
            state_outbound=state_outbound,
        ),
        "explanation": (
            "Scenario and path-risk evidence only; this run neither proves edge nor replaces "
            "the source validation's randomized-price robustness tests."
        ),
        **identity.manifest_fields(),
    }
    _artifacts.write_manifest(rdir, manifest)


@dataclasses.dataclass(frozen=True)
class KronosInputs:
    """The source run, its matching forecast evaluation and the bars and dividends it read."""

    source: SourceRun
    eval_run_id: str
    eval_dir: Path
    eval_manifest: dict[str, Any]
    bars: Sequence[Bar]
    dividends: Any


@dataclasses.dataclass(frozen=True)
class KronosTail:
    """The frozen geometry of the synthetic tail: what is real and what Kronos makes."""

    spec: _runner.RunSpec
    training_prefix: list[Bar]
    steps: int
    future_timestamps: tuple[datetime, ...]
    context: int
    lowered: str | None
    model_input: list[Bar]


@dataclasses.dataclass(frozen=True)
class Sampling:
    paths: int
    temperature: float
    top_p: float
    top_k: int
    master_seed: int
    generator_seed: int


@dataclasses.dataclass(frozen=True)
class Generation:
    provenance: dict[str, Any]
    result: ForecastResult
    timing: _forecast.Calibration


@dataclasses.dataclass(frozen=True)
class Replay:
    """Every synthetic path after its full engine replay."""

    path_matrix: np.ndarray
    synthetic_rows: list[dict[str, object]]
    adjustment_count: int
    volume_zeroed: int
    scored_ts: list[datetime]


@dataclasses.dataclass(frozen=True)
class KronosReading:
    source_info: dict[str, Any]
    calibration: dict[str, Any]
    pretrain: dict[str, Any]
    summary: MonteCarloFamilySummaryV1


def plan_tail(
    inputs: KronosInputs, *, horizon: int | None, context: int | None, default_context: int
) -> KronosTail:
    spec = _spec_from_validation(inputs.source.manifest)
    bars = inputs.bars
    if spec.train_size >= len(bars):
        raise DataError("source validation has no future tail after its training prefix")
    training_prefix = list(bars[: spec.train_size])
    future = len(bars) - spec.train_size
    steps = _horizon_steps(horizon, spec, future)
    future_timestamps = tuple(bar.ts for bar in bars[spec.train_size :][:steps])
    resolved_context, lowered = _forecast.fit_context(
        context,
        default=default_context,
        available=len(training_prefix),
        what=f"training bars in run {inputs.source.run_id}",
    )
    return KronosTail(
        spec=spec,
        training_prefix=training_prefix,
        steps=steps,
        future_timestamps=future_timestamps,
        context=resolved_context,
        lowered=lowered,
        model_input=training_prefix[-resolved_context:],
    )


def generate_tails(
    forecaster: Forecaster,
    tail: KronosTail,
    sampling: Sampling,
    *,
    model: str,
    provenance: dict[str, Any],
) -> Generation:
    """Time the model, say how long it takes, then make every tail in one batch."""
    paths = sampling.paths
    timing = _forecast.calibrate(
        forecaster,
        tail.training_prefix,
        context=tail.context,
        rows=paths,
        horizon=tail.steps,
        model=model,
    )
    expected = timing.seconds(horizon=tail.steps, rows=paths)
    for line in (tail.lowered, _forecast.expected_time_line(model, expected)):
        if line is not None:
            typer.echo(line)
    with heartbeat("Monte Carlo (Kronos)", expected=expected):
        generated = forecaster.forecast(
            tail.model_input,
            horizon=tail.steps,
            sample_count=paths,
            temperature=sampling.temperature,
            top_p=sampling.top_p,
            top_k=sampling.top_k,
            seed=sampling.generator_seed,
            step_ts=tail.future_timestamps,
        )
    if generated.step_ts != tail.future_timestamps:
        raise DataError("Kronos changed the frozen future timestamps")
    if len(generated.samples) != paths:
        raise DataError(f"Kronos returned {len(generated.samples)} paths, not {paths}")
    return Generation(provenance=provenance, result=generated, timing=timing)


def observed_window(
    inputs: KronosInputs,
    source_equity: Sequence[tuple[datetime, float]],
    replay: Replay,
    *,
    paths: int,
) -> dict[str, Any]:
    """What the paths were built from: the observed sessions the replayed paths cover."""
    scored_ts = replay.scored_ts
    if [ts for ts, _ in source_equity] != scored_ts:
        raise DataError("Kronos paths do not cover the source run's first out-of-sample days")
    source_dir = inputs.source.rdir
    source_info = _mc_reading.built_from(inputs.source.run_id, source_dir, source_equity, "kronos")
    if source_info["n_trades"] is not None:  # count the observed trades of this window only
        source_info["n_trades"] = (
            pl.read_parquet(source_dir / "trades.parquet")
            .filter(pl.col("entry_ts") <= scored_ts[-1])
            .height
        )
    source_horizon = source_info["n_returns"]
    if replay.path_matrix.shape != (paths, source_horizon):
        raise DataError(
            f"Kronos engine path shape {replay.path_matrix.shape} differs from source OOS "
            f"geometry ({paths}, {source_horizon})"
        )
    return source_info


def kronos_identity(
    inputs: KronosInputs,
    tail: KronosTail,
    sampling: Sampling,
    provenance: dict[str, Any],
    source_info: dict[str, Any],
) -> tuple[dict[str, object], RunIdentity]:
    """The identity payload of a Kronos run, bound to the source, evaluation and model."""
    source = inputs.source
    eval_manifest_hash = sha256_file(inputs.eval_dir / "manifest.json")
    eval_origins_hash = sha256_file(inputs.eval_dir / "origins.parquet")
    source_equity_hash = sha256_file(source.rdir / "equity_curve.parquet")
    provenance_json = canonical_json(provenance)
    model_identity = hashlib.sha256(provenance_json.encode("utf-8")).hexdigest()
    payload: dict[str, object] = {
        "command": "monte_carlo_kronos",
        "source_run_id": source.run_id,
        "built_from": source_info,
        "forecast_eval_run_id": inputs.eval_run_id,
        "source_equity_hash": source_equity_hash,
        "forecast_eval_manifest_hash": eval_manifest_hash,
        "forecast_eval_origins_hash": eval_origins_hash,
        "symbol": source.symbol,
        "strategy_name": tail.spec.strategy_name,
        "paths": sampling.paths,
        "horizon": source_info["n_returns"],
        "synthetic_tail_horizon": len(tail.future_timestamps),
        "context": tail.context,
        "temperature": sampling.temperature,
        "top_p": sampling.top_p,
        "top_k": sampling.top_k,
        "master_seed": sampling.master_seed,
        "generator_seed": sampling.generator_seed,
        "generator_version": 2,
        "model_identity": model_identity,
        "model": provenance,
    }
    identity = _runner.run_identity_for(
        payload,
        source_fingerprint=_runner.combine_source_fingerprints(
            {
                "source_run": str(source.manifest["source_fingerprint"]),
                "source_oos_equity": source_equity_hash,
                "forecast_evaluation": eval_manifest_hash,
                "forecast_evaluation_origins": eval_origins_hash,
            }
        ),
        snapshot_hash=source.manifest.get("snapshot_hash"),
    )
    return payload, identity


def publish_kronos_data(
    rdir: Path,
    inputs: KronosInputs,
    source_equity: Sequence[tuple[datetime, float]],
    replay: Replay,
    reading: KronosReading,
    payload: dict[str, object],
) -> None:
    """Publish the observed, synthetic, path and calibration tables and the model diagnostics."""
    synthetic_frame = pl.DataFrame(replay.synthetic_rows)
    family_paths = (("kronos_synthetic", replay.path_matrix),)
    observed_oos = _observed_frame(source_equity)
    _artifacts.publish_artifact(rdir / "observed_oos.parquet", observed_oos.write_parquet)
    _artifacts.publish_artifact(rdir / "synthetic_bars.parquet", synthetic_frame.write_parquet)
    _artifacts.publish_artifact(rdir / "paths.parquet", _path_frame(family_paths).write_parquet)
    _artifacts.publish_artifact(
        rdir / "path_metrics.parquet", _metric_frame(family_paths).write_parquet
    )
    calibration_origins = pl.read_parquet(inputs.eval_dir / "origins.parquet")
    _artifacts.publish_artifact(
        rdir / "calibration_origins.parquet", calibration_origins.write_parquet
    )
    provenance: Any = payload["model"]
    diagnostics: dict[str, object] = {
        "schema_version": 1,
        "model": provenance,
        "model_identity": payload["model_identity"],
        "determinism": provenance.get("determinism"),
        "pretrain": reading.pretrain,
        "calibration": reading.calibration,
        "forecast_eval_run_id": inputs.eval_run_id,
        "forecast_eval_manifest_hash": payload["forecast_eval_manifest_hash"],
        "forecast_eval_origins_hash": payload["forecast_eval_origins_hash"],
        "raw_values_preserved": True,
        "candle_projection": "expand high/low only to enclose open/close",
        "projection_adjustments": replay.adjustment_count,
        "negative_volumes_set_to_zero": replay.volume_zeroed,
    }
    encoded_diagnostics = json.dumps(
        _artifacts.sanitize(diagnostics),
        indent=2,
        sort_keys=True,
        allow_nan=False,
    )
    _artifacts.publish_artifact(
        rdir / "model_diagnostics.json",
        lambda path: path.write_text(encoded_diagnostics, encoding="utf-8"),
    )


def kronos_manifest(
    inputs: KronosInputs,
    replay: Replay,
    reading: KronosReading,
    *,
    payload: dict[str, object],
    identity: RunIdentity,
) -> dict[str, Any]:
    summary = reading.summary
    return {
        **payload,
        "run_id": identity.run_id,
        **_source_manifest_fields(inputs.source),
        "family": dataclasses.asdict(summary),
        "status": summary.status,
        "calibration": reading.calibration,
        "pretrain": reading.pretrain,
        "projection_adjustments": replay.adjustment_count,
        "explanation": (
            "Synthetic path-risk evidence only; Kronos is not an edge oracle and this run "
            "does not authorize holdout, paper, or execution activity."
        ),
        **identity.manifest_fields(),
    }


def kronos_summary(
    path_matrix: np.ndarray, *, caveats: Sequence[str], warning: bool
) -> MonteCarloFamilySummaryV1:
    summary = summarize_path_family(
        "kronos_synthetic",
        path_matrix,
        caveats=tuple(caveats),
    )
    if warning and summary.status != "warning":
        summary = dataclasses.replace(summary, status="warning")
    return summary


def echo_kronos(
    run_id: str,
    rdir: Path,
    replay: Replay,
    source_info: dict[str, Any],
    timing: _forecast.Calibration,
    *,
    paths: int,
    steps: int,
) -> None:
    """Print what a finished Kronos run did and what a larger one would cost."""
    source_horizon = source_info["n_returns"]
    typer.echo(
        f"monte-carlo kronos -> run {run_id}: {paths} full-engine paths over the first "
        f"{source_horizon} out-of-sample days"
    )
    _mc_reading.echo_stored(rdir, _artifacts.read_manifest(rdir))
    if not np.any(replay.path_matrix):
        typer.echo(
            f"No path made a trade in these {source_horizon} days: the rule did not act on "
            f"them. A longer window shows more: --horizon {_forecast.MAX_WINDOW} is the most."
        )
    if replay.volume_zeroed:
        typer.echo(
            f"The model gave a negative volume on {replay.volume_zeroed} simulated bars. "
            "Each was set to zero. Prices were not changed."
        )
    typer.echo(
        f"More paths give a fuller fan: --paths {4 * paths} takes "
        f"{_forecast.say_time(timing.seconds(horizon=steps, rows=4 * paths))} "
        "on a desktop CPU."
    )
    typer.echo(
        f"{_mc_reading.built_from_sentence(source_info)}\nmanifest at {rdir / 'manifest.json'}"
    )
