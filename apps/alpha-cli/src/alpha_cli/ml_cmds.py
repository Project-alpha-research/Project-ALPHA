"""CLI projections for the isolated Qlib JSON/Parquet exchange contract."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Annotated, Any

import typer

from alpha_cli._ml_replay import run_ml_replay
from alpha_cli._runner import parse_as_of
from alpha_cli.ml_compare import compare_exchanges, publish_comparison
from alpha_cli.ml_contract import (
    MLContractError,
    ValidatedResult,
    prepare_exchange,
    sha256_file,
    tabular_model_names,
    validate_input_anchor,
    validate_request_bundle,
)
from alpha_cli.ml_glosses import held_back_sentence
from alpha_cli.ml_input import export_input as export_ml_input
from alpha_cli.ml_refit import plan_refit, publish_refit_plan, status_refit_plan
from alpha_cli.ml_replay_signal import evaluate_result_bundle, publish_replay_signal_frame
from alpha_cli.ml_result_validation import validate_result_bundle
from alpha_core import DataError
from alpha_core.config import AlphaSettings

ml_app = typer.Typer(help="Prepare and validate isolated cross-sectional ML worker exchanges.")

_WORKER_ENV_NAMES = frozenset(
    {
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "PATH",
        "PYTHONPATH",
        "TMPDIR",
        "TZ",
        "UV_CACHE_DIR",
        "VIRTUAL_ENV",
    }
)


def _worker_environment(*, seed: int) -> dict[str, str]:
    """Build the credential-free environment allowed into the isolated Qlib worker."""
    environment = {name: value for name, value in os.environ.items() if name in _WORKER_ENV_NAMES}  # noqa: TID251
    environment["PYTHONHASHSEED"] = str(seed)
    for name in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "BLIS_NUM_THREADS",
    ):
        environment[name] = "1"
    return environment


def _default_worker_project() -> Path:
    return Path(__file__).resolve().parents[4] / "workers" / "qlib"


def _worker_project(path: Path | None) -> tuple[Path, Path]:
    project = _default_worker_project() if path is None else Path(path)
    if project.is_symlink() or not project.is_dir():
        raise MLContractError(f"Qlib worker project must be a regular directory: {project}")
    if not (project / "pyproject.toml").is_file():
        raise MLContractError(f"Qlib worker project is missing pyproject.toml: {project}")
    lock = project / "uv.lock"
    if lock.is_symlink() or not lock.is_file():
        raise MLContractError(f"Qlib worker project is missing a regular uv.lock: {project}")
    return project, lock


def _emit(value: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        typer.echo(json.dumps(value, sort_keys=True, allow_nan=False))
        return
    for key, item in value.items():
        typer.echo(f"{key}: {item}")


def _capability_state(item: dict[str, Any]) -> str:
    """One plain state phrase: status, reason, then the inspected version names."""
    parts = [str(item.get("status", "unknown")).replace("_", " ")]
    reason = item.get("reason")
    if reason:
        parts.append(str(reason))
    versions = item.get("versions") or {}
    if versions:
        parts.append(", ".join(f"{name} {version}" for name, version in sorted(versions.items())))
    return "; ".join(parts)


def _capabilities_lines(payload: dict[str, Any]) -> list[str]:
    """One plain line per backend and per feature recipe; no raw Python dictionaries."""
    version = payload.get("qlib_version")
    lines = [
        f"Qlib version: {version if version is not None else 'unknown'}.",
        f"Schema version: {payload.get('schema_version')}.",
    ]
    for recipe in payload.get("feature_recipes", []):
        lines.append(
            f"Feature recipe {recipe['name']} version {recipe['version']} "
            f"({recipe['scope']}): {_capability_state(recipe)}"
        )
    for backend in payload.get("backends", []):
        lines.append(f"Backend {backend['name']}: {_capability_state(backend)}")
    return lines


def _emit_capabilities(payload: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        _emit(payload, as_json=True)
        return
    for line in _capabilities_lines(payload):
        typer.echo(line)


@ml_app.command()
def capabilities(
    worker_project: Annotated[Path | None, typer.Option("--worker-project")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Inspect installed isolated model capabilities without training or installation."""
    try:
        project, _ = _worker_project(worker_project)
        entrypoint = project / ".venv" / "bin" / "alpha-qlib-worker"
        try:
            entrypoint.lstat()
        except FileNotFoundError:
            _emit_capabilities(
                {
                    "schema_version": 1,
                    "qlib_version": None,
                    "feature_recipes": [
                        {
                            "name": "alpha158",
                            "version": version,
                            "status": "missing_dependency",
                            "versions": {},
                            "reason": "isolated worker entrypoint is not installed",
                            "scope": scope,
                        }
                        for version, scope in (
                            (1, "historical_alpha158_style"),
                            (2, "partial_alpha158_style_40_column_correction"),
                            (3, "upstream_alpha158_all_158_columns"),
                        )
                    ],
                    "backends": [
                        {
                            "name": name,
                            "status": "missing_dependency",
                            "reason": "isolated worker entrypoint is not installed; "
                            "backend dependencies have not been inspected",
                            "versions": {},
                        }
                        for name in tabular_model_names()
                    ],
                },
                as_json=as_json,
            )
            return
        if not entrypoint.is_file():
            raise MLContractError("isolated worker entrypoint is not a file")
        uv = shutil.which("uv")
        if uv is None:
            raise MLContractError("uv is required to inspect the isolated Qlib worker")
        command = [
            uv,
            "run",
            "--project",
            str(project),
            "--locked",
            "--no-sync",
            "alpha-qlib-worker",
            "capabilities",
        ]
        completed = subprocess.run(
            command,
            cwd=project,
            env=_worker_environment(seed=7),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if completed.returncode:
            raise MLContractError(
                f"isolated capability inspection failed: {completed.stderr[-2000:]}"
            )
        payload = json.loads(completed.stdout)
        if not isinstance(payload, dict) or payload.get("schema_version") != 1:
            raise MLContractError("isolated capability inspection returned an invalid contract")
    except (MLContractError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit_capabilities(payload, as_json=as_json)


@ml_app.command("export-input")
def export_input(
    output: Annotated[Path, typer.Argument(help="new immutable input-bundle directory")],
    spec: Annotated[
        Path,
        typer.Option(
            "--spec", help="experiment spec JSON file (snapshot, universe, splits, costs)"
        ),
    ],
    as_of: Annotated[
        str | None,
        typer.Option("--as-of", help="inclusive research cutoff YYYY-MM-DD"),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="emit machine-readable JSON")] = False,
) -> None:
    """Generate a validated Alpha158 starter bundle from one frozen ALPHA snapshot."""
    try:
        summary = export_ml_input(
            data_dir=AlphaSettings().data_dir,
            spec_path=spec,
            output_dir=output,
            as_of=as_of,
        )
    except (DataError, MLContractError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(summary, as_json=as_json)


@ml_app.command()
def prepare(
    spec: Annotated[Path, typer.Argument(help="experiment spec JSON")],
    panel: Annotated[Path, typer.Argument(help="aligned OHLCV panel Parquet")],
    exchange: Annotated[Path, typer.Argument(help="new immutable exchange directory")],
    worker_lock: Annotated[
        Path | None,
        typer.Option(
            "--worker-lock",
            help="optional lockfile whose SHA-256 must match worker_lock_hash",
        ),
    ] = None,
    model: Annotated[
        str | None,
        typer.Option("--model", help="publish a schema3 tabular recipe in the new exchange"),
    ] = None,
    parameters_json: Annotated[
        str | None,
        typer.Option("--parameters-json", help="bounded model parameters as a JSON object"),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="emit machine-readable JSON")] = False,
) -> None:
    """Validate and atomically publish a worker request bundle."""
    try:
        if parameters_json is not None and model is None:
            raise MLContractError("--parameters-json requires --model")

        def unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            values: dict[str, Any] = {}
            for key, value in pairs:
                if key in values:
                    raise MLContractError(f"duplicate model parameter {key}")
                values[key] = value
            return values

        override = (
            None
            if model is None
            else {
                "name": model,
                "parameters": json.loads(parameters_json or "{}", object_pairs_hook=unique_pairs),
            }
        )
        request = prepare_exchange(
            spec,
            panel,
            exchange,
            worker_lock_path=worker_lock,
            model_override=override,
        )
    except (MLContractError, json.JSONDecodeError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(
        {
            "status": "prepared",
            "exchange": str(exchange),
            "config_hash": request["config_hash"],
            "snapshot_hash": request["snapshot_hash"],
            "worker_lock_hash": request["worker_lock_hash"],
        },
        as_json=as_json,
    )


@ml_app.command()
def compare(
    exchanges: Annotated[list[Path], typer.Argument(help="2–10 completed comparable exchanges")],
    output: Annotated[
        Path | None, typer.Option("--output", help="immutable comparison JSON")
    ] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Compare lineage-bound predictions on identical frozen research inputs."""
    try:
        report = compare_exchanges(exchanges)
        if output is not None:
            publish_comparison(report, output)
    except (MLContractError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(report, as_json=as_json)


@ml_app.command("refit-plan")
def refit_plan(
    original: Annotated[Path, typer.Argument(help="original prepared schema3 exchange")],
    changed: Annotated[Path, typer.Argument(help="declared engineering-world exchange")],
    protocol: Annotated[Path, typer.Option("--protocol")],
    protocol_sha256: Annotated[str, typer.Option("--protocol-sha256")],
    output: Annotated[Path | None, typer.Option("--output")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Verify frozen engineering inputs; no fits, admission or acceptance."""
    try:
        report = plan_refit(
            original, changed, protocol_path=protocol, expected_protocol_sha256=protocol_sha256
        )
        if output is not None:
            publish_refit_plan(report, output)
    except (MLContractError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(report, as_json=as_json)


@ml_app.command("refit-status")
def refit_status(
    record: Annotated[Path, typer.Argument(help="previously published engineering plan")],
    original: Annotated[Path, typer.Argument(help="original prepared schema3 exchange")],
    changed: Annotated[Path, typer.Argument(help="declared engineering-world exchange")],
    protocol: Annotated[Path, typer.Option("--protocol")],
    protocol_sha256: Annotated[str, typer.Option("--protocol-sha256")],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Reverify a plan against current bytes; no dispatch or continuation."""
    try:
        report = status_refit_plan(
            record,
            original,
            changed,
            protocol_path=protocol,
            expected_protocol_sha256=protocol_sha256,
        )
    except (MLContractError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(report, as_json=as_json)


def train_exchange(
    exchange: Path,
    *,
    mode: str,
    worker_project: Path | None,
    no_sync: bool,
    timeout_seconds: int,
) -> ValidatedResult:
    """Run the separately locked worker on a prepared exchange; return its validated result."""
    request = validate_request_bundle(exchange, for_execution=True)
    expected_input_anchor = validate_input_anchor(exchange)
    project, lock = _worker_project(worker_project)
    actual_lock_hash = sha256_file(lock)
    if request.request["worker_lock_hash"] != actual_lock_hash:
        raise MLContractError(
            "request worker_lock_hash does not match the selected isolated worker lock"
        )
    uv = shutil.which("uv")
    if uv is None:
        raise MLContractError("uv is required to launch the isolated Qlib worker")
    command = [uv, "run", "--project", str(project), "--locked"]
    if no_sync:
        command.append("--no-sync")
    command.extend(
        [
            "alpha-qlib-worker",
            mode,
            str(Path(exchange).resolve()),
            "--worker-lock",
            str(lock.resolve()),
        ]
    )
    environment = _worker_environment(seed=int(request.request["seed"]))
    completed = subprocess.run(
        command,
        cwd=project,
        env=environment,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
    )
    if completed.returncode != 0:
        detail = "\n".join([*completed.stdout.splitlines(), *completed.stderr.splitlines()][-20:])
        raise MLContractError(
            f"isolated {mode} worker failed with exit {completed.returncode}: {detail}"
        )
    return validate_result_bundle(exchange, expected_input_anchor=expected_input_anchor)


@ml_app.command()
def train(
    exchange: Annotated[Path, typer.Argument(help="prepared worker exchange directory")],
    mode: Annotated[
        str,
        typer.Option("--mode", help="real Qlib/LightGBM or deterministic fake worker"),
    ] = "real",
    worker_project: Annotated[
        Path | None,
        typer.Option(
            "--worker-project",
            help="isolated worker project (default: repository workers/qlib)",
        ),
    ] = None,
    no_sync: Annotated[
        bool,
        typer.Option(
            "--no-sync",
            help="require an already-synced worker environment; never install dependencies",
        ),
    ] = False,
    timeout_seconds: Annotated[
        int,
        typer.Option(
            "--timeout-seconds",
            min=60,
            max=86_400,
            help="hard worker timeout",
        ),
    ] = 7_200,
    as_json: Annotated[bool, typer.Option("--json", help="emit machine-readable JSON")] = False,
) -> None:
    """Run the separately locked worker and validate its portable result."""
    if mode not in {"real", "fake"}:
        raise typer.BadParameter("--mode must be 'real' or 'fake'")
    try:
        validated = train_exchange(
            exchange,
            mode=mode,
            worker_project=worker_project,
            no_sync=no_sync,
            timeout_seconds=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise typer.BadParameter(
            f"isolated {mode} worker exceeded {timeout_seconds} seconds"
        ) from exc
    except (MLContractError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(
        {
            "status": "trained",
            "mode": mode,
            "exchange": str(exchange),
            "rows": validated.predictions.height,
            "worker": validated.result["worker"],
            "config_hash": validated.result["config_hash"],
            "worker_lock_hash": validated.result["worker_lock_hash"],
            "diagnostic_only": True,
            "counterfactual_refit": False,
        },
        as_json=as_json,
    )


@ml_app.command(name="import")
def import_result(
    exchange: Annotated[Path, typer.Argument(help="completed worker exchange directory")],
    as_json: Annotated[bool, typer.Option("--json", help="emit machine-readable JSON")] = False,
) -> None:
    """Validate a completed worker result without publishing an ALPHA run."""
    try:
        validated = validate_result_bundle(exchange)
    except MLContractError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(
        {
            "status": "validated",
            "exchange": str(exchange),
            "rows": validated.predictions.height,
            "config_hash": validated.result["config_hash"],
            "worker_lock_hash": validated.result["worker_lock_hash"],
            "diagnostic_only": True,
            "membership_status": validated.request.membership_status,
            "next_required_step": (
                "Frozen result is inspection-only because point_in_time membership is "
                "unverified; training and replay are disabled"
                if validated.request.membership_status == "declared_unverified"
                else "canonical ALPHA replay: run `alpha ml replay EXCHANGE` for validation"
            ),
        },
        as_json=as_json,
    )


@ml_app.command()
def evaluate(
    exchange: Annotated[Path, typer.Argument(help="completed worker exchange directory")],
    as_json: Annotated[bool, typer.Option("--json", help="emit machine-readable JSON")] = False,
) -> None:
    """Compute portable score diagnostics; this is not an ALPHA verdict."""
    try:
        summary = evaluate_result_bundle(exchange)
    except MLContractError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(summary, as_json=as_json)


@ml_app.command("prepare-replay")
def prepare_replay(
    exchange: Annotated[Path, typer.Argument(help="completed worker exchange directory")],
    output: Annotated[
        Path,
        typer.Argument(help="immutable replay_signals.parquet output path"),
    ],
    as_json: Annotated[bool, typer.Option("--json", help="emit machine-readable JSON")] = False,
) -> None:
    """Publish the causal top-quintile signal handoff for canonical ALPHA replay."""
    try:
        frame = publish_replay_signal_frame(exchange, output)
    except MLContractError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(
        {
            "status": "replay_handoff_prepared",
            "output": str(output),
            "rows": frame.height,
            "selected_rows": frame.filter(frame["selected"]).height,
            "sha256": sha256_file(output),
            "authority": "signal_handoff_only",
            "next_required_step": "run `alpha ml replay EXCHANGE`",
        },
        as_json=as_json,
    )


@ml_app.command()
def replay(
    exchange: Annotated[Path, typer.Argument(help="completed worker exchange directory")],
    starting_cash: Annotated[
        float,
        typer.Option("--starting-cash", min=1.0, help="canonical replay starting net liquidation"),
    ] = 1_000_000.0,
    periods_per_year: Annotated[
        int,
        typer.Option("--periods-per-year", min=1, help="annualization periods for ALPHA metrics"),
    ] = 252,
    as_of: Annotated[
        str | None,
        typer.Option("--as-of", help="inclusive research cutoff YYYY-MM-DD"),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="emit machine-readable JSON")] = False,
) -> None:
    """Replay validated OOS predictions through ALPHA and publish an immutable v3 run."""
    try:
        result = run_ml_replay(
            exchange,
            data_dir=AlphaSettings().data_dir,
            starting_cash=starting_cash,
            periods_per_year=periods_per_year,
            research_cutoff=parse_as_of(as_of),
        )
    except (DataError, MLContractError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    manifest = result.manifest
    _emit(
        {
            "status": "replayed",
            "run_id": result.run_id,
            "authority": manifest["authority"],
            "label": manifest["label"],
            "n_oos_periods": manifest["n_oos_periods"],
            "metrics": manifest["metrics"],
            "validation": manifest["validation"],
            **(
                {
                    "reserve": manifest["reserve"],
                    "reserve_sentence": held_back_sentence(
                        manifest["reserve"], len(manifest["universe"])
                    ),
                }
                if "reserve" in manifest
                else {}
            ),
        },
        as_json=as_json,
    )


@ml_app.command("run")
def run(
    spec: Annotated[Path, typer.Argument(help="spec.toml: assets, features, model, split")],
    as_of: Annotated[
        str | None,
        typer.Option("--as-of", help="inclusive research cutoff YYYY-MM-DD"),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="emit machine-readable JSON")] = False,
) -> None:
    """Train a Qlib model from a plain spec and replay it with costs; store one ordinary run.

    It uses Alpha158 feature version 1. To use another version, go through `alpha ml prepare`.
    """
    from alpha_cli import ml_run

    try:
        result = ml_run.run_spec(spec, data_dir=AlphaSettings().data_dir, as_of=as_of)
    except (DataError, MLContractError, ml_run.MlRunError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    if as_json:
        _emit(result, as_json=True)
        return
    from alpha_cli.ml_reading import ml_reading, run_text
    from alpha_cli.run_store import find_run_dir, read_manifest

    home = AlphaSettings().data_dir
    rdir = find_run_dir(home, result["run_id"])
    if rdir is None:
        raise typer.BadParameter(f"the stored run {result['run_id']} cannot be found")
    reading = ml_reading(home, rdir, read_manifest(rdir))
    typer.echo(run_text(result, reading["sentence"], reading["folds"]))
