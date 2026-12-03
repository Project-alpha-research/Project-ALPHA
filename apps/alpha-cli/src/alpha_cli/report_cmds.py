"""``alpha report <run_id>``: re-display any stored run from its manifest (no engine re-run).

Searches every run-type directory (``runs/`` gauntlet + backtest runs, ``portfolio/``,
``cross_sectional/``, ``optim/``) for ``<run_id>/manifest.json`` and prints a summary appropriate to
whatever the manifest contains. The manifest is self-sufficient, so this never loads data or touches
the backtest engine.

``--json`` prints the same run as JSON: the stored manifest, artifact-verified and verbatim.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

import typer

from alpha_cli.artifact_contract import verify_manifest_artifacts
from alpha_cli.run_store import RUN_DIRS, find_run_dir, read_manifest
from alpha_cli.spine.facts import read_json
from alpha_cli.spine.reading import stored_reading
from alpha_cli.spine.report_plain import plain_report_lines
from alpha_cli.spine.report_readings import (
    costs_line,
    gate_lines,
    monte_carlo_lines,
    null_line,
    reading_line,
)
from alpha_cli.spine.reserve import describe
from alpha_core.config import AlphaSettings


def _block_value(value: object) -> object:
    if isinstance(value, float):
        return _fmt(value)
    return f"[{len(value)} values]" if isinstance(value, list) else value


def _fmt(x: Any) -> str:
    # bool is an int subclass; never render True/False as "1.0000"
    return f"{x:.4f}" if isinstance(x, int | float) and not isinstance(x, bool) else "n/a"


def _find_manifest(data_dir: Path, run_id: str) -> dict[str, Any] | None:
    rdir = find_run_dir(data_dir, run_id)
    if rdir is None:
        return None
    result = read_manifest(rdir)
    result["__dir"] = str(rdir)
    return result


def _echo_json(value: Any) -> None:
    typer.echo(json.dumps(value, sort_keys=True, allow_nan=False))


def _forecast_use(manifest: dict[str, Any]) -> str:
    """How a forecast run used the reserved period: a run is forward use, an evaluation holds it."""
    if manifest.get("command") == "forecast_eval":
        block = manifest.get("reserve")
        return describe(block) if isinstance(block, dict) else "reserve: no hold-back recorded"
    if manifest.get("use") == "forward":
        return "use: forward (the reserved period is not held back)"
    return "use: not recorded"


def _echo_reading(manifest: dict[str, Any], plain: bool) -> None:
    """A rule test or gauntlet run gets the plain summary (--json has every field)."""
    if not plain:
        for shown in (reading_line(manifest), costs_line(manifest)):
            if shown:
                typer.echo(shown)
        return
    found, diagnostics = None, None
    if isinstance(manifest.get("oos_metrics"), dict):
        diagnostics = read_json(Path(manifest["__dir"]) / "diagnostics.json")
        found = stored_reading(manifest, diagnostics)
    for text in plain_report_lines(manifest, found, diagnostics):
        typer.echo(text)


def _echo_header(run_id: str, manifest: dict[str, Any]) -> None:
    """The run line, then the research-gate watermark when the run carries one."""
    metadata = manifest.get("metadata", {})
    symbol = metadata.get("symbol") or manifest.get("symbol")
    symbols = manifest.get("symbols") or manifest.get("universe")
    label = symbol or (", ".join(symbols) if symbols else "?")
    version = manifest.get("schema_version")
    typer.echo(
        f"run {run_id}  {manifest.get('command', 'gauntlet')}  [{label}]"
        + ("" if isinstance(manifest.get("verdict"), dict) else f"  schema_version={version}")
    )

    research_gate = manifest.get("research_gate")
    if isinstance(research_gate, dict) and research_gate.get("watermark"):
        # spec §15 / ADR-0026: a run launched under an owner research-gate override is
        # permanently watermarked EXPLORATORY / RESEARCH GATE NOT COMPLETED.
        typer.secho(str(research_gate["watermark"]), fg=typer.colors.YELLOW, bold=True)


def _echo_forecast_run(manifest: dict[str, Any]) -> None:
    """A Kronos forecast run or evaluation: model, params, use, summaries and overlap."""
    model = manifest.get("model") or {}
    params = manifest.get("params") or {}
    typer.echo(
        f"model: {model.get('model_id')}@{model.get('model_revision')} "
        f"device={model.get('device')} determinism={model.get('determinism')}"
    )
    typer.echo(
        f"params: context={params.get('context')} horizon={params.get('horizon')} "
        f"samples={params.get('samples')} seed={params.get('seed')}"
    )
    typer.echo(_forecast_use(manifest))
    if isinstance(summary := manifest.get("summary"), dict):
        typer.echo("summary: " + ", ".join(f"{k}={_fmt(v)}" for k, v in sorted(summary.items())))
    for key, split_label in (
        ("summary_pre_cutoff", "pre-cutoff"),
        ("summary_post_cutoff", "post-cutoff"),
    ):
        split = manifest.get(key)
        if isinstance(split, dict):
            typer.echo(
                f"{split_label}: " + ", ".join(f"{k}={_fmt(v)}" for k, v in sorted(split.items()))
            )
    pretrain = manifest.get("pretrain") or {}
    if pretrain.get("overlap"):
        typer.secho(
            f"PRETRAIN OVERLAP: window {pretrain.get('overlap_start')}"
            f"..{pretrain.get('overlap_end')} <= assumed cutoff {pretrain.get('cutoff')} "
            f"— results may be memorized (ADR-0009)",
            fg=typer.colors.YELLOW,
        )


def _echo_forecast_model(forecast_block: dict[str, Any]) -> None:
    """The forecast model behind a Kronos strategy run (backtest/validate)."""
    fmodel = forecast_block.get("model") or {}
    typer.echo(
        f"forecast model: {fmodel.get('model_id')}@{fmodel.get('model_revision')} "
        f"cache={forecast_block.get('cache_key')} "
        f"tier2={forecast_block.get('tier2_policy', 'n/a')}"
    )
    fp = forecast_block.get("pretrain") or {}
    if fp.get("overlap"):
        typer.secho(
            f"PRETRAIN OVERLAP: forecasts consumed bars <= assumed cutoff "
            f"{fp.get('cutoff')} — results may be memorized (ADR-0009)",
            fg=typer.colors.YELLOW,
        )


def _echo_propfirm(manifest: dict[str, Any]) -> None:
    """The firm and account rules of a prop-firm Monte Carlo run."""
    rules = manifest.get("rules", {})
    typer.echo(f"prop-firm: {manifest.get('firm')} (source {manifest.get('source')})")
    typer.echo(
        f"rules: account ${_fmt(rules.get('account_size'))}, "
        f"target ${_fmt(rules.get('profit_target'))}, "
        f"max-dd ${_fmt(rules.get('max_drawdown'))}"
    )


def _echo_monte_carlo(manifest: dict[str, Any]) -> None:
    """The stored Monte Carlo reading, when its files are there, then its lines."""
    from alpha_cli import _mc_reading

    folder = Path(manifest["__dir"])
    if all((folder / name).is_file() for name in _mc_reading.READS):
        _mc_reading.echo_stored(folder, manifest)
    for text in monte_carlo_lines(manifest):
        typer.echo(text)


def _echo_ml_replay(data_dir: Path, manifest: dict[str, Any]) -> None:
    """A stored model run: the reading in plain words."""
    from alpha_cli.ml_glosses import number_lines
    from alpha_cli.ml_reading import fold_table, ml_reading, read_folds

    rdir = Path(manifest["__dir"])
    typer.echo(ml_reading(data_dir, rdir, manifest)["sentence"])
    typer.echo("\n".join(fold_table(read_folds(rdir))))
    typer.echo("Numbers:\n" + "\n".join(f"  {line}" for line in number_lines(manifest)))
    typer.echo(
        f"The replay placed {manifest['orders']} orders and filled {manifest['fills']}; "
        f"{manifest['rejected']} were rejected. The account ended at "
        f"{_fmt(manifest['final_equity'])}."
    )


def _echo_statistics(manifest: dict[str, Any], plain: bool) -> None:
    """Metrics, scalar statistics, folds, nulls and intervals."""
    if "oos_metrics" in manifest and not plain:
        metrics = ", ".join(f"{k}={_fmt(v)}" for k, v in sorted(manifest["oos_metrics"].items()))
        typer.echo(f"OOS metrics: {metrics}")
    if "metrics" in manifest:  # portfolio / cross-sectional
        metrics = ", ".join(f"{k}={_fmt(v)}" for k, v in sorted(manifest["metrics"].items()))
        typer.echo(f"metrics: {metrics}")
    for key in ("psr", "dsr", "best_sharpe"):
        val = manifest.get(key)
        # Only scalar values here; a dict-valued `dsr` (gauntlet/optim) is rendered by the block
        # loop in `_echo_details` — printing it here would emit a spurious, contradictory
        # `dsr: n/a` line.
        if isinstance(val, int | float) and not isinstance(val, bool):
            typer.echo(f"{key}: {_fmt(val)}")
    if manifest.get("folds") and not plain:
        typer.echo(f"walk-forward: {len(manifest['folds'])} OOS folds")
    for n in [] if plain else manifest.get("nulls", []):
        typer.echo(null_line(n))
    for key in ("sharpe_ci", "cagr_ci"):  # portfolio / cross-sectional intervals
        ci = manifest.get(key)
        if isinstance(ci, dict):
            typer.echo(f"{key}: [{_fmt(ci.get('lower'))}, {_fmt(ci.get('upper'))}]")
    for c in [] if plain else manifest.get("cis", []):  # gauntlet intervals
        typer.echo(
            f"CI[{c['metric']}]: {_fmt(c['point'])} [{_fmt(c['lower'])}, {_fmt(c['upper'])}] "
            f"@ {_fmt(c['confidence'])}"
        )


def _echo_details(manifest: dict[str, Any], plain: bool) -> None:
    """Verdict blocks, best config, portfolio legs, gates and order counts."""
    for key in ("dsr", "pbo", "spa", "reality_check"):  # optim verdict blocks (nested dicts)
        block = manifest.get(key)
        if isinstance(block, dict) and not plain:
            # Headline value first; a recorded list (trial Sharpes) shows as its length.
            items = sorted(
                ((k, v) for k, v in block.items() if k != "passed"), key=lambda item: item[0] != key
            )
            inner = ", ".join(f"{k}={_block_value(v)}" for k, v in items)
            typer.echo(f"{key}: {inner}")
    if manifest.get("best_config"):
        best = ", ".join(f"{name}={val:g}" for name, val in manifest["best_config"])
        typer.echo(f"best config: {best}")
    for leg in manifest.get("legs", []):
        sharpe = _fmt(leg.get("oos_sharpe"))
        typer.echo(f"leg[{leg['symbol']}]: weight={_fmt(leg['weight'])} oos_sharpe={sharpe}")
    for gate in [] if plain else gate_lines(manifest):
        typer.echo(gate)
    if "orders" in manifest:  # plain backtest run
        typer.echo(
            f"orders={manifest['orders']} fills={manifest.get('fills')} "
            f"rejected={manifest.get('rejected', 0)} "
            f"final_equity={_fmt(manifest.get('final_equity'))}"
        )


def report(
    run_id: str,
    json_out: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Print a plain summary of the stored result for RUN_ID (any run type)."""
    settings = AlphaSettings()
    manifest = _find_manifest(settings.data_dir, run_id)
    if manifest is None:
        raise typer.BadParameter(
            f"no run {run_id!r} under {settings.data_dir} ({'/'.join(RUN_DIRS)})"
        )
    if json_out:
        rdir = Path(manifest.pop("__dir"))
        verify_manifest_artifacts(rdir, manifest)
        _echo_json(manifest)
        return

    _echo_header(run_id, manifest)
    if manifest.get("command") in ("forecast_run", "forecast_eval"):  # Kronos forecasting
        _echo_forecast_run(manifest)
    forecast_block = manifest.get("forecast")
    if isinstance(forecast_block, dict):  # kronos strategy runs (backtest/validate)
        _echo_forecast_model(forecast_block)
    if manifest.get("command") == "propfirm":  # prop-firm Monte Carlo run
        _echo_propfirm(manifest)
    if manifest.get("command") in {"monte_carlo_classical", "monte_carlo_kronos"}:
        _echo_monte_carlo(manifest)
    if manifest.get("command") == "ml_replay":
        _echo_ml_replay(settings.data_dir, manifest)
        return
    plain = isinstance(manifest.get("verdict"), dict)
    _echo_reading(manifest, plain)
    _echo_statistics(manifest, plain)
    _echo_details(manifest, plain)
    tearsheet = Path(manifest["__dir"]) / "tearsheet.html"
    if tearsheet.exists():
        typer.echo(f"tear sheet: {tearsheet}")
