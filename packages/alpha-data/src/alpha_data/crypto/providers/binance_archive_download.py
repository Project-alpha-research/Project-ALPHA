"""Bounded, resumable Binance public archive and checksum downloads."""

from __future__ import annotations

from pathlib import Path

from alpha_core import DataError

from ._wire import fetch_bounded
from .binance import _ARCHIVE_MIME, _resume_binance_archive


def _fetch_archive_resource(
    url: str,
    *,
    timeout_seconds: int,
    max_bytes: int,
    content_types: frozenset[str],
) -> bytes:
    if not 1 <= timeout_seconds <= 120:
        raise DataError("Binance archive timeout must be between 1 and 120 seconds")
    if not url.startswith("https://data.binance.vision/data/"):
        raise DataError("Binance archive host is invalid")
    from urllib.request import Request

    return fetch_bounded(
        Request(url, headers={"User-Agent": "Project-ALPHA/1.0"}),
        provider="Binance archive",
        host_prefix="https://data.binance.vision/data/",
        content_types=content_types,
        max_bytes=max_bytes,
        timeout_seconds=timeout_seconds,
        mime_message="response MIME is invalid",
        report_http_code=True,
    )


def fetch_binance_archive(
    url: str,
    staging_root: Path | None = None,
    expected_sha256: str | None = None,
    *,
    timeout_seconds: int = 120,
) -> bytes:
    if not url.endswith(".zip"):
        raise DataError("Binance archive URL must identify a ZIP")
    if not 1 <= timeout_seconds <= 120:
        raise DataError("Binance archive timeout must be between 1 and 120 seconds")
    if not url.startswith("https://data.binance.vision/data/"):
        raise DataError("Binance archive host is invalid")
    if (staging_root is None) != (expected_sha256 is None):
        raise DataError("Binance archive resumability requires staging and checksum together")
    if staging_root is not None and expected_sha256 is not None:
        return _resume_binance_archive(
            url,
            Path(staging_root),
            expected_sha256,
            timeout_seconds=timeout_seconds,
        )
    return _fetch_archive_resource(
        url,
        timeout_seconds=timeout_seconds,
        max_bytes=512 * 1024 * 1024,
        content_types=_ARCHIVE_MIME,
    )


def fetch_binance_checksum(url: str, *, timeout_seconds: int = 30) -> bytes:
    if not url.endswith(".zip.CHECKSUM"):
        raise DataError("Binance checksum URL is invalid")
    return _fetch_archive_resource(
        url,
        timeout_seconds=timeout_seconds,
        max_bytes=4_096,
        # Binance serves ASCII CHECKSUM sidecars as binary/octet-stream (seen live 2026-11-16;
        # older runs saw application/zip). The 4 KiB bound plus strict SHA-256 sidecar parser
        # still rejects archive bytes.
        content_types=_ARCHIVE_MIME | {"text/plain"},
    )
