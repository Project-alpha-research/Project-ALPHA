"""Fold-refitted Qlib/LightGBM worker behind the portable ALPHA exchange contract."""

from __future__ import annotations

import hashlib
import importlib
import os
import tempfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import polars as pl

from alpha_qlib_worker import __version__
from alpha_qlib_worker._real_steps import (
    _bind_legacy_observation,
    _combined_predictions,
    _fit_provenance_record,
    _fit_ridge,
    _fold_diagnostic,
    _FoldFit,
    _FoldInputs,
    _FoldResults,
    _lightgbm_model,
    _observe_lightgbm,
    _prediction_frame,
    _prepare_fold,
    _ridge_diagnostic,
    _ridge_predictions,
    _sorted_concat,
)
from alpha_qlib_worker.contract import (
    WorkerRequest,
    canonical_json_bytes,
    sha256_file,
    validate_request,
)
from alpha_qlib_worker.diagnostics import _portable_diagnostics
from alpha_qlib_worker.feature_recipes import build_features, feature_recipe_diagnostics
from alpha_qlib_worker.features import alpha158_feature_names, alpha158_features
from alpha_qlib_worker.fit_provenance import (
    FitInvocation,
    FitTrace,
    observe_call,
    value_digest,
)
from alpha_qlib_worker.qlib_runtime import (
    _ensure_qlib_runtime,
    _qlib_runtime_directory,
    resolve_model_parameters,
)
from alpha_qlib_worker.rank_ensemble import rank_ensemble_v1
from alpha_qlib_worker.tabular_adapters import fit_tabular


class WorkerDependencyError(RuntimeError):
    """The optional real-worker dependency stack is unavailable."""


def require_real_dependencies(
    *, import_module: Callable[[str], ModuleType] = importlib.import_module
) -> tuple[ModuleType, ModuleType]:
    """Load the heavy stack lazily, outside every ALPHA process."""
    loaded: list[ModuleType] = []
    missing: list[str] = []
    for name in ("qlib", "lightgbm"):
        try:
            loaded.append(import_module(name))
        except (ImportError, ModuleNotFoundError):
            missing.append(name)
    if missing:
        raise WorkerDependencyError(
            "Qlib and LightGBM are unavailable in the isolated worker environment "
            f"(missing: {', '.join(missing)}). Run `uv sync --project workers/qlib "
            "--locked` or use the deterministic fake worker."
        )
    return loaded[0], loaded[1]


def _official_feature_names() -> tuple[str, ...]:
    loader = importlib.import_module("qlib.contrib.data.loader").Alpha158DL
    config = {
        "kbar": {},
        "price": {"windows": [0], "feature": ["OPEN", "HIGH", "LOW", "VWAP"]},
        "rolling": {},
    }
    _, names = loader.get_feature_config(config)
    result = tuple(str(name) for name in names)
    if result != alpha158_feature_names():
        raise RuntimeError("installed Qlib Alpha158 definition differs from worker recipe")
    return result


def _sample_table(request: WorkerRequest, features: pd.DataFrame) -> pd.DataFrame:
    sessions = list(request.sessions)
    next_session = {sessions[index]: sessions[index + 1] for index in range(len(sessions) - 1)}
    panel = request.panel.to_pandas()
    opens = panel.pivot(index="session_ts", columns="symbol", values="open").sort_index()
    realized = opens.shift(-1) / opens - 1.0
    label_lookup = realized.stack(future_stack=True).to_dict()
    table = features.reset_index()
    table["target_ts"] = table["datetime"].map(next_session)
    table["label"] = [
        label_lookup.get((target, symbol), float("nan"))
        for target, symbol in zip(table["target_ts"], table["instrument"], strict=True)
    ]
    # A prediction for the final aligned session cannot be evaluated as an open-to-open target:
    # its realized label needs the following aligned open.  Filter it before model inference so
    # the real worker emits the same production contract as the fake worker and canonical import.
    return table.loc[table["target_ts"].isin(next_session)].copy()


def _fit_tabular_fold(
    request: WorkerRequest,
    fold: dict[str, Any],
    inputs: _FoldInputs,
    qlib_module: ModuleType,
    trace: FitTrace | None,
) -> _FoldFit:
    """Schema 3: fit the selected tabular backend inside one Qlib experiment."""
    recorder = _ensure_qlib_runtime(qlib_module)
    with _qlib_runtime_directory():
        recorder.start_exp(
            experiment_name=f"alpha-{request.payload['config_hash'][:12]}",
            recorder_name=f"fold-{fold['fold']}",
        )
        try:
            fitted = fit_tabular(
                inputs.dataset,
                name=request.payload["model"]["name"],
                raw=request.payload["model"]["parameters"],
                seed=int(request.payload["seed"]),
                recorder=trace,
            )
        except BaseException:
            recorder.end_exp("FAILED")
            raise
        else:
            recorder.end_exp("FINISHED")
    tabular_diagnostic = fitted.diagnostics
    return _FoldFit(
        scores=fitted.scores,
        model_hash=fitted.model_hash,
        importance=fitted.importance,
        best_iteration=int(tabular_diagnostic["best_iteration"]),
        evaluations=tabular_diagnostic["training_history"],
        seed=int(request.payload["seed"]),
        tabular_diagnostic=tabular_diagnostic,
    )


def _fit_lightgbm_fold(
    request: WorkerRequest,
    fold: dict[str, Any],
    inputs: _FoldInputs,
    qlib_module: ModuleType,
    trace: FitTrace | None,
    context: Mapping[str, object],
) -> _FoldFit:
    """Schema 1 and 2: fit the Qlib LightGBM model and read its booster."""
    params = resolve_model_parameters(request.payload["model"]["parameters"])
    seed = int(request.payload["seed"])
    model = _lightgbm_model(params, seed)
    recorder = _ensure_qlib_runtime(qlib_module)
    evaluations: dict[str, Any] = {}
    with (
        _qlib_runtime_directory(),
        recorder.start(
            experiment_name=f"alpha-{request.payload['config_hash'][:12]}",
            recorder_name=f"fold-{fold['fold']}",
        ),
    ):
        scores, fitted_state = _observe_lightgbm(model, inputs, fold, evaluations, trace, context)
    booster = model.model
    if booster is None:
        raise RuntimeError(f"Qlib fold {fold['fold']} did not produce a LightGBM booster")
    model_text = booster.model_to_string(num_iteration=booster.best_iteration)
    model_hash = hashlib.sha256(model_text.encode("utf-8")).hexdigest()
    best_iteration = int(booster.best_iteration)
    importance = [
        (name, float(gain), int(split))
        for name, gain, split in zip(
            alpha158_feature_names(),
            booster.feature_importance(importance_type="gain"),
            booster.feature_importance(importance_type="split"),
            strict=True,
        )
    ]
    return _FoldFit(
        scores=scores,
        model_hash=model_hash,
        importance=importance,
        best_iteration=best_iteration,
        evaluations=evaluations,
        seed=seed,
        fitted_state=fitted_state,
    )


def _assemble_ensemble(
    predictions: pl.DataFrame,
    ridge_predictions: pl.DataFrame,
    *,
    fit: _FoldFit,
    ridge_scores: Any,
    coefficients: Any,
    trace: FitTrace | None,
    context: Mapping[str, object],
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Rank-ensemble the LightGBM and ridge members under observation."""
    fitted_state = fit.fitted_state
    assert fitted_state is not None  # schema 2 always takes the LightGBM path
    predictions, ensemble_diagnostics = observe_call(
        trace,
        "rank_ensemble",
        "assemble",
        {
            "context": context,
            **(
                {
                    "lightgbm_predictions": predictions.write_json(),
                    "ridge_predictions": ridge_predictions.write_json(),
                    "lightgbm_scores": fit.scores,
                    "ridge_scores": ridge_scores,
                    "lightgbm_state": fitted_state(None)["state"],
                    "ridge_state": coefficients,
                }
                if trace is not None
                else {}
            ),
        },
        lambda: rank_ensemble_v1(predictions, ridge_predictions),
        lambda result: {
            "predictions": result[0].write_json(),
            "diagnostics": result[1].write_json(),
        },
    )
    return predictions, ensemble_diagnostics


def _fold_model(
    *,
    request: WorkerRequest,
    samples: pd.DataFrame,
    fold: dict[str, Any],
    qlib_module: ModuleType,
    lightgbm_module: ModuleType,
    fit_trace: FitTrace | None = None,
    feature_names: Sequence[str] | None = None,
) -> tuple[
    pl.DataFrame,
    dict[str, Any],
    list[tuple[str, float, int]],
    pl.DataFrame | None,
]:
    del lightgbm_module
    schema3 = request.payload["schema_version"] == 3
    trace = fit_trace if fit_trace is not None else (FitTrace() if schema3 else None)
    context = (
        {
            "request_sha256": value_digest(request.payload),
            "fold": int(fold["fold"]),
        }
        if trace is not None and not schema3
        else {}
    )
    # Minimal synthetic payloads in diagnostic tests carry no recipe; that is legacy v1.
    upstream_v3 = request.payload.get("feature_recipe", {}).get("version") == 3
    inputs = _prepare_fold(
        request, samples, fold, feature_names, trace, schema3=schema3, upstream_v3=upstream_v3
    )
    fit = (
        _fit_tabular_fold(request, fold, inputs, qlib_module, trace)
        if schema3
        else _fit_lightgbm_fold(request, fold, inputs, qlib_module, trace, context)
    )
    predictions = _prediction_frame(request, fold, fit, inputs.test_meta)
    ensemble_diagnostics: pl.DataFrame | None = None
    ridge_diagnostic: dict[str, Any] | None = None
    if request.payload["schema_version"] == 2:
        coefficients, ridge_scores = _fit_ridge(inputs, trace, context)
        ridge_hash, ridge_predictions = _ridge_predictions(
            predictions, coefficients, ridge_scores, fit.scores.index
        )
        predictions, ensemble_diagnostics = _assemble_ensemble(
            predictions,
            ridge_predictions,
            fit=fit,
            ridge_scores=ridge_scores,
            coefficients=coefficients,
            trace=trace,
            context=context,
        )
        ridge_diagnostic = _ridge_diagnostic(coefficients, ridge_hash)
    diagnostic = _fold_diagnostic(
        request, fold, inputs, fit, trace, ridge_diagnostic, upstream_v3=upstream_v3
    )
    return predictions, diagnostic, fit.importance, ensemble_diagnostics


def source_fingerprint() -> str:
    sources = (
        "real.py",
        "_real_steps.py",
        "diagnostics.py",
        "fold_inputs.py",
        "qlib_runtime.py",
        "features.py",
        "feature_recipes.py",
        "native_feature_corrections.py",
        "upstream_alpha158.py",
        "fit_provenance.py",
        "contract.py",
        "tabular.py",
        "tabular_contract.py",
        "tabular_adapters.py",
    )
    return hashlib.sha256(
        canonical_json_bytes({name: sha256_file(Path(__file__).parent / name) for name in sources})
    ).hexdigest()


def _publish(
    path: Path,
    writer: Callable[[Path], object],
    *,
    before_publish: Callable[[], None] | None = None,
) -> None:
    fd, raw_temp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    os.close(fd)
    temp = Path(raw_temp)
    try:
        writer(temp)
        if before_publish is not None:
            before_publish()
        if path.exists():
            if path.stat().st_size == temp.stat().st_size and sha256_file(path) == sha256_file(
                temp
            ):
                return
            raise RuntimeError(f"immutable worker artifact {path.name} already differs")
        try:
            os.link(temp, path)
        except FileExistsError:
            if sha256_file(path) != sha256_file(temp):
                raise RuntimeError(
                    f"immutable worker artifact {path.name} was concurrently published differently"
                ) from None
    finally:
        temp.unlink(missing_ok=True)


def run_real(
    exchange_dir: Path, *, worker_lock_path: Path, _observation: FitInvocation | None = None
) -> dict[str, Any]:
    """Run one exchange; optionally expose its private in-memory component observations."""
    observation = _observation if _observation is not None else FitInvocation()
    observation.start()
    try:
        result = _run_real(
            exchange_dir,
            worker_lock_path=worker_lock_path,
            observation=observation,
            observe_legacy=_observation is not None,
        )
    except BaseException as exc:
        observation.failed(exc)
        raise
    observation.complete()
    return result


def _checked_lock_hash(request: WorkerRequest, worker_lock_path: Path) -> str:
    """Hash the executing worker lock and require it to be the one the request names."""
    if worker_lock_path.is_symlink() or not worker_lock_path.is_file():
        raise RuntimeError(f"worker lock must be a regular file: {worker_lock_path}")
    actual_lock_hash = sha256_file(worker_lock_path)
    if request.payload["worker_lock_hash"] != actual_lock_hash:
        raise RuntimeError(
            "worker_lock_hash does not match the executing worker lock: "
            f"expected {actual_lock_hash}"
        )
    return actual_lock_hash


def _recipe_features(
    request: WorkerRequest,
) -> tuple[int, dict[str, Any] | None, pd.DataFrame]:
    """The requested recipe version, its source binding (v2, v3) and the features it builds."""
    feature_version = int(request.payload["feature_recipe"]["version"])
    feature_binding = (
        feature_recipe_diagnostics(feature_version) if feature_version in (2, 3) else None
    )
    features = (
        alpha158_features(request.panel)
        if feature_version == 1
        else build_features(request.panel, version=feature_version)
    )
    return feature_version, feature_binding, features


def _run_folds(
    request: WorkerRequest,
    features: pd.DataFrame,
    samples: pd.DataFrame,
    *,
    qlib_module: ModuleType,
    lightgbm_module: ModuleType,
    observation: FitInvocation,
    adapter_hash: str | None,
    observe_legacy: bool,
) -> _FoldResults:
    """Fit every declared fold in order and collect its outputs."""
    results = _FoldResults()
    for fold in request.folds:
        trace = (
            observation.new_trace(int(fold["fold"]))
            if adapter_hash is not None or observe_legacy
            else None
        )
        predictions, diagnostic, importance, ensemble_diagnostics = _fold_model(
            request=request,
            samples=samples,
            fold=fold,
            qlib_module=qlib_module,
            lightgbm_module=lightgbm_module,
            fit_trace=trace,
            feature_names=list(features.columns),
        )
        if adapter_hash is not None:
            results.provenance_folds.append(diagnostic.pop("_fit_provenance"))
        results.prediction_frames.append(predictions)
        results.fold_diagnostics.append(diagnostic)
        results.importances.append(importance)
        if ensemble_diagnostics is not None:
            results.ensemble_frames.append(ensemble_diagnostics)
    return results


def _publish_exchange(
    exchange_dir: Path,
    request: WorkerRequest,
    combined: pl.DataFrame,
    folds: _FoldResults,
    *,
    qlib_module: ModuleType,
    lightgbm_module: ModuleType,
    adapter_hash: str | None,
    fit_provenance: dict[str, Any] | None,
    verify_source: Callable[[], None],
) -> dict[str, Any]:
    """Publish the artifacts, then the result that binds them, re-verifying identity each time."""
    verify_source()
    predictions_path = exchange_dir / "predictions.parquet"
    _publish(predictions_path, combined.write_parquet, before_publish=verify_source)
    combined_ensemble = _sorted_concat(folds.ensemble_frames) if folds.ensemble_frames else None
    ensemble_path = exchange_dir / "ensemble_diagnostics.parquet"
    if combined_ensemble is not None:
        _publish(ensemble_path, combined_ensemble.write_parquet, before_publish=verify_source)
    diagnostics = _portable_diagnostics(
        request,
        combined,
        folds.fold_diagnostics,
        folds.importances,
        qlib_version=str(getattr(qlib_module, "__version__", "unknown")),
        lightgbm_version=str(getattr(lightgbm_module, "__version__", "unknown")),
        ensemble_diagnostics=combined_ensemble,
        adapter_source_hash=adapter_hash,
    )
    if fit_provenance is not None:
        diagnostics["fit_provenance"] = fit_provenance
    result: dict[str, Any] = {
        "schema_version": request.payload["schema_version"],
        "status": "succeeded",
        "request_sha256": sha256_file(exchange_dir / "request.json"),
        "snapshot_hash": request.payload["snapshot_hash"],
        "config_hash": request.payload["config_hash"],
        "worker_lock_hash": request.payload["worker_lock_hash"],
        "seed": request.payload["seed"],
        "worker": {"kind": "qlib", "implementation_version": __version__},
        "predictions": {
            "path": "predictions.parquet",
            "sha256": sha256_file(predictions_path),
            "rows": combined.height,
        },
        "diagnostics": diagnostics,
        "diagnostic_only": True,
        "counterfactual_refit": False,
    }
    if combined_ensemble is not None:
        result["ensemble_diagnostics"] = {
            "schema": "QlibRankEnsembleDiagnosticsV1",
            "schema_version": 1,
            "path": "ensemble_diagnostics.parquet",
            "sha256": sha256_file(ensemble_path),
            "rows": combined_ensemble.height,
        }
    _publish(
        exchange_dir / "result.json",
        lambda path: path.write_bytes(canonical_json_bytes(result)),
        before_publish=verify_source,
    )
    return result


def _run_real(
    exchange_dir: Path,
    *,
    worker_lock_path: Path,
    observation: FitInvocation,
    observe_legacy: bool = False,
) -> dict[str, Any]:
    """Train one deterministic CPU LightGBM per declared fold and publish portable OOS scores."""
    exchange_dir = Path(exchange_dir)
    if (exchange_dir / "result.json").exists():
        raise RuntimeError("worker result already exists; refusing to overwrite immutable exchange")
    request = validate_request(exchange_dir)
    adapter_hash = source_fingerprint() if request.payload["schema_version"] == 3 else None
    request_hash = value_digest(request.payload)

    feature_binding: dict[str, Any] | None = None

    def verify_source() -> None:
        if feature_binding is not None and (
            feature_recipe_diagnostics(feature_version) != feature_binding
        ):
            raise RuntimeError(
                f"feature recipe v{feature_version} source or dependency binding changed"
            )
        if adapter_hash is not None and source_fingerprint() != adapter_hash:
            raise RuntimeError("worker adapter source changed during execution")
        if (adapter_hash is not None or observe_legacy) and (
            sha256_file(exchange_dir / "request.json") != request_hash
            or sha256_file(exchange_dir / "panel.parquet") != request.payload["panel"]["sha256"]
            or sha256_file(worker_lock_path) != request.payload["worker_lock_hash"]
        ):
            raise RuntimeError("worker input identity changed during execution")

    worker_lock_path = Path(worker_lock_path)
    actual_lock_hash = _checked_lock_hash(request, worker_lock_path)
    verify_source()
    if observe_legacy and adapter_hash is None:
        _bind_legacy_observation(observation, request, request_hash, actual_lock_hash)
    observation.require_checkpoint_context()
    qlib_module, lightgbm_module = require_real_dependencies()
    _official_feature_names()
    feature_version, feature_binding, features = _recipe_features(request)
    folds = _run_folds(
        request,
        features,
        _sample_table(request, features),
        qlib_module=qlib_module,
        lightgbm_module=lightgbm_module,
        observation=observation,
        adapter_hash=adapter_hash,
        observe_legacy=observe_legacy,
    )
    combined = _combined_predictions(folds.prediction_frames)
    fit_provenance = (
        _fit_provenance_record(
            request,
            request_hash=request_hash,
            adapter_hash=adapter_hash,
            lock_hash=actual_lock_hash,
            folds=folds.provenance_folds,
        )
        if adapter_hash is not None
        else None
    )
    return _publish_exchange(
        exchange_dir,
        request,
        combined,
        folds,
        qlib_module=qlib_module,
        lightgbm_module=lightgbm_module,
        adapter_hash=adapter_hash,
        fit_provenance=fit_provenance,
        verify_source=verify_source,
    )
