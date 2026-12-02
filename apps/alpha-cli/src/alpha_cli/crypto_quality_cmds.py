"""Governed crypto-data coverage and quality commands."""

from __future__ import annotations

from datetime import datetime

import typer

from alpha_cli._crypto_acquisition_errors import plain_error
from alpha_cli._crypto_analysis import coverage_row as _coverage_row
from alpha_cli._crypto_bulk_access import BulkVolumeUnconfigured, _bulk_store
from alpha_cli._crypto_cli_io import _emit
from alpha_core import DataError
from alpha_data.crypto.contracts import CryptoQualityReportV1
from alpha_data.crypto.verification import DEFAULT_METADATA_READ_BYTES

quality_app = typer.Typer()


@quality_app.command("coverage")
def coverage(
    json_out: bool = typer.Option(False, "--json", help="emit JSON"),
    metadata_only: bool = typer.Option(
        False, "--metadata-only", help="discover without artifact verification"
    ),
) -> None:
    """Show exact normalized family coverage and qualification without provider probes."""
    try:
        store = _bulk_store()
    except BulkVolumeUnconfigured:
        _emit(
            {
                "items": [],
                "count": 0,
                "canonical_next_action": "Configure the reviewed Expansion volume UUID.",
                "automatic_fallback": False,
                "execution_authority": False,
            },
            json_out=json_out,
        )
        return
    except DataError as exc:
        plain_error(exc)
    try:
        if metadata_only:
            store.verify_readable()
        items = [
            _coverage_row(manifest, store=None if metadata_only else store)
            for manifest in (store.metadata_inventory() if metadata_only else store.inventory())
            if manifest.get("artifact_kind") == "normalized"
        ]
    except DataError as exc:
        plain_error(exc)
    items.sort(
        key=lambda row: (str(row["family"]), str(row["instrument"]), str(row["manifest_id"]))
    )
    _emit(
        {
            "items": items,
            "verification": "metadata_only" if metadata_only else "artifact_verified",
            "count": len(items),
            "canonical_next_action": (
                "Select qualified families for a snapshot."
                if any(item["state"] == "qualified" for item in items)
                else "Acquire and qualify one bounded dataset."
            ),
            "automatic_fallback": False,
            "execution_authority": False,
        },
        json_out=json_out,
    )


@quality_app.command("quality")
def quality(
    manifest_id: str,
    json_out: bool = typer.Option(False, "--json", help="emit JSON"),
    coverage_start: str | None = typer.Option(
        None, help="explicit expected daily grid start, ISO-8601"
    ),
    coverage_end: str | None = typer.Option(
        None, help="explicit exclusive daily grid end, ISO-8601"
    ),
    as_of: str | None = typer.Option(None, help="closure cutoff; not a source availability claim"),
    expected_cadence_seconds: int | None = typer.Option(
        None, min=1, help="must match native 1d: 86400"
    ),
    max_verify_artifact_bytes: int | None = typer.Option(
        None, min=1, help="required hash cap for grid audit"
    ),
    max_input_bytes: int | None = typer.Option(None, min=1, max=32 * 1024 * 1024),
    max_rows: int | None = typer.Option(None, min=1, max=50000),
    max_missing_ranges: int | None = typer.Option(None, min=1, max=1000),
    max_verify_metadata_bytes: int | None = typer.Option(None, min=1),
) -> None:
    """Reverify and display one normalized artifact's mechanical quality report."""
    if any(
        value is not None
        for value in (
            coverage_start,
            coverage_end,
            as_of,
            expected_cadence_seconds,
            max_verify_artifact_bytes,
            max_input_bytes,
            max_rows,
            max_missing_ranges,
            max_verify_metadata_bytes,
        )
    ):
        if any(
            value is None
            for value in (
                coverage_start,
                coverage_end,
                as_of,
                expected_cadence_seconds,
                max_verify_artifact_bytes,
            )
        ):
            raise typer.BadParameter(
                "grid audit requires coverage-start/end, as-of, cadence and hash cap"
            )
        from alpha_cli._crypto_bar_coverage import retained_daily_bar_audit
        from alpha_data.crypto.contracts import require_utc

        assert coverage_start is not None and coverage_end is not None and as_of is not None  # noqa: S101
        assert expected_cadence_seconds is not None and max_verify_artifact_bytes is not None  # noqa: S101
        try:
            first, final, cutoff = (
                require_utc(datetime.fromisoformat(value.replace("Z", "+00:00")), "grid instant")
                for value in (coverage_start, coverage_end, as_of)
            )
            result = retained_daily_bar_audit(
                _bulk_store(),
                manifest_id,
                start=first,
                end=final,
                as_of=cutoff,
                cadence_seconds=expected_cadence_seconds,
                max_hash_bytes=max_verify_artifact_bytes,
                max_input_bytes=max_input_bytes or 32 * 1024 * 1024,
                max_rows=max_rows or 50000,
                max_missing_ranges=max_missing_ranges or 1000,
                max_metadata_bytes=max_verify_metadata_bytes or DEFAULT_METADATA_READ_BYTES,
            )
        except (DataError, OSError, ValueError, RecursionError):
            result = {
                "audit_state": "unavailable",
                "reason": "RETAINED_BAR_AUDIT_UNAVAILABLE",
                "execution_authority": False,
                "inspection_provider_calls": 0,
            }
        _emit(result, json_out=json_out)
        if (
            result["audit_state"] != "inspected"
            or not result["row_audit"]["declared_grid_satisfied"]
        ):
            raise typer.Exit(code=1)
        return
    try:
        manifest = _bulk_store().verify_manifest(manifest_id)
        if manifest.get("artifact_kind") != "normalized":
            raise DataError("crypto quality requires a normalized manifest")
        row = _coverage_row(manifest, store=_bulk_store())
        report = CryptoQualityReportV1.from_dict(manifest.get("quality"))
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(
        {
            "manifest_id": manifest_id,
            "dataset": {
                key: row[key]
                for key in (
                    "provider",
                    "venue",
                    "market_type",
                    "family",
                    "instrument",
                    "base_asset",
                    "quote_asset",
                    "frequency",
                    "units",
                    "timestamp_convention",
                )
            },
            "quality": report.to_dict(),
            "next_action": (
                "Select this dataset for a frozen snapshot."
                if report.state == "qualified"
                else "Resolve the reported failures or warnings; do not substitute another venue."
            ),
        },
        json_out=json_out,
    )
