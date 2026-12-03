"""Pydantic schemas for harness JSON: doctor reports and the harness baseline.

Hooks never import this module; ``gate.py`` imports it lazily so the stdlib-only commands keep
working before ``uv sync`` has run.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DoctorCheck(_Strict):
    name: str
    ok: bool
    detail: str


class DoctorReport(_Strict):
    created_at: str
    checks: list[DoctorCheck]
    ok: bool


class HarnessBaseline(_Strict):
    """Explicit safety configuration; actual tests enforce architecture and bias controls."""

    schema_version: Literal[2] = 2
    deny_rules: list[str]
    hook_events: list[str]
    coverage_fail_under: int
    strict_markers: bool
    quant_suppressions: int
