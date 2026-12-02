"""The Bybit public fetch: the cursor-following page loop and its HTTP options."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

from alpha_cli._crypto_acquisition import (
    AcquisitionPlan as _AcquisitionPlan,
)
from alpha_cli._crypto_fetch_result import _require_observations_in_range
from alpha_core import DataError
from alpha_data.crypto.providers.bybit import fetch_bybit_public

if TYPE_CHECKING:
    from collections.abc import Callable

    from alpha_data.crypto.providers.bybit import CompleteHttpResponse, HttpAttemptHook


class _BybitHttpOptions(TypedDict, total=False):
    http_attempt_hook: HttpAttemptHook
    http_response_evidence: Callable[[CompleteHttpResponse], None]
    http_error_response_evidence: Callable[[CompleteHttpResponse], None]
    http_retry_429: bool


def _fetch_bybit_pages(
    plan: _AcquisitionPlan,
    *,
    follow_cursors: bool,
    http_attempt_hook: HttpAttemptHook | None = None,
    http_response_evidence: Callable[[CompleteHttpResponse], None] | None = None,
    http_error_response_evidence: Callable[[CompleteHttpResponse], None] | None = None,
    http_retry_429: bool = False,
) -> tuple[tuple[bytes, tuple[tuple[str, str], ...], tuple[str, ...]], ...]:
    pages: list[tuple[bytes, tuple[tuple[str, str], ...], tuple[str, ...]]] = []
    params = dict(plan.params)
    seen_cursors: set[str] = set()
    for page_number in range(1, 101):
        payload = (
            fetch_bybit_public(plan.endpoint, params)
            if http_attempt_hook is None and http_response_evidence is None
            else fetch_bybit_public(
                plan.endpoint,
                params,
                attempt_hook=http_attempt_hook,
                response_evidence=http_response_evidence,
                error_response_evidence=http_error_response_evidence,
                retry_429=http_retry_429,
            )
        )
        frame = plan.parser(payload)
        range_start = params.get("startTime", params.get("start"))
        range_end = params.get("endTime", params.get("end"))
        if isinstance(range_start, int) and isinstance(range_end, int):
            _require_observations_in_range(
                frame,
                column=plan.observed_column,
                start_ms=range_start,
                end_ms=range_end,
                provider="Bybit",
            )
        next_cursor = plan.next_cursor(payload) if plan.next_cursor is not None else None
        request = tuple((key, str(value)) for key, value in sorted(params.items()))
        pagination = (f"page={page_number}", f"next_cursor={next_cursor or 'terminal'}")
        pages.append((payload, request, pagination))
        if next_cursor is None or not follow_cursors:
            if (
                plan.page_limit is not None
                and {"startTime", "start"} & params.keys()
                and frame.height >= plan.page_limit
            ):
                raise DataError(
                    "Bybit bounded window fills one provider page; narrow the range to avoid "
                    "silently truncated evidence"
                )
            return tuple(pages)
        if next_cursor in seen_cursors:
            raise DataError("Bybit pagination cursor repeated")
        seen_cursors.add(next_cursor)
        params["cursor"] = next_cursor
    raise DataError("Bybit acquisition exceeded the 100-page safety limit")
