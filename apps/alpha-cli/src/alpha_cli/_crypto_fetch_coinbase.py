"""The Coinbase comparison fetch: the CCXT payload round trip and the exact-range fetch."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from functools import partial
from typing import cast

import polars as pl

from alpha_cli._crypto_acquisition import (
    AcquisitionPlan as _AcquisitionPlan,
)
from alpha_cli._crypto_fetch_result import _FetchedAcquisition
from alpha_core import DataError
from alpha_data.adapters.ccxt_adapter import CCXTAdapter, parse_ccxt_ohlcv
from alpha_data.crypto.contracts import CryptoDatasetIdentityV1, CryptoFamily


def _ccxt_comparison_payload(frame: pl.DataFrame) -> bytes:
    required = ("ts", "open", "high", "low", "close", "volume")
    if any(column not in frame.columns for column in required) or frame.is_empty():
        raise DataError("CCXT comparison output is empty or malformed")
    rows: list[list[float | int]] = []
    for row in frame.select(required).iter_rows(named=True):
        timestamp = row["ts"]
        if not isinstance(timestamp, datetime):
            raise DataError("CCXT comparison timestamp is invalid")
        rows.append(
            [
                int(timestamp.timestamp() * 1_000),
                float(cast(float, row["open"])),
                float(cast(float, row["high"])),
                float(cast(float, row["low"])),
                float(cast(float, row["close"])),
                float(cast(float, row["volume"])),
            ]
        )
    return json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()


def _parse_ccxt_comparison(payload: bytes, *, symbol: str) -> pl.DataFrame:
    try:
        raw = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DataError("CCXT comparison payload is invalid") from exc
    if not isinstance(raw, list) or any(not isinstance(row, list) for row in raw):
        raise DataError("CCXT comparison payload is invalid")
    return parse_ccxt_ohlcv(raw, symbol).bars.rename({"ts": "timestamp"})


def _fetch_coinbase_comparison(
    family: CryptoFamily,
    instrument: str,
    *,
    base: str,
    quote: str,
    category: str,
    frequency: str,
    period: str | None,
    network: str | None,
    pool_address: str | None,
    metrics: str | None,
    start: str | None,
    end: str | None,
    fetched_at: datetime,
) -> _FetchedAcquisition:
    if family != "comparison_bars":
        raise DataError("ccxt:coinbase is diagnostic authority only for comparison_bars")
    cadence_seconds = {"1m": 60, "5m": 300, "1h": 3_600, "1d": 86_400}.get(frequency)
    if category != "spot" or cadence_seconds is None:
        raise DataError("ccxt:coinbase comparison supports exact 1m, 5m, 1h, or 1d spot bars")
    if any(value is not None for value in (period, network, pool_address, metrics)):
        raise DataError("ccxt:coinbase comparison received an unsupported provider option")
    if start is None or end is None:
        raise DataError("ccxt:coinbase comparison requires --start and --end")
    base_value, quote_value = base.strip().upper(), quote.strip().upper()
    symbol = instrument.strip().upper()
    if symbol != f"{base_value}/{quote_value}":
        raise DataError("ccxt:coinbase instrument must exactly match BASE/QUOTE")
    try:
        start_at = datetime.fromisoformat(start.replace("Z", "+00:00"))
        end_at = datetime.fromisoformat(end.replace("Z", "+00:00"))
    except ValueError as exc:
        raise DataError("ccxt:coinbase start and end must be ISO-8601 timestamps") from exc
    if start_at.tzinfo is None and len(start) == 10:
        start_at = start_at.replace(tzinfo=UTC)
    if end_at.tzinfo is None and len(end) == 10:
        end_at = end_at.replace(tzinfo=UTC)
    if (
        start_at.tzinfo is None
        or start_at.utcoffset() is None
        or end_at.tzinfo is None
        or end_at.utcoffset() is None
    ):
        raise DataError("ccxt:coinbase intraday bounds must include a timezone")
    start_at = start_at.astimezone(UTC)
    end_at = end_at.astimezone(UTC)
    current_interval = int(fetched_at.timestamp()) // cadence_seconds * cadence_seconds
    if end_at < start_at or int(end_at.timestamp()) >= current_interval:
        raise DataError("ccxt:coinbase range must end before the current incomplete UTC interval")
    result = CCXTAdapter(exchange="coinbase").fetch_timeframe(
        symbol, start_at, end_at, timeframe=frequency
    )
    timestamps = result.bars["ts"].to_list() if "ts" in result.bars.columns else []
    if not timestamps or any(
        not isinstance(value, datetime) or not start_at <= value <= end_at for value in timestamps
    ):
        raise DataError("ccxt:coinbase returned bars outside the exact requested range")
    payload = _ccxt_comparison_payload(result.bars)
    params: dict[str, str | int] = {
        "symbol": symbol,
        "timeframe": frequency,
        "start": start,
        "end": end,
    }
    return _FetchedAcquisition(
        plan=_AcquisitionPlan(
            endpoint="ccxt_fetch_ohlcv",
            params=params,
            dataset=CryptoDatasetIdentityV1(
                provider="ccxt:coinbase",
                venue="coinbase",
                market_type="spot",
                family="comparison_bars",
                instrument=symbol,
                base_asset=base_value,
                quote_asset=quote_value,
                frequency=frequency,
                units="quote_per_base_and_base_volume",
                timestamp_convention="interval_start_utc",
            ),
            parser=partial(_parse_ccxt_comparison, symbol=symbol),
            observed_column="timestamp",
            key_columns=("timestamp",),
        ),
        payload=payload,
        provider_schema="ccxt-unified-ohlcv-v1",
        parser_version="ccxt-adapter-v2-parser-v1",
        logical_name="comparison_bars.json",
        expected_cadence_seconds=cadence_seconds,
        period_start_timestamps=True,
    )
