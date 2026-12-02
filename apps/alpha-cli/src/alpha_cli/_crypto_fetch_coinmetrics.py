"""The Coin Metrics Community fetch: the metric catalog pages and asset metric series."""

from __future__ import annotations

import hashlib
from functools import partial
from typing import TYPE_CHECKING

import polars as pl

from alpha_cli._crypto_acquisition import (
    AcquisitionPlan as _AcquisitionPlan,
)
from alpha_cli._crypto_fetch_result import _FetchedAcquisition, _FetchedPagedAcquisition
from alpha_core import DataError
from alpha_data.crypto.contracts import CryptoDatasetIdentityV1, CryptoFamily
from alpha_data.crypto.providers.coinmetrics import (
    REVIEWED_COMMUNITY_METRICS,
    coinmetrics_community_url,
    coinmetrics_next_page_token,
    fetch_coinmetrics_community,
    parse_asset_metric_catalog,
    parse_asset_metrics,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime


def _coinmetrics_catalog_frame(payload: bytes, *, fetched_at: datetime) -> pl.DataFrame:
    return parse_asset_metric_catalog(payload).with_columns(pl.lit(fetched_at).alias("fetched_at"))


def _coinmetrics_catalog_parser_at(completed_at: datetime) -> Callable[[bytes], pl.DataFrame]:
    return partial(_coinmetrics_catalog_frame, fetched_at=completed_at)


def _fetch_coinmetrics(
    family: CryptoFamily,
    instrument: str,
    *,
    base: str,
    frequency: str,
    metrics: str | None,
    start: str | None,
    end: str | None,
    fetched_at: datetime,
) -> _FetchedAcquisition | _FetchedPagedAcquisition:
    instrument_value = instrument.strip()
    if family == "onchain_catalog":
        catalog_page_size = 1_000
        catalog_params: dict[str, str | int] = {"page_size": catalog_page_size}
        parser = partial(_coinmetrics_catalog_frame, fetched_at=fetched_at)
        plan = _AcquisitionPlan(
            endpoint="catalog",
            params=catalog_params,
            dataset=CryptoDatasetIdentityV1(
                provider="coinmetrics",
                venue="coinmetrics-community",
                market_type="network",
                family="onchain_catalog",
                instrument="community",
                base_asset=None,
                quote_asset=None,
                frequency="catalog_snapshot",
                units="provider_native_metric_identity",
                timestamp_convention="provider_observation_utc",
            ),
            parser=parser,
            observed_column="fetched_at",
            key_columns=("asset", "metric", "frequency"),
            availability_column="fetched_at",
            parser_at=_coinmetrics_catalog_parser_at,
        )
        pages: list[tuple[bytes, tuple[tuple[str, str], ...], tuple[str, ...]]] = []
        page_parsers: list[Callable[[bytes], pl.DataFrame]] = []
        page_token: str | None = None
        seen_tokens: set[str] = set()
        for page_number in range(1, 101):
            page_params = dict(catalog_params)
            if page_token is not None:
                page_params["next_page_token"] = page_token
            payload = fetch_coinmetrics_community(coinmetrics_community_url("catalog", page_params))
            if parser(payload).is_empty():
                raise DataError("Coin Metrics Community catalog page has no reviewed metrics")
            pages.append(
                (
                    payload,
                    (
                        ("page", str(page_number)),
                        ("page_size", str(catalog_page_size)),
                        *(
                            (
                                (
                                    "cursor_sha256",
                                    hashlib.sha256(page_token.encode()).hexdigest(),
                                ),
                            )
                            if page_token is not None
                            else ()
                        ),
                    ),
                    (f"page={page_number}",),
                )
            )
            page_parsers.append(parser)
            next_token = coinmetrics_next_page_token(payload)
            if next_token is None:
                return _FetchedPagedAcquisition(
                    plan=plan,
                    pages=tuple(pages),
                    page_parsers=tuple(page_parsers),
                    upstream_checksums=tuple(None for _ in pages),
                    combine_frames=None,
                    provider_schema="coinmetrics-community-v4",
                    parser_version="coinmetrics-community-catalog-v1",
                    logical_name="onchain_catalog.json",
                )
            if next_token in seen_tokens:
                raise DataError("Coin Metrics Community catalog cursor repeated")
            seen_tokens.add(next_token)
            page_token = next_token
        raise DataError("Coin Metrics Community catalog exceeded the 100-page safety limit")
    if family != "onchain_metrics":
        raise DataError(f"Coin Metrics Community is not authoritative for {family}")
    selected_metrics = tuple(item.strip() for item in (metrics or "").split(",") if item.strip())
    if not selected_metrics or any(
        item not in REVIEWED_COMMUNITY_METRICS for item in selected_metrics
    ):
        raise DataError("Coin Metrics requires reviewed --metrics values")
    if not start or not end:
        raise DataError("Coin Metrics acquisition requires --start and --end")
    params: dict[str, str | int] = {
        "assets": instrument_value.lower(),
        "metrics": ",".join(selected_metrics),
        "frequency": frequency,
        "start_time": start,
        "end_time": end,
        "page_size": 10_000,
    }
    payload = fetch_coinmetrics_community(coinmetrics_community_url("asset_metrics", params))
    plan = _AcquisitionPlan(
        endpoint="asset_metrics",
        params=params,
        dataset=CryptoDatasetIdentityV1(
            provider="coinmetrics",
            venue="coinmetrics-community",
            market_type="network",
            family="onchain_metrics",
            instrument=instrument_value.lower(),
            base_asset=base.strip().upper(),
            quote_asset=None,
            frequency=frequency,
            units="metric_native",
            timestamp_convention="provider_observation_utc",
        ),
        parser=partial(
            parse_asset_metrics,
            assets=(instrument_value.lower(),),
            metrics=selected_metrics,
        ),
        observed_column="timestamp",
        key_columns=("asset", "timestamp", "metric"),
    )
    return _FetchedAcquisition(
        plan=plan,
        payload=payload,
        provider_schema="coinmetrics-community-v4",
        parser_version="coinmetrics-community-v1",
        logical_name="onchain_metrics.json",
    )
