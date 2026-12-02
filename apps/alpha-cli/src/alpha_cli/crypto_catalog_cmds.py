"""Governed crypto-data catalog, estimate, capabilities and market-catalog commands."""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime, timedelta
from typing import Final

import polars as pl
import typer

from alpha_cli._crypto_bulk_access import BulkVolumeUnconfigured, _bulk_store
from alpha_cli._crypto_cli_io import _emit, _family
from alpha_cli._crypto_snapshot_files import _qualified_normalized_frame
from alpha_core import DataError
from alpha_data.crypto.capabilities import project_provider_capabilities
from alpha_data.crypto.contracts import (
    FAMILY_AUTHORITIES,
    CryptoDatasetIdentityV1,
    CryptoFamily,
    CryptoQualityReportV1,
)

catalog_app = typer.Typer()

_ROW_BYTES: Final[dict[CryptoFamily, int]] = {
    "market_bars": 160,
    "trades": 120,
    "aggregate_trades": 128,
    "book_snapshots": 1_600,
    "market_membership": 256,
    "instrument_catalog": 256,
    "derivative_bars": 160,
    "derivative_trades": 160,
    "derivative_book_snapshots": 1_600,
    "funding": 96,
    "open_interest": 112,
    "long_short_ratio": 128,
    "mark_bars": 128,
    "index_bars": 128,
    "premium_bars": 112,
    "option_instruments": 256,
    "option_quotes": 384,
    "historical_volatility": 112,
    "asset_metadata": 1_024,
    "market_reference": 384,
    "protocol_tvl": 128,
    "stablecoin_supply": 128,
    "yield_pools": 256,
    "yield_history": 128,
    "onchain_catalog": 192,
    "onchain_metrics": 128,
    "dex_pools": 512,
    "dex_ohlcv": 176,
    "dex_transactions": 192,
    "comparison_bars": 128,
    "defi_tvl": 96,
}


_OBSERVATIONS_PER_DAY: Final = {
    "1d": 1,
    "1w": 1 / 7,
    "3d": 1 / 3,
    "12h": 2,
    "8h": 3,
    "6h": 4,
    "4h": 6,
    "2h": 12,
    "1h": 24,
    "30m": 48,
    "15m": 96,
    "5m": 288,
    "1m": 1_440,
    "tick": 100_000,
}


@catalog_app.command("catalog")
def catalog(json_out: bool = typer.Option(False, "--json", help="emit JSON")) -> None:
    """List the exact provider authority for every supported dataset family."""
    families = [
        {
            "family": family,
            "provider": provider,
            "role": "diagnostic_comparison"
            if family == "comparison_bars"
            else "primary_acquisition",
        }
        for family, provider in FAMILY_AUTHORITIES.items()
    ]
    _emit(
        {
            "families": families,
            "automatic_fallback": False,
            "execution_authority": False,
            "next_action": "Check storage before estimating or acquiring data.",
        },
        json_out=json_out,
    )


@catalog_app.command("estimate")
def estimate(
    family: str,
    instruments: int = typer.Option(1, min=1, max=250),
    days: int = typer.Option(30, min=1, max=3_650),
    frequency: str = typer.Option("1d", help="1d, 1h, 5m, 1m, or tick"),
    json_out: bool = typer.Option(False, "--json", help="emit JSON"),
) -> None:
    """Estimate a bounded acquisition before any network or storage write."""
    dataset_family = _family(family)
    observations = _OBSERVATIONS_PER_DAY.get(frequency)
    if observations is None:
        raise typer.BadParameter("--frequency must be one of 1d, 1h, 5m, 1m, or tick")
    if frequency == "tick" and (
        dataset_family not in {"trades", "aggregate_trades", "book_snapshots"}
        or instruments > 50
        or days > 31
    ):
        raise typer.BadParameter(
            "tick data is permitted only for at most 50 instruments and "
            "31-day bounded research windows"
        )
    if frequency == "1m" and instruments > 50:
        raise typer.BadParameter(
            "one-minute acquisition is capped at 50 research-selected instruments"
        )
    estimated_rows = math.ceil(instruments * days * observations)
    estimated_bytes = math.ceil(estimated_rows * _ROW_BYTES[dataset_family] * 1.25)
    _emit(
        {
            "family": dataset_family,
            "provider": FAMILY_AUTHORITIES[dataset_family],
            "instruments": instruments,
            "days": days,
            "frequency": frequency,
            "estimated_rows": estimated_rows,
            "estimated_bytes": estimated_bytes,
            "bounded": True,
            "estimate_only": True,
            "next_action": "Verify storage, then start one bounded acquisition.",
        },
        json_out=json_out,
    )


@catalog_app.command("capabilities")
def capabilities(json_out: bool = typer.Option(False, "--json", help="emit JSON")) -> None:
    """Project discovered support and recorded qualification without hashing data artifacts.

    The immutable manifests are hash-checked for discovery. Selected artifacts and their raw
    lineage are fully verified when a user opens or admits them; ``storage-verify`` remains the
    explicit full-volume integrity audit.
    """
    try:
        store = _bulk_store()
    except BulkVolumeUnconfigured:
        _emit(
            {
                "items": [],
                "count": 0,
                "receipt_verified_count": 0,
                "qualified_count": 0,
                "provider_probe_performed": False,
                "automatic_fallback": False,
                "execution_authority": False,
                "canonical_next_action": "Configure the reviewed Expansion volume UUID.",
            },
            json_out=json_out,
        )
        return
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    try:
        store.verify_ready(required_bytes=0)
        projected = project_provider_capabilities(store.metadata_inventory())
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    verified = sum(item.verification_state == "receipt_verified" for item in projected)
    qualified = sum(item.qualification_state == "qualified" for item in projected)
    _emit(
        {
            "items": [item.to_dict() for item in projected],
            "count": len(projected),
            "receipt_verified_count": verified,
            "qualified_count": qualified,
            "provider_probe_performed": False,
            "automatic_fallback": False,
            "execution_authority": False,
            "canonical_next_action": (
                "Inspect qualified coverage and freeze an exact snapshot."
                if qualified
                else "Acquire and qualify one bounded provider-native dataset."
            ),
        },
        json_out=json_out,
    )


@catalog_app.command("market-catalog")
def market_catalog(
    query: str = typer.Option("", help="substring in base, quote, or provider symbol"),
    limit: int = typer.Option(100, min=1, max=500),
    json_out: bool = typer.Option(False, "--json", help="emit JSON"),
) -> None:
    """Search the latest qualified Binance spot listing catalog without network access."""
    try:
        store = _bulk_store()
    except BulkVolumeUnconfigured:
        _emit(
            {
                "state": "unavailable",
                "venue": "binance",
                "market_type": "spot",
                "as_of": None,
                "stale": True,
                "total_matches": 0,
                "markets": [],
                "next_action": "Configure storage and acquire Binance spot market membership.",
            },
            json_out=json_out,
        )
        return
    candidates: list[tuple[datetime, str]] = []
    for manifest in store.metadata_inventory():
        if manifest.get("artifact_kind") != "normalized":
            continue
        dataset = CryptoDatasetIdentityV1.from_dict(manifest.get("dataset"))
        quality = CryptoQualityReportV1.from_dict(manifest.get("quality"))
        if (
            dataset.provider == "binance"
            and dataset.family == "market_membership"
            and dataset.market_type == "spot"
            and dataset.instrument == "spot"
            and quality.state == "qualified"
        ):
            candidates.append(
                (
                    quality.observed_end
                    or quality.observed_start
                    or datetime.min.replace(tzinfo=UTC),
                    str(manifest["manifest_id"]),
                )
            )
    if not candidates:
        _emit(
            {
                "state": "unavailable",
                "venue": "binance",
                "market_type": "spot",
                "as_of": None,
                "stale": True,
                "total_matches": 0,
                "markets": [],
                "next_action": "Acquire a qualified Binance spot market_membership catalog.",
            },
            json_out=json_out,
        )
        return
    manifest_id = max(candidates)[1]
    frame, quality = _qualified_normalized_frame(
        store, manifest_id, family="market_membership", instrument="spot"
    )
    needle = query.strip().upper().replace("/", "")
    if len(needle) > 32 or (needle and not re.fullmatch(r"[A-Z0-9._-]{1,32}", needle)):
        raise typer.BadParameter("market query must contain letters or digits only")
    if not {"symbol", "base_asset", "quote_asset", "status"} <= set(frame.columns):
        raise DataError("verified Binance spot membership has an unsupported schema")
    listings = frame.filter(pl.col("status") == "TRADING")
    if "active" in frame.columns:
        listings = listings.filter(pl.col("active"))
    matches = [
        {
            "pair": f"{row['base_asset']}/{row['quote_asset']}",
            "provider_symbol": str(row["symbol"]),
            "base_asset": str(row["base_asset"]),
            "quote_asset": str(row["quote_asset"]),
            "status": str(row["status"]),
        }
        for row in listings.sort("symbol").iter_rows(named=True)
        if not needle
        or needle in str(row["symbol"]).upper()
        or needle in str(row["base_asset"]).upper()
        or needle in str(row["quote_asset"]).upper()
    ]
    matches.sort(
        key=lambda row: (
            row["base_asset"] != needle,
            {"USDT": 0, "USD": 1, "USDC": 2, "FDUSD": 3, "BUSD": 4}.get(row["quote_asset"], 5),
            not row["pair"].startswith(f"{needle}/"),
            row["provider_symbol"] != needle,
            row["provider_symbol"],
        )
    )
    _emit(
        {
            "state": "available",
            "venue": "binance",
            "market_type": "spot",
            "as_of": quality.observed_end.isoformat() if quality.observed_end else None,
            "stale": quality.observed_end is None
            or datetime.now(UTC) - quality.observed_end > timedelta(hours=24),
            "total_matches": len(matches),
            "markets": matches[:limit],
            "next_action": "Select a pair, then acquire its exact venue and interval history.",
        },
        json_out=json_out,
    )
