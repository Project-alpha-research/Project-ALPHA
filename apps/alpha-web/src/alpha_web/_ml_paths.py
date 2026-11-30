"""Opaque ML resource identifiers and the server paths they resolve to.

A client never names a filesystem path: identifiers resolve under the CLI-owned ``data/control/ml``
exchange root, and the isolated Qlib worker project sits at a fixed place in the repository.
"""

from __future__ import annotations

import re
from pathlib import Path

from alpha_web._ml_json import MlNotFoundError

_ID = re.compile(r"^[0-9a-f]{16,64}$")


def _worker_project() -> Path:
    return Path(__file__).resolve().parents[4] / "workers" / "qlib"


def _ml_root(data_dir: Path) -> Path:
    return Path(data_dir) / "control" / "ml"


def _safe_id(value: str, label: str) -> str:
    if _ID.fullmatch(value) is None:
        raise MlNotFoundError(f"invalid {label}")
    return value


def _resource_dir(data_dir: Path, collection: str, resource_id: str, label: str) -> Path:
    safe = _safe_id(resource_id, label)
    path = _ml_root(data_dir) / collection / safe
    if path.is_symlink() or not path.is_dir():
        raise MlNotFoundError(f"{label} must resolve to an existing regular directory")
    return path


def _exchange_dir(exchange_id: str, *, data_dir: Path) -> Path:
    return _resource_dir(data_dir, "exchanges", exchange_id, "exchange_id")
