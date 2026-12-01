"""Immutable crypto snapshot and asset-master files, and their reverification."""

from __future__ import annotations

import io
import json
import re
from typing import Final

import polars as pl

from alpha_cli._crypto_asset_master_sources import verify_asset_master_sources
from alpha_cli._crypto_bulk_access import _asset_master_root, _bulk_store, _snapshot_root
from alpha_cli._crypto_persistence import write_immutable_json
from alpha_cli._crypto_snapshot_members import check_dataset_ranges, resolve_member
from alpha_core import DataError
from alpha_data.crypto.asset_master import REVIEWED_NATIVE_LABELS, AssetMaster
from alpha_data.crypto.contracts import (
    FAMILY_AUTHORITIES,
    CryptoDatasetIdentityV1,
    CryptoFamily,
    CryptoQualityReportV1,
    CryptoSnapshotV1,
)
from alpha_data.crypto.research import (
    CryptoResearchEligibilityV1,
    CryptoResearchPurpose,
    assess_crypto_snapshot,
)
from alpha_data.crypto.storage import CryptoBulkStore

_SHA256: Final = re.compile(r"^[0-9a-f]{64}$")


def _write_asset_master(master: AssetMaster) -> None:
    root = _asset_master_root()
    root.mkdir(parents=True, exist_ok=True)
    write_immutable_json(
        root / f"{master.version}.json",
        master.to_dict(),
        collision="crypto asset-master identity collision",
    )


def _read_asset_master(version: str) -> AssetMaster:
    if _SHA256.fullmatch(version) is None:
        raise DataError("crypto asset-master version is invalid")
    try:
        raw = json.loads((_asset_master_root() / f"{version}.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DataError("crypto asset-master is unavailable or corrupt") from exc
    master = AssetMaster.from_dict(raw)
    if master.version != version:
        raise DataError("crypto asset-master file identity does not match its requested version")
    return master


def _verified_asset_master(store: CryptoBulkStore, version: str) -> AssetMaster:
    master = _read_asset_master(version)
    verify_asset_master_sources(store, master)
    return master


def _write_snapshot(snapshot: CryptoSnapshotV1) -> None:
    root = _snapshot_root()
    root.mkdir(parents=True, exist_ok=True)
    write_immutable_json(
        root / f"{snapshot.snapshot_id}.json",
        snapshot.to_dict(),
        collision="crypto snapshot identity collision",
    )


def _read_snapshot(snapshot_id: str) -> CryptoSnapshotV1:
    if _SHA256.fullmatch(snapshot_id) is None:
        raise DataError("crypto snapshot id is invalid")
    root = _snapshot_root()
    path = root / f"{snapshot_id}.json"
    if path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
        raise DataError("crypto snapshot path is unsafe")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DataError("crypto snapshot is unavailable or corrupt") from exc
    snapshot = CryptoSnapshotV1.from_dict(raw)
    if snapshot.snapshot_id != snapshot_id:
        raise DataError("crypto snapshot file identity does not match its requested id")
    return snapshot


def _verify_snapshot_members(
    snapshot_id: str,
    *,
    required_families: tuple[CryptoFamily, ...],
    purpose: CryptoResearchPurpose,
) -> tuple[CryptoSnapshotV1, dict[str, CryptoQualityReportV1], CryptoResearchEligibilityV1]:
    """Reverify one snapshot's bytes and identity."""
    snapshot = _read_snapshot(snapshot_id)
    store = _bulk_store()
    if snapshot.asset_master_version not in REVIEWED_NATIVE_LABELS:
        master = _verified_asset_master(store, snapshot.asset_master_version)
        if master.version != snapshot.asset_master_version:
            raise DataError("crypto snapshot asset-master identity is mismatched")
    retained = store.inventory()
    raw_by_id = {str(manifest["manifest_id"]): manifest for manifest in retained}
    reports: dict[str, CryptoQualityReportV1] = {}
    for member in snapshot.members:
        manifest = resolve_member(member, retained, raw_by_id)
        reports[member.artifact_sha256] = CryptoQualityReportV1.from_dict(manifest.get("quality"))
    check_dataset_ranges((member, reports[member.artifact_sha256]) for member in snapshot.members)
    projection = assess_crypto_snapshot(
        snapshot,
        quality_reports=reports,
        required_families=required_families,
        purpose=purpose,
    )
    return snapshot, reports, projection


def _verified_snapshot(
    snapshot_id: str,
    *,
    required_families: tuple[CryptoFamily, ...],
    purpose: CryptoResearchPurpose,
) -> tuple[CryptoSnapshotV1, dict[str, CryptoQualityReportV1], CryptoResearchEligibilityV1]:
    return _verify_snapshot_members(
        snapshot_id, required_families=required_families, purpose=purpose
    )


def _snapshot_asset_master(snapshot: CryptoSnapshotV1) -> AssetMaster:
    return (
        AssetMaster.with_reviewed_native_assets(snapshot.asset_master_version)
        if snapshot.asset_master_version in REVIEWED_NATIVE_LABELS
        else _verified_asset_master(_bulk_store(), snapshot.asset_master_version)
    )


def _integrity_verified_snapshot(snapshot_id: str) -> tuple[CryptoSnapshotV1, bool]:
    """Verify historical bytes and identity; report whether the snapshot is research-eligible."""
    snapshot, _, projection = _verify_snapshot_members(
        snapshot_id, required_families=(), purpose="research"
    )
    return snapshot, projection.eligible


def _qualified_normalized_frame(
    store: CryptoBulkStore,
    manifest_id: str,
    *,
    family: CryptoFamily,
    instrument: str | None = None,
) -> tuple[pl.DataFrame, CryptoQualityReportV1]:
    store.require_active(manifest_id)
    manifest, payload = store.read_verified_normalized(manifest_id, max_bytes=32 * 1024 * 1024)
    if manifest.get("artifact_kind") != "normalized":
        raise DataError("crypto asset-master sources must be normalized artifacts")
    dataset = CryptoDatasetIdentityV1.from_dict(manifest.get("dataset"))
    quality_report = CryptoQualityReportV1.from_dict(manifest.get("quality"))
    if (
        dataset.family != family
        or dataset.provider != FAMILY_AUTHORITIES[family]
        or (instrument is not None and dataset.instrument != instrument)
    ):
        raise DataError(f"crypto asset-master source is not authoritative {family}")
    if quality_report.state != "qualified":
        raise DataError("crypto asset-master sources must be mechanically qualified")
    artifact_key = manifest.get("artifact_key")
    if not isinstance(artifact_key, str):
        raise DataError("crypto asset-master source artifact key is invalid")
    try:
        frame = pl.read_parquet(io.BytesIO(payload))
    except (OSError, pl.exceptions.PolarsError) as exc:
        raise DataError("crypto asset-master source artifact is unreadable") from exc
    return frame, quality_report
