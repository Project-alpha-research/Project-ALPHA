"""Run-artifact layout: ``data_dir/runs/<run_id>/`` with a JSON manifest + Parquet series.

The ``manifest.json`` is the byte-stable reproducibility artifact (sorted keys, ``allow_nan=False``
so non-finite values must already be ``null``); the equity curve and trade log ride alongside as
Parquet. Export views such as HTML are also published immutably and pinned in the artifact contract.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import polars as pl

from alpha_cli._execution_trace_schemas import (
    _ANNOTATION_TRACE_SCHEMA,
    _DECISION_TRACE_SCHEMA,
    _FILL_TRACE_SCHEMA,
    _INDICATOR_TRACE_SCHEMA,
    _ORDER_TRACE_SCHEMA,
    _PRETRADE_REJECTION_SCHEMA,
    _TRACE_SCHEMA,
)
from alpha_cli.artifact_contract import (
    ARTIFACT_CONTRACT_VERSION,
    MANIFEST_SCHEMA_VERSION,
    RESEARCH_PILOT_REQUIRED_ARTIFACTS,
    verify_manifest_artifacts,
)
from alpha_cli.artifact_contract import (
    artifact_contract as _artifact_contract,
)
from alpha_cli.artifact_contract import (
    sha256_file as _sha256,
)
from alpha_cli.artifact_contract import (
    validate_identity_fields as _validate_identity_fields,
)
from alpha_cli.run_store import (
    RESEARCH_GATE_OVERRIDE_WATERMARK,
)
from alpha_cli.run_store import (
    find_run_dir as find_run_dir,
)
from alpha_core import DataError


def sanitize(value: Any) -> Any:
    """Non-finite floats → None so manifests stay valid under ``allow_nan=False``.

    The one shared manifest sanitizer (propfirm/optim/forecast all write manifests).
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: sanitize(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [sanitize(v) for v in value]
    return value


def research_gate_override_identity(overridden: bool) -> dict[str, bool]:
    """Identity-payload fields for a run launched under an owner research-gate override.

    Conditional so unmarked runs keep their historical run ids, and a watermarked run is a
    DIFFERENT immutable run — the marker can never byte-conflict with, or be silently dropped
    from, an unmarked identity-matched run (spec §15, ADR-0026).
    """
    return {"research_gate_override": True} if overridden else {}


def research_gate_override_fields(overridden: bool) -> dict[str, dict[str, str]]:
    """Manifest fields recording the EXPLORATORY watermark under an overridden research gate."""
    if not overridden:
        return {}
    return {
        "research_gate": {
            "state": "overridden",
            "watermark": RESEARCH_GATE_OVERRIDE_WATERMARK,
        }
    }


if TYPE_CHECKING:
    from alpha_backtest.results import BacktestResult

_NATIVE_TEARSHEET_PARQUET = (
    "calendar_returns.parquet",
    "benchmark_comparison.parquet",
    "exposure_turnover.parquet",
    "return_distribution.parquet",
    "rolling_metrics.parquet",
    "trade_statistics.parquet",
)
_REQUIRED_ARTIFACTS: dict[str, tuple[str, ...]] = {
    "backtest_run": (
        "equity_curve.parquet",
        "trades.parquet",
        "decision_trace.parquet",
        "orders.parquet",
        "fills.parquet",
        "execution_trace.parquet",
        "indicator_series.parquet",
        "chart_annotations.parquet",
        *_NATIVE_TEARSHEET_PARQUET,
    ),
    "backtest_oos": (
        "equity_curve.parquet",
        "trades.parquet",
        "decision_trace.parquet",
        "orders.parquet",
        "fills.parquet",
        "execution_trace.parquet",
        "indicator_series.parquet",
        "chart_annotations.parquet",
        *_NATIVE_TEARSHEET_PARQUET,
    ),
    "backtest_holdout": (
        "equity_curve.parquet",
        "trades.parquet",
        "decision_trace.parquet",
        "orders.parquet",
        "fills.parquet",
        "execution_trace.parquet",
        "indicator_series.parquet",
        "chart_annotations.parquet",
        *_NATIVE_TEARSHEET_PARQUET,
    ),
    "validate": (
        "equity_curve.parquet",
        "trades.parquet",
        "decision_trace.parquet",
        "orders.parquet",
        "fills.parquet",
        "execution_trace.parquet",
        "indicator_series.parquet",
        "chart_annotations.parquet",
        "nulls.parquet",
        "tearsheet.html",
        *_NATIVE_TEARSHEET_PARQUET,
    ),
    "backtest_portfolio": (
        "equity_curve.parquet",
        "tearsheet.html",
        "portfolio_allocations.parquet",
        "correlations.parquet",
        *_NATIVE_TEARSHEET_PARQUET,
    ),
    "cross_sectional": (
        "equity_curve.parquet",
        "tearsheet.html",
        *_NATIVE_TEARSHEET_PARQUET,
    ),
    "backtest_cross_sectional": (
        "equity_curve.parquet",
        "tearsheet.html",
        *_NATIVE_TEARSHEET_PARQUET,
    ),
    "optim_grid": ("trials.parquet", "trial_ledger.parquet"),
    "optim_mcpt": ("mcpt_null.parquet",),
    "propfirm": ("propfirm_paths.parquet",),
    "propfirm_run": ("propfirm_paths.parquet",),
    "forecast_run": ("paths.parquet", "quantiles.parquet", "history.parquet"),
    "forecast_eval": ("origins.parquet",),
    "monte_carlo_classical": (
        "observed_oos.parquet",
        "paths.parquet",
        "path_metrics.parquet",
        "regime_diagnostics.parquet",
        "regime_emissions.parquet",
        "report.md",
    ),
    "monte_carlo_kronos": (
        "observed_oos.parquet",
        "synthetic_bars.parquet",
        "paths.parquet",
        "path_metrics.parquet",
        "model_diagnostics.json",
        "calibration_origins.parquet",
        "report.md",
    ),
    "ml_replay": (
        "equity_curve.parquet",
        "trades.parquet",
        "decision_trace.parquet",
        "orders.parquet",
        "fills.parquet",
        "execution_trace.parquet",
        "indicator_series.parquet",
        "chart_annotations.parquet",
        "ml_predictions.parquet",
        "ml_signals.parquet",
        "ml_periods.parquet",
        "folds.parquet",
        *_NATIVE_TEARSHEET_PARQUET,
    ),
    "research_pilot": RESEARCH_PILOT_REQUIRED_ARTIFACTS,
}


def _same_bytes(left: Path, right: Path) -> bool:
    return left.stat().st_size == right.stat().st_size and _sha256(left) == _sha256(right)


def publish_artifact(path: Path, writer: Callable[[Path], object]) -> None:
    """Create one immutable artifact atomically; identical concurrent/repeated writes are no-ops."""
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path = path.parent / "manifest.json"
    if manifest_path.exists() and not path.exists():
        raise DataError(f"cannot add artifact {path.name!r} after immutable manifest publication")
    fd, raw_tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    os.close(fd)
    tmp = Path(raw_tmp)
    try:
        writer(tmp)
        if path.exists():
            if _same_bytes(path, tmp):
                return
            raise DataError(f"immutable artifact {path} already exists with different bytes")
        if manifest_path.exists():
            raise DataError(
                f"cannot add artifact {path.name!r} after immutable manifest publication"
            )
        try:
            os.link(tmp, path)
        except FileExistsError:
            if not _same_bytes(path, tmp):
                raise DataError(
                    f"immutable artifact {path} was concurrently published with different bytes"
                ) from None
    finally:
        tmp.unlink(missing_ok=True)


def run_dir(data_dir: Path, run_id: str) -> Path:
    """The artifact directory for a run: ``data_dir/runs/<run_id>``."""
    return data_dir / "runs" / run_id


def _trace_event(
    key: str,
    parent: str | None,
    event_type: str,
    ts: datetime,
    instrument_id: str,
    **fields: Any,
) -> dict[str, Any]:
    """One causal-sequence event; every field a given event type does not carry stays ``None``."""
    return {
        "_key": key,
        "_parent": parent,
        "event_type": event_type,
        "ts": ts,
        "instrument_id": instrument_id,
        "side": None,
        "quantity": None,
        "filled_quantity": None,
        "price": None,
        "status": None,
        "signal": None,
        "decision_reason": None,
        "entry_ts": None,
        "exit_ts": None,
        "entry_price": None,
        "exit_price": None,
        "realized_pnl": None,
        "realized_return": None,
        **fields,
    }


def _latest_decision_key(
    decision_events: list[dict[str, Any]], instrument_id: str, ts: datetime
) -> str | None:
    """Key of the newest decision for ``instrument_id`` strictly before ``ts``, if any."""
    candidates = [
        event
        for event in decision_events
        if event["instrument_id"] == instrument_id and event["ts"] < ts
    ]
    return max(candidates, key=lambda event: event["ts"])["_key"] if candidates else None


def _collect_decisions(
    result: BacktestResult, events: list[dict[str, Any]], decision_rows: list[dict[str, Any]]
) -> None:
    decisions = sorted(
        result.decision_trace,
        key=lambda item: (item.ts, item.instrument_id, item.reason, item.target_quantity),
    )
    for index, decision in enumerate(decisions, start=1):
        decision_rows.append(
            {
                "sequence_id": index,
                "ts": decision.ts,
                "instrument_id": decision.instrument_id,
                "signal": decision.signal,
                "target_quantity": decision.target_quantity,
                "reason": decision.reason,
            }
        )
        events.append(
            _trace_event(
                f"decision:{index}",
                None,
                "decision",
                decision.ts,
                decision.instrument_id,
                quantity=decision.target_quantity,
                signal=decision.signal,
                decision_reason=decision.reason,
            )
        )


def _collect_orders(
    result: BacktestResult,
    events: list[dict[str, Any]],
    order_rows: list[dict[str, Any]],
    decision_events: list[dict[str, Any]],
) -> None:
    for order in result.order_trace:
        parent = _latest_decision_key(decision_events, order.instrument_id, order.ts)
        decision_sequence_id = int(parent.split(":", maxsplit=1)[1]) if parent else None
        order_rows.append(
            {
                "sequence_id": order.sequence_id,
                "decision_sequence_id": decision_sequence_id,
                "ts": order.ts,
                "instrument_id": order.instrument_id,
                "side": order.side,
                "quantity": order.quantity,
                "filled_quantity": order.filled_quantity,
                "status": order.status,
            }
        )
        events.append(
            _trace_event(
                f"order:{order.sequence_id}",
                parent,
                "order",
                order.ts,
                order.instrument_id,
                side=order.side,
                quantity=order.quantity,
                filled_quantity=order.filled_quantity,
                status=order.status,
            )
        )


def _collect_fills(
    result: BacktestResult, events: list[dict[str, Any]], fill_rows: list[dict[str, Any]]
) -> None:
    for fill in result.fill_trace:
        fill_rows.append(
            {
                "sequence_id": fill.sequence_id,
                "order_sequence_id": fill.order_sequence_id,
                "ts": fill.ts,
                "instrument_id": fill.instrument_id,
                "side": fill.side,
                "quantity": fill.quantity,
                "price": fill.price,
            }
        )
        events.append(
            _trace_event(
                f"fill:{fill.sequence_id}",
                f"order:{fill.order_sequence_id}",
                "fill",
                fill.ts,
                fill.instrument_id,
                side=fill.side,
                quantity=fill.quantity,
                filled_quantity=fill.quantity,
                price=fill.price,
            )
        )


def _collect_rejections(
    result: BacktestResult,
    events: list[dict[str, Any]],
    pretrade_rejection_rows: list[dict[str, Any]],
    decision_events: list[dict[str, Any]],
) -> None:
    rejections = sorted(
        result.execution_rejections,
        key=lambda item: (item.ts, item.instrument_id, item.side, item.reason),
    )
    for index, rejection in enumerate(rejections, start=1):
        parent = _latest_decision_key(decision_events, rejection.instrument_id, rejection.ts)
        pretrade_rejection_rows.append(
            {
                "sequence_id": index,
                "ts": rejection.ts,
                "instrument_id": rejection.instrument_id,
                "side": rejection.side,
                "requested_quantity": rejection.requested_quantity,
                "reference_price": rejection.reference_price,
                "available_cash": rejection.available_cash,
                "estimated_fee": rejection.estimated_fee,
                "required_cash": rejection.required_cash,
                "reason": rejection.reason,
            }
        )
        events.append(
            _trace_event(
                f"execution_rejection:{index}",
                parent,
                "execution_rejection",
                rejection.ts,
                rejection.instrument_id,
                side=rejection.side,
                quantity=rejection.requested_quantity,
                filled_quantity=0.0,
                price=rejection.reference_price,
                status=rejection.reason,
                decision_reason=rejection.reason,
            )
        )


def _collect_trades(result: BacktestResult, events: list[dict[str, Any]]) -> None:
    fill_events = [event for event in events if event["event_type"] == "fill"]
    trades = sorted(
        result.trades, key=lambda item: (item.exit_ts, item.entry_ts, item.instrument_id)
    )
    for index, trade in enumerate(trades, start=1):
        exit_side = "SELL" if trade.side == "BUY" else "BUY"
        candidates = [
            event
            for event in fill_events
            if event["instrument_id"] == trade.instrument_id
            and event["ts"] == trade.exit_ts
            and event["side"] == exit_side
        ]
        parent = candidates[0]["_key"] if candidates else None
        events.append(
            _trace_event(
                f"trade:{index}",
                parent,
                "trade",
                trade.exit_ts,
                trade.instrument_id,
                side=trade.side,
                quantity=trade.quantity,
                price=trade.exit_price,
                status="CLOSED",
                entry_ts=trade.entry_ts,
                exit_ts=trade.exit_ts,
                entry_price=trade.entry_price,
                exit_price=trade.exit_price,
                realized_pnl=trade.realized_pnl,
                realized_return=trade.realized_return,
            )
        )


def _consolidate_sequence(
    events: list[dict[str, Any]],
    decision_rows: list[dict[str, Any]],
    order_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Sort ``events`` into the canonical sequence, remap decision ids and return the trace rows."""
    rank = {"decision": 0, "order": 1, "execution_rejection": 2, "fill": 3, "trade": 4}
    events.sort(key=lambda event: (event["ts"], rank[event["event_type"]], event["_key"]))
    sequence_by_key = {event["_key"]: index for index, event in enumerate(events, start=1)}
    # A decision's artifact identifier is its position in the one canonical causal sequence, not
    # its earlier position in the decision-only list.  The two positions diverge as soon as an
    # order/fill is interleaved before a later decision.  Remap every decision reference only after
    # the consolidated sequence is final so all sidecars and projections share one immutable id.
    decision_global_ids = {
        local_id: sequence_by_key[f"decision:{local_id}"]
        for local_id in range(1, len(decision_rows) + 1)
    }
    for row in decision_rows:
        row["sequence_id"] = decision_global_ids[int(row["sequence_id"])]
    for row in order_rows:
        local_id = row["decision_sequence_id"]
        if local_id is not None:
            row["decision_sequence_id"] = decision_global_ids[int(local_id)]
    return [
        {
            "sequence_id": sequence_by_key[event["_key"]],
            "event_type": event["event_type"],
            "ts": event["ts"],
            "parent_sequence_id": sequence_by_key.get(event["_parent"]),
            **{
                key: value
                for key, value in event.items()
                if not key.startswith("_") and key not in {"event_type", "ts"}
            },
        }
        for event in events
    ]


def _evidence_rows(
    result: BacktestResult, decision_rows: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Indicator and annotation rows, each tied to the decision it was computed at."""
    decision_ids = {(row["ts"], row["instrument_id"]): row["sequence_id"] for row in decision_rows}
    if len(decision_ids) != len(decision_rows):
        raise DataError(
            "causal decision evidence is ambiguous: duplicate decision timestamp/instrument"
        )
    evidence_keys = {
        (indicator.ts, indicator.instrument_id) for indicator in result.indicator_trace
    } | {
        (annotation.decision_ts, annotation.instrument_id)
        for annotation in result.chart_annotations
    }
    if missing := evidence_keys.difference(decision_ids):
        raise DataError(f"causal evidence has no matching decision: {sorted(missing)!r}")
    indicator_rows = [
        {
            "sequence_id": index,
            "decision_sequence_id": decision_ids[(indicator.ts, indicator.instrument_id)],
            "ts": indicator.ts,
            "instrument_id": indicator.instrument_id,
            "name": indicator.name,
            "value": indicator.value,
            "unit": indicator.unit,
        }
        for index, indicator in enumerate(
            sorted(
                result.indicator_trace,
                key=lambda item: (item.ts, item.instrument_id, item.name),
            ),
            start=1,
        )
    ]
    annotation_rows: list[dict[str, Any]] = []
    annotations = sorted(
        result.chart_annotations,
        key=lambda item: (item.decision_ts, item.instrument_id, item.kind, item.label),
    )
    for annotation_id, annotation in enumerate(annotations, start=1):
        for anchor_index, anchor in enumerate(annotation.anchors):
            annotation_rows.append(
                {
                    "annotation_id": annotation_id,
                    "decision_sequence_id": decision_ids[
                        (annotation.decision_ts, annotation.instrument_id)
                    ],
                    "kind": annotation.kind,
                    "label": annotation.label,
                    "unit": annotation.unit,
                    "reason": annotation.reason,
                    "anchor_index": anchor_index,
                    "ts": anchor.ts,
                    "value": anchor.value,
                }
            )
    return indicator_rows, annotation_rows


def _trace_frame(rows: list[dict[str, Any]], schema: Any) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=schema) if rows else pl.DataFrame(schema=schema)


def write_execution_trace(rdir: Path, result: BacktestResult) -> None:
    """Persist truthful typed sidecars plus one consolidated canonical causal sequence."""
    events: list[dict[str, Any]] = []
    decision_rows: list[dict[str, Any]] = []
    order_rows: list[dict[str, Any]] = []
    fill_rows: list[dict[str, Any]] = []
    pretrade_rejection_rows: list[dict[str, Any]] = []
    _collect_decisions(result, events, decision_rows)
    decision_events = [event for event in events if event["event_type"] == "decision"]
    _collect_orders(result, events, order_rows, decision_events)
    _collect_fills(result, events, fill_rows)
    _collect_rejections(result, events, pretrade_rejection_rows, decision_events)
    _collect_trades(result, events)
    rows = _consolidate_sequence(events, decision_rows, order_rows)
    decision_frame = _trace_frame(decision_rows, _DECISION_TRACE_SCHEMA)
    order_frame = _trace_frame(order_rows, _ORDER_TRACE_SCHEMA)
    fill_frame = _trace_frame(fill_rows, _FILL_TRACE_SCHEMA)
    indicator_rows, annotation_rows = _evidence_rows(result, decision_rows)
    indicator_frame = _trace_frame(indicator_rows, _INDICATOR_TRACE_SCHEMA)
    annotation_frame = _trace_frame(annotation_rows, _ANNOTATION_TRACE_SCHEMA)
    frame = _trace_frame(rows, _TRACE_SCHEMA)
    publish_artifact(rdir / "decision_trace.parquet", decision_frame.write_parquet)
    publish_artifact(rdir / "orders.parquet", order_frame.write_parquet)
    publish_artifact(rdir / "fills.parquet", fill_frame.write_parquet)
    publish_artifact(rdir / "execution_trace.parquet", frame.write_parquet)
    if pretrade_rejection_rows:
        rejection_frame = pl.DataFrame(pretrade_rejection_rows, schema=_PRETRADE_REJECTION_SCHEMA)
        publish_artifact(rdir / "pretrade_rejections.parquet", rejection_frame.write_parquet)
    publish_artifact(rdir / "indicator_series.parquet", indicator_frame.write_parquet)
    publish_artifact(rdir / "chart_annotations.parquet", annotation_frame.write_parquet)


def write_manifest(rdir: Path, manifest: dict[str, Any]) -> None:
    """Publish an immutable v3 completion marker after hashing every deterministic sidecar."""
    from alpha_cli.run_context import run_context_from_environment

    run_context = run_context_from_environment()
    if run_context is not None:
        supplied_context = manifest.get("run_context")
        if supplied_context is not None and supplied_context != run_context:
            raise DataError("manifest run context differs from the authenticated child context")
        manifest = {**manifest, "run_context": run_context}
    _validate_identity_fields(manifest)
    # Compare the same JSON-domain value that is persisted.  In-memory specs legitimately carry
    # tuples (for example normalized strategy parameters); after the first read those values are
    # JSON lists, so comparing the raw Python containers would reject an otherwise byte-identical
    # rerun under the same identity.
    normalized = sanitize(manifest)
    if not isinstance(normalized, dict):  # defensive: the public input is typed as a mapping
        raise DataError("run manifest must normalize to an object")
    complete = normalized
    complete["schema_version"] = MANIFEST_SCHEMA_VERSION
    complete["artifact_contract_version"] = ARTIFACT_CONTRACT_VERSION
    complete["artifacts"] = _artifact_contract(rdir)
    required = _REQUIRED_ARTIFACTS.get(str(complete.get("command")), ())
    missing = sorted(set(required) - set(complete["artifacts"]))
    if missing:
        raise DataError(f"cannot publish incomplete run {rdir}: missing artifacts {missing}")
    verify_manifest_artifacts(rdir, complete)
    text = json.dumps(complete, indent=2, sort_keys=True, allow_nan=False)
    path = rdir / "manifest.json"
    if path.exists():
        existing = read_manifest(rdir)
        if existing == complete:
            return
        raise DataError(f"immutable manifest {path} already exists with different content")
    fd, raw_tmp = tempfile.mkstemp(prefix=".manifest.json.", suffix=".tmp", dir=rdir)
    os.close(fd)
    tmp = Path(raw_tmp)
    try:
        tmp.write_text(text, encoding="utf-8")
        try:
            os.link(tmp, path)
        except FileExistsError:
            existing = read_manifest(rdir)
            if existing != complete:
                raise DataError(
                    f"immutable manifest {path} was concurrently published with different content"
                ) from None
    finally:
        tmp.unlink(missing_ok=True)


def read_manifest(rdir: Path) -> dict[str, Any]:
    """Load a run's ``manifest.json`` back into a dict."""
    path = rdir / "manifest.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise DataError(f"corrupt run manifest at {path}") from exc
    if not isinstance(raw, dict):
        raise DataError(f"invalid run manifest at {path}: expected a JSON object")
    result: dict[str, Any] = raw
    verify_manifest_artifacts(rdir, result)
    return result


def read_equity(rdir: Path) -> list[tuple[datetime, float]]:
    """Load a run's ``equity_curve.parquet`` back into ``(timestamp, equity)`` pairs (ts order).

    The symmetric reader for :func:`write_run`'s equity column — used by ``alpha propfirm
    --from-run`` to recover a prior run's return stream without re-running the engine. Fails loud
    (``DataError``) if the run has no equity curve (e.g. an optim/portfolio run).
    """
    path = rdir / "equity_curve.parquet"
    if not path.exists():
        raise DataError(f"run at {rdir} has no equity_curve.parquet")
    frame = pl.read_parquet(path)
    return list(zip(frame["ts"].to_list(), frame["equity"].to_list(), strict=True))
