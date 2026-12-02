"""Resolve the run options a command was given: shorting, strategy params, cutoff, annualisation."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from alpha_cli._runner import parse_as_of
from alpha_core import Bar, DataError
from alpha_data.timeframe import DAILY, BarTimeframe


def resolve_allow_short(allow_short: bool | None, account_type: str) -> bool:
    """Resolve the CLI's tri-state ``--allow-short`` default from the account type.

    ``None`` (flag omitted) becomes ``True`` on MARGIN and ``False`` on CASH — the only
    combination a CASH account can actually hold is long-flat. An explicit ``--allow-short`` on
    CASH is passed through so ``run_full_backtest`` fails loud instead of silently coercing.
    """
    if allow_short is None:
        return account_type.upper() == "MARGIN"
    return allow_short


def parse_strategy_params(
    strategy_name: str, items: Sequence[str] | None
) -> tuple[tuple[str, float], ...]:
    """Parse repeatable ``name=value`` CLI options into the spec's sorted ``strategy_params`` shape.

    Sorted by name so the same params in any CLI order produce the same ``RunSpec`` (and run id).
    Fails loud (``DataError``) on a malformed item or a non-numeric value.
    """
    from alpha_cli._schemas import normalize_params

    parsed: list[tuple[str, float]] = []
    for item in items or ():
        if "=" not in item:
            raise DataError(f"strategy param must be name=value, got {item!r}")
        name, _, raw = item.partition("=")
        name = name.strip()
        if not name:
            raise DataError(f"strategy param has empty name: {item!r}")
        try:
            parsed.append((name, float(raw)))
        except ValueError:
            raise DataError(f"strategy param {name!r} must be numeric, got {raw!r}") from None
    return normalize_params(strategy_name, tuple(parsed))


def parse_cutoff(value: str | None) -> datetime | None:
    """Accept a canonical date or an exact ISO 8601 instant with an explicit offset."""
    if value is None:
        return None
    if len(value) == 10:
        return parse_as_of(value)
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise DataError(
            f"cutoff must be YYYY-MM-DD or an ISO instant with offset, got {value!r}"
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise DataError(f"cutoff must include a timezone offset, got {value!r}")
    return parsed.astimezone(UTC)


def resolve_periods_per_year(
    bars: Sequence[Bar],
    *,
    timeframe: BarTimeframe = DAILY,
    session: str | None = None,
    override: int | None = None,
) -> int:
    """Bars per year for annualisation: daily keeps 252; intraday follows the bar size.

    Intraday counts come from the timeframe and session, not from the sample: a calendar-time
    estimate (bars over elapsed years) over-counts a short regular-session sample (one week of 5m
    bars reads about 1.7 times too high) and would also change vol-target sizing with sample
    length. Continuous (24/7) markets: 365.25 days of bars; regular stock sessions: 252 sessions
    of 390 minutes; extended hours: 252 sessions of 960 minutes (04:00-20:00 New York).
    """
    if override is not None:
        return override
    if timeframe.is_daily:
        return 252
    if not bars:
        raise DataError("annualisation needs at least one bar")
    minutes = timeframe.minutes
    if session in (None, "continuous"):
        return 525_960 // minutes
    if session == "regular":
        return 252 * -(-390 // minutes)
    if session == "extended":
        return 252 * -(-960 // minutes)
    raise DataError(f"unknown session {session!r} for annualisation")
