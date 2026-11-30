"""Pinned Polars schemas for the trade log and the execution-trace Parquet sidecars."""

from __future__ import annotations

import polars as pl

# schema for an EMPTY trade log (no rows to infer dtypes from); non-empty infers from the rows
_TRADES_SCHEMA: dict[str, pl.DataType] = {
    "instrument_id": pl.String(),
    "side": pl.String(),
    "quantity": pl.Float64(),
    "entry_price": pl.Float64(),
    "exit_price": pl.Float64(),
    "entry_ts": pl.Datetime(time_unit="us", time_zone="UTC"),
    "exit_ts": pl.Datetime(time_unit="us", time_zone="UTC"),
    "realized_pnl": pl.Float64(),
    "realized_return": pl.Float64(),
}

_TRACE_SCHEMA: dict[str, pl.DataType] = {
    "sequence_id": pl.Int64(),
    "event_type": pl.String(),
    "ts": pl.Datetime(time_unit="us", time_zone="UTC"),
    "parent_sequence_id": pl.Int64(),
    "instrument_id": pl.String(),
    "side": pl.String(),
    "quantity": pl.Float64(),
    "filled_quantity": pl.Float64(),
    "price": pl.Float64(),
    "status": pl.String(),
    "signal": pl.Int64(),
    "decision_reason": pl.String(),
    "entry_ts": pl.Datetime(time_unit="us", time_zone="UTC"),
    "exit_ts": pl.Datetime(time_unit="us", time_zone="UTC"),
    "entry_price": pl.Float64(),
    "exit_price": pl.Float64(),
    "realized_pnl": pl.Float64(),
    "realized_return": pl.Float64(),
}

_DECISION_TRACE_SCHEMA: dict[str, pl.DataType] = {
    "sequence_id": pl.Int64(),
    "ts": pl.Datetime(time_unit="us", time_zone="UTC"),
    "instrument_id": pl.String(),
    "signal": pl.Int64(),
    "target_quantity": pl.Float64(),
    "reason": pl.String(),
}

_ORDER_TRACE_SCHEMA: dict[str, pl.DataType] = {
    "sequence_id": pl.Int64(),
    "decision_sequence_id": pl.Int64(),
    "ts": pl.Datetime(time_unit="us", time_zone="UTC"),
    "instrument_id": pl.String(),
    "side": pl.String(),
    "quantity": pl.Float64(),
    "filled_quantity": pl.Float64(),
    "status": pl.String(),
}

_FILL_TRACE_SCHEMA: dict[str, pl.DataType] = {
    "sequence_id": pl.Int64(),
    "order_sequence_id": pl.Int64(),
    "ts": pl.Datetime(time_unit="us", time_zone="UTC"),
    "instrument_id": pl.String(),
    "side": pl.String(),
    "quantity": pl.Float64(),
    "price": pl.Float64(),
}

_PRETRADE_REJECTION_SCHEMA: dict[str, pl.DataType] = {
    "sequence_id": pl.Int64(),
    "ts": pl.Datetime(time_unit="us", time_zone="UTC"),
    "instrument_id": pl.String(),
    "side": pl.String(),
    "requested_quantity": pl.Float64(),
    "reference_price": pl.Float64(),
    "available_cash": pl.Float64(),
    "estimated_fee": pl.Float64(),
    "required_cash": pl.Float64(),
    "reason": pl.String(),
}

_INDICATOR_TRACE_SCHEMA: dict[str, pl.DataType] = {
    "sequence_id": pl.Int64(),
    "decision_sequence_id": pl.Int64(),
    "ts": pl.Datetime(time_unit="us", time_zone="UTC"),
    "instrument_id": pl.String(),
    "name": pl.String(),
    "value": pl.Float64(),
    "unit": pl.String(),
}

_ANNOTATION_TRACE_SCHEMA: dict[str, pl.DataType] = {
    "annotation_id": pl.Int64(),
    "decision_sequence_id": pl.Int64(),
    "kind": pl.String(),
    "label": pl.String(),
    "unit": pl.String(),
    "reason": pl.String(),
    "anchor_index": pl.Int64(),
    "ts": pl.Datetime(time_unit="us", time_zone="UTC"),
    "value": pl.Float64(),
}
