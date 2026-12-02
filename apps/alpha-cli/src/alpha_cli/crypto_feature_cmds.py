"""Governed crypto-data feature commands: create, list and show derived research features."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

import typer

from alpha_cli._crypto_analysis import (
    create_feature as _create_feature_with_store,
)
from alpha_cli._crypto_analysis import (
    feature_input_names as _feature_input_names,
)
from alpha_cli._crypto_analysis import (
    feature_projection as _feature_projection,
)
from alpha_cli._crypto_bulk_access import BulkVolumeUnconfigured, _bulk_store
from alpha_cli._crypto_cli_io import _emit
from alpha_cli._crypto_snapshot_files import _SHA256
from alpha_core import DataError

feature_app = typer.Typer()


def _create_feature(
    feature_name: str,
    *,
    inputs: tuple[tuple[str, str], ...],
    available_at: datetime | None,
) -> dict[str, object]:
    return _create_feature_with_store(
        _bulk_store(), feature_name, inputs=inputs, available_at=available_at
    )


@feature_app.command("feature-create")
def feature_create(
    feature_name: str,
    inputs: Annotated[
        list[str] | None,
        typer.Option("--input", help="repeat exact NAME=MANIFEST_ID"),
    ] = None,
    available_at: Annotated[
        str | None,
        typer.Option(
            "--available-at",
            help="exact UTC availability; defaults to the ordered inputs' own bound",
        ),
    ] = None,
    json_out: bool = typer.Option(False, "--json", help="emit JSON"),
) -> None:
    """Materialize one immutable provenance-bound research feature."""
    availability: datetime | None = None
    if available_at is not None:
        try:
            availability = datetime.fromisoformat(available_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise typer.BadParameter("feature availability is invalid") from exc
        if availability.tzinfo is None or availability.utcoffset() is None:
            raise typer.BadParameter("feature availability must be timezone-aware")
    parsed: list[tuple[str, str]] = []
    for value in inputs or ():
        if "=" not in value:
            raise typer.BadParameter("feature input must be NAME=MANIFEST_ID")
        name, manifest_id = value.split("=", 1)
        if _SHA256.fullmatch(manifest_id) is None:
            raise typer.BadParameter("feature input manifest id is invalid")
        parsed.append((name, manifest_id))
    expected = _feature_input_names(feature_name)
    if expected is None:
        raise typer.BadParameter("crypto feature name is unsupported")
    by_name = dict(parsed)
    if len(by_name) != len(parsed) or set(by_name) != set(expected):
        raise typer.BadParameter(
            f"crypto {feature_name} feature requires inputs: {', '.join(expected)}"
        )
    ordered = tuple((name, by_name[name]) for name in expected)
    try:
        result = _create_feature(feature_name, inputs=ordered, available_at=availability)
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(result, json_out=json_out)


@feature_app.command("features")
def features(json_out: bool = typer.Option(False, "--json", help="emit JSON")) -> None:
    """List immutable derived crypto features after full lineage re-verification."""
    try:
        store = _bulk_store()
    except BulkVolumeUnconfigured:
        _emit(
            {
                "items": [],
                "count": 0,
                "research_authority": False,
                "execution_authority": False,
                "next_action": "Configure the reviewed Expansion volume UUID.",
            },
            json_out=json_out,
        )
        return
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    try:
        items = [
            _feature_projection(store, store.verify_manifest(str(manifest["manifest_id"])))
            for manifest in store.metadata_inventory()
            if manifest.get("artifact_kind") == "derived"
            and manifest.get("derived_kind") == "crypto-feature"
        ]
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    items.sort(key=lambda item: (str(item["feature_name"]), str(item["manifest_id"])))
    _emit(
        {
            "items": items,
            "count": len(items),
            "research_authority": False,
            "execution_authority": False,
            "next_action": "Create only a feature supported by exact qualified inputs.",
        },
        json_out=json_out,
    )


@feature_app.command("feature-show")
def feature_show(
    manifest_id: str,
    json_out: bool = typer.Option(False, "--json", help="emit JSON"),
) -> None:
    """Reverify one immutable derived feature and its exact input lineage."""
    try:
        store = _bulk_store()
        result = _feature_projection(store, store.verify_manifest(manifest_id))
    except DataError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _emit(result, json_out=json_out)
