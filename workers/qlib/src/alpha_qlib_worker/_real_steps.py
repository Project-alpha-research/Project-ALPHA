"""Steps of the real worker's fold model and exchange run; ``real.py`` calls them in order."""

from __future__ import annotations

import hashlib
import importlib
import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
import polars as pl

from alpha_qlib_worker.contract import PREDICTION_COLUMNS, WorkerRequest, canonical_json_bytes
from alpha_qlib_worker.fit_provenance import FitInvocation, FitTrace, observe_call, value_digest
from alpha_qlib_worker.fold_inputs import (
    _fold_input_provenance,
    _normalize_features,
    _normalize_label,
    _normalize_upstream,
    _seal_fold_provenance,
    _select_split,
)
from alpha_qlib_worker.qlib_runtime import _history, _MemoryDataset, _qlib_frame


@dataclass
class _FoldInputs:
    """One fold's normalised segments, ready to fit."""

    train_x: pd.DataFrame
    train_y: pd.Series
    valid_x: pd.DataFrame
    valid_y: pd.Series
    test_x: pd.DataFrame
    test_meta: pd.DataFrame
    normalization_hash: str
    all_missing: int
    provenance: dict[str, Any] | None
    dataset: _MemoryDataset


@dataclass
class _FoldFit:
    """What one fold's primary model produced."""

    scores: Any
    model_hash: str
    importance: list[tuple[str, float, int]]
    best_iteration: int
    evaluations: dict[str, Any]
    seed: int
    tabular_diagnostic: dict[str, Any] | None = None
    # The observed booster state; only the schema 1 and 2 LightGBM path has one.
    fitted_state: Callable[[Any], Mapping[str, object]] | None = None


@dataclass
class _FoldResults:
    """Per-fold outputs of one exchange, in fold order."""

    prediction_frames: list[pl.DataFrame] = field(default_factory=list)
    ensemble_frames: list[pl.DataFrame] = field(default_factory=list)
    fold_diagnostics: list[dict[str, Any]] = field(default_factory=list)
    provenance_folds: list[dict[str, Any]] = field(default_factory=list)
    importances: list[list[tuple[str, float, int]]] = field(default_factory=list)


def _select_segments(
    samples: pd.DataFrame, fold: dict[str, Any], feature_names: Sequence[str] | None
) -> tuple[tuple[pd.DataFrame, pd.Series, pd.DataFrame], ...]:
    """The fold's train, validation and test rows; only the test segment may lack labels."""
    names = list(feature_names) if feature_names is not None else None
    train = _select_split(
        samples,
        start=fold["train_start"],
        end=fold["train_end"],
        require_label=True,
        feature_names=names,
    )
    validation = _select_split(
        samples,
        start=fold["validation_start"],
        end=fold["validation_end"],
        require_label=True,
        feature_names=names,
    )
    test = _select_split(
        samples,
        start=fold["test_start"],
        end=fold["test_end"],
        require_label=False,
        feature_names=names,
    )
    return train, validation, test


def _prepare_fold(
    request: WorkerRequest,
    samples: pd.DataFrame,
    fold: dict[str, Any],
    feature_names: Sequence[str] | None,
    trace: FitTrace | None,
    *,
    schema3: bool,
    upstream_v3: bool,
) -> _FoldInputs:
    """Select the three segments, record their provenance and normalise on the training rows."""
    train, validation, test = _select_segments(samples, fold, feature_names)
    train_x, train_y, train_meta = train
    valid_x, valid_y, valid_meta = validation
    test_x, _, test_meta = test
    input_provenance = (
        _fold_input_provenance(
            request,
            samples,
            fold,
            train=(train_x, train_y, train_meta),
            validation=(valid_x, valid_y, valid_meta),
            test=(test_x, None, test_meta),
        )
        if schema3
        else None
    )
    if upstream_v3:
        (
            train_x,
            (valid_x, test_x),
            train_y,
            valid_y,
            normalization_hash,
            all_missing,
        ) = _normalize_upstream(
            (train_x, train_y, train_meta),
            (valid_x, valid_y, valid_meta),
            test_x,
            recorder=trace,
        )
    else:
        train_x, (valid_x, test_x), normalization_hash, all_missing = _normalize_features(
            train_x, [valid_x, test_x], recorder=trace
        )
        train_y = _normalize_label(
            train_y, train_meta["target_ts"], recorder=trace, component="label.train"
        )
        valid_y = _normalize_label(
            valid_y, valid_meta["target_ts"], recorder=trace, component="label.validation"
        )
    dataset = _MemoryDataset(
        {
            "train": _qlib_frame(train_x, train_y),
            "valid": _qlib_frame(valid_x, valid_y),
            "test": _qlib_frame(test_x),
        },
        flatten_single=request.payload["schema_version"] == 3,
    )
    return _FoldInputs(
        train_x=train_x,
        train_y=train_y,
        valid_x=valid_x,
        valid_y=valid_y,
        test_x=test_x,
        test_meta=test_meta,
        normalization_hash=normalization_hash,
        all_missing=all_missing,
        provenance=input_provenance,
        dataset=dataset,
    )


def _lightgbm_model(params: dict[str, int | float], seed: int) -> Any:
    """Build the deterministic CPU Qlib LightGBM model from resolved parameters."""
    rounds = int(params.pop("num_boost_round"))
    early = int(params.pop("early_stopping_rounds"))
    model_class = importlib.import_module("qlib.contrib.model.gbdt").LGBModel
    return model_class(
        loss="mse",
        num_boost_round=rounds,
        early_stopping_rounds=early,
        objective="regression",
        metric="l2",
        device_type="cpu",
        deterministic=True,
        force_col_wise=True,
        seed=seed,
        bagging_seed=seed,
        feature_fraction_seed=seed,
        data_random_seed=seed,
        verbosity=-1,
        **params,
    )


def _observe_lightgbm(
    model: Any,
    inputs: _FoldInputs,
    fold: dict[str, Any],
    evaluations: dict[str, Any],
    trace: FitTrace | None,
    context: Mapping[str, object],
) -> tuple[Any, Callable[[Any], Mapping[str, object]]]:
    """Fit and predict under observation; return test scores and the booster state reader."""

    def fitted_state(_: Any) -> Mapping[str, object]:
        if model.model is None:
            raise RuntimeError(f"Qlib fold {fold['fold']} did not produce a LightGBM booster")
        return {
            "state": model.model.model_to_string(num_iteration=model.model.best_iteration).encode(
                "utf-8"
            )
        }

    observe_call(
        trace,
        "lightgbm",
        "fit",
        {
            "context": context,
            "train_features": inputs.train_x,
            "train_labels": inputs.train_y,
            "validation_features": inputs.valid_x,
            "validation_labels": inputs.valid_y,
        },
        lambda: model.fit(inputs.dataset, verbose_eval=0, evals_result=evaluations),
        fitted_state,
    )
    scores = observe_call(
        trace,
        "lightgbm",
        "predict",
        {
            "context": context,
            "test_features": inputs.test_x,
            **({"model_state": fitted_state(None)["state"]} if trace is not None else {}),
        },
        lambda: model.predict(inputs.dataset, segment="test"),
        lambda result: {"scores": result},
    )
    return scores, fitted_state


def _prediction_frame(
    request: WorkerRequest, fold: dict[str, Any], fit: _FoldFit, test_meta: pd.DataFrame
) -> pl.DataFrame:
    """Portable OOS prediction rows in the exchange column order."""
    availability = {
        (row[0], row[1]): row[2]
        for row in request.panel.select("symbol", "session_ts", "available_at").iter_rows()
    }
    prediction_rows: list[dict[str, Any]] = []
    for (origin, symbol), score in fit.scores.items():
        target = test_meta.loc[(origin, symbol), "target_ts"]
        prediction_rows.append(
            {
                "symbol": str(symbol),
                "origin_ts": origin.to_pydatetime(),
                "available_at": availability[(str(symbol), origin.to_pydatetime())],
                "target_ts": target.to_pydatetime(),
                "score": float(score),
                "fold": int(fold["fold"]),
                "split": "test",
                "model_hash": fit.model_hash,
                "config_hash": request.payload["config_hash"],
                "worker_lock_hash": request.payload["worker_lock_hash"],
                "seed": fit.seed,
            }
        )
    return pl.DataFrame(
        prediction_rows,
        schema={
            "symbol": pl.String,
            "origin_ts": pl.Datetime("us", "UTC"),
            "available_at": pl.Datetime("us", "UTC"),
            "target_ts": pl.Datetime("us", "UTC"),
            "score": pl.Float64,
            "fold": pl.Int64,
            "split": pl.String,
            "model_hash": pl.String,
            "config_hash": pl.String,
            "worker_lock_hash": pl.String,
            "seed": pl.Int64,
        },
    ).select(PREDICTION_COLUMNS)


def _fit_ridge(
    inputs: _FoldInputs, trace: FitTrace | None, context: Mapping[str, object]
) -> tuple[np.ndarray[Any, Any], Any]:
    """Fit the fixed ridge member; return its finite coefficients and finite test scores."""
    ridge_class = importlib.import_module("qlib.contrib.model.linear").LinearModel
    ridge = ridge_class(
        estimator="ridge",
        alpha=1.0,
        fit_intercept=False,
        include_valid=False,
    )
    # NumPy 2 may emit spurious matmul overflow warnings from sklearn's finite-check fast
    # path even for the bounded, fold-normalized matrix.  Validate the fitted outputs below.
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="(divide by zero|overflow) encountered in matmul",
            category=RuntimeWarning,
        )
        observe_call(
            trace,
            "ridge",
            "fit",
            {
                "context": context,
                "train_features": inputs.train_x,
                "train_labels": inputs.train_y,
            },
            lambda: ridge.fit(inputs.dataset),
            lambda _: {"state": np.asarray(ridge.coef_, dtype="float64")},
        )
        ridge_scores = observe_call(
            trace,
            "ridge",
            "predict",
            {
                "context": context,
                "test_features": inputs.test_x,
                **(
                    {"model_state": np.asarray(ridge.coef_, dtype="float64")}
                    if trace is not None
                    else {}
                ),
            },
            lambda: ridge.predict(inputs.dataset, segment="test"),
            lambda result: {"scores": result},
        )
    coefficients = np.asarray(ridge.coef_, dtype="float64")
    if not np.isfinite(coefficients).all():
        raise RuntimeError("Qlib ridge produced non-finite coefficients")
    if not np.isfinite(ridge_scores.to_numpy(dtype="float64")).all():
        raise RuntimeError("Qlib ridge produced non-finite OOS scores")
    return coefficients, ridge_scores


def _ridge_predictions(
    predictions: pl.DataFrame,
    coefficients: np.ndarray[Any, Any],
    ridge_scores: Any,
    order: pd.Index,
) -> tuple[str, pl.DataFrame]:
    """Hash the ridge member and lay its scores over the primary prediction rows."""
    ridge_hash = hashlib.sha256(
        canonical_json_bytes(
            {
                "recipe": "qlib_ridge_v1",
                "alpha": 1.0,
                "fit_intercept": False,
                "include_valid": False,
                "coefficients": [float(value) for value in coefficients],
            }
        )
    ).hexdigest()
    ridge_predictions = predictions.with_columns(
        pl.Series(
            "score",
            [float(ridge_scores.loc[index]) for index in order],
            dtype=pl.Float64,
        ),
        pl.lit(ridge_hash).alias("model_hash"),
    )
    return ridge_hash, ridge_predictions


def _ridge_diagnostic(coefficients: np.ndarray[Any, Any], ridge_hash: str) -> dict[str, Any]:
    return {
        "recipe": "qlib_ridge_v1",
        "alpha": 1.0,
        "fit_intercept": False,
        "include_valid": False,
        "model_hash": ridge_hash,
        "coefficient_l1": float(np.abs(coefficients).sum()),
        "coefficient_l2": float(np.linalg.norm(coefficients)),
        "nonzero_coefficients": int(np.count_nonzero(coefficients)),
    }


def _fold_diagnostic(
    request: WorkerRequest,
    fold: dict[str, Any],
    inputs: _FoldInputs,
    fit: _FoldFit,
    trace: FitTrace | None,
    ridge_diagnostic: dict[str, Any] | None,
    *,
    upstream_v3: bool,
) -> dict[str, Any]:
    """The fold's diagnostic record, with sealed provenance for schema 3."""
    diagnostic: dict[str, Any] = {
        "fold": int(fold["fold"]),
        "fit_count": 2 if ridge_diagnostic is not None else 1,
        "train_rows": len(inputs.train_x),
        "validation_rows": len(inputs.valid_x),
        "test_rows": len(inputs.test_x),
        "best_iteration": fit.best_iteration,
        "model_hash": fit.model_hash,
        "normalization": {
            "method": "qlib_processors_v3" if upstream_v3 else "train_only_median_then_zscore",
            "statistics_hash": inputs.normalization_hash,
            "all_missing_train_features": inputs.all_missing,
        },
        "training_history": _history(fit.evaluations),
        "boundaries": {
            name: fold[name].isoformat()
            for name in (
                "train_start",
                "train_end",
                "validation_start",
                "validation_end",
                "test_start",
                "test_end",
            )
        },
    }
    if fit.tabular_diagnostic is not None:
        diagnostic.update(fit.tabular_diagnostic)
        if trace is None or inputs.provenance is None:
            raise RuntimeError("schema 3 fitted-component observation is missing")
        diagnostic["_fit_provenance"] = _seal_fold_provenance(
            trace,
            fold=int(fold["fold"]),
            model_hash=fit.model_hash,
            inputs=inputs.provenance,
            model_name=request.payload["model"]["name"],
            parameters=fit.tabular_diagnostic["resolved_parameters"],
        )
    if ridge_diagnostic is not None:
        diagnostic["ridge"] = ridge_diagnostic
        diagnostic["feature_importance"] = [
            {"feature": name, "gain": gain, "split_count": split_count}
            for name, gain, split_count in fit.importance
        ]
    return diagnostic


def _bind_legacy_observation(
    observation: FitInvocation, request: WorkerRequest, request_hash: str, lock_hash: str
) -> None:
    observation.bind(
        {
            "request_schema_version": request.payload["schema_version"],
            "recipe": request.payload["model"]["name"],
            "request_sha256": request_hash,
            "panel_sha256": request.payload["panel"]["sha256"],
            "snapshot_sha256": request.payload["snapshot_hash"],
            "worker_lock_sha256": lock_hash,
        }
    )


def _sorted_concat(frames: list[pl.DataFrame]) -> pl.DataFrame:
    return pl.concat(frames).sort(["fold", "split", "target_ts", "symbol", "origin_ts"])


def _combined_predictions(frames: list[pl.DataFrame]) -> pl.DataFrame:
    combined = _sorted_concat(frames)
    if not combined.get_column("score").is_finite().all():
        raise RuntimeError("real worker produced non-finite OOS scores")
    return combined


def _fit_provenance_record(
    request: WorkerRequest,
    *,
    request_hash: str,
    adapter_hash: str,
    lock_hash: str,
    folds: list[dict[str, Any]],
) -> dict[str, Any]:
    fit_provenance: dict[str, Any] = {
        "schema_version": 1,
        "authority": "engineering_provenance_only",
        "request_sha256": request_hash,
        "panel_sha256": request.payload["panel"]["sha256"],
        "worker_source_sha256": adapter_hash,
        "worker_lock_sha256": lock_hash,
        "seed": int(request.payload["seed"]),
        "model": request.payload["model"],
        "folds": folds,
    }
    fit_provenance["provenance_sha256"] = value_digest(fit_provenance)
    return fit_provenance
