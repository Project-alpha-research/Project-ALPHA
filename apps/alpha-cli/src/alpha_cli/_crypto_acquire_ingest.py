"""The acquisition path's ingest step: hand fetched bytes to the store and summarise the result."""

from __future__ import annotations

from datetime import datetime, timedelta

from alpha_cli._crypto_acquisition import (
    AcquisitionPlan as _AcquisitionPlan,
)
from alpha_cli._crypto_fetch_result import _FetchedAcquisition, _FetchedPagedAcquisition
from alpha_data.crypto.contracts import CryptoFamily, CryptoQualityReportV1
from alpha_data.crypto.ingestion import ingest_provider_pages, ingest_provider_payload
from alpha_data.crypto.storage import CryptoBulkStore

_AcquiredIngest = tuple[CryptoQualityReportV1, dict[str, object], tuple[dict[str, object], ...]]
_BybitPages = tuple[tuple[bytes, tuple[tuple[str, str], ...], tuple[str, ...]], ...]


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
