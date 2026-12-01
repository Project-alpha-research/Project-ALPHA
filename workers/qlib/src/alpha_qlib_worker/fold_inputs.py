"""Fold inputs for the real worker: split selection, fold provenance and normalisation."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from alpha_qlib_worker.contract import WorkerRequest, canonical_json_bytes
from alpha_qlib_worker.features import alpha158_feature_names
from alpha_qlib_worker.fit_provenance import (
    FitTrace,
    row_digest,
    validate_reference_graph,
    value_digest,
)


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
