"""Governed crypto-data storage commands: identity, inventory, verification and cache cleaning."""

from __future__ import annotations

import typer

from alpha_cli._crypto_bulk_access import (
    BulkVolumeUnconfigured,
    _asset_master_root,
    _bulk_store,
    _snapshot_root,
)
from alpha_cli._crypto_cli_io import _emit
from alpha_cli._crypto_snapshot_files import _integrity_verified_snapshot, _read_asset_master
from alpha_core import DataError
from alpha_core.config import AlphaSettings

storage_app = typer.Typer()


def _storage_blocker(message: str) -> str:
    if "free-space reserve" in message:
        return "bulk_storage_reserve_blocked"
    if "disposable" in message:
        return "bulk_cloud_root_disposable"
    if "cloud bulk root" in message and ("identity" in message or "symlink" in message):
        return "bulk_cloud_root_identity_mismatch"
    if "configuration" in message or "cannot also configure" in message:
        return "bulk_storage_configuration_invalid"
    if "not mounted" in message:
        return "bulk_volume_not_mounted"
    if "UUID" in message:
        return "bulk_volume_uuid_mismatch"
    if "reserve" in message:
        return "bulk_storage_reserve_blocked"
    if "writable" in message:
        return "bulk_volume_not_writable"
    return "bulk_storage_verification_failed"


@storage_app.command("storage")
def storage(
    json_out: bool = typer.Option(False, "--json", help="emit JSON"),
    metadata_only: bool = typer.Option(
        False, "--metadata-only", help="mounted identity and metadata only"
    ),
) -> None:
    """Verify the configured bulk identity and inventory without probing providers."""
    from alpha_cli.crypto_bulk_store import ConfiguredCryptoBulkStore

    settings = AlphaSettings()
    label = settings.bulk_data_dir.name or "bulk"
    backend = settings.bulk_storage_backend
    try:
        store = _bulk_store()
        label = store.bulk_root.name or "bulk"
        backend = "cloud_root_identity" if store.cloud_root_identity else "macos_volume_uuid"
        capacity = (
            store.verify_readable() if metadata_only else store.verify_ready(required_bytes=0)
        )
        inventory = store.metadata_inventory() if metadata_only else store.inventory()
        advisory = (
            store.low_space_advisory(capacity)
            if isinstance(store, ConfiguredCryptoBulkStore)
            else None
        )
    except BulkVolumeUnconfigured:
        _emit(
            {
                "state": "blocked",
                "blocker": "bulk_volume_uuid_not_configured",
                "identity_backend": backend,
                "bulk_root_label": label,
                "manifest_count": 0,
                "cache_bytes": 0,
                "next_action": "Configure a reviewed Mac volume or an explicit durable cloud root.",
            },
            json_out=json_out,
        )
        return
    except DataError as exc:
        if "cloud control_root" in str(exc):
            backend = "cloud_root_identity"
        blocker = _storage_blocker(str(exc))
        _emit(
            {
                "state": "blocked",
                "blocker": blocker,
                "identity_backend": backend,
                "bulk_root_label": label,
                "manifest_count": 0,
                "cache_bytes": 0,
                "next_action": (
                    "REFUSED: free space is below the configured reserve. " + str(exc)
                    if blocker == "bulk_storage_reserve_blocked"
                    else "Resolve the configured storage identity or capacity, then recheck."
                ),
            },
            json_out=json_out,
        )
        return
    _emit(
        {
            "state": "ready",
            "identity_backend": backend,
            "verification": "metadata_only" if metadata_only else "artifact_verified",
            "blocker": None,
            "bulk_root_label": label,
            "free_bytes": capacity.free_bytes,
            "total_bytes": capacity.total_bytes,
            "reserve_fraction": store.reserve_fraction,
            "minimum_free_bytes": store.minimum_free_bytes,
            "manifest_count": len(inventory),
            "cache_bytes": store.cache_size(),
            "next_action": (advisory + " " if advisory else "")
            + (
                "Mounted identity and discovery metadata checked; "
                "run storage-verify for an artifact audit."
                if metadata_only
                else "Estimate one bounded dataset acquisition."
            ),
        },
        json_out=json_out,
    )


@storage_app.command("storage-inventory")
def storage_inventory(json_out: bool = typer.Option(False, "--json", help="emit JSON")) -> None:
    """Inventory immutable artifacts and removable cache without exposing private paths."""
    try:
        store = _bulk_store()
    except BulkVolumeUnconfigured:
        _emit(
            {
                "manifest_count": 0,
                "snapshot_count": 0,
                "counts_by_kind": {},
                "bytes_by_kind": {},
                "cache_bytes": 0,
                "staging_count": 0,
                "private_paths_exposed": False,
                "next_action": "Configure the reviewed Expansion volume UUID.",
            },
            json_out=json_out,
        )
        return
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    try:
        store.verify_ready(required_bytes=0)
        inventory = store.inventory(include_retired=True)
        counts: dict[str, int] = {}
        artifact_bytes: dict[str, int] = {}
        for manifest in inventory:
            kind = str(manifest.get("artifact_kind", "unknown"))
            counts[kind] = counts.get(kind, 0) + 1
            size = manifest.get("artifact_bytes")
            if not isinstance(size, int) or isinstance(size, bool):
                raise DataError("crypto manifest artifact size is invalid")
            artifact_bytes[kind] = artifact_bytes.get(kind, 0) + size
        snapshots = (
            tuple(sorted(_snapshot_root().glob("*.json"))) if _snapshot_root().exists() else ()
        )
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(
        {
            "manifest_count": len(inventory),
            "snapshot_count": len(snapshots),
            "counts_by_kind": counts,
            "bytes_by_kind": artifact_bytes,
            "cache_bytes": store.cache_size(),
            "staging_count": len(tuple(store.staging_root.rglob("staging.json")))
            + len(tuple(store.staging_root.rglob("download.json"))),
            "private_paths_exposed": False,
            "next_action": "Run storage-verify before relying on frozen snapshots.",
        },
        json_out=json_out,
    )


@storage_app.command("storage-verify")
def storage_verify(json_out: bool = typer.Option(False, "--json", help="emit JSON")) -> None:
    """Re-hash every manifest artifact and rederive every frozen snapshot membership."""
    try:
        store = _bulk_store()
        store.verify_ready(required_bytes=0)
        inventory = store.inventory(include_retired=True)
        snapshot_count = 0
        eligible_count = 0
        asset_master_count = 0
        if _asset_master_root().exists():
            for path in sorted(_asset_master_root().glob("*.json")):
                master = _read_asset_master(path.stem)
                if master.version != path.stem:
                    raise DataError("crypto asset-master filename identity is mismatched")
                asset_master_count += 1
        if _snapshot_root().exists():
            for path in sorted(_snapshot_root().glob("*.json")):
                snapshot, eligible = _integrity_verified_snapshot(path.stem)
                snapshot_count += 1
                eligible_count += int(eligible and snapshot.snapshot_id == path.stem)
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(
        {
            "state": "verified",
            "manifest_count": len(inventory),
            "snapshot_count": snapshot_count,
            "research_eligible_snapshot_count": eligible_count,
            "asset_master_count": asset_master_count,
            "cache_bytes": store.cache_size(),
            "private_paths_exposed": False,
            "next_action": "Continue with one bounded acquisition or exact snapshot selection.",
        },
        json_out=json_out,
    )


@storage_app.command("cache-clean")
def cache_clean(
    confirm: bool = typer.Option(False, "--confirm", help="confirm disposable cache deletion"),
    json_out: bool = typer.Option(False, "--json", help="emit JSON"),
) -> None:
    """Delete only the explicitly disposable external cache; immutable data is untouched."""
    if not confirm:
        raise typer.BadParameter("--confirm is required to delete the removable cache")
    try:
        store = _bulk_store()
        store.verify_ready(required_bytes=0)
        removed = store.clean_cache()
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(
        {
            "state": "cleaned",
            "removed_bytes": removed,
            "immutable_artifacts_removed": 0,
            "private_paths_exposed": False,
            "next_action": "Run storage-inventory to confirm current capacity.",
        },
        json_out=json_out,
    )
