"""Shared-root workspace contracts with artificial data.

Two owner-confirmed projects share one data root; the workspace marker of one project gives no
authority to another. These tests do not accept a worker, process or native result.
"""

from __future__ import annotations

import json

import pytest

from alpha_cli._native_daily_rule_study import DailyRuleStudyV1
from alpha_cli._native_loop_admission import NativeLaunch
from alpha_cli._native_rule_authority import RuleAuthority
from alpha_cli.native_supervisor import prepare_daily_workspace, start_daily_owner
from alpha_core import DataError
from tests.unit.test_daily_native_dispatch_contracts import PortableCase
from tests.unit.test_daily_native_dispatch_contracts import portable_case as portable_case
from tests.unit.test_native_daily_rule_lifecycle import _case, _reservations
from tests.unit.test_research_control_store import PROJECT_ID

SECOND = "cc55f253-3ffc-4b03-bd81-5343f29357df"
JOB = "e855f253-3ffc-4b03-bd81-5343f29357df"


def _second(case: PortableCase, monkeypatch: pytest.MonkeyPatch) -> tuple[str, NativeLaunch]:
    assert isinstance(case.launch.study, DailyRuleStudyV1)
    _, contract_id, launch = _case(
        case.root,
        monkeypatch,
        case.launch.source,
        project_id=SECOND,
        study=case.launch.study,
        prepare_workspace=False,
    )
    return contract_id, launch


def test_legacy_project_marker_remains_unchanged_but_is_not_cross_project_authority(
    portable_case: PortableCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = portable_case
    cid, second = _second(case, monkeypatch)
    assert second.authority is not None
    marker = case.root / "daily-rule-workspace.json"
    legacy = json.dumps(
        {"schema": "DailyRuleWorkspaceV1", "root": str(case.root), "project_id": PROJECT_ID},
        indent=2,
    ).encode()
    marker.write_bytes(legacy)
    before = _reservations(case.store)
    assert prepare_daily_workspace(second.authority) == case.root
    assert marker.read_bytes() == legacy
    assert case.store.get_research_contract(cid)["project_id"] == SECOND
    with pytest.raises(DataError):
        prepare_daily_workspace(RuleAuthority(case.root, SECOND, case.contract_id))
    assert marker.read_bytes() == legacy
    assert _reservations(case.store) == before


def test_wrong_store_or_project_authority_cannot_prepare_or_charge_shared_root(
    portable_case: PortableCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = portable_case
    _, second = _second(case, monkeypatch)
    before = _reservations(case.store)
    with pytest.raises(DataError):
        prepare_daily_workspace(RuleAuthority(case.root, SECOND, case.contract_id))
    other = case.root / "another-root"
    with pytest.raises(DataError, match="typed approved study"):
        start_daily_owner(other, JOB, native=second, seconds=59)
    assert not other.exists()
    assert _reservations(case.store) == before
