"""Fingerprints: the one home for canonical JSON and for hashing a whole file."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

_CHUNK_BYTES = 1 << 20  # read a file in 1 MiB chunks, so a large file never sits in memory


def canonical_json(value: object) -> str:
    """Encode ``value`` with sorted keys and compact separators; NaN and infinity fail loud."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha256_file(path: Path) -> str:
    """The SHA-256 hex digest of the bytes of the file at ``path``; a missing file fails loud."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()
