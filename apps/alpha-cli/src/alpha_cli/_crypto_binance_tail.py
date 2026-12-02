"""The Binance REST tail: the bounded range, the tail page loop and the archive join."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal

from alpha_cli._crypto_fetch_result import _require_observations_in_range
from alpha_core import DataError
from alpha_data.crypto.providers.binance import (
    binance_public_api_url,
    fetch_binance_public_api,
    parse_binance_klines,
    reconcile_archive_tail,
)

if TYPE_CHECKING:
    import polars as pl

    from alpha_data.crypto.providers.binance import RequestBudget


def _binance_range(
    start: str | None, end: str | None, *, fetched_at: datetime
) -> tuple[int, int] | None:
    if (start is None) != (end is None):
        raise DataError("Binance --start and --end must be supplied together")
    if start is None or end is None:
        return None
    try:
        start_at = datetime.fromisoformat(start.replace("Z", "+00:00"))
        end_at = datetime.fromisoformat(end.replace("Z", "+00:00"))
    except ValueError as exc:
        raise DataError("Binance start and end must be ISO-8601 timestamps") from exc
    if (
        start_at.tzinfo is None
        or start_at.utcoffset() is None
        or end_at.tzinfo is None
        or end_at.utcoffset() is None
    ):
        raise DataError("Binance start and end must include a timezone")
    start_ms = int(start_at.astimezone(UTC).timestamp() * 1_000)
    end_ms = int(end_at.astimezone(UTC).timestamp() * 1_000)
    if end_ms <= start_ms:
        raise DataError("Binance end must be later than start")
    if end_ms > int(fetched_at.timestamp() * 1_000):
        raise DataError("Binance end exceeds the acquisition knowledge time")
    return start_ms, end_ms


def _fetch_binance_tail_pages(
    *,
    category: Literal["spot", "linear", "inverse"],
    symbol: str,
    frequency: str,
    start_ms: int,
    end_ms: int,
    budget: RequestBudget | None = None,
) -> tuple[tuple[bytes, tuple[tuple[str, str], ...], tuple[str, ...]], ...]:
    cadence_ms = {
        "1d": 86_400_000,
        "3d": 259_200_000,
        "1w": 604_800_000,
        "12h": 43_200_000,
        "8h": 28_800_000,
        "6h": 21_600_000,
        "4h": 14_400_000,
        "2h": 7_200_000,
        "1h": 3_600_000,
        "30m": 1_800_000,
        "15m": 900_000,
        "5m": 300_000,
        "1m": 60_000,
    }.get(frequency)
    if cadence_ms is None:
        raise DataError("Binance REST-tail frequency is unsupported")
    pages: list[tuple[bytes, tuple[tuple[str, str], ...], tuple[str, ...]]] = []
    next_start = start_ms
    for page_number in range(1, 101):
        params: dict[str, str | int] = {
            "symbol": symbol,
            "interval": frequency,
            "limit": 1_000,
            "startTime": next_start,
            "endTime": end_ms,
        }
        url = binance_public_api_url(category, "klines", params)
        payload = (
            fetch_binance_public_api(url)
            if budget is None
            else fetch_binance_public_api(url, budget=budget)
        )
        frame = parse_binance_klines(payload, source="rest_json")
        _require_observations_in_range(
            frame,
            column="open_time",
            start_ms=next_start,
            end_ms=end_ms,
            provider="Binance REST tail",
        )
        last_open = frame["open_time"][-1]
        assert isinstance(last_open, datetime)  # noqa: S101
        last_ms = int(last_open.timestamp() * 1_000)
        if last_ms < next_start:
            raise DataError("Binance REST tail did not advance its requested range")
        following = last_ms + cadence_ms
        terminal = frame.height < 1_000 or following > end_ms
        request = tuple((key, str(value)) for key, value in sorted(params.items()))
        pages.append(
            (
                payload,
                request,
                (f"page={page_number}", f"next_start={following if not terminal else 'terminal'}"),
            )
        )
        if terminal:
            return tuple(pages)
        if following <= next_start:
            raise DataError("Binance REST-tail pagination did not advance")
        next_start = following
    raise DataError("Binance REST-tail acquisition exceeded the 100-page safety limit")


def _combine_binance_archive_tail(frames: tuple[pl.DataFrame, ...]) -> pl.DataFrame:
    if not frames:
        raise DataError("Binance archive/tail combination is empty")
    combined = frames[0]
    for tail in frames[1:]:
        combined = reconcile_archive_tail(combined, tail)
    return combined
