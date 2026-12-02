"""Governed crypto-data asset-master and snapshot commands."""

from __future__ import annotations

from typing import Annotated, Final, cast

import typer

from alpha_cli._crypto_asset_master_sources import (
    builtin_asset_master,
    verify_asset_master_sources,
)
from alpha_cli._crypto_bulk_access import _asset_master_root, _bulk_store
from alpha_cli._crypto_cli_io import _emit, _family
from alpha_cli._crypto_snapshot_files import (
    _qualified_normalized_frame,
    _read_asset_master,
    _verified_asset_master,
    _verified_snapshot,
    _write_asset_master,
    _write_snapshot,
)
from alpha_cli._crypto_snapshot_members import (
    resolve_creation_members,
)
from alpha_core import DataError
from alpha_data.crypto.asset_master import (
    REVIEWED_NATIVE_LABELS,
    REVIEWED_NATIVE_V1,
    AssetMaster,
    build_cross_provider_asset_master,
)
from alpha_data.crypto.contracts import CryptoSnapshotV1
from alpha_data.crypto.research import (
    CryptoResearchPurpose,
)

snapshot_app = typer.Typer()

_DEFAULT_BINANCE_HOURLY_SCOPES: Final = (
    ("spot", "USDT"),
    ("linear", "USDT"),
    ("inverse", "USD"),
)


@snapshot_app.command("asset-master-create")
def asset_master_create(
    coingecko_manifest_id: Annotated[
        str, typer.Option("--coingecko-manifest-id", help="qualified asset_metadata manifest")
    ],
    geckoterminal_manifest_ids: Annotated[
        list[str],
        typer.Option("--geckoterminal-manifest-id", help="qualified DEX pool catalog manifest"),
    ],
    json_out: bool = typer.Option(False, "--json", help="emit JSON"),
) -> None:
    """Freeze exact cross-provider contract identities; ticker joins remain prohibited."""
    if not geckoterminal_manifest_ids or len(set(geckoterminal_manifest_ids)) != len(
        geckoterminal_manifest_ids
    ):
        raise typer.BadParameter("--geckoterminal-manifest-id must contain unique pool catalogs")
    try:
        store = _bulk_store()
        store.verify_ready(required_bytes=0)
        with store.admission_lock():
            coingecko, quality_report = _qualified_normalized_frame(
                store, coingecko_manifest_id, family="asset_metadata", instrument="all"
            )
            pools = tuple(
                _qualified_normalized_frame(store, manifest_id, family="dex_pools")[0]
                for manifest_id in geckoterminal_manifest_ids
            )
            if quality_report.observed_end is None:
                raise DataError("CoinGecko asset catalog has no observation time")
            master = build_cross_provider_asset_master(
                coingecko_catalog=coingecko,
                geckoterminal_pools=pools,
                observed_at=quality_report.observed_end,
                source_manifest_ids=(coingecko_manifest_id, *geckoterminal_manifest_ids),
            )
            verify_asset_master_sources(store, master)
            _write_asset_master(master)
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(
        {
            "asset_master_version": master.version,
            "identity_count": len(master.identities),
            "contract_identity_count": sum(
                not identity.native_asset for identity in master.identities
            ),
            "source_manifest_ids": list(master.source_manifest_ids),
            "ticker_join_allowed": False,
            "state": "frozen",
            "next_action": "Use this exact asset-master version when freezing a snapshot.",
        },
        json_out=json_out,
    )


@snapshot_app.command("asset-master-verify")
def asset_master_verify(
    version: str,
    json_out: bool = typer.Option(False, "--json", help="emit JSON"),
) -> None:
    """Rederive a frozen asset master's content identity before snapshot use."""
    try:
        master = builtin_asset_master(version) or _verified_asset_master(_bulk_store(), version)
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(
        {
            "asset_master_version": master.version,
            "identity_count": len(master.identities),
            "contract_identity_count": sum(
                not identity.native_asset for identity in master.identities
            ),
            "source_manifest_ids": list(master.source_manifest_ids),
            "ticker_join_allowed": False,
            "state": "verified",
            "next_action": "Freeze a snapshot bound to this exact asset-master version.",
        },
        json_out=json_out,
    )


@snapshot_app.command("asset-masters")
def asset_masters(json_out: bool = typer.Option(False, "--json", help="emit JSON")) -> None:
    """List verified asset masters without exposing internal paths or requiring opaque input."""
    try:
        items: list[dict[str, object]] = [
            {
                "asset_master_version": label,
                "identity_count": len(AssetMaster.with_reviewed_native_assets(label).identities),
                "contract_identity_count": 0,
                "builtin": True,
                "state": "verified",
            }
            for label in REVIEWED_NATIVE_LABELS
        ]
        if _asset_master_root().exists():
            for path in sorted(_asset_master_root().glob("*.json")):
                master = _read_asset_master(path.stem)
                items.append(
                    {
                        "asset_master_version": master.version,
                        "identity_count": len(master.identities),
                        "contract_identity_count": sum(
                            not identity.native_asset for identity in master.identities
                        ),
                        "builtin": False,
                        "state": "verified",
                    }
                )
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(
        {
            "items": items,
            "count": len(items),
            "ticker_join_allowed": False,
            "next_action": (
                "Select a contract-capable asset master when freezing contract data."
                if len(items) > 1
                else "Acquire CoinGecko metadata and a DEX pool catalog to map contract assets."
            ),
        },
        json_out=json_out,
    )


@snapshot_app.command("snapshot-create")
def snapshot_create(
    manifest_ids: Annotated[
        list[str], typer.Option("--manifest-id", help="normalized manifest id")
    ],
    asset_master_version: str = typer.Option(
        REVIEWED_NATIVE_V1, help="exact frozen asset-master version"
    ),
    json_out: bool = typer.Option(False, "--json", help="emit JSON"),
) -> None:
    """Freeze qualified membership in canonical order; the id is independent of option order."""
    if not manifest_ids or len(set(manifest_ids)) != len(manifest_ids):
        raise typer.BadParameter("--manifest-id must contain unique normalized manifests")
    try:
        store = _bulk_store()
        with store.admission_lock():
            if asset_master_version not in REVIEWED_NATIVE_LABELS:
                _verified_asset_master(store, asset_master_version)
            resolved = resolve_creation_members(store, manifest_ids)
            snapshot = CryptoSnapshotV1.create(
                members=tuple(member for member, _ in resolved),
                asset_master_version=asset_master_version,
                qualification_versions=tuple(
                    sorted({quality.method_version for _, quality in resolved})
                ),
            )
            _write_snapshot(snapshot)
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(
        {
            "snapshot_id": snapshot.snapshot_id,
            "member_count": len(snapshot.members),
            "families": sorted({member.dataset.family for member in snapshot.members}),
            "providers": sorted({member.dataset.provider for member in snapshot.members}),
            "asset_master_version": snapshot.asset_master_version,
            "state": "frozen",
            "next_action": "Verify the snapshot for the exact research purpose.",
            "execution_authority": False,
        },
        json_out=json_out,
    )


@snapshot_app.command("snapshot-verify")
def snapshot_verify(
    snapshot_id: str,
    required_families: Annotated[
        list[str] | None,
        typer.Option("--required-family", help="family required by the research contract"),
    ] = None,
    purpose: str = typer.Option("research", help="research, validation, or execution_price"),
    json_out: bool = typer.Option(False, "--json", help="emit JSON"),
) -> None:
    """Reverify every external byte and current qualification before research binding."""
    if purpose not in {"research", "validation", "execution_price"}:
        raise typer.BadParameter("--purpose must be research, validation, or execution_price")
    try:
        required = tuple(_family(family) for family in (required_families or []))
        snapshot, _, projection = _verified_snapshot(
            snapshot_id,
            required_families=required,
            purpose=cast(CryptoResearchPurpose, purpose),
        )
    except (DataError, typer.BadParameter) as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(
        {
            "snapshot_id": snapshot.snapshot_id,
            "eligible": projection.eligible,
            "purpose": projection.purpose,
            "qualified_families": list(projection.qualified_families),
            "supplemental_families": list(projection.supplemental_families),
            "blockers": list(projection.blockers),
            "next_action": (
                "Bind this snapshot to the exact research proposal."
                if projection.eligible
                else "Resolve every blocker and create a new snapshot; never edit this one."
            ),
            "execution_authority": False,
        },
        json_out=json_out,
    )
