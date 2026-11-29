"""Staging lifecycle of the crypto bulk store: begin, resume, append and publish raw bytes."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from alpha_core import DataError

from .contracts import CryptoRawReceiptV1, canonical_bytes

_SAFE = re.compile(r"^[A-Za-z0-9._:-]+$")


@dataclass(frozen=True)
class StagingHandle:
    staging_id: str
    provider: str
    receipt_id: str
    logical_name: str
    expected_bytes: int
    bytes_written: int


def _safe_component(value: str, label: str) -> str:
    if not isinstance(value, str) or _SAFE.fullmatch(value) is None or value in {".", ".."}:
        raise DataError(f"invalid crypto storage {label}")
    return value


def sha256_file(path: Path) -> str:
    """Stream one file through SHA-256 without holding it in memory."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _reject_symlink_path(root: Path, path: Path) -> None:
    try:
        relative = path.relative_to(root)
    except ValueError as exc:
        raise DataError("crypto storage path escapes its root") from exc
    current = root
    if current.is_symlink():
        raise DataError("crypto storage path is unsafe")
    for component in relative.parts:
        current /= component
        if current.is_symlink():
            raise DataError("crypto storage path is unsafe")


def _mkdir_confined(root: Path, directory: Path) -> None:
    _reject_symlink_path(root, directory)
    try:
        relative = directory.relative_to(root)
    except ValueError as exc:
        raise DataError("crypto storage path escapes its root") from exc
    current = root
    for component in relative.parts:
        current /= component
        try:
            current.mkdir()
        except FileExistsError:
            if current.is_symlink() or not current.is_dir():
                raise DataError("crypto storage path is unsafe") from None


class StagingLifecycle:
    """Stage provider bytes under the bulk root and publish them as raw artifacts."""

    bulk_root: Path

    def verify_ready(self, *, required_bytes: int) -> object:
        raise NotImplementedError

    def _publish_manifest(self, body: dict[str, object]) -> dict[str, object]:
        raise NotImplementedError

    def _replace_file(self, source: Path, destination: Path) -> None:
        raise NotImplementedError

    @property
    def staging_root(self) -> Path:
        return self.bulk_root / "staging"

    def begin_staging(
        self, *, provider: str, receipt_id: str, logical_name: str, expected_bytes: int
    ) -> StagingHandle:
        self.verify_ready(required_bytes=expected_bytes)
        provider = _safe_component(provider, "provider")
        receipt_id = _safe_component(receipt_id, "receipt id")
        logical_name = _safe_component(logical_name, "logical name")
        seed = canonical_bytes(
            {
                "provider": provider,
                "receipt_id": receipt_id,
                "logical_name": logical_name,
                "expected_bytes": expected_bytes,
            }
        )
        staging_id = hashlib.sha256(seed).hexdigest()
        root = self.staging_root / staging_id
        metadata = root / "staging.json"
        payload = root / "payload.part"
        expected = {
            "schema_version": 1,
            "staging_id": staging_id,
            "provider": provider,
            "receipt_id": receipt_id,
            "logical_name": logical_name,
            "expected_bytes": expected_bytes,
        }
        _mkdir_confined(self.bulk_root, root)
        _reject_symlink_path(self.bulk_root, metadata)
        _reject_symlink_path(self.bulk_root, payload)
        rendered = json.dumps(expected, sort_keys=True, indent=2, allow_nan=False) + "\n"
        if metadata.exists() and not metadata.is_file():
            raise DataError("crypto staging metadata path is unsafe")
        if metadata.exists() and metadata.read_text(encoding="utf-8") != rendered:
            raise DataError("crypto staging identity collision")
        if not metadata.exists():
            temporary = root / "staging.json.tmp"
            temporary.write_text(rendered, encoding="utf-8")
            self._replace_file(temporary, metadata)
        if payload.exists() and not payload.is_file():
            raise DataError("crypto staging payload path is unsafe")
        payload.touch(exist_ok=True)
        return self.resume_staging(staging_id)

    def _staging_path(self, staging_id: str) -> Path:
        return self.staging_root / _safe_component(staging_id, "staging id")

    def resume_staging(self, staging_id: str) -> StagingHandle:
        root = self._staging_path(staging_id)
        metadata = root / "staging.json"
        payload = root / "payload.part"
        _reject_symlink_path(self.bulk_root, root)
        _reject_symlink_path(self.bulk_root, metadata)
        _reject_symlink_path(self.bulk_root, payload)
        if not root.is_dir() or not metadata.is_file() or not payload.is_file():
            raise DataError("crypto staging path is unsafe")
        try:
            raw = json.loads(metadata.read_text(encoding="utf-8"))
            size = payload.stat().st_size
        except (OSError, json.JSONDecodeError) as exc:
            raise DataError("crypto staging metadata is unavailable or corrupt") from exc
        if not isinstance(raw, dict) or raw.get("schema_version") != 1:
            raise DataError("crypto staging metadata has an unsupported schema")
        try:
            handle = StagingHandle(
                staging_id=raw["staging_id"],
                provider=raw["provider"],
                receipt_id=raw["receipt_id"],
                logical_name=raw["logical_name"],
                expected_bytes=raw["expected_bytes"],
                bytes_written=size,
            )
        except (KeyError, TypeError) as exc:
            raise DataError("crypto staging metadata is invalid") from exc
        expected_id = hashlib.sha256(
            canonical_bytes(
                {
                    "provider": handle.provider,
                    "receipt_id": handle.receipt_id,
                    "logical_name": handle.logical_name,
                    "expected_bytes": handle.expected_bytes,
                }
            )
        ).hexdigest()
        if handle.staging_id != staging_id or expected_id != staging_id:
            raise DataError("crypto staging metadata identity does not match")
        if (
            not isinstance(handle.expected_bytes, int)
            or isinstance(handle.expected_bytes, bool)
            or handle.expected_bytes < 0
            or size > handle.expected_bytes
        ):
            raise DataError("crypto staging bytes do not match the bounded contract")
        return handle

    def append_staging(self, handle: StagingHandle, data: bytes) -> StagingHandle:
        current = self.resume_staging(handle.staging_id)
        if current != handle:
            raise DataError("crypto staging offset is stale; resume before appending")
        if not isinstance(data, bytes) or not data:
            raise DataError("crypto staging append requires non-empty bytes")
        if current.bytes_written + len(data) > current.expected_bytes:
            raise DataError("crypto staging append exceeds expected bytes")
        with (self._staging_path(handle.staging_id) / "payload.part").open("ab") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        return self.resume_staging(handle.staging_id)

    def resume_payload(self, handle: StagingHandle, payload: bytes) -> StagingHandle:
        """Resume from an exact verified prefix; never splice different provider bytes."""
        current = self.resume_staging(handle.staging_id)
        if current != handle:
            raise DataError("crypto staging offset is stale; resume before appending")
        if not isinstance(payload, bytes) or len(payload) != current.expected_bytes:
            raise DataError("crypto resumed payload does not match the bounded byte count")
        staged = (self._staging_path(handle.staging_id) / "payload.part").read_bytes()
        if payload[: current.bytes_written] != staged:
            raise DataError("crypto resumed payload prefix does not match staged bytes")
        if current.bytes_written == current.expected_bytes:
            return current
        return self.append_staging(current, payload[current.bytes_written :])

    def publish_staging(
        self,
        handle: StagingHandle,
        *,
        expected_sha256: str,
        receipt: CryptoRawReceiptV1 | None = None,
    ) -> dict[str, object]:
        current = self.resume_staging(handle.staging_id)
        if current.bytes_written != current.expected_bytes:
            raise DataError("crypto staging payload is incomplete")
        source = self._staging_path(handle.staging_id) / "payload.part"
        actual_hash = sha256_file(source)
        if actual_hash != expected_sha256:
            raise DataError("crypto staging payload hash does not match")
        artifact_key = f"raw/{current.provider}/{current.receipt_id}/{current.logical_name}"
        destination = self.bulk_root / artifact_key
        _mkdir_confined(self.bulk_root, destination.parent)
        _reject_symlink_path(self.bulk_root, destination)
        if destination.exists():
            if sha256_file(destination) != actual_hash:
                raise DataError("crypto external artifact identity collision")
        else:
            temporary = destination.with_name(f".{destination.name}.{current.staging_id}.tmp")
            try:
                os.link(source, temporary)
                self._replace_file(temporary, destination)
            finally:
                temporary.unlink(missing_ok=True)
        body = {
            "schema_version": 1,
            "artifact_kind": "raw",
            "artifact_key": artifact_key,
            "artifact_sha256": actual_hash,
            "artifact_bytes": current.expected_bytes,
            "provider": current.provider,
            "receipt_id": current.receipt_id,
        }
        if receipt is not None:
            if (
                receipt.receipt_id != current.receipt_id
                or receipt.dataset.provider != current.provider
                or receipt.response_sha256 != actual_hash
                or receipt.response_bytes != current.expected_bytes
            ):
                raise DataError("crypto raw receipt does not match staged provider bytes")
            body["receipt"] = receipt.to_dict()
        manifest = self._publish_manifest(body)
        shutil.rmtree(self._staging_path(handle.staging_id))
        return manifest
