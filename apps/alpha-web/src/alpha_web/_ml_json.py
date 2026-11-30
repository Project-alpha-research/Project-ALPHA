"""JSON reading and projection checks for the bounded ML control surface.

Immutable control records are read with a size cap, no duplicate keys and no non-finite constants;
every projection is checked for shape and finite numbers, and job requests are canonical JSON.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NoReturn, cast

_MAX_CONTROL_JSON_BYTES = 16 * 1024 * 1024


class MlError(RuntimeError):
    """The bounded ML control surface cannot satisfy a request safely."""


class MlNotFoundError(MlError):
    """An opaque ML resource identifier is invalid or absent."""


class MlBusyError(MlError):
    """The one-heavy-job workstation limit is already occupied."""


def _reject_constant(value: str) -> NoReturn:
    raise MlError(f"immutable JSON contains forbidden non-finite constant {value}")


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise MlError(f"immutable JSON contains duplicate key {key!r}")
        result[key] = value
    return result


def _json_object(path: Path, label: str) -> dict[str, Any]:
    try:
        if path.is_symlink() or not path.is_file():
            raise MlError(f"invalid immutable {label}")
        size = path.stat().st_size
        if size > _MAX_CONTROL_JSON_BYTES:
            raise MlError(f"{label} exceeds the bounded control-record size")
        value: object = json.loads(
            path.read_text(encoding="utf-8"),
            parse_constant=_reject_constant,
            object_pairs_hook=_reject_duplicate_pairs,
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MlError(f"invalid immutable {label}") from exc
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise MlError(f"invalid immutable {label}")
    return cast(dict[str, Any], value)


def _object(value: object, label: str) -> dict[str, Any]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise MlError(f"invalid {label} projection")
    return cast(dict[str, Any], value)


def _objects(value: object, label: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise MlError(f"invalid {label} projection")
    return [_object(item, label) for item in value]


def _finite(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise MlError(f"{label} must be finite")
    result = float(value)
    if not math.isfinite(result):
        raise MlError(f"{label} must be finite")
    return result


def _optional_finite(value: object, label: str) -> float | None:
    if value is None:
        return None
    return _finite(value, label)


def _page(items: Sequence[dict[str, Any]], *, limit: int, offset: int) -> dict[str, Any]:
    return {
        "items": list(items[offset : offset + limit]),
        "limit": limit,
        "offset": offset,
        "total": len(items),
        "has_more": offset + limit < len(items),
    }


def _canonical_json(value: Mapping[str, object]) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise MlError("ML job request must be finite JSON") from exc
