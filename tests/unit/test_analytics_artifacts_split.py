"""Analytics writers and execution-trace schemas live in their own modules, not in _artifacts."""

from __future__ import annotations

import polars as pl

from alpha_cli import _analytics_artifacts, _artifacts, _execution_trace_schemas, _run_sidecars

ANALYTICS_WRITERS = (
    "write_portfolio_analytics",
    "write_nulls",
    "write_trials",
    "write_propfirm_paths",
    "write_tradable_comparison",
)
# Each schema maps to the module whose writer looks it up: write_run (in _run_sidecars) writes
# trades; write_execution_trace (in _artifacts) writes the traces.
TRACE_SCHEMAS = {
    "_TRADES_SCHEMA": _run_sidecars,
    "_TRACE_SCHEMA": _artifacts,
    "_DECISION_TRACE_SCHEMA": _artifacts,
    "_ORDER_TRACE_SCHEMA": _artifacts,
    "_FILL_TRACE_SCHEMA": _artifacts,
    "_PRETRADE_REJECTION_SCHEMA": _artifacts,
    "_INDICATOR_TRACE_SCHEMA": _artifacts,
    "_ANNOTATION_TRACE_SCHEMA": _artifacts,
}


def test_analytics_writers_live_in_their_own_module_with_no_shim() -> None:
    for name in ANALYTICS_WRITERS:
        writer = getattr(_analytics_artifacts, name)
        assert writer.__module__ == "alpha_cli._analytics_artifacts"
        assert not hasattr(_artifacts, name)
    assert vars(_analytics_artifacts)["publish_artifact"] is _artifacts.publish_artifact


def test_execution_trace_schemas_are_the_ones_artifacts_writes_with() -> None:
    for name, writer_module in TRACE_SCHEMAS.items():
        schema = getattr(_execution_trace_schemas, name)
        assert schema and all(isinstance(dtype, pl.DataType) for dtype in schema.values())
        assert getattr(writer_module, name) is schema
