"""The GeckoTerminal public fetch: top-pool catalog pages, pool OHLCV and pool trades."""

from __future__ import annotations

import time
from functools import partial
from typing import TYPE_CHECKING

import polars as pl

from alpha_cli._crypto_acquisition import (
    AcquisitionPlan as _AcquisitionPlan,
)
from alpha_cli._crypto_fetch_result import _FetchedAcquisition, _FetchedPagedAcquisition
from alpha_core import DataError
from alpha_data.crypto.contracts import CryptoDatasetIdentityV1
from alpha_data.crypto.providers.geckoterminal import (
    fetch_geckoterminal_public,
    geckoterminal_public_url,
    parse_pool_ohlcv,
    parse_pool_trades,
    parse_top_pools,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from alpha_data.crypto.contracts import CryptoFamily


def _pause_geckoterminal_page() -> None:
    """Stay within the keyless public rate before requesting the next catalog page."""
    time.sleep(2.1)


def _top_pools_parser_at(
    completed_at: datetime, *, network: str
) -> Callable[[bytes], pl.DataFrame]:
    return partial(_top_pools_frame, network=network, fetched_at=completed_at)


def _top_pools_frame(payload: bytes, *, network: str, fetched_at: datetime) -> pl.DataFrame:
    return parse_top_pools(payload, network=network).with_columns(
        pl.lit(fetched_at).alias("fetched_at")
    )


def _fetch_geckoterminal(
    family: CryptoFamily,
    *,
    base: str,
    quote: str,
    frequency: str,
    network: str | None,
    pool_address: str | None,
    fetched_at: datetime,
) -> _FetchedAcquisition | _FetchedPagedAcquisition:
    if network is None:
        raise DataError("GeckoTerminal acquisition requires --network")
    base_value = base.strip().upper()
    quote_value = quote.strip().upper()
    keys: tuple[str, ...]
    parser: Callable[[bytes], pl.DataFrame]
    parser_at: Callable[[datetime], Callable[[bytes], pl.DataFrame]] | None
    if family == "dex_pools":
        params: dict[str, str | int | bool] = {"page": 1}
        parser = partial(_top_pools_frame, network=network, fetched_at=fetched_at)
        parser_at = partial(_top_pools_parser_at, network=network)
        observed_column = "fetched_at"
        keys = ("network", "pool_address")
        endpoint = "top_pools"
        frequency_value = "daily_catalog"
    elif family in {"dex_ohlcv", "dex_transactions"}:
        parser_at = None
        if pool_address is None:
            raise DataError("pool data acquisition requires --pool-address")
        if family == "dex_ohlcv":
            timeframe = {"1d": "day", "1h": "hour", "1m": "minute"}.get(frequency)
            if timeframe is None:
                raise DataError("GeckoTerminal OHLCV frequency must be 1m, 1h, or 1d")
            params = {"aggregate": 1, "limit": 1_000, "currency": "usd"}
            url = geckoterminal_public_url(
                "ohlcv",
                network=network,
                pool_address=pool_address,
                timeframe=timeframe,
                params=params,
            )
            parser = partial(parse_pool_ohlcv, network=network, pool_address=pool_address)
            keys = ("network", "pool_address", "timestamp")
            endpoint = "ohlcv"
        else:
            params = {}
            url = geckoterminal_public_url(
                "trades", network=network, pool_address=pool_address, params=params
            )
            parser = partial(parse_pool_trades, network=network, pool_address=pool_address)
            keys = ("network", "pool_address", "trade_id")
            endpoint = "trades"
        payload = fetch_geckoterminal_public(url)
        observed_column = "timestamp"
        frequency_value = frequency
    else:
        raise DataError(f"GeckoTerminal is not authoritative for {family}")
    plan = _AcquisitionPlan(
        endpoint=endpoint,
        params={
            key: int(value) if isinstance(value, bool) else value for key, value in params.items()
        },
        dataset=CryptoDatasetIdentityV1(
            provider="geckoterminal",
            venue=network,
            market_type="dex",
            family=family,
            instrument=pool_address or network,
            base_asset=base_value if pool_address else None,
            quote_asset=quote_value if pool_address else None,
            frequency=frequency_value,
            units="provider_native_dex",
            timestamp_convention="provider_observation_utc",
        ),
        parser=parser,
        observed_column=observed_column,
        key_columns=keys,
        parser_at=parser_at,
    )
    if family == "dex_pools":
        pages: list[tuple[bytes, tuple[tuple[str, str], ...], tuple[str, ...]]] = []
        page_parsers: list[Callable[[bytes], pl.DataFrame]] = []
        for page_number in range(1, 6):
            page_params: dict[str, str | int | bool] = {"page": page_number}
            url = geckoterminal_public_url("top_pools", network=network, params=page_params)
            page_payload = fetch_geckoterminal_public(url)
            page_parser = partial(_top_pools_frame, network=network, fetched_at=fetched_at)
            if page_parser(page_payload).height != 20:
                raise DataError("GeckoTerminal top-100 catalog page is incomplete")
            pages.append(
                (
                    page_payload,
                    (("page", str(page_number)),),
                    (f"page={page_number}",),
                )
            )
            page_parsers.append(page_parser)
            if page_number < 5:
                _pause_geckoterminal_page()
        return _FetchedPagedAcquisition(
            plan=plan,
            pages=tuple(pages),
            page_parsers=tuple(page_parsers),
            upstream_checksums=tuple(None for _ in pages),
            combine_frames=None,
            provider_schema="geckoterminal-v2",
            parser_version="geckoterminal-public-v1",
            logical_name=f"{family}.json",
        )
    return _FetchedAcquisition(
        plan=plan,
        payload=payload,
        provider_schema="geckoterminal-v2",
        parser_version="geckoterminal-public-v1",
        logical_name=f"{family}.json",
    )
