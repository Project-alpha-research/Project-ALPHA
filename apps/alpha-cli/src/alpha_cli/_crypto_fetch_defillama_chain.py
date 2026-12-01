"""The one bounded DefiLlama chain-TVL fetch."""

from __future__ import annotations

from functools import partial

from alpha_cli._crypto_acquisition import (
    AcquisitionPlan as _AcquisitionPlan,
)
from alpha_cli._crypto_fetch_result import _FetchedAcquisition
from alpha_core import DataError
from alpha_data.crypto.contracts import CryptoDatasetIdentityV1, CryptoFamily
from alpha_data.crypto.providers.defillama import defillama_url, fetch_defillama, parse_chain_tvl


def _fetch_defillama_chain_tvl(
    family: CryptoFamily, instrument: str, *, base: str, quote: str, frequency: str
) -> _FetchedAcquisition:
    """One bounded chain-TVL series (ADR-0036): keyless, one request, next-day availability."""
    if family != "defi_tvl":
        raise DataError(f"DefiLlama is not authoritative for {family}")
    if frequency != "1d":
        raise DataError("DefiLlama chain TVL is published daily; --frequency must be 1d")
    if quote.strip().upper() != "USD":
        raise DataError("DefiLlama TVL is denominated in USD; --quote must be USD")
    chain = instrument.strip().lower()
    url = defillama_url("chain_tvl", chain=chain)
    payload = fetch_defillama(url)
    plan = _AcquisitionPlan(
        endpoint="chain_tvl",
        params={"chain": chain},
        dataset=CryptoDatasetIdentityV1(
            provider="defillama",
            venue="defillama",
            market_type="network",
            family="defi_tvl",
            instrument=chain,
            base_asset=base.strip().upper(),
            quote_asset="USD",
            frequency="1d",
            units="usd",
            timestamp_convention="utc_day_start_available_next_day",
        ),
        parser=partial(parse_chain_tvl, chain=chain),
        observed_column="observed_at",
        key_columns=("chain", "observed_at"),
        availability_column="available_at",
    )
    return _FetchedAcquisition(
        plan=plan,
        payload=payload,
        provider_schema="defillama-v2-historical-chain-tvl",
        parser_version="defillama-chain-tvl-v1",
        logical_name="defi_tvl.json",
    )
