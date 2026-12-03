"""Mechanical qualification for provider-native crypto observations."""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Final, TypeGuard, cast

import polars as pl

from alpha_core import DataError

from .contracts import (
    CryptoDatasetIdentityV1,
    CryptoQualityReportV1,
    QualificationState,
    require_utc,
)

QUALITY_METHOD_VERSION: Final = "crypto-quality-v1"
_SHA256: Final = re.compile(r"^[0-9a-f]{64}$")


def _times(frame: pl.DataFrame, column: str) -> list[datetime]:
    if column not in frame.columns:
        return []
    values = frame[column].to_list()
    if any(
        not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None
        for value in values
    ):
        raise DataError(f"crypto quality column {column} must contain aware datetimes")
    return [value.astimezone(UTC) for value in values]


def _numeric_failures(frame: pl.DataFrame) -> set[str]:
    for column in frame.columns:
        for value in frame[column].to_list():
            if isinstance(value, float) and not math.isfinite(value):
                return {"nonfinite_value"}
    return set()


_VOLUME_COLUMNS: Final = ("volume", "base_volume", "quote_volume", "volume_usd")
_OHLC_FAMILIES: Final = frozenset(
    {"market_bars", "comparison_bars", "derivative_bars", "mark_bars", "index_bars", "dex_ohlcv"}
)


@dataclass(frozen=True)
class _Columns:
    """Column reads that record a missing or non-numeric column as a failure."""

    frame: pl.DataFrame
    failures: set[str]

    def values(self, column: str) -> list[object]:
        if column not in self.frame.columns:
            self.failures.add(f"missing_required_column:{column}")
            return []
        return self.frame[column].to_list()

    def numbers(self, column: str) -> list[float]:
        result: list[float] = []
        for value in self.values(column):
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int | float):
                self.failures.add(f"invalid_numeric_column:{column}")
            else:
                result.append(float(value))
        return result


def _bar_checks(family: str, columns: _Columns) -> None:
    failures, frame = columns.failures, columns.frame
    opens, highs, lows, closes = (columns.values(name) for name in ("open", "high", "low", "close"))
    for open_, high, low, close in zip(opens, highs, lows, closes, strict=False):
        raw = (open_, high, low, close)
        if any(isinstance(item, bool) or not isinstance(item, int | float) for item in raw):
            failures.add("invalid_ohlc")
            continue
        open_value, high_value, low_value, close_value = (
            float(cast(int | float, item)) for item in raw
        )
        if (
            high_value < max(open_value, close_value)
            or low_value > min(open_value, close_value)
            or high_value < low_value
        ):
            failures.add("invalid_ohlc")
    if family != "index_bars":
        present = [name for name in _VOLUME_COLUMNS if name in frame.columns]
        if not present:
            failures.add("missing_required_column:volume")
        elif any(
            isinstance(value, int | float) and not isinstance(value, bool) and value < 0
            for name in present
            for value in frame[name].to_list()
        ):
            failures.add("negative_volume")


def _listing_checks(family: str, columns: _Columns) -> None:
    """Families checked only for the presence of their required columns."""
    values = columns.values
    if family == "premium_bars":
        values("close")
    elif family == "instrument_catalog":
        values("symbol")
        values("status")
        values("base_coin")
        values("quote_coin")
    elif family == "market_membership":
        values("symbol")
        values("status")
        values("base_asset")
        values("quote_asset")
        values("contract_type")
        values("contract_size")
    elif family == "onchain_catalog":
        values("asset")
        values("metric")
        values("family")
        values("frequency")


def _trading_checks(family: str, columns: _Columns) -> None:
    """Trade, book, funding, open interest and positioning families."""
    failures, values, numbers = columns.failures, columns.values, columns.numbers
    if family == "derivative_trades":
        values("trade_id")
        if any(value <= 0 for value in numbers("price")):
            failures.add("invalid_trade_price")
        if any(value <= 0 for value in numbers("size")):
            failures.add("invalid_trade_size")
    elif family == "derivative_book_snapshots":
        values("side")
        values("level")
        if any(value <= 0 for value in numbers("price")):
            failures.add("invalid_book_price")
        if any(value <= 0 for value in numbers("size")):
            failures.add("invalid_book_size")
    elif family == "funding":
        if any(abs(value) > 1 for value in numbers("funding_rate")):
            failures.add("funding_rate_out_of_bounds")
    elif family == "open_interest":
        if any(value < 0 for value in numbers("open_interest")):
            failures.add("negative_open_interest")
    elif family == "long_short_ratio":
        if any(value <= 0 for value in numbers("long_short_ratio")):
            failures.add("invalid_long_short_ratio")


def _volatility_checks(family: str, columns: _Columns, warnings: set[str]) -> None:
    """Option and historical volatility families."""
    failures, frame, numbers = columns.failures, columns.frame, columns.numbers
    if family in {"option_quotes", "option_instruments"}:
        if family == "option_quotes":
            if any(value < 0 for value in numbers("mark_iv")):
                failures.add("negative_implied_volatility")
            if any(value < 0 for value in numbers("open_interest")):
                failures.add("negative_open_interest")
            if "crossed_market" in frame.columns and frame["crossed_market"].any():
                warnings.add("crossed_option_market")
            if "stale_snapshot" in frame.columns and frame["stale_snapshot"].any():
                warnings.add("stale_option_snapshot")
        elif any(value <= 0 for value in numbers("strike_price")):
            failures.add("invalid_option_strike")
    elif family == "historical_volatility" and any(value < 0 for value in numbers("volatility")):
        failures.add("negative_volatility")


def _onchain_and_defi_checks(family: str, columns: _Columns, warnings: set[str]) -> None:
    """DEX pool, on-chain metric, reference, TVL, stablecoin and yield families."""
    failures, frame = columns.failures, columns.frame
    values, numbers = columns.values, columns.numbers
    if family == "dex_pools":
        reserves = values("reserve_usd")
        volumes = values("h24_volume_usd")
        if any(value is None for value in reserves) or any(
            value <= 0 for value in numbers("reserve_usd")
        ):
            failures.add("invalid_dex_liquidity")
        if any(value < 0 for value in numbers("h24_volume_usd")):
            failures.add("negative_dex_volume")
        if any(isinstance(value, int | float) and 0 < value < 10_000 for value in reserves):
            warnings.add("thin_dex_liquidity")
        for reserve, volume in zip(reserves, volumes, strict=True):
            if (
                isinstance(reserve, int | float)
                and isinstance(volume, int | float)
                and reserve > 0
                and volume / reserve > 100
            ):
                warnings.add("dex_volume_reserve_extreme")
    elif family == "onchain_metrics":
        metric_values = values("value")
        if any(value is None for value in metric_values):
            warnings.add("missing_onchain_value")
        if any(value < 0 for value in numbers("value")):
            failures.add("negative_onchain_value")
    elif family == "market_reference":
        if "current_price" in frame.columns and frame["current_price"].null_count() > 0:
            warnings.add("missing_reference_price")
    elif family == "protocol_tvl":
        if any(value < 0 for value in numbers("tvl_usd")):
            failures.add("negative_protocol_tvl")
    elif family == "stablecoin_supply":
        if any(value < 0 for value in numbers("circulating_supply")):
            failures.add("negative_stablecoin_supply")
    elif family == "yield_pools":
        values("pool_id")
        values("chain")
        values("project")
        values("symbol")
        if any(value < 0 for value in numbers("tvl_usd")):
            failures.add("negative_yield_tvl")
        numbers("apy")
    elif family == "yield_history":
        if any(value < 0 for value in numbers("tvl_usd")):
            failures.add("negative_yield_tvl")
        numbers("apy")


def _family_checks(
    dataset: CryptoDatasetIdentityV1, frame: pl.DataFrame
) -> tuple[set[str], set[str]]:
    columns = _Columns(frame, set())
    warnings: set[str] = set()
    if dataset.family in _OHLC_FAMILIES:
        _bar_checks(dataset.family, columns)
    # Each step below ignores the families it does not own.
    _listing_checks(dataset.family, columns)
    _trading_checks(dataset.family, columns)
    _volatility_checks(dataset.family, columns, warnings)
    _onchain_and_defi_checks(dataset.family, columns, warnings)
    return columns.failures, warnings


def qualify_crypto_frame(
    dataset: CryptoDatasetIdentityV1,
    frame: pl.DataFrame,
    *,
    artifact_sha256: str,
    observed_column: str,
    key_columns: tuple[str, ...],
    knowledge_time: datetime,
    as_of: datetime,
    expected_cadence: timedelta | None = None,
    period_start_timestamps: bool = False,
    availability_column: str | None = None,
    correction_lineage: tuple[str, ...] = (),
    unexplained_revision: bool = False,
) -> CryptoQualityReportV1:
    """Classify exact bytes without repairing, replacing, or dropping observations."""
    knowledge = require_utc(knowledge_time, "knowledge time", prefix="crypto quality")
    cutoff = require_utc(as_of, "as_of", prefix="crypto quality")
    failures: set[str] = set()
    warnings: set[str] = set()
    if frame.is_empty():
        return CryptoQualityReportV1(
            dataset_sha256=artifact_sha256,
            method_version=QUALITY_METHOD_VERSION,
            state="unavailable",
            failures=("empty_dataset",),
            warnings=(),
            observed_start=None,
            observed_end=None,
            row_count=0,
            correction_lineage=correction_lineage,
        )
    missing_keys = [name for name in (observed_column, *key_columns) if name not in frame.columns]
    if missing_keys:
        failures.update(f"missing_required_column:{name}" for name in missing_keys)
        observations: list[datetime] = []
    else:
        observations = _times(frame, observed_column)
        if frame.select(pl.struct(key_columns).is_duplicated().any()).item():
            failures.add("duplicate_observation")
        if any(right < left for left, right in zip(observations, observations[1:], strict=False)):
            failures.add("non_monotonic_time")
        if any(value > min(knowledge, cutoff) for value in observations):
            failures.add("future_observation")
    if knowledge > cutoff:
        failures.add("future_knowledge_time")
    if availability_column is not None:
        availability = _times(frame, availability_column)
        if not availability:
            failures.add(f"missing_required_column:{availability_column}")
        elif any(value > cutoff for value in availability):
            failures.add("future_availability")
    failures.update(_numeric_failures(frame))
    if unexplained_revision:
        if not correction_lineage:
            raise DataError("unexplained crypto revision requires correction lineage")
        failures.add("unexplained_provider_revision")
    if expected_cadence is not None and observations:
        if expected_cadence <= timedelta(0):
            raise DataError("crypto quality cadence must be positive")
        gaps = [right - left for left, right in zip(observations, observations[1:], strict=False)]
        if any(gap != expected_cadence for gap in gaps):
            warnings.add("cadence_gap")
        if period_start_timestamps and observations[-1] + expected_cadence > knowledge:
            failures.add("partial_period")
    family_failures, family_warnings = _family_checks(dataset, frame)
    failures.update(family_failures)
    warnings.update(family_warnings)
    state: QualificationState = (
        "quarantined" if failures else ("warning" if warnings else "qualified")
    )
    return CryptoQualityReportV1(
        dataset_sha256=artifact_sha256,
        method_version=QUALITY_METHOD_VERSION,
        state=state,
        failures=tuple(sorted(failures)),
        warnings=tuple(sorted(warnings)),
        observed_start=min(observations) if observations else None,
        observed_end=max(observations) if observations else None,
        row_count=frame.height,
        correction_lineage=correction_lineage,
    )


__all__ = [
    "QUALITY_METHOD_VERSION",
    "qualify_crypto_frame",
]


DAILY_BAR_AUDIT_COLUMNS: Final = (
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "base_volume",
    "close_time",
    "quote_volume",
    "trade_count",
    "taker_buy_base_volume",
    "taker_buy_quote_volume",
)
DAILY_BAR_AUDIT_NUMERIC_COLUMNS: Final = tuple(
    name for name in DAILY_BAR_AUDIT_COLUMNS if name not in {"open_time", "close_time"}
)


def missing_slot_ranges(slots: set[int], expected: int) -> Iterator[range]:
    """Absent stretches of a declared daily grid, without expanding every missing slot."""
    cursor = 0
    for position in [*sorted(slots), expected]:
        if position > cursor:
            yield range(cursor, position)
        cursor = position + 1


def _require_daily_bar_request(
    dataset: CryptoDatasetIdentityV1,
    frame: pl.DataFrame,
    *,
    cadence_seconds: int,
    max_rows: int,
    max_missing_ranges: int,
) -> None:
    """Refuse an identity, limit or schema the daily bar audit does not support."""
    if not (
        dataset.provider == dataset.venue == "binance"
        and dataset.market_type == "spot"
        and dataset.family == "market_bars"
        and dataset.frequency == "1d"
        and dataset.timestamp_convention == "interval_start_utc"
        and dataset.units == "provider_native_ohlcv"
    ):
        raise DataError("retained bar audit supports only Binance spot daily native OHLCV")
    if type(cadence_seconds) is not int or cadence_seconds != 86400:
        raise DataError("retained daily bar audit cadence must match native 1d identity")
    if any(type(value) is not int or value < 1 for value in (max_rows, max_missing_ranges)):
        raise DataError("retained bar audit limits must be positive")
    if frame.height > max_rows:
        raise DataError("retained bar audit row limit exceeded; no prefix audit")
    if not set(DAILY_BAR_AUDIT_COLUMNS) <= set(frame.columns):
        raise DataError("retained daily bar audit columns are missing")
    for name in ("open_time", "close_time"):
        dtype = frame.schema[name]
        if isinstance(dtype, pl.Datetime) and dtype.time_unit == "ns":
            raise DataError("retained daily bar audit timestamp precision unsupported")


def _micros(delta: timedelta) -> int:
    return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds


def _is_aware(value: object) -> TypeGuard[datetime]:
    return (
        isinstance(value, datetime) and value.tzinfo is not None and value.utcoffset() is not None
    )


def _value_key(value: object) -> object:
    """Comparable identity of one retained value, for duplicate-conflict detection."""
    if _is_aware(value):
        return value.astimezone(UTC)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return (type(value).__name__, repr(value))
    if isinstance(value, float) and not math.isfinite(value):
        return ("nonfinite", repr(value))
    return value


def _invalid_trade_count(count: object) -> bool:
    return (
        isinstance(count, bool)
        or not isinstance(count, int | float)
        or not math.isfinite(count)
        or count < 0
        or (isinstance(count, float) and not count.is_integer())
    )


@dataclass
class _DailyRowScan:
    """Per-row findings of one pass over the retained bars, in original row order."""

    mask: list[bool] = field(default_factory=list)
    invalid_time: int = 0
    invalid_close_time: int = 0
    outside: int = 0
    off_grid: int = 0
    invalid_numeric: int = 0
    invalid_count: int = 0
    slots: set[int] = field(default_factory=set)
    groups: dict[datetime, list[tuple[object, ...]]] = field(default_factory=dict)


def _scan_daily_rows(
    frame: pl.DataFrame, *, first: datetime, final: datetime, cadence_seconds: int
) -> _DailyRowScan:
    scan = _DailyRowScan()
    step = cadence_seconds * 1_000_000
    for row in frame.select(DAILY_BAR_AUDIT_COLUMNS).iter_rows(named=True):
        timestamp = row["open_time"]
        if not _is_aware(timestamp):
            scan.invalid_time += 1
            scan.mask.append(False)
            continue
        timestamp = timestamp.astimezone(UTC)
        inside = first <= timestamp < final
        scan.mask.append(inside)
        if not inside:
            scan.outside += 1
            continue
        close_time = row["close_time"]
        if not _is_aware(close_time) or not timestamp <= close_time.astimezone(
            UTC
        ) < timestamp + timedelta(seconds=cadence_seconds):
            scan.invalid_close_time += 1
        values = tuple(row[name] for name in DAILY_BAR_AUDIT_COLUMNS[1:])
        if any(
            isinstance(row[name], bool)
            or not isinstance(row[name], int | float)
            or not math.isfinite(row[name])
            for name in DAILY_BAR_AUDIT_NUMERIC_COLUMNS
        ):
            scan.invalid_numeric += 1
        if _invalid_trade_count(row["trade_count"]):
            scan.invalid_count += 1
        scan.groups.setdefault(timestamp, []).append(tuple(_value_key(value) for value in values))
        offset = _micros(timestamp - first)
        if offset % step:
            scan.off_grid += 1
        else:
            scan.slots.add(offset // step)
    return scan


def _scan_failures(scan: _DailyRowScan) -> set[str]:
    found = (
        (scan.invalid_time, "invalid_or_unplaceable_timestamp"),
        (scan.invalid_close_time, "invalid_native_bar_close_time"),
        (scan.invalid_numeric, "invalid_required_ohlcv_numeric"),
        (scan.invalid_count, "invalid_native_trade_count"),
        (scan.off_grid, "off_declared_grid"),
    )
    return {failure for count, failure in found if count}


def _missing_range_report(
    slots: set[int], expected: int, *, first: datetime, step: int, max_missing_ranges: int
) -> tuple[list[dict[str, object]], int]:
    """The first missing stretches up to the limit, and how many stretches there are in all."""
    ranges: list[dict[str, object]] = []
    missing_ranges = 0
    for gap in missing_slot_ranges(slots, expected):
        missing_ranges += 1
        if len(ranges) >= max_missing_ranges:
            continue
        # The stored end is exclusive, matching the caller's grid window.
        start_time = first + timedelta(microseconds=gap.start * step)
        end_time = first + timedelta(microseconds=gap.stop * step)
        ranges.append(
            {
                "start": start_time.isoformat(),
                "end": end_time.isoformat(),
                "slots": len(gap),
            }
        )
    return ranges, missing_ranges


def _duplicate_report(groups: dict[datetime, list[tuple[object, ...]]]) -> dict[str, int]:
    duplicates = [values for values in groups.values() if len(values) > 1]
    conflicts = sum(len(set(values)) > 1 for values in duplicates)
    return {
        "duplicate_timestamp_groups": len(duplicates),
        "duplicate_extra_rows": sum(len(values) - 1 for values in duplicates),
        "conflicting_duplicate_groups": conflicts,
        "identical_duplicate_groups": len(duplicates) - conflicts,
    }


def audit_daily_bar_grid(
    dataset: CryptoDatasetIdentityV1,
    frame: pl.DataFrame,
    *,
    artifact_sha256: str,
    start: datetime,
    end: datetime,
    as_of: datetime,
    cadence_seconds: int,
    max_rows: int,
    max_missing_ranges: int,
) -> dict[str, object]:
    """Inspect one explicit daily UTC grid; never repair or requalify retained bars.

    Grid anchor is caller start, not inferred exchange/calendar/source availability.
    Missing slots mean absent observations on that grid, not a provider-history claim.
    Only in-window valid timestamps enter OHLCV/order checks; unplaceable timestamps
    remain a blocking finding. Original order/duplicates are preserved for qualification.
    """
    _require_daily_bar_request(
        dataset,
        frame,
        cadence_seconds=cadence_seconds,
        max_rows=max_rows,
        max_missing_ranges=max_missing_ranges,
    )
    first = require_utc(start, "audit start")
    final = require_utc(end, "audit end")
    cutoff = require_utc(as_of, "audit as_of")
    step = cadence_seconds * 1_000_000
    duration = _micros(final - first)
    if duration <= 0 or duration % step or final > cutoff:
        raise DataError("retained daily grid must have whole closed periods before as_of")
    expected = duration // step
    scan = _scan_daily_rows(frame, first=first, final=final, cadence_seconds=cadence_seconds)
    checked = frame.select(DAILY_BAR_AUDIT_COLUMNS).filter(pl.Series(scan.mask, dtype=pl.Boolean))
    mechanical = qualify_crypto_frame(
        dataset,
        checked,
        artifact_sha256=artifact_sha256,
        observed_column="open_time",
        key_columns=("open_time",),
        knowledge_time=cutoff,
        as_of=cutoff,
        expected_cadence=timedelta(seconds=cadence_seconds),
        period_start_timestamps=True,
    )
    failures = set(mechanical.failures) | _scan_failures(scan)
    ranges, missing_ranges = _missing_range_report(
        scan.slots, expected, first=first, step=step, max_missing_ranges=max_missing_ranges
    )
    missing = expected - len(scan.slots)
    return {
        "grid_basis": "caller_declared_start_and_native_daily_cadence",
        "start": first.isoformat(),
        "end_exclusive": final.isoformat(),
        "as_of": cutoff.isoformat(),
        "cadence_seconds": cadence_seconds,
        "expected_slots": expected,
        "covered_slots": len(scan.slots),
        "missing_slots": missing,
        "missing_ranges": ranges,
        "missing_range_count": missing_ranges,
        "missing_ranges_truncated": missing_ranges > len(ranges),
        "row_count": frame.height,
        "in_window_rows": checked.height,
        "outside_window_rows": scan.outside,
        "invalid_timestamp_rows": scan.invalid_time,
        "invalid_close_timestamp_rows": scan.invalid_close_time,
        "off_grid_rows": scan.off_grid,
        "invalid_numeric_rows": scan.invalid_numeric,
        **_duplicate_report(scan.groups),
        "failures": sorted(failures),
        "warnings": list(mechanical.warnings),
        "audited_columns": list(DAILY_BAR_AUDIT_COLUMNS),
        "declared_grid_satisfied": not failures and missing == 0,
        "provider_history_complete": False,
        "point_in_time_eligibility": False,
        "execution_authority": False,
    }
