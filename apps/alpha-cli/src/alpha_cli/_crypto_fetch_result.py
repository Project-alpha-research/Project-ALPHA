"""What one provider fetch hands back, and the checks and lineage that go with it."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import polars as pl

from alpha_cli._crypto_acquisition import (
    AcquisitionPlan as _AcquisitionPlan,
)
from alpha_core import DataError
from alpha_data.crypto.contracts import CryptoDatasetIdentityV1
from alpha_data.crypto.storage import CryptoBulkStore


@dataclass(frozen=True)
class _FetchedAcquisition:
    plan: _AcquisitionPlan
    payload: bytes
    provider_schema: str
    parser_version: str
    logical_name: str
    upstream_checksum: str | None = None
    expected_cadence_seconds: int | None = None
    period_start_timestamps: bool = False


@dataclass(frozen=True)
class _FetchedPagedAcquisition:
    plan: _AcquisitionPlan
    pages: tuple[tuple[bytes, tuple[tuple[str, str], ...], tuple[str, ...]], ...]
    page_parsers: tuple[Callable[[bytes], pl.DataFrame], ...]
    upstream_checksums: tuple[str | None, ...]
    combine_frames: Callable[[tuple[pl.DataFrame, ...]], pl.DataFrame] | None
    provider_schema: str
    parser_version: str
    logical_name: str
    expected_cadence_seconds: int | None = None
    period_start_timestamps: bool = False


def _require_observations_in_range(
    frame: pl.DataFrame,
    *,
    column: str,
    start_ms: int,
    end_ms: int,
    provider: str,
) -> None:
    if frame.is_empty():
        raise DataError(f"{provider} returned no observations for the exact requested range")
    if column not in frame.columns:
        raise DataError(f"{provider} response has no requested-range timestamp")
    first = frame[column].min()
    last = frame[column].max()
    if not isinstance(first, datetime) or not isinstance(last, datetime):
        raise DataError(f"{provider} requested-range timestamp is invalid")
    first_ms = int(first.timestamp() * 1_000)
    last_ms = int(last.timestamp() * 1_000)
    if first_ms < start_ms or last_ms > end_ms:
        raise DataError(f"{provider} returned observations outside the exact requested range")


def _stable_resource_revision_lineage(
    store: CryptoBulkStore,
    *,
    dataset: CryptoDatasetIdentityV1,
    request: tuple[tuple[str, str], ...],
    response_sha256: str,
) -> tuple[str, ...]:
    """Keep revision detection scoped to the exact provider resource.

    The command's store owns discovery; matching raw artifacts still fully verify.
    """
    return store.stable_resource_revision_lineage(
        dataset=dataset, request=request, response_sha256=response_sha256
    )


def _acquisition_correction_lineage(
    store: CryptoBulkStore,
    plan: _AcquisitionPlan,
    fetched: _FetchedAcquisition | _FetchedPagedAcquisition | None,
) -> tuple[str, ...]:
    if isinstance(fetched, _FetchedPagedAcquisition):
        if not fetched.upstream_checksums or fetched.upstream_checksums[0] is None:
            return ()
        archive_payload, archive_request, _ = fetched.pages[0]
        return _stable_resource_revision_lineage(
            store,
            dataset=plan.dataset,
            request=archive_request,
            response_sha256=hashlib.sha256(archive_payload).hexdigest(),
        )
    if (
        isinstance(fetched, _FetchedAcquisition)
        and fetched.plan.dataset.provider == "binance"
        and fetched.upstream_checksum is not None
    ):
        archive_request = tuple((key, str(value)) for key, value in sorted(plan.params.items()))
        return _stable_resource_revision_lineage(
            store,
            dataset=plan.dataset,
            request=archive_request,
            response_sha256=hashlib.sha256(fetched.payload).hexdigest(),
        )
    return ()
