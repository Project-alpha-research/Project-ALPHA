"""Governed crypto-data catalog, storage, estimation, and identity commands."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Final, cast

import polars as pl
import typer

from alpha_cli._crypto_acquisition import (
    AcquisitionPlan as _AcquisitionPlan,
)
from alpha_cli._crypto_acquisition import bybit_plan, option_quote_frame
from alpha_cli._crypto_acquisition_errors import FixtureAccountingBlocked
from alpha_cli._crypto_bulk_access import _bulk_store as _bulk_store
from alpha_cli._crypto_cli_io import _emit, _family, _now
from alpha_cli._crypto_fetch_binance import _fetch_binance
from alpha_cli._crypto_fetch_bybit import _BybitHttpOptions, _fetch_bybit_pages
from alpha_cli._crypto_fetch_coinbase import _fetch_coinbase_comparison
from alpha_cli._crypto_fetch_coingecko import _fetch_coingecko
from alpha_cli._crypto_fetch_coinmetrics import _fetch_coinmetrics
from alpha_cli._crypto_fetch_defillama_chain import _fetch_defillama_chain_tvl
from alpha_cli._crypto_fetch_geckoterminal import _fetch_geckoterminal
from alpha_cli._crypto_fetch_result import (
    _acquisition_correction_lineage,
    _FetchedAcquisition,
    _FetchedPagedAcquisition,
)
from alpha_cli.crypto_catalog_cmds import catalog_app
from alpha_cli.crypto_feature_cmds import feature_app
from alpha_cli.crypto_quality_cmds import quality_app
from alpha_cli.crypto_snapshot_cmds import snapshot_app
from alpha_cli.crypto_storage_cmds import storage_app
from alpha_core import DataError
from alpha_core.config import AlphaSettings
from alpha_data.crypto.contracts import (
    CryptoDatasetIdentityV1,
    CryptoFamily,
    CryptoQualityReportV1,
)
from alpha_data.crypto.ingestion import ingest_provider_pages, ingest_provider_payload
from alpha_data.crypto.providers._wire import CompleteHttpResponse, HttpAttemptHook, RequestBudget
from alpha_data.crypto.providers.defillama import (
    defillama_url,
    fetch_defillama_public,
    parse_protocol_tvl,
    parse_stablecoin_supply,
    parse_yield_history,
    parse_yield_pools,
)
from alpha_data.crypto.storage import CryptoBulkStore
from alpha_data.crypto.verification import DEFAULT_METADATA_READ_BYTES

crypto_data_app = typer.Typer(
    help="Provider-native crypto acquisition, qualification, snapshots, and storage."
)
_acquire_app = typer.Typer()
_backfill_app = typer.Typer()

# Historical test and composition seams remain available while implementation lives privately.
_bybit_plan = bybit_plan
_option_quote_frame = option_quote_frame

_NATIVE_NETWORKS: Final = {"BTC": "bitcoin", "ETH": "ethereum", "XRP": "xrp", "SOL": "solana"}


def _fetch_defillama(
    family: CryptoFamily,
    instrument: str,
    *,
    fetched_at: datetime,
) -> _FetchedAcquisition:
    instrument_value = instrument.strip()
    params: dict[str, str | int] = {}
    if family == "protocol_tvl":
        endpoint = "protocol"
        params["slug"] = instrument_value
        parser = partial(parse_protocol_tvl, fetched_at=fetched_at)
        observed_column, key_columns = "timestamp", ("timestamp",)
        frequency_value, units = "1d", "usd_total_value_locked"
    elif family == "stablecoin_supply":
        endpoint = "stablecoin"
        params["stablecoin_id"] = instrument_value
        parser = partial(parse_stablecoin_supply, fetched_at=fetched_at)
        observed_column, key_columns = "timestamp", ("timestamp",)
        frequency_value, units = "1d", "native_usd_pegged_token_units"
    elif family == "yield_pools":
        if instrument_value != "all":
            raise DataError("DefiLlama yield-pool catalog instrument must be all")
        endpoint = "yield_pools"
        parser = partial(parse_yield_pools, fetched_at=fetched_at)
        observed_column, key_columns = "fetched_at", ("pool_id",)
        frequency_value, units = "catalog_snapshot", "usd_tvl_and_annualized_percent"
    elif family == "yield_history":
        instrument_value = instrument_value.lower()
        endpoint = "yield_history"
        params["pool_id"] = instrument_value
        parser = partial(parse_yield_history, fetched_at=fetched_at)
        observed_column, key_columns = "timestamp", ("timestamp",)
        frequency_value, units = "1d", "usd_tvl_and_annualized_percent"
    else:
        raise DataError(f"DefiLlama is not authoritative for {family}")

    dataset = CryptoDatasetIdentityV1(
        provider="defillama",
        venue="defillama",
        market_type="reference",
        family=family,
        instrument=instrument_value,
        base_asset=None,
        quote_asset=None if family == "stablecoin_supply" else "USD",
        frequency=frequency_value,
        units=units,
        timestamp_convention="provider_observation_utc",
    )
    plan = _AcquisitionPlan(
        endpoint=endpoint,
        params=params,
        dataset=dataset,
        parser=parser,
        observed_column=observed_column,
        key_columns=key_columns,
        availability_column="fetched_at",
        parser_at=lambda completed_at: _defillama_parser_at(family, completed_at),
    )
    payload = fetch_defillama_public(defillama_url(endpoint, params))
    return _FetchedAcquisition(
        plan=plan,
        payload=payload,
        provider_schema="defillama-public-v1",
        parser_version="defillama-parser-v2",
        logical_name=f"{family}.json",
    )


def _defillama_parser_at(
    family: CryptoFamily, fetched_at: datetime
) -> Callable[[bytes], pl.DataFrame]:
    parsers = {
        "protocol_tvl": parse_protocol_tvl,
        "stablecoin_supply": parse_stablecoin_supply,
        "yield_pools": parse_yield_pools,
        "yield_history": parse_yield_history,
    }
    parser = parsers.get(family)
    if parser is None:
        raise DataError(f"DefiLlama is not authoritative for {family}")
    return partial(parser, fetched_at=fetched_at)


def _fetch_non_bybit(
    provider: str,
    family: CryptoFamily,
    instrument: str,
    staging_root: Path,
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
    budget: RequestBudget | None = None,
) -> _FetchedAcquisition | _FetchedPagedAcquisition:
    base_value, quote_value = base.strip().upper(), quote.strip().upper()
    instrument_value = instrument.strip()
    if not base_value.isalnum() or not quote_value.isalnum() or not instrument_value:
        raise DataError("crypto acquisition identity is invalid")

    if provider == "ccxt:coinbase":
        return _fetch_coinbase_comparison(
            family,
            instrument,
            base=base,
            quote=quote,
            category=category,
            frequency=frequency,
            period=period,
            network=network,
            pool_address=pool_address,
            metrics=metrics,
            start=start,
            end=end,
            fetched_at=fetched_at,
        )

    if provider == "coingecko":
        return _fetch_coingecko(
            family,
            instrument,
            base=base,
            quote=quote,
            fetched_at=fetched_at,
        )

    if provider == "geckoterminal":
        return _fetch_geckoterminal(
            family,
            base=base,
            quote=quote,
            frequency=frequency,
            network=network,
            pool_address=pool_address,
            fetched_at=fetched_at,
        )

    if provider == "coinmetrics":
        return _fetch_coinmetrics(
            family,
            instrument,
            base=base,
            frequency=frequency,
            metrics=metrics,
            start=start,
            end=end,
            fetched_at=fetched_at,
        )

    if provider == "defillama":
        if family == "defi_tvl":
            return _fetch_defillama_chain_tvl(
                family, instrument, base=base, quote=quote, frequency=frequency
            )
        expected_frequency = "catalog_snapshot" if family == "yield_pools" else "1d"
        if frequency != expected_frequency:
            raise DataError(f"DefiLlama {family} requires frequency {expected_frequency}")
        return _fetch_defillama(family, instrument, fetched_at=fetched_at)

    if provider == "binance":
        return _fetch_binance(
            family,
            instrument,
            staging_root,
            base=base,
            quote=quote,
            category=category,
            frequency=frequency,
            period=period,
            start=start,
            end=end,
            fetched_at=fetched_at,
            budget=budget,
        )
    raise DataError(f"unsupported crypto acquisition provider {provider!r}")


_AcquiredIngest = tuple[CryptoQualityReportV1, dict[str, object], tuple[dict[str, object], ...]]
_BybitPages = tuple[tuple[bytes, tuple[tuple[str, str], ...], tuple[str, ...]], ...]


def _check_http_accounting(
    provider: str,
    http_attempt_hook: HttpAttemptHook | None,
    http_response_evidence: Callable[[CompleteHttpResponse], None] | None,
    http_error_response_evidence: Callable[[CompleteHttpResponse], None] | None,
    http_retry_429: bool,
) -> None:
    if (http_error_response_evidence is not None or http_retry_429) and (
        http_response_evidence is None or http_attempt_hook is None
    ):
        raise FixtureAccountingBlocked("BOUND_RESPONSE_EVIDENCE_REQUIRED")
    if http_response_evidence is not None and (provider != "bybit" or http_attempt_hook is None):
        raise FixtureAccountingBlocked("COMPLETE_RESPONSE_REQUIRES_BYBIT_HTTP_ACCOUNTING")
    if http_attempt_hook is not None and provider != "bybit":
        raise FixtureAccountingBlocked("HTTP_ACCOUNTING_ROUTE_UNSUPPORTED")


def _strict_request_budget(
    provider: str,
    dataset_family: CryptoFamily,
    *,
    category: str,
    frequency: str,
    period: str | None,
    start: str | None,
    end: str | None,
    max_requests: int | None,
    max_total_bytes: int | None,
) -> RequestBudget | None:
    if max_requests is None and max_total_bytes is None:
        return None
    if max_requests is None or max_total_bytes is None:
        raise DataError("strict acquisition requires both request and byte budgets")
    if not (
        provider == "binance"
        and dataset_family == "market_bars"
        and category == "spot"
        and frequency == "1d"
        and period is None
        and start is not None
        and end is not None
    ):
        raise DataError("strict budgets require bounded Binance spot daily REST bars")
    return RequestBudget(max_requests, max_total_bytes)


def _fetch_bybit_plan(
    dataset_family: CryptoFamily,
    instrument: str,
    *,
    base: str,
    quote: str,
    category: str,
    frequency: str,
    start: str | None,
    end: str | None,
    fetched_at: datetime,
    http_attempt_hook: HttpAttemptHook | None,
    http_response_evidence: Callable[[CompleteHttpResponse], None] | None,
    http_error_response_evidence: Callable[[CompleteHttpResponse], None] | None,
    http_retry_429: bool,
) -> tuple[_AcquisitionPlan, _BybitPages]:
    plan = _bybit_plan(
        dataset_family,
        instrument,
        base=base,
        quote=quote,
        category=category,
        frequency=frequency,
        start=start,
        end=end,
        fetched_at=fetched_at,
    )
    http_options: _BybitHttpOptions = {}
    if http_attempt_hook is not None:
        http_options["http_attempt_hook"] = http_attempt_hook
    if http_response_evidence is not None:
        http_options["http_response_evidence"] = http_response_evidence
    if http_error_response_evidence is not None:
        http_options["http_error_response_evidence"] = http_error_response_evidence
    if http_retry_429:
        http_options["http_retry_429"] = http_retry_429
    pages = _fetch_bybit_pages(
        plan,
        **http_options,
        follow_cursors=(
            start is not None or dataset_family in {"instrument_catalog", "option_instruments"}
        ),
    )
    return plan, pages


def _refresh_parser(
    plan: _AcquisitionPlan,
    fetched: _FetchedAcquisition | _FetchedPagedAcquisition | None,
    fetched_at: datetime,
) -> tuple[_AcquisitionPlan, _FetchedAcquisition | _FetchedPagedAcquisition | None]:
    if plan.parser_at is None:
        return plan, fetched
    plan = replace(plan, parser=plan.parser_at(fetched_at))
    if isinstance(fetched, _FetchedPagedAcquisition):
        fetched = replace(fetched, page_parsers=tuple(plan.parser for _ in fetched.pages))
    return plan, fetched


def _ingest_fetched_pages(
    store: CryptoBulkStore,
    plan: _AcquisitionPlan,
    fetched: _FetchedPagedAcquisition,
    fetched_at: datetime,
    correction_lineage: tuple[str, ...],
) -> _AcquiredIngest:
    result = ingest_provider_pages(
        store,
        dataset=plan.dataset,
        pages=fetched.pages,
        fetched_at=fetched_at,
        provider_schema=fetched.provider_schema,
        parser_version=fetched.parser_version,
        logical_name=fetched.logical_name,
        parser=plan.parser,
        page_parsers=fetched.page_parsers,
        upstream_checksums=fetched.upstream_checksums,
        combine_frames=fetched.combine_frames,
        observed_column=plan.observed_column,
        key_columns=plan.key_columns,
        availability_column=plan.availability_column,
        expected_cadence=(
            timedelta(seconds=fetched.expected_cadence_seconds)
            if fetched.expected_cadence_seconds is not None
            else None
        ),
        period_start_timestamps=fetched.period_start_timestamps,
        correction_lineage=correction_lineage,
        unexplained_revision=bool(correction_lineage),
    )
    return result.quality, result.normalized_manifest, result.raw_manifests


def _ingest_bybit_pages(
    store: CryptoBulkStore,
    plan: _AcquisitionPlan,
    dataset_family: CryptoFamily,
    pages: _BybitPages,
    fetched_at: datetime,
    correction_lineage: tuple[str, ...],
) -> _AcquiredIngest:
    result = ingest_provider_pages(
        store,
        dataset=plan.dataset,
        pages=pages,
        fetched_at=fetched_at,
        provider_schema="bybit-v5",
        parser_version="bybit-public-v1",
        logical_name=f"{dataset_family}.json",
        parser=plan.parser,
        observed_column=plan.observed_column,
        key_columns=plan.key_columns,
        availability_column=plan.availability_column,
        expected_cadence=(
            timedelta(seconds=plan.expected_cadence_seconds)
            if plan.expected_cadence_seconds is not None
            else None
        ),
        period_start_timestamps=plan.period_start_timestamps,
        correction_lineage=correction_lineage,
        unexplained_revision=bool(correction_lineage),
    )
    return result.quality, result.normalized_manifest, result.raw_manifests


def _ingest_single_payload(
    store: CryptoBulkStore,
    plan: _AcquisitionPlan,
    dataset_family: CryptoFamily,
    provider: str,
    pages: _BybitPages | None,
    fetched: _FetchedAcquisition | None,
    fetched_at: datetime,
    correction_lineage: tuple[str, ...],
) -> _AcquiredIngest:
    if provider == "bybit":
        assert pages is not None  # noqa: S101
        payload, request, pagination = pages[0]
        provider_schema = "bybit-v5"
        parser_version = "bybit-public-v1"
        logical_name = f"{dataset_family}.json"
        upstream_checksum = None
        expected_cadence_seconds = plan.expected_cadence_seconds
        period_start_timestamps = plan.period_start_timestamps
    else:
        assert fetched is not None  # noqa: S101
        payload = fetched.payload
        request = tuple((key, str(value)) for key, value in sorted(plan.params.items()))
        pagination = ()
        provider_schema = fetched.provider_schema
        parser_version = fetched.parser_version
        logical_name = fetched.logical_name
        upstream_checksum = fetched.upstream_checksum
        expected_cadence_seconds = fetched.expected_cadence_seconds
        period_start_timestamps = fetched.period_start_timestamps
    single_result = ingest_provider_payload(
        store,
        dataset=plan.dataset,
        payload=payload,
        request=request,
        fetched_at=fetched_at,
        provider_schema=provider_schema,
        parser_version=parser_version,
        logical_name=logical_name,
        parser=plan.parser,
        observed_column=plan.observed_column,
        key_columns=plan.key_columns,
        pagination=pagination,
        availability_column=plan.availability_column,
        upstream_checksum=upstream_checksum,
        expected_cadence=(
            timedelta(seconds=expected_cadence_seconds)
            if expected_cadence_seconds is not None
            else None
        ),
        period_start_timestamps=period_start_timestamps,
        correction_lineage=correction_lineage,
        unexplained_revision=bool(correction_lineage),
    )
    return (
        single_result.quality,
        single_result.normalized_manifest,
        (single_result.raw_manifest,),
    )


def _acquire_summary(
    provider: str,
    dataset_family: CryptoFamily,
    plan: _AcquisitionPlan,
    ingest: _AcquiredIngest,
) -> dict[str, object]:
    quality, normalized_manifest, raw_manifests = ingest
    if quality.state == "qualified":
        next_action = "Create or extend a frozen crypto snapshot."
    elif quality.state == "warning":
        next_action = "Review the quality warnings before selecting stronger evidence."
    else:
        next_action = "Review the quality blockers before using this dataset."
    return {
        "provider": provider,
        "family": dataset_family,
        "instrument": plan.dataset.instrument,
        "state": quality.state,
        "failures": list(quality.failures),
        "warnings": list(quality.warnings),
        "raw_manifest_id": raw_manifests[0]["manifest_id"],
        "raw_manifest_ids": [item["manifest_id"] for item in raw_manifests],
        "raw_page_count": len(raw_manifests),
        "normalized_manifest_id": normalized_manifest["manifest_id"],
        "artifact_sha256": normalized_manifest["artifact_sha256"],
        "next_action": next_action,
        "execution_authority": False,
    }


def _acquire_result(
    provider: str,
    family: str,
    instrument: str,
    base: str = typer.Option(..., help="exact base asset"),
    quote: str = typer.Option(..., help="exact quote asset; USD, USDT, and USDC stay distinct"),
    category: str = typer.Option("linear", help="spot, linear, inverse, or option market"),
    frequency: str = typer.Option("1h", help="provider-native bounded frequency"),
    period: str | None = typer.Option(None, help="Binance monthly archive period YYYY-MM"),
    network: str | None = typer.Option(None, help="reviewed GeckoTerminal network id"),
    pool_address: str | None = typer.Option(None, help="exact DEX pool address"),
    metrics: str | None = typer.Option(None, help="comma-separated reviewed Coin Metrics metrics"),
    start: str | None = typer.Option(None, help="provider-native bounded start time"),
    end: str | None = typer.Option(None, help="provider-native bounded end time"),
    max_requests: int | None = None,
    max_total_bytes: int | None = None,
    http_attempt_hook: HttpAttemptHook | None = None,
    http_response_evidence: Callable[[CompleteHttpResponse], None] | None = None,
    http_error_response_evidence: Callable[[CompleteHttpResponse], None] | None = None,
    http_retry_429: bool = False,
    store: CryptoBulkStore | None = None,
) -> dict[str, object]:
    """Acquire one bounded public provider page; this grants no research or order authority."""
    dataset_family = _family(family)
    fetched_at = _now()
    _check_http_accounting(
        provider,
        http_attempt_hook,
        http_response_evidence,
        http_error_response_evidence,
        http_retry_429,
    )
    try:
        budget = _strict_request_budget(
            provider,
            dataset_family,
            category=category,
            frequency=frequency,
            period=period,
            start=start,
            end=end,
            max_requests=max_requests,
            max_total_bytes=max_total_bytes,
        )
        store = store if store is not None else _bulk_store()
        store.verify_ready(required_bytes=0)
        pages: _BybitPages | None = None
        fetched: _FetchedAcquisition | _FetchedPagedAcquisition | None = None
        if provider == "bybit":
            plan, pages = _fetch_bybit_plan(
                dataset_family,
                instrument,
                base=base,
                quote=quote,
                category=category,
                frequency=frequency,
                start=start,
                end=end,
                fetched_at=fetched_at,
                http_attempt_hook=http_attempt_hook,
                http_response_evidence=http_response_evidence,
                http_error_response_evidence=http_error_response_evidence,
                http_retry_429=http_retry_429,
            )
        else:
            fetched = _fetch_non_bybit(
                provider,
                dataset_family,
                instrument,
                store.staging_root,
                base=base,
                quote=quote,
                category=category,
                frequency=frequency,
                period=period,
                network=network,
                pool_address=pool_address,
                metrics=metrics,
                start=start,
                end=end,
                fetched_at=fetched_at,
                budget=budget,
            )
            plan = fetched.plan
        fetched_at = _now()
        plan, fetched = _refresh_parser(plan, fetched, fetched_at)
        correction_lineage = _acquisition_correction_lineage(store, plan, fetched)
        if isinstance(fetched, _FetchedPagedAcquisition):
            ingest = _ingest_fetched_pages(store, plan, fetched, fetched_at, correction_lineage)
        elif provider == "bybit" and pages is not None and len(pages) > 1:
            ingest = _ingest_bybit_pages(
                store, plan, dataset_family, pages, fetched_at, correction_lineage
            )
        else:
            ingest = _ingest_single_payload(
                store,
                plan,
                dataset_family,
                provider,
                pages,
                fetched,
                fetched_at,
                correction_lineage,
            )
    except FixtureAccountingBlocked:
        raise
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    return _acquire_summary(provider, dataset_family, plan, ingest)


@_acquire_app.command("acquire")
def acquire(
    provider: str,
    family: str,
    instrument: str,
    base: str = typer.Option(..., help="exact base asset"),
    quote: str = typer.Option(..., help="exact quote asset; USD, USDT, and USDC stay distinct"),
    category: str = typer.Option("linear", help="spot, linear, inverse, or option market"),
    frequency: str = typer.Option("1h", help="provider-native bounded frequency"),
    period: str | None = typer.Option(None, help="Binance monthly archive period YYYY-MM"),
    network: str | None = typer.Option(None, help="reviewed GeckoTerminal network id"),
    pool_address: str | None = typer.Option(None, help="exact DEX pool address"),
    metrics: str | None = typer.Option(None, help="comma-separated reviewed Coin Metrics metrics"),
    start: str | None = typer.Option(None, help="provider-native bounded start time"),
    end: str | None = typer.Option(None, help="provider-native bounded end time"),
    max_requests: int | None = typer.Option(None, help="strict total HTTP attempt cap"),
    max_total_bytes: int | None = typer.Option(None, help="strict total response body byte cap"),
    json_out: bool = typer.Option(False, "--json", help="emit JSON"),
) -> None:
    """Acquire one bounded public provider page; this grants no research or order authority."""
    result = _acquire_result(
        provider,
        family,
        instrument,
        base=base,
        quote=quote,
        category=category,
        frequency=frequency,
        period=period,
        network=network,
        pool_address=pool_address,
        metrics=metrics,
        start=start,
        end=end,
        max_requests=max_requests,
        max_total_bytes=max_total_bytes,
    )
    _emit(result, json_out=json_out)


__all__ = ["crypto_data_app"]


def _backfill_acquire(
    provider: str,
    family: str,
    instrument: str,
    store_factory: Callable[[], CryptoBulkStore] | None = None,
    **window: object,
) -> dict[str, object]:
    """Call the acquisition path in-process with every unused typer default made explicit.

    ``_acquire_result``'s defaults are ``typer.Option`` sentinels when it is called as a plain
    function, and a sentinel is ``not None``.
    """
    try:
        return _acquire_result(
            provider,
            family,
            instrument,
            store=None if store_factory is None else store_factory(),
            network=None,
            pool_address=None,
            metrics=None,
            **window,  # type: ignore[arg-type]
        )
    except typer.BadParameter as exc:
        # The CLI path re-raises provider/data failures as usage errors; the backfill needs the
        # typed failure so one bad window is recorded and the run continues.
        raise DataError(str(exc)) from exc


@_backfill_app.command("backfill")
def backfill(
    provider: str,
    family: str,
    symbols: str = typer.Option(..., help="comma-separated provider symbols, e.g. BTCUSDT,ETHUSDT"),
    quote: str = typer.Option(..., help="exact quote asset shared by every symbol"),
    start: str = typer.Option(..., help="first session YYYY-MM-DD (inclusive)"),
    end: str = typer.Option(..., help="last bound YYYY-MM-DD (exclusive; clamped below now)"),
    category: str = typer.Option("linear", help="spot, linear, or inverse market"),
    frequency: str = typer.Option("1h", help="provider-native bounded frequency"),
    ledger: str = typer.Option(..., help="ledger name under data_dir/crypto/backfill/"),
    dry_run: bool = typer.Option(False, "--dry-run", help="plan and count windows only"),
    max_verify_artifact_bytes: int | None = typer.Option(
        None,
        min=1,
        help="resume artifact hashing byte cap only; excludes metadata and HTTP",
    ),
    json_out: bool = typer.Option(False, "--json", help="emit JSON"),
) -> None:
    """Run many bounded `acquire` pages over symbols x windows, resumably; grants no authority."""
    from alpha_cli._crypto_backfill import BackfillWindow, run_backfill, unpublished_binance_periods
    from alpha_cli._crypto_backfill_evidence import verify_completed_window
    from alpha_cli._crypto_backfill_state import CommandStore
    from alpha_data.crypto.verification import ArtifactVerificationBudget

    command_store = CommandStore(_bulk_store)
    verification_budget = None
    if max_verify_artifact_bytes is not None:
        verification_budget = ArtifactVerificationBudget(max_verify_artifact_bytes)

    def verify_completed(symbol: str, window: BackfillWindow, entry: Mapping[str, object]) -> None:
        verify_completed_window(
            command_store.get(),
            symbol,
            window,
            entry,
            provider=provider,
            family=_family(family),
            category=category,
            frequency=frequency,
            quote=quote,
            now=_now(),
            budget=verification_budget,
        )

    try:
        start_date, end_date = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError as exc:
        raise typer.BadParameter("backfill --start/--end must be YYYY-MM-DD") from exc
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", ledger):
        raise typer.BadParameter("ledger name must be a short filesystem-safe token")
    symbol_list = [item.strip() for item in symbols.split(",") if item.strip()]
    if not symbol_list:
        raise typer.BadParameter("backfill needs at least one symbol")
    ledger_path = AlphaSettings().data_dir / "crypto" / "backfill" / f"{ledger}.json"
    try:
        summary = run_backfill(
            provider=provider,
            family=_family(family),
            symbols=symbol_list,
            quote=quote,
            category=category,
            frequency=frequency,
            start=start_date,
            end=end_date,
            ledger_path=ledger_path,
            acquire=partial(_backfill_acquire, store_factory=command_store.get),
            now=(started := _now()),
            dry_run=dry_run,
            log=None if json_out else lambda line: typer.echo(line, err=True),
            verify_completed=verify_completed,
        )
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    summary.update(
        not_published_yet=sorted(
            set(unpublished_binance_periods(start_date, end_date, started))
            | set(cast(list[str], summary["awaiting_publication"]))
        )
        if provider == "binance"
        else [],
        verification_artifact_byte_limit=max_verify_artifact_bytes,
        verification_artifact_bytes_reserved=None
        if verification_budget is None
        else verification_budget.reserved_bytes,
        verification_artifact_bytes_read=None
        if verification_budget is None
        else verification_budget.bytes_read,
    )
    _emit(summary, json_out=json_out)
    if summary["failed"]:
        raise typer.Exit(code=1)


@_backfill_app.command("backfill-status")
def backfill_status(
    provider: str,
    family: str,
    symbols: str = typer.Option(..., help="exact comma-separated provider symbols"),
    quote: str = typer.Option(..., help="exact quote asset"),
    start: str = typer.Option(..., help="requested first session YYYY-MM-DD"),
    end: str = typer.Option(..., help="requested exclusive end YYYY-MM-DD"),
    ledger: str = typer.Option(..., help="existing ledger name under data_dir/crypto/backfill/"),
    max_ledger_bytes: int = typer.Option(..., min=1, help="maximum progress bytes per read"),
    max_windows: int = typer.Option(..., min=1, help="maximum plan and split-node visits"),
    max_verify_artifact_bytes: int = typer.Option(..., min=1, help="artifact hashing bytes only"),
    max_verify_metadata_bytes: int = typer.Option(
        DEFAULT_METADATA_READ_BYTES,
        min=1,
        help="total manifest/retirement JSON bytes (inspection only)",
    ),
    category: str = typer.Option("linear", help="exact spot, linear or inverse category"),
    frequency: str = typer.Option("1h", help="requested native frequency"),
    json_out: bool = typer.Option(False, "--json", help="emit structured inspection receipt"),
) -> None:
    """Inspect retained progress/evidence without writes or provider calls; grants no authority."""
    from alpha_cli._crypto_backfill import unpublished_binance_periods
    from alpha_cli._crypto_backfill_inspection import inspect_backfill

    try:
        start_date, end_date = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError as exc:
        raise typer.BadParameter("backfill-status --start/--end must be YYYY-MM-DD") from exc
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", ledger):
        raise typer.BadParameter("ledger name must be a short filesystem-safe token")
    summary = inspect_backfill(
        provider=provider,
        family=_family(family),
        symbols=[symbol.strip() for symbol in symbols.split(",") if symbol.strip()],
        quote=quote,
        category=category,
        frequency=frequency,
        start=start_date,
        end=end_date,
        ledger_path=AlphaSettings().data_dir / "crypto" / "backfill" / f"{ledger}.json",
        now=(started := _now()),
        max_ledger_bytes=max_ledger_bytes,
        max_windows=max_windows,
        max_verify_artifact_bytes=max_verify_artifact_bytes,
        max_verify_metadata_bytes=max_verify_metadata_bytes,
        load_store=_bulk_store,
    )
    summary["not_published_yet"] = (
        list(unpublished_binance_periods(start_date, end_date, started))
        if provider == "binance"
        else []
    )
    _emit(summary, json_out=json_out)
    if summary["inspection_state"] != "complete":
        raise typer.Exit(code=1)


crypto_data_app.add_typer(catalog_app)
crypto_data_app.add_typer(storage_app)
crypto_data_app.add_typer(_acquire_app)
crypto_data_app.add_typer(quality_app)
crypto_data_app.add_typer(feature_app)
crypto_data_app.add_typer(snapshot_app)
crypto_data_app.add_typer(_backfill_app)
