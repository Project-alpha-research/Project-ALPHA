"""Crypto-data command output, family parsing and clock."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import typer

from alpha_data.crypto.contracts import FAMILY_AUTHORITIES, CryptoFamily


def _emit(value: object, *, json_out: bool) -> None:
    typer.echo(
        json.dumps(value, sort_keys=True, allow_nan=False)
        if json_out
        else json.dumps(value, sort_keys=True, indent=2, allow_nan=False)
    )


def _family(value: str) -> CryptoFamily:
    if value not in FAMILY_AUTHORITIES:
        raise typer.BadParameter(
            f"unknown crypto dataset family {value!r}; use `alpha crypto-data catalog`"
        )
    return value


def _now() -> datetime:
    return datetime.now(UTC)
