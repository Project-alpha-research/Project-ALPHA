"""Qlib runtime, in-memory dataset and model-parameter helpers for the real worker."""

from __future__ import annotations

import importlib
import math
import os
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd

from alpha_qlib_worker.diagnostics import _finite_float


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
