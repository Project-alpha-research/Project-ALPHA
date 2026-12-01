"""Fold-refitted Qlib/LightGBM worker behind the portable ALPHA exchange contract."""

from __future__ import annotations

import hashlib
import importlib
import math
import os
import tempfile
import warnings
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pandas as pd
import polars as pl

from alpha_qlib_worker import __version__
from alpha_qlib_worker.contract import (
    PREDICTION_COLUMNS,
    WorkerRequest,
    canonical_json_bytes,
    sha256_file,
    validate_request,
)
from alpha_qlib_worker.diagnostics import _finite_float, _portable_diagnostics
from alpha_qlib_worker.feature_recipes import build_features, feature_recipe_diagnostics
from alpha_qlib_worker.features import alpha158_feature_names, alpha158_features
from alpha_qlib_worker.fit_provenance import (
    FitInvocation,
    FitTrace,
    observe_call,
    row_digest,
    validate_reference_graph,
    value_digest,
)
from alpha_qlib_worker.rank_ensemble import rank_ensemble_v1
from alpha_qlib_worker.tabular_adapters import fit_tabular


class WorkerDependencyError(RuntimeError):
    """The optional real-worker dependency stack is unavailable."""


class _MemoryDataset:
    """Small DatasetH-compatible adapter for already-verified, in-memory fold frames."""

    def __init__(self, frames: Mapping[str, pd.DataFrame], *, flatten_single: bool = False) -> None:
        self._flatten_single = flatten_single
        self._frames = dict(frames)
        self.segments = {name: name for name in self._frames}

    def prepare(
        self,
        segment: str | Sequence[str],
        col_set: str | Sequence[str] = "__all",
        data_key: str = "infer",
        **_: object,
    ) -> Any:
        del data_key
        if not isinstance(segment, str):
            return [self.prepare(name, col_set=col_set) for name in segment]
        frame = self._frames[segment]
        if col_set == "__all__":
            return frame
        if isinstance(col_set, str):
            if self._flatten_single:
                return frame[col_set]
            return frame.loc[:, frame.columns.get_level_values(0) == col_set]
        requested = set(col_set)
        return frame.loc[:, frame.columns.get_level_values(0).isin(requested)]


_QLIB_RUNTIME: tempfile.TemporaryDirectory[str] | None = None
_MODEL_PARAMETER_DEFAULTS: dict[str, int | float] = {
    "bagging_fraction": 1.0,
    "early_stopping_rounds": 20,
    "feature_fraction": 1.0,
    "lambda_l1": 0.0,
    "lambda_l2": 0.0,
    "learning_rate": 0.05,
    "max_depth": -1,
    "min_data_in_leaf": 20,
    "num_boost_round": 300,
    "num_leaves": 31,
    "num_threads": 4,
}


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


def _number(
    value: object,
    name: str,
    *,
    minimum: float,
    maximum: float | None = None,
    integer: bool = False,
) -> int | float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise RuntimeError(f"model.parameters.{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number) or number < minimum or (maximum is not None and number > maximum):
        ceiling = f" and <= {maximum}" if maximum is not None else ""
        raise RuntimeError(f"model.parameters.{name} must be >= {minimum}{ceiling}")
    if integer:
        if not number.is_integer():
            raise RuntimeError(f"model.parameters.{name} must be an integer")
        return int(number)
    return number


def resolve_model_parameters(raw: object) -> dict[str, int | float]:
    """Resolve the bounded CPU-only model recipe; seeds and determinism are not overridable."""
    if not isinstance(raw, dict):
        raise RuntimeError("model.parameters must be an object")
    unknown = sorted(set(raw) - set(_MODEL_PARAMETER_DEFAULTS))
    if unknown:
        raise RuntimeError(f"unsupported model parameters: {unknown}")
    result = dict(_MODEL_PARAMETER_DEFAULTS)
    validators: dict[str, tuple[float, float | None, bool]] = {
        "bagging_fraction": (0.01, 1.0, False),
        "early_stopping_rounds": (1.0, 1000.0, True),
        "feature_fraction": (0.01, 1.0, False),
        "lambda_l1": (0.0, 1_000_000.0, False),
        "lambda_l2": (0.0, 1_000_000.0, False),
        "learning_rate": (0.0001, 1.0, False),
        "max_depth": (-1.0, 64.0, True),
        "min_data_in_leaf": (1.0, 1_000_000.0, True),
        "num_boost_round": (1.0, 5000.0, True),
        "num_leaves": (2.0, 4096.0, True),
        "num_threads": (1.0, 8.0, True),
    }
    for name, value in raw.items():
        minimum, maximum, integer = validators[name]
        result[name] = _number(value, name, minimum=minimum, maximum=maximum, integer=integer)
    return result


def _ensure_qlib_runtime(qlib_module: ModuleType) -> Any:
    global _QLIB_RUNTIME
    if _QLIB_RUNTIME is None:
        _QLIB_RUNTIME = tempfile.TemporaryDirectory(prefix="alpha-qlib-runtime-")
        root = Path(_QLIB_RUNTIME.name)
        qlib_module.init(
            provider_uri=root / "provider",
            exp_manager={
                "class": "MLflowExpManager",
                "module_path": "qlib.workflow.expm",
                "kwargs": {
                    "uri": f"sqlite:///{root / 'mlflow.db'}",
                    "default_exp_name": "ALPHA",
                },
            },
        )
    return importlib.import_module("qlib.workflow").R


@contextmanager
def _qlib_runtime_directory() -> Iterator[None]:
    if _QLIB_RUNTIME is None:
        raise RuntimeError("Qlib runtime was not initialized")
    previous = Path.cwd()
    os.chdir(_QLIB_RUNTIME.name)
    try:
        yield
    finally:
        os.chdir(previous)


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


def _select_split(
    samples: pd.DataFrame,
    *,
    start: datetime,
    end: datetime,
    require_label: bool,
    feature_names: Sequence[str] | None = None,
) -> tuple[pd.DataFrame, pd.Series, pd.DataFrame]:
    if feature_names is None:
        feature_names = alpha158_feature_names()
    selected = samples.loc[samples["target_ts"].between(start, end, inclusive="both")].copy()
    if require_label:
        selected = selected.loc[selected["label"].notna()].copy()
    if selected.empty:
        raise RuntimeError(f"fold segment {start}..{end} has no usable samples")
    selected = selected.sort_values(["datetime", "instrument"], kind="mergesort").set_index(
        ["datetime", "instrument"]
    )
    features = selected.loc[:, list(feature_names)].astype("float64")
    labels = selected["label"].astype("float64")
    metadata = selected.loc[:, ["target_ts"]]
    return features, labels, metadata


def _interval_records(request: WorkerRequest, metadata: pd.DataFrame) -> list[list[str]]:
    sessions = [pd.Timestamp(session) for session in request.sessions]
    following = dict(zip(sessions[:-1], sessions[1:], strict=True))
    available = {
        (pd.Timestamp(session), symbol): pd.Timestamp(known)
        for session, symbol, known in request.panel.select(
            "session_ts", "symbol", "available_at"
        ).iter_rows()
    }
    records: list[list[str]] = []
    for row, target_raw in metadata["target_ts"].items():
        if not isinstance(row, tuple) or len(row) != 2 or not isinstance(row[1], str):
            raise RuntimeError("provenance requires canonical origin/symbol row keys")
        origin_raw, symbol = row
        origin, target = pd.Timestamp(origin_raw), pd.Timestamp(target_raw)
        if following.get(origin) != target or target not in following:
            raise RuntimeError("provenance requires the declared one-session target interval")
        end = following[target]
        feature_known, label_known = available[(origin, symbol)], available[(end, symbol)]
        if feature_known >= target or label_known < end:
            raise RuntimeError("provenance availability clock violates the target interval")
        records.append(
            [
                origin.isoformat(),
                str(symbol),
                target.isoformat(),
                end.isoformat(),
                feature_known.isoformat(),
                label_known.isoformat(),
            ]
        )
    return records


def _scope_provenance(
    features: pd.DataFrame,
    labels: pd.Series | None,
    metadata: pd.DataFrame,
    records: list[list[str]],
) -> dict[str, Any]:
    if (
        not features.index.equals(metadata.index)
        or len(features) != len(records)
        or (labels is not None and not labels.index.equals(features.index))
        or not records
    ):
        raise RuntimeError("provenance scope rows are empty or misaligned")
    windows: dict[str, str] = {}
    for name, column in [
        ("origin", 0),
        ("target", 2),
        ("label_end", 3),
        ("feature_known_at", 4),
        ("label_known_at", 5),
    ]:
        values = [record[column] for record in records]
        windows[f"{name}_start"], windows[f"{name}_end"] = min(values), max(values)
    return {
        "row_count": len(features),
        "origin_session_count": len({record[0] for record in records}),
        "target_session_count": len({record[2] for record in records}),
        "outcome_interval_count": len({(record[2], record[3]) for record in records}),
        "event_cluster_count": len({(record[2], record[3]) for record in records}),
        "row_ids_sha256": row_digest(features),
        "feature_values_sha256": value_digest(features),
        "label_values_sha256": value_digest(labels) if labels is not None else None,
        "target_sessions_sha256": value_digest(pd.Index(metadata["target_ts"])),
        "intervals_sha256": value_digest(records),
        "windows": windows,
    }


def _fold_input_provenance(
    request: WorkerRequest,
    samples: pd.DataFrame,
    fold: dict[str, Any],
    *,
    train: tuple[pd.DataFrame, pd.Series, pd.DataFrame],
    validation: tuple[pd.DataFrame, pd.Series, pd.DataFrame],
    test: tuple[pd.DataFrame, None, pd.DataFrame],
) -> dict[str, Any]:
    segments = {"train": train, "validation": validation, "test": test}
    records = {name: _interval_records(request, meta) for name, (_, _, meta) in segments.items()}
    scopes = {
        name: _scope_provenance(features, labels, meta, records[name])
        for name, (features, labels, meta) in segments.items()
    }

    def excluded(left: datetime, right: datetime) -> dict[str, Any]:
        selected = (
            samples.loc[
                (samples["target_ts"] > left) & (samples["target_ts"] < right),
                ["datetime", "instrument", "target_ts"],
            ]
            .sort_values(["datetime", "instrument"], kind="mergesort")
            .set_index(["datetime", "instrument"])
        )
        return {
            "row_count": len(selected),
            "row_ids_sha256": row_digest(selected),
            "intervals_sha256": value_digest(_interval_records(request, selected)),
        }

    train_cutoff = scopes["validation"]["windows"]["feature_known_at_start"]
    validation_cutoff = scopes["test"]["windows"]["feature_known_at_start"]
    if pd.Timestamp(scopes["train"]["windows"]["label_known_at_end"]) > pd.Timestamp(
        train_cutoff
    ) or pd.Timestamp(scopes["validation"]["windows"]["label_known_at_end"]) > pd.Timestamp(
        validation_cutoff
    ):
        raise RuntimeError("fitted labels were unavailable at the next segment origin")
    intervals = {
        name: sorted({(record[2], record[3]) for record in role_records})
        for name, role_records in records.items()
    }
    overlaps = sum(
        1
        for left, right in [("train", "validation"), ("train", "test"), ("validation", "test")]
        for left_start, left_end in intervals[left]
        for right_start, right_end in intervals[right]
        if left_start < right_end and right_start < left_end
    )
    if overlaps:
        raise RuntimeError("fitted and evaluation label intervals overlap")
    session_index = {session: index for index, session in enumerate(request.sessions)}
    return {
        "scopes": scopes,
        "exclusions": {
            "interval_policy": "aligned_session_open_to_next_open_half_open",
            "horizon_sessions": 1,
            "purge_sessions": int(request.payload["purge_sessions"]),
            "embargo_sessions": int(request.payload["embargo_sessions"]),
            "train_validation_gap_sessions": session_index[fold["validation_start"]]
            - session_index[fold["train_end"]]
            - 1,
            "validation_test_gap_sessions": session_index[fold["test_start"]]
            - session_index[fold["validation_end"]]
            - 1,
            "train_validation": excluded(fold["train_end"], fold["validation_start"]),
            "validation_test": excluded(fold["validation_end"], fold["test_start"]),
            "train_label_cutoff": train_cutoff,
            "validation_label_cutoff": validation_cutoff,
            "cross_split_interval_overlap_count": overlaps,
            "dependence_policy": "same_target_session_across_symbols_is_dependent",
            "general_event_clusters": "not_evaluated",
        },
    }


def _seal_fold_provenance(
    trace: FitTrace,
    *,
    fold: int,
    model_hash: str,
    inputs: dict[str, Any],
    model_name: str,
    parameters: Mapping[str, Any],
) -> dict[str, Any]:
    sealed = trace.seal()
    events = {event["component"]: event for event in sealed["events"]}
    normalizer = events.get("normalizer", {})
    train = inputs["scopes"]["train"]
    if (
        normalizer.get("input_row_ids_sha256", {}).get("train") != train["row_ids_sha256"]
        or normalizer.get("input_hashes", {}).get("train") != train["feature_values_sha256"]
        or normalizer.get("input_row_counts", {}).get("train") != train["row_count"]
    ):
        raise RuntimeError("normalizer consumed a different raw training scope")
    for role in ["train", "validation"]:
        label = events.get(f"label.{role}", {})
        scope = inputs["scopes"][role]
        if (
            label.get("input_hashes", {}).get("labels") != scope["label_values_sha256"]
            or label.get("input_hashes", {}).get("target_sessions")
            != scope["target_sessions_sha256"]
            or label.get("input_row_ids_sha256", {}).get("labels") != scope["row_ids_sha256"]
            or label.get("input_row_counts", {}).get("labels") != scope["row_count"]
        ):
            raise RuntimeError("label transform consumed a different raw label scope")
    graph_status = validate_reference_graph(sealed, name=model_name, parameters=parameters)
    return {
        "fold": fold,
        "model_hash": model_hash,
        **inputs,
        **sealed,
        "graph_status": graph_status,
    }


def _normalize_label(
    labels: pd.Series,
    targets: pd.Series,
    *,
    recorder: FitTrace | None = None,
    component: str = "label",
) -> pd.Series:
    token = (
        recorder.begin(
            component, "transform", {"labels": labels, "target_sessions": pd.Index(targets)}
        )
        if recorder is not None
        else None
    )
    try:
        frame = pd.DataFrame({"label": labels, "target": targets}, index=labels.index)

        def normalize(group: pd.Series) -> pd.Series:
            std = float(group.std(ddof=0))
            if not math.isfinite(std) or std <= 0.0:
                return pd.Series(0.0, index=group.index)
            return (group - float(group.mean())) / std

        result = frame.groupby("target", sort=False, observed=True)["label"].transform(normalize)
        if recorder is not None and token is not None:
            recorder.complete(token, {"state": result, "normalized_labels": result})
        return result
    except BaseException as exc:
        if recorder is not None and token is not None:
            recorder.failed_if_entered(token, exc)
        raise


def _normalize_features(
    train: pd.DataFrame,
    others: Sequence[pd.DataFrame],
    *,
    recorder: FitTrace | None = None,
) -> tuple[pd.DataFrame, list[pd.DataFrame], str, int]:
    token = recorder.begin("normalizer", "fit", {"train": train}) if recorder is not None else None
    try:
        median = train.median(axis=0, skipna=True)
        all_missing = int(median.isna().sum())
        median = median.fillna(0.0)
        filled_train = train.fillna(median)
        center = filled_train.mean(axis=0)
        scale = filled_train.std(axis=0, ddof=0).replace(0.0, 1.0).fillna(1.0)
        normalized_train = (filled_train - center) / scale
        normalized_others = [(frame.fillna(median) - center) / scale for frame in others]
        for frame in [normalized_train, *normalized_others]:
            if not np.isfinite(frame.to_numpy(dtype="float64")).all():
                raise RuntimeError("fold-local feature normalization produced non-finite values")
        payload = {
            "method": "train_only_median_then_zscore",
            "median": [float(value) for value in median],
            "center": [float(value) for value in center],
            "scale": [float(value) for value in scale],
        }
        normalization_hash = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
        if recorder is not None and token is not None:
            recorder.complete(
                token,
                {
                    "state": payload,
                    "train_features": normalized_train,
                    **{
                        f"other_{index}_features": frame
                        for index, frame in enumerate(normalized_others)
                    },
                },
            )
        return normalized_train, normalized_others, normalization_hash, all_missing
    except BaseException as exc:
        if recorder is not None and token is not None:
            recorder.failed_if_entered(token, exc)
        raise


def _normalize_upstream(
    train: tuple[pd.DataFrame, pd.Series, pd.DataFrame],
    validation: tuple[pd.DataFrame, pd.Series, pd.DataFrame],
    test: pd.DataFrame,
    *,
    recorder: FitTrace | None = None,
) -> tuple[pd.DataFrame, list[pd.DataFrame], pd.Series, pd.Series, str, int]:
    """Feature recipe v3: upstream DataHandlerLP processors, fitted on training rows only.

    The trace keeps the legacy component names so provenance links stay comparable: the
    ``normalizer`` window covers the single upstream handler run, which also produces the
    labels recorded afterwards under ``label.train`` and ``label.validation``.
    """
    from alpha_qlib_worker.upstream_alpha158 import upstream_fold_frames

    train_x, train_y, train_meta = train
    valid_x, valid_y, valid_meta = validation
    token = (
        recorder.begin("normalizer", "fit", {"train": train_x}) if recorder is not None else None
    )
    try:
        processed = upstream_fold_frames((train_x, train_y), (valid_x, valid_y), test)
        state = processed["state"]
        normalization_hash = hashlib.sha256(canonical_json_bytes(state)).hexdigest()
        if recorder is not None and token is not None:
            recorder.complete(
                token,
                {
                    "state": state,
                    "train_features": processed["train_features"],
                    "other_0_features": processed["validation_features"],
                    "other_1_features": processed["test_features"],
                },
            )
    except BaseException as exc:
        if recorder is not None and token is not None:
            recorder.failed_if_entered(token, exc)
        raise
    labels: dict[str, pd.Series] = {}
    for role, raw, meta, key in (
        ("train", train_y, train_meta, "train_labels"),
        ("validation", valid_y, valid_meta, "validation_labels"),
    ):
        result = processed[key]
        if recorder is not None:
            label_token = recorder.begin(
                f"label.{role}",
                "transform",
                {"labels": raw, "target_sessions": pd.Index(meta["target_ts"])},
            )
            recorder.complete(label_token, {"state": result, "normalized_labels": result})
        labels[role] = result
    return (
        processed["train_features"],
        [processed["validation_features"], processed["test_features"]],
        labels["train"],
        labels["validation"],
        normalization_hash,
        int(processed["all_missing"]),
    )


def _qlib_frame(
    features: pd.DataFrame,
    labels: pd.Series | None = None,
) -> pd.DataFrame:
    feature_frame = features.copy()
    feature_frame.columns = pd.MultiIndex.from_product([["feature"], list(feature_frame.columns)])
    if labels is None:
        return feature_frame
    label_frame = labels.to_frame("LABEL0")
    label_frame.columns = pd.MultiIndex.from_product([["label"], ["LABEL0"]])
    return pd.concat([feature_frame, label_frame], axis=1)


def _history(evals: Mapping[str, Mapping[str, Sequence[object]]]) -> dict[str, Any]:
    return {
        split: {
            metric: [_finite_float(value, f"training history {split}.{metric}") for value in values]
            for metric, values in metrics.items()
        }
        for split, metrics in evals.items()
    }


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
    names = list(feature_names) if feature_names is not None else None
    train_x, train_y, train_meta = _select_split(
        samples,
        start=fold["train_start"],
        end=fold["train_end"],
        require_label=True,
        feature_names=names,
    )
    valid_x, valid_y, valid_meta = _select_split(
        samples,
        start=fold["validation_start"],
        end=fold["validation_end"],
        require_label=True,
        feature_names=names,
    )
    test_x, _, test_meta = _select_split(
        samples,
        start=fold["test_start"],
        end=fold["test_end"],
        require_label=False,
        feature_names=names,
    )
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
    tabular_diagnostic: dict[str, Any] | None = None
    evaluations: dict[str, Any] = {}
    scores: Any
    if request.payload["schema_version"] == 3:
        recorder = _ensure_qlib_runtime(qlib_module)
        with _qlib_runtime_directory():
            recorder.start_exp(
                experiment_name=f"alpha-{request.payload['config_hash'][:12]}",
                recorder_name=f"fold-{fold['fold']}",
            )
            try:
                fitted = fit_tabular(
                    dataset,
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
        scores, model_hash, importance = fitted.scores, fitted.model_hash, fitted.importance
        tabular_diagnostic = fitted.diagnostics
        best_iteration = int(tabular_diagnostic["best_iteration"])
        evaluations = tabular_diagnostic["training_history"]
        seed = int(request.payload["seed"])
    else:
        params = resolve_model_parameters(request.payload["model"]["parameters"])
        rounds = int(params.pop("num_boost_round"))
        early = int(params.pop("early_stopping_rounds"))
        seed = int(request.payload["seed"])
        model_class = importlib.import_module("qlib.contrib.model.gbdt").LGBModel
        model = model_class(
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
        recorder = _ensure_qlib_runtime(qlib_module)
        evaluations = {}
        with (
            _qlib_runtime_directory(),
            recorder.start(
                experiment_name=f"alpha-{request.payload['config_hash'][:12]}",
                recorder_name=f"fold-{fold['fold']}",
            ),
        ):

            def fitted_state(_: Any) -> Mapping[str, object]:
                if model.model is None:
                    raise RuntimeError(
                        f"Qlib fold {fold['fold']} did not produce a LightGBM booster"
                    )
                return {
                    "state": model.model.model_to_string(
                        num_iteration=model.model.best_iteration
                    ).encode("utf-8")
                }

            observe_call(
                trace,
                "lightgbm",
                "fit",
                {
                    "context": context,
                    "train_features": train_x,
                    "train_labels": train_y,
                    "validation_features": valid_x,
                    "validation_labels": valid_y,
                },
                lambda: model.fit(dataset, verbose_eval=0, evals_result=evaluations),
                fitted_state,
            )
            scores = observe_call(
                trace,
                "lightgbm",
                "predict",
                {
                    "context": context,
                    "test_features": test_x,
                    **({"model_state": fitted_state(None)["state"]} if trace is not None else {}),
                },
                lambda: model.predict(dataset, segment="test"),
                lambda result: {"scores": result},
            )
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
    availability = {
        (row[0], row[1]): row[2]
        for row in request.panel.select("symbol", "session_ts", "available_at").iter_rows()
    }
    prediction_rows: list[dict[str, Any]] = []
    for (origin, symbol), score in scores.items():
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
                "model_hash": model_hash,
                "config_hash": request.payload["config_hash"],
                "worker_lock_hash": request.payload["worker_lock_hash"],
                "seed": seed,
            }
        )
    predictions = pl.DataFrame(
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
    ensemble_diagnostics: pl.DataFrame | None = None
    ridge_diagnostic: dict[str, Any] | None = None
    if request.payload["schema_version"] == 2:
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
                    "train_features": train_x,
                    "train_labels": train_y,
                },
                lambda: ridge.fit(dataset),
                lambda _: {"state": np.asarray(ridge.coef_, dtype="float64")},
            )
            ridge_scores = observe_call(
                trace,
                "ridge",
                "predict",
                {
                    "context": context,
                    "test_features": test_x,
                    **(
                        {"model_state": np.asarray(ridge.coef_, dtype="float64")}
                        if trace is not None
                        else {}
                    ),
                },
                lambda: ridge.predict(dataset, segment="test"),
                lambda result: {"scores": result},
            )
        coefficients = np.asarray(ridge.coef_, dtype="float64")
        if not np.isfinite(coefficients).all():
            raise RuntimeError("Qlib ridge produced non-finite coefficients")
        if not np.isfinite(ridge_scores.to_numpy(dtype="float64")).all():
            raise RuntimeError("Qlib ridge produced non-finite OOS scores")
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
                [float(ridge_scores.loc[index]) for index in scores.index],
                dtype=pl.Float64,
            ),
            pl.lit(ridge_hash).alias("model_hash"),
        )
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
                        "lightgbm_scores": scores,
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
        ridge_diagnostic = {
            "recipe": "qlib_ridge_v1",
            "alpha": 1.0,
            "fit_intercept": False,
            "include_valid": False,
            "model_hash": ridge_hash,
            "coefficient_l1": float(np.abs(coefficients).sum()),
            "coefficient_l2": float(np.linalg.norm(coefficients)),
            "nonzero_coefficients": int(np.count_nonzero(coefficients)),
        }
    diagnostic: dict[str, Any] = {
        "fold": int(fold["fold"]),
        "fit_count": 2 if ridge_diagnostic is not None else 1,
        "train_rows": len(train_x),
        "validation_rows": len(valid_x),
        "test_rows": len(test_x),
        "best_iteration": best_iteration,
        "model_hash": model_hash,
        "normalization": {
            "method": "qlib_processors_v3" if upstream_v3 else "train_only_median_then_zscore",
            "statistics_hash": normalization_hash,
            "all_missing_train_features": all_missing,
        },
        "training_history": _history(evaluations),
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
    if tabular_diagnostic is not None:
        diagnostic.update(tabular_diagnostic)
        if trace is None or input_provenance is None:
            raise RuntimeError("schema 3 fitted-component observation is missing")
        diagnostic["_fit_provenance"] = _seal_fold_provenance(
            trace,
            fold=int(fold["fold"]),
            model_hash=model_hash,
            inputs=input_provenance,
            model_name=request.payload["model"]["name"],
            parameters=tabular_diagnostic["resolved_parameters"],
        )
    if ridge_diagnostic is not None:
        diagnostic["ridge"] = ridge_diagnostic
        diagnostic["feature_importance"] = [
            {"feature": name, "gain": gain, "split_count": split_count}
            for name, gain, split_count in importance
        ]
    return predictions, diagnostic, importance, ensemble_diagnostics


def source_fingerprint() -> str:
    sources = (
        "real.py",
        "diagnostics.py",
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


def _run_real(
    exchange_dir: Path,
    *,
    worker_lock_path: Path,
    observation: FitInvocation,
    observe_legacy: bool = False,
) -> dict[str, Any]:
    """Train one deterministic CPU LightGBM per declared fold and publish portable OOS scores."""
    exchange_dir = Path(exchange_dir)
    result_path = exchange_dir / "result.json"
    if result_path.exists():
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
    if worker_lock_path.is_symlink() or not worker_lock_path.is_file():
        raise RuntimeError(f"worker lock must be a regular file: {worker_lock_path}")
    actual_lock_hash = sha256_file(worker_lock_path)
    if request.payload["worker_lock_hash"] != actual_lock_hash:
        raise RuntimeError(
            "worker_lock_hash does not match the executing worker lock: "
            f"expected {actual_lock_hash}"
        )
    verify_source()
    if observe_legacy and adapter_hash is None:
        observation.bind(
            {
                "request_schema_version": request.payload["schema_version"],
                "recipe": request.payload["model"]["name"],
                "request_sha256": request_hash,
                "panel_sha256": request.payload["panel"]["sha256"],
                "snapshot_sha256": request.payload["snapshot_hash"],
                "worker_lock_sha256": actual_lock_hash,
            }
        )
    observation.require_checkpoint_context()
    qlib_module, lightgbm_module = require_real_dependencies()
    _official_feature_names()
    feature_version = int(request.payload["feature_recipe"]["version"])
    feature_binding = (
        feature_recipe_diagnostics(feature_version) if feature_version in (2, 3) else None
    )
    features = (
        alpha158_features(request.panel)
        if feature_version == 1
        else build_features(request.panel, version=feature_version)
    )
    samples = _sample_table(request, features)
    prediction_frames: list[pl.DataFrame] = []
    ensemble_frames: list[pl.DataFrame] = []
    fold_diagnostics: list[dict[str, Any]] = []
    provenance_folds: list[dict[str, Any]] = []
    importances: list[list[tuple[str, float, int]]] = []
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
            provenance_folds.append(diagnostic.pop("_fit_provenance"))
        prediction_frames.append(predictions)
        fold_diagnostics.append(diagnostic)
        importances.append(importance)
        if ensemble_diagnostics is not None:
            ensemble_frames.append(ensemble_diagnostics)
    combined = pl.concat(prediction_frames).sort(
        ["fold", "split", "target_ts", "symbol", "origin_ts"]
    )
    if not combined.get_column("score").is_finite().all():
        raise RuntimeError("real worker produced non-finite OOS scores")
    fit_provenance: dict[str, Any] | None = None
    if adapter_hash is not None:
        fit_provenance = {
            "schema_version": 1,
            "authority": "engineering_provenance_only",
            "request_sha256": request_hash,
            "panel_sha256": request.payload["panel"]["sha256"],
            "worker_source_sha256": adapter_hash,
            "worker_lock_sha256": actual_lock_hash,
            "seed": int(request.payload["seed"]),
            "model": request.payload["model"],
            "folds": provenance_folds,
        }
        fit_provenance["provenance_sha256"] = value_digest(fit_provenance)
    verify_source()
    predictions_path = exchange_dir / "predictions.parquet"
    _publish(predictions_path, combined.write_parquet, before_publish=verify_source)
    combined_ensemble = (
        pl.concat(ensemble_frames).sort(["fold", "split", "target_ts", "symbol", "origin_ts"])
        if ensemble_frames
        else None
    )
    ensemble_path = exchange_dir / "ensemble_diagnostics.parquet"
    if combined_ensemble is not None:
        _publish(ensemble_path, combined_ensemble.write_parquet, before_publish=verify_source)
    diagnostics = _portable_diagnostics(
        request,
        combined,
        fold_diagnostics,
        importances,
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
        result_path,
        lambda path: path.write_bytes(canonical_json_bytes(result)),
        before_publish=verify_source,
    )
    return result
