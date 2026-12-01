"""Configured crypto bulk store and the snapshot and asset-master roots under data_dir."""

from __future__ import annotations

from pathlib import Path

from alpha_core import DataError
from alpha_core.config import AlphaSettings
from alpha_data.crypto.storage import CryptoBulkStore


class BulkVolumeUnconfigured(DataError):
    """No external volume is configured at all.

    Distinct from every other bulk-volume failure (unmounted, wrong UUID, not
    writable), which mean something is *wrong* and must fail loud. Nothing is
    configured means there is simply nothing to describe, so the read-only
    projections answer honestly and empty — the way ``storage`` already does.
    """


def _bulk_store() -> CryptoBulkStore:
    from alpha_cli.crypto_bulk_store import configured_crypto_bulk_store

    settings = AlphaSettings()
    if (
        not settings.bulk_volume_uuid
        and settings.bulk_storage_backend == "macos_volume_uuid"
        and not (settings.data_dir / "crypto" / "storage-config.json").exists()
    ):
        raise BulkVolumeUnconfigured("crypto bulk volume UUID is not configured")
    return configured_crypto_bulk_store(settings)


def _snapshot_root() -> Path:
    return AlphaSettings().data_dir / "crypto" / "snapshots"


def _asset_master_root() -> Path:
    return AlphaSettings().data_dir / "crypto" / "asset-masters"
