"""Bounded, resumable Binance public archive and checksum downloads."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from alpha_core import DataError

from ..storage_staging import sha256_file
from ._wire import fetch_bounded

# data.binance.vision labels its ZIPs and sidecars binary/octet-stream (checked live 2026-11-16).
_ARCHIVE_MIME = frozenset({"application/zip", "application/octet-stream", "binary/octet-stream"})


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


def _download_identity(url: str, expected_sha256: str, max_bytes: int) -> str:
    canonical = json.dumps(
        {"expected_sha256": expected_sha256, "max_bytes": max_bytes, "url": url},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(canonical).hexdigest()


def _content_length(raw: str | None, *, label: str) -> int | None:
    if raw is None:
        return None
    try:
        value = int(raw)
    except ValueError as exc:
        raise DataError(f"Binance archive {label} is invalid") from exc
    if value < 0:
        raise DataError(f"Binance archive {label} is invalid")
    return value


def _mkdir_archive_path(root: Path, *components: str, label: str) -> Path:
    """Create a downloader-owned path without following substituted directories."""
    current = root
    if current.is_symlink():
        raise DataError(f"Binance archive {label} path is unsafe")
    current.mkdir(exist_ok=True)
    if not current.is_dir():
        raise DataError(f"Binance archive {label} path is unsafe")
    for component in components:
        current /= component
        if current.is_symlink():
            raise DataError(f"Binance archive {label} path is unsafe")
        current.mkdir(exist_ok=True)
        if not current.is_dir():
            raise DataError(f"Binance archive {label} path is unsafe")
    return current


def _resume_binance_archive(
    url: str,
    staging_root: Path,
    expected_sha256: str,
    *,
    timeout_seconds: int,
) -> bytes:
    import http.client
    import urllib.error
    import urllib.request

    max_bytes = 512 * 1024 * 1024
    if re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is None:
        raise DataError("Binance archive expected checksum is invalid")
    request_id = _download_identity(url, expected_sha256, max_bytes)
    storage_root = staging_root.parent
    root = _mkdir_archive_path(
        storage_root,
        staging_root.name,
        "downloads",
        request_id,
        label="staging",
    )
    metadata_path = root / "download.json"
    payload_path = root / "payload.part"
    cache_root = _mkdir_archive_path(storage_root, "cache", "downloads", label="cache")
    cache_path = cache_root / f"{expected_sha256}.zip"
    expected_metadata = {
        "contract": "BinanceArchiveDownloadV1",
        "expected_sha256": expected_sha256,
        "max_bytes": max_bytes,
        "url": url,
    }
    if cache_path.exists():
        if not cache_path.is_file() or cache_path.is_symlink():
            raise DataError("Binance archive cache path is unsafe")
        cached = cache_path.read_bytes()
        if len(cached) > max_bytes or hashlib.sha256(cached).hexdigest() != expected_sha256:
            raise DataError("Binance archive cache does not match its checksum identity")
        return cached

    if metadata_path.exists():
        if not metadata_path.is_file() or metadata_path.is_symlink():
            raise DataError("Binance archive resume metadata path is unsafe")
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DataError("Binance archive resume metadata is unreadable") from exc
        if metadata != expected_metadata:
            raise DataError("Binance archive resume metadata does not match the request")
    else:
        temporary = metadata_path.with_suffix(".json.tmp")
        if temporary.exists() and (not temporary.is_file() or temporary.is_symlink()):
            raise DataError("Binance archive resume metadata path is unsafe")
        temporary.write_text(
            json.dumps(expected_metadata, sort_keys=True, separators=(",", ":")),
            encoding="utf-8",
        )
        os.replace(temporary, metadata_path)
    if payload_path.exists() and (not payload_path.is_file() or payload_path.is_symlink()):
        raise DataError("Binance archive partial path is unsafe")
    offset = payload_path.stat().st_size if payload_path.exists() else 0
    if offset > max_bytes:
        raise DataError("Binance archive partial exceeds the byte limit")

    headers = {"Accept-Encoding": "identity", "User-Agent": "Project-ALPHA/1.0"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    request = urllib.request.Request(url, headers=headers)
    total_bytes: int | None = None
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            if not str(response.geturl()).startswith("https://data.binance.vision/data/"):
                raise DataError("Binance archive redirect host is invalid")
            content_type = str(response.headers.get("Content-Type", "")).split(";", 1)[0]
            if content_type not in _ARCHIVE_MIME:
                raise DataError("Binance archive response MIME is invalid")
            if str(response.headers.get("Content-Encoding", "identity")).lower() != "identity":
                raise DataError("Binance archive response encoding is invalid")
            status = int(getattr(response, "status", response.getcode()))
            response_length = _content_length(
                response.headers.get("Content-Length"), label="content length"
            )
            if offset:
                if status != 206:
                    raise DataError("Binance archive server refused the exact resume range")
                content_range = str(response.headers.get("Content-Range", ""))
                match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", content_range)
                if match is None or int(match.group(1)) != offset:
                    raise DataError("Binance archive resume range is invalid")
                end = int(match.group(2))
                total_bytes = int(match.group(3))
                if end < offset or end + 1 != total_bytes:
                    raise DataError("Binance archive resume range is incomplete")
                if response_length is not None and response_length != end - offset + 1:
                    raise DataError("Binance archive resume length is inconsistent")
            else:
                if status != 200:
                    raise DataError("Binance archive initial response status is invalid")
                total_bytes = response_length
            if total_bytes is not None and total_bytes > max_bytes:
                raise DataError("Binance archive response exceeds the byte limit")
            mode = "ab" if offset else "wb"
            with payload_path.open(mode) as stream:
                while chunk := response.read(1024 * 1024):
                    if stream.tell() + len(chunk) > max_bytes:
                        raise DataError("Binance archive response exceeds the byte limit")
                    stream.write(chunk)
                    stream.flush()
                    os.fsync(stream.fileno())
    except DataError:
        raise
    except urllib.error.HTTPError as exc:
        raise DataError(f"Binance archive request failed with HTTP {exc.code}") from exc
    except (
        http.client.HTTPException,
        urllib.error.URLError,
        TimeoutError,
        OSError,
    ) as exc:
        raise DataError("Binance archive request interrupted; rerun to resume") from exc

    actual_size = payload_path.stat().st_size
    if total_bytes is not None and actual_size != total_bytes:
        raise DataError("Binance archive request interrupted; rerun to resume")
    actual_sha256 = sha256_file(payload_path)
    if actual_sha256 != expected_sha256:
        quarantine = root.with_name(f"{root.name}.corrupt-{actual_sha256[:12]}")
        if quarantine.exists():
            raise DataError("Binance archive corrupt quarantine already exists")
        os.replace(root, quarantine)
        raise DataError("Binance archive checksum does not match exact resumed bytes")
    os.replace(payload_path, cache_path)
    metadata_path.unlink()
    root.rmdir()
    downloads_root = root.parent
    if not any(downloads_root.iterdir()):
        downloads_root.rmdir()
    return cache_path.read_bytes()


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
