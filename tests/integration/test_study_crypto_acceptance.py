"""Point-in-time acceptance for the crypto inputs of research studies."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import polars as pl
import pytest

from alpha_core import DataError
from alpha_data.crypto.providers.binance import point_in_time_liquid_markets
from alpha_research import ResearchArtifactRef
from alpha_research.crypto_crowding import (
    CryptoCrowdingObservationV1,
    registered_crypto_crowding_plan,
    select_registered_crypto_crowding_events,
)
from alpha_study import FeatureInputRefV1, FeatureValueV1

HASH_A = "a" * 64
HASH_B = "b" * 64
ORIGIN = datetime(2026, 8, 1, tzinfo=UTC)


def _crowding_observations() -> tuple[CryptoCrowdingObservationV1, ...]:
    rows: list[CryptoCrowdingObservationV1] = []
    for index in range(420):
        funding_time = ORIGIN + timedelta(hours=8 * index)
        is_event = index == 380
        rows.append(
            CryptoCrowdingObservationV1(
                funding_time=funding_time,
                funding_available_at=funding_time,
                funding_rate=0.02 if is_event else 0.001 + index * 0.000001,
                open_interest=120.0 + index + (25.0 if is_event else 0.0),
                open_interest_available_at=funding_time,
                premium=0.002 if is_event else -0.001,
                premium_available_at=funding_time,
                entry_time=funding_time + timedelta(hours=1),
                entry_available_at=funding_time + timedelta(hours=1),
                entry_mark=100.0,
                entry_index=100.0,
                exit_time=funding_time + timedelta(hours=8),
                exit_available_at=funding_time + timedelta(hours=8),
                exit_mark=99.8 if is_event else 100.0,
                exit_index=100.0,
                long_short_ratio=1.2 if is_event else 1.0,
                recent_trend=0.01,
                recent_volatility=0.02,
                regime="normal",
                diagnostics_available_at=funding_time,
            )
        )
    return tuple(rows)


def _decided_inputs(observations: tuple[CryptoCrowdingObservationV1, ...]) -> tuple[object, ...]:
    events = select_registered_crypto_crowding_events(observations)
    assert len(events) == 1
    event = events[0]
    return (
        event.observation_index,
        event.funding_time,
        event.funding_rate,
        event.funding_threshold,
        event.percentile,
        event.open_interest_change_24h,
        event.premium,
    )


def test_crypto_crowding_study_selects_only_pit_event_inputs() -> None:
    plan = registered_crypto_crowding_plan()
    assert (plan.provider, plan.venue, plan.market_type, plan.instrument, plan.quote_asset) == (
        "bybit",
        "BYBIT",
        "linear",
        "BTCUSDT",
        "USDT",
    )
    assert plan.required_families == (
        "funding",
        "open_interest",
        "premium_bars",
        "mark_bars",
        "index_bars",
        "derivative_bars",
        "instrument_catalog",
    )
    clean = _crowding_observations()
    poisoned = list(clean)
    poisoned[380] = replace(poisoned[380], exit_mark=1_000_000.0, exit_index=1.0)
    assert _decided_inputs(tuple(poisoned)) == _decided_inputs(clean)
    with pytest.raises(DataError, match="event input is not point-in-time available"):
        replace(
            poisoned[380],
            premium_available_at=poisoned[380].funding_time + timedelta(seconds=1),
        )


def test_cross_sectional_crypto_study_binds_exact_universe_and_quote() -> None:
    available_at = ORIGIN + timedelta(hours=24, minutes=2)
    observations = pl.DataFrame(
        {
            "session": [ORIGIN, ORIGIN, ORIGIN + timedelta(days=1)],
            "category": ["spot", "spot", "spot"],
            "symbol": ["BTCUSDT", "ETHUSDT", "FUTUREUSDT"],
            "base_asset": ["BTC", "ETH", "FUTURE"],
            "quote_asset": ["USDT", "USDT", "USDT"],
            "base_volume": [10.0, 50.0, 1_000_000.0],
            "quote_volume": [1_000.0, 500.0, 1_000_000.0],
            "contract_size": [None, None, None],
        }
    )
    selected = point_in_time_liquid_markets(
        observations,
        as_of=available_at,
        category="spot",
        quote_asset="USDT",
        limit=2,
        cadence=timedelta(days=1),
    )

    assert set(selected["symbol"]) == {"BTCUSDT", "ETHUSDT"}
    assert selected.select("category", "quote_asset", "liquidity_units").unique().row(0) == (
        "spot",
        "USDT",
        "USDT_quote_volume",
    )


def test_factor_value_rejects_future_source_poison() -> None:
    available_at = ORIGIN + timedelta(hours=24, minutes=2)
    observed_at = ORIGIN + timedelta(hours=24)
    source = FeatureInputRefV1(
        artifact=ResearchArtifactRef(
            "market_bars-fixture", "table", "application/json", HASH_A, 100, 2
        ),
        input_available_at=available_at,
        snapshot_id="snapshot-market_bars",
        snapshot_manifest_sha256=HASH_B,
        provider="binance",
        data_family="market_bars",
        frequency="1h",
        venue="binance",
    )
    factor = FeatureValueV1(
        feature_id="cross_sectional.trailing_return_24h",
        role="factor",
        value=0.031,
        value_type="float",
        observed_at=observed_at,
        available_at=available_at,
        vintage_at=observed_at,
        vintage_id="market_bars-vintage-2026-08-02T00:00:00Z",
        sources=(source,),
        computation_sha256=HASH_A,
        unit="ratio",
        venue="binance",
    )
    future_source = replace(source, input_available_at=available_at + timedelta(seconds=1))
    with pytest.raises(DataError, match="source input_available_at"):
        replace(factor, sources=(future_source,))
