"""Reverified crypto snapshot projections for the crowding and hedged-basis research paths."""

from __future__ import annotations

from datetime import datetime
from typing import cast

from alpha_cli._crypto_bulk_access import _bulk_store, _snapshot_root
from alpha_cli._crypto_cli_io import _family
from alpha_cli._crypto_snapshot_files import _snapshot_asset_master, _verified_snapshot
from alpha_cli.research_crypto_data import load_crypto_crowding_observations
from alpha_cli.research_crypto_strategy import load_hedged_basis_observations
from alpha_core import DataError
from alpha_core.fingerprint import sha256_file
from alpha_data.crypto.contracts import CryptoQualityReportV1, CryptoSnapshotV1
from alpha_data.crypto.research import (
    CryptoDatasetRequirementV1,
    CryptoResearchEligibilityV1,
    assess_crypto_dataset_requirements,
)
from alpha_research import (
    CryptoCrowdingObservationV1,
    CryptoCrowdingResearchPlanV1,
    registered_crypto_crowding_plan,
)
from alpha_strategies.hedged_basis import HedgedBasisObservationV1


def _crypto_crowding_requirements(
    plan: CryptoCrowdingResearchPlanV1,
) -> tuple[CryptoDatasetRequirementV1, ...]:
    semantic_fields = {
        "funding": (
            "funding_interval",
            "dimensionless_rate",
            plan.event_timestamp_convention,
        ),
        "open_interest": (
            "1h",
            "base_coin_if_linear_quote_coin_if_inverse",
            plan.event_timestamp_convention,
        ),
        "premium_bars": (
            plan.bar_frequency,
            "quote_price",
            plan.bar_timestamp_convention,
        ),
        "mark_bars": (plan.bar_frequency, "quote_price", plan.bar_timestamp_convention),
        "index_bars": (plan.bar_frequency, "quote_price", plan.bar_timestamp_convention),
        "derivative_bars": (
            plan.bar_frequency,
            "quote_price",
            plan.bar_timestamp_convention,
        ),
        "instrument_catalog": (
            "catalog_snapshot",
            "provider_native",
            plan.catalog_timestamp_convention,
        ),
        "long_short_ratio": (
            plan.bar_frequency,
            "dimensionless_ratio",
            plan.event_timestamp_convention,
        ),
    }
    requirements: list[CryptoDatasetRequirementV1] = []
    for family_name in (*plan.required_families, plan.confounder_family):
        family = _family(family_name)
        try:
            frequency, units, timestamp_convention = semantic_fields[family_name]
        except KeyError as exc:  # pragma: no cover - closed plan validates its own generation
            raise DataError("crypto crowding plan contains an unsupported family") from exc
        catalog = family == "instrument_catalog"
        requirements.append(
            CryptoDatasetRequirementV1(
                family=family,
                provider=plan.provider,
                venue=plan.venue.casefold(),
                market_type=plan.market_type,
                instrument=plan.market_type if catalog else plan.instrument,
                base_asset=None if catalog else plan.base_asset,
                quote_asset=None if catalog else plan.quote_asset,
                frequency=frequency,
                units=units,
                timestamp_convention=timestamp_convention,
            )
        )
    return tuple(requirements)


def _verified_crypto_crowding_snapshot(
    snapshot_id: str,
) -> tuple[
    CryptoSnapshotV1,
    dict[str, CryptoQualityReportV1],
    CryptoResearchEligibilityV1,
    CryptoCrowdingResearchPlanV1,
]:
    plan = registered_crypto_crowding_plan()
    snapshot, reports, _ = _verified_snapshot(
        snapshot_id,
        required_families=tuple(
            _family(family) for family in (*plan.required_families, plan.confounder_family)
        ),
        purpose="research",
    )
    projection = assess_crypto_dataset_requirements(
        snapshot,
        quality_reports=reports,
        requirements=_crypto_crowding_requirements(plan),
        purpose="research",
    )
    if not projection.eligible:
        raise DataError(
            "crypto snapshot is incompatible with the registered crowding operator: "
            f"{', '.join(projection.blockers)}"
        )
    observed = tuple(
        value
        for report in reports.values()
        for value in (report.observed_start, report.observed_end)
        if value is not None
    )
    if len(observed) != 2 * len(reports):
        raise DataError("crypto crowding snapshot has an incomplete observed range")
    if any(report.correction_lineage for report in reports.values()):
        raise DataError(
            "crypto crowding snapshot corrections lack row-level availability timestamps"
        )
    master = _snapshot_asset_master(snapshot)
    for instant in (min(observed), max(observed)):
        identity = master.resolve_native(network="bitcoin", as_of=instant)
        if (
            identity.coingecko_id != "bitcoin"
            or ("bybit", plan.base_asset) not in identity.provider_symbols
        ):
            raise DataError("crypto crowding snapshot asset master does not resolve Bybit BTC")
    return snapshot, reports, projection, plan


def crypto_crowding_snapshot_compatibility(snapshot_id: str) -> dict[str, object]:
    """Reverify an exact snapshot against the registered BTCUSDT crowding operator."""
    snapshot, _, projection, plan = _verified_crypto_crowding_snapshot(snapshot_id)
    return {
        "snapshot_id": snapshot.snapshot_id,
        "bundle_id": plan.bundle_id,
        "operator_fingerprint": plan.operator_fingerprint,
        "asset_master_version": snapshot.asset_master_version,
        "qualification_versions": list(snapshot.qualification_versions),
        "required_families": [*plan.required_families, plan.confounder_family],
        "qualified_families": list(projection.qualified_families),
        "eligible": True,
        "execution_authority": False,
    }


def crypto_crowding_observations(snapshot_id: str) -> tuple[CryptoCrowdingObservationV1, ...]:
    """Reverify and compose one exact snapshot without creating an attempt or evidence."""
    snapshot, reports, _, _ = _verified_crypto_crowding_snapshot(snapshot_id)
    return load_crypto_crowding_observations(
        snapshot,
        reports,
        bulk_root=_bulk_store().bulk_root,
    )


def _hedged_basis_requirements() -> tuple[CryptoDatasetRequirementV1, ...]:
    return (
        *_crypto_crowding_requirements(registered_crypto_crowding_plan()),
        CryptoDatasetRequirementV1(
            family="market_bars",
            provider="binance",
            venue="binance",
            market_type="spot",
            instrument="BTCUSDT",
            base_asset="BTC",
            quote_asset="USDT",
            frequency="1h",
            units="provider_native_ohlcv",
            timestamp_convention="interval_start_utc",
        ),
    )


def _verified_hedged_basis_snapshot(
    snapshot_id: str,
) -> tuple[CryptoSnapshotV1, dict[str, CryptoQualityReportV1], CryptoResearchEligibilityV1]:
    requirements = _hedged_basis_requirements()
    snapshot, reports, _ = _verified_snapshot(
        snapshot_id,
        required_families=tuple(item.family for item in requirements),
        purpose="validation",
    )
    projection = assess_crypto_dataset_requirements(
        snapshot,
        quality_reports=reports,
        requirements=requirements,
        purpose="validation",
    )
    if not projection.eligible:
        raise DataError(
            "crypto snapshot is incompatible with the registered hedged basis candidate: "
            f"{', '.join(projection.blockers)}"
        )
    if len(snapshot.members) != len(requirements):
        raise DataError("hedged basis snapshot contains unregistered supplemental members")
    observed = tuple(
        value
        for report in reports.values()
        for value in (report.observed_start, report.observed_end)
        if value is not None
    )
    if len(observed) != 2 * len(reports):
        raise DataError("hedged basis snapshot has an incomplete observed range")
    master = _snapshot_asset_master(snapshot)
    for instant in (min(observed), max(observed)):
        identity = master.resolve_native(network="bitcoin", as_of=instant)
        if identity.coingecko_id != "bitcoin" or any(
            symbol not in identity.provider_symbols
            for symbol in (("bybit", "BTC"), ("binance", "BTC"))
        ):
            raise DataError("hedged basis snapshot asset master does not resolve both BTC legs")
    return snapshot, reports, projection


def crypto_hedged_basis_snapshot_compatibility(snapshot_id: str) -> dict[str, object]:
    """Reverify the exact two-venue snapshot without creating strategy evidence."""
    snapshot, _, projection = _verified_hedged_basis_snapshot(snapshot_id)
    return {
        "snapshot_id": snapshot.snapshot_id,
        "strategy_name": "hedged_basis_crowding_v1",
        "qualified_families": list(projection.qualified_families),
        "asset_master_version": snapshot.asset_master_version,
        "qualification_versions": list(snapshot.qualification_versions),
        "eligible": True,
        "deployment_scope": "sandbox_only",
        "execution_authority": False,
    }


def crypto_hedged_basis_observations(
    snapshot_id: str, *, before_reserved: bool = True
) -> tuple[HedgedBasisObservationV1, ...]:
    """Reverify and compose the exact candidate stream without creating a run.

    Reserved-day rows are read only if ``before_reserved`` is False (a sealed holdout window)."""
    snapshot, reports, _ = _verified_hedged_basis_snapshot(snapshot_id)
    return load_hedged_basis_observations(
        snapshot, reports, bulk_root=_bulk_store().bulk_root, before_reserved=before_reserved
    )


def crypto_snapshot_registration(snapshot_id: str, *, symbol: str) -> dict[str, object]:
    """Reverify and project one immutable crypto snapshot for research-only registration."""
    clean_symbol = symbol.strip().upper()
    if not clean_symbol or not clean_symbol.replace("-", "").isalnum():
        raise DataError("crypto snapshot registration symbol is invalid")
    snapshot, reports, projection = _verified_snapshot(
        snapshot_id, required_families=(), purpose="research"
    )
    if not projection.eligible:
        raise DataError(
            f"crypto snapshot is not research eligible: {', '.join(projection.blockers)}"
        )
    if not any(
        member.dataset.base_asset == clean_symbol or member.dataset.instrument == clean_symbol
        for member in snapshot.members
    ):
        raise DataError("crypto snapshot does not contain the requested asset identity")
    starts = [report.observed_start for report in reports.values()]
    ends = [report.observed_end for report in reports.values()]
    if any(value is None for value in starts) or any(value is None for value in ends):
        raise DataError("crypto snapshot has no complete observed range for registration")
    frequencies = {member.dataset.frequency for member in snapshot.members}
    bar_minutes = None
    if len(frequencies) == 1:
        bar_minutes = {"1m": 1, "5m": 5, "1h": 60, "1d": 1_440}.get(next(iter(frequencies)))
    snapshot_path = _snapshot_root() / f"{snapshot.snapshot_id}.json"
    return {
        "dataset_kind": "snapshot",
        "instrument": clean_symbol,
        "provider": "crypto-data-house",
        "start_ts": min(cast(datetime, value) for value in starts).isoformat(),
        "end_ts": max(cast(datetime, value) for value in ends).isoformat(),
        "bar_duration_minutes": bar_minutes,
        "origin": {
            "snapshot_id": snapshot.snapshot_id,
            "manifest_sha256": sha256_file(snapshot_path),
            "snapshot_schema": "CryptoSnapshotV1",
        },
    }


__all__ = [
    "crypto_crowding_observations",
    "crypto_crowding_snapshot_compatibility",
    "crypto_hedged_basis_observations",
    "crypto_hedged_basis_snapshot_compatibility",
    "crypto_snapshot_registration",
]
