"""Explicit synthetic owner confirmation for one closed rule capability."""

from __future__ import annotations

import hashlib
import os
from copy import deepcopy
from pathlib import Path
from typing import Any, cast

import pytest

from alpha_cli._native_rule_protocol import fixed_study, rule_plan, validate_rule_plan
from alpha_cli.control_store import ControlStore, ResearchPhase
from alpha_core import DataError
from tests.unit.test_research_control_store import PROJECT_ID


@pytest.fixture
def configured_rule_source() -> Path:
    from alpha_cli._native_rule_environment import WORKER

    configured = os.environ.get("ALPHA_RDAGENT_SOURCE")
    if configured is None:
        pytest.skip("explicit ALPHA_RDAGENT_SOURCE and qualified rule profiles required")
    source = Path(configured).resolve()
    assert (source / "rdagent").is_dir(), "configured native source is missing/broken"
    for name in (".venv-rule-qualified", ".venv-economics-qualified"):
        runtime = WORKER / name
        assert (runtime / "bin/python").is_file(), f"configured worker {name} is missing"
        assert (runtime / "rule-profile.json").is_file(), f"configured profile {name} is missing"
    return source


def test_rule_protocol_is_exact_and_has_no_statistical_claim() -> None:
    study = fixed_study()
    plan = rule_plan()
    assert plan["study"] == study.to_dict()
    assert validate_rule_plan(plan, max_grid_cells=1) == plan
    assert study.data.dataset.provider == "synthetic"
    for key in ("schema", "study", "trial_limit", "control"):
        changed = deepcopy(plan)
        changed[key] = "changed"
        with pytest.raises(DataError):
            validate_rule_plan(changed, max_grid_cells=1)
    with pytest.raises(DataError):
        validate_rule_plan({**plan, "extra": True}, max_grid_cells=1)


def test_actual_rule_positions_match_hand_reference() -> None:
    from alpha_cli._native_rule_protocol import position_payload

    assert position_payload()["baseline"] == [1, 0, 1]
    assert position_payload()["control"] == [0, 0, 0]


def _draft(
    store: ControlStore,
    fingerprints: dict[str, str | None] | None = None,
    *,
    costed: bool = False,
    project_id: str = PROJECT_ID,
) -> tuple[str, dict[str, object]]:
    from datetime import timedelta

    from alpha_cli._native_rule_protocol import draft_rule_contract
    from tests.unit.test_research_control_store import START

    store.create_project(
        name="Synthetic frozen rule fixture",
        hypothesis="Fixed engineering mechanics only",
        falsification_criterion="Reject mismatched canonical mechanics",
        project_id=project_id,
        at=START,
    )
    source = store.create_research_source(
        project_id,
        title="Independent synthetic arithmetic",
        locator="synthetic:fixed-rule-reference-v1",
        provider="synthetic",
        access_mode="metadata_only",
        metadata={"synthetic": True},
        at=START + timedelta(minutes=1),
    )
    pack = store.create_research_source_pack(
        project_id,
        source_ids=[str(source["source_id"])],
        definition={"synthetic": True, "reference": "hand-specified positions and economics"},
        at=START + timedelta(minutes=2),
    )
    payload = draft_rule_contract(
        str(pack["pack_id"]),
        fingerprints
        or {
            **{
                key: hashlib.sha256(key.encode()).hexdigest()
                for key in ("code", "environment", "evaluator", "dependency_lock")
            },
            "data": fixed_study().data.dataset.content_sha256,
        },
        {
            "wall_seconds": 300,
            "source_requests": 1,
            "variants": 5,
            "rdagent_native_v1_model_calls": 0,
            "rdagent_native_v1_input_tokens": 0,
            "rdagent_native_v1_output_tokens": 0,
            "rdagent_native_v1_loop_steps": 5,
            "rdagent_native_v1_tool_calls": 0,
            "rdagent_native_v1_cpu_milliseconds": 10000,
        },
        costed=costed,
    )
    contract = store.create_research_contract(
        project_id,
        scope="exploration",
        payload=payload,
        created_by="synthetic-test-agent",
        author_kind="agent",
        at=START + timedelta(minutes=3),
    )
    cid = str(contract["contract_id"])
    for minute, phase in ((4, "triage"), (5, "exploration_review")):
        store.transition_research_phase(
            project_id,
            to_phase=cast(ResearchPhase, phase),
            contract_id=cid,
            actor="synthetic-test-agent",
            reason="Synthetic engineering fixture",
            next_action="Explicit synthetic owner confirmation",
            responsibility="owner",
            at=START + timedelta(minutes=minute),
        )
    return cid, payload


def _approve(
    tmp_path: Path,
    fingerprints: dict[str, str | None] | None = None,
    *,
    costed: bool = False,
    project_id: str = PROJECT_ID,
) -> None:
    from datetime import timedelta

    from alpha_cli import owner_auth
    from alpha_cli.control_store import ControlStore, research_case_revision
    from tests.unit.test_research_control_store import START

    store = ControlStore(tmp_path)
    cid, payload = _draft(store, fingerprints, costed=costed, project_id=project_id)
    kwargs: dict[str, Any] = dict(
        scope="exploration",
        decision="approve",
        actor="owner:local-confirmation",
        actor_kind="human",
        reason="Explicit synthetic engineering approval",
        at=START + timedelta(minutes=6),
    )
    with pytest.raises(DataError, match="consumed owner confirmation"):
        store.review_research_contract(project_id, cid, **kwargs)
    request = {"contract_id": cid}
    binding = owner_auth.action_binding(
        data_dir=tmp_path,
        action_type="approve_exploration",
        project_id=project_id,
        artifact_hash=cid.removeprefix("rc_"),
        expected_case_revision=research_case_revision(store.research_case_summary(project_id)),
        consequence_summary="Approve synthetic rule mechanics only",
        reason="Synthetic test owner decision",
        payload=request,
    )
    envelope = owner_auth.local_confirmation_options(
        data_dir=tmp_path, binding=binding, now=START + timedelta(minutes=6)
    )
    confirm: dict[str, Any] = dict(
        data_dir=tmp_path,
        challenge_id=envelope["challenge_id"],
        confirmation_token=envelope["confirmation_token"],
        payload=request,
        now=START + timedelta(minutes=6),
    )
    result = owner_auth.verify_local_confirmation(**confirm)
    assert result["actor"] == "owner:local-confirmation"
    store.review_research_contract(project_id, cid, **kwargs)
    with pytest.raises(DataError, match="already used"):
        owner_auth.verify_local_confirmation(**confirm)


def _pilot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    project_id: str = PROJECT_ID,
) -> None:
    """Put one approved rule contract in deep research, as a store from before the cut holds it.

    The rule D0 run writer and reader are gone, so the fixture stands in for a D0 run that the
    retired reader admitted. Only the two D0 run readers are replaced, for the rest of the test,
    because case reads reverify the D0 run; the D1 reservation guards under test run unchanged.
    """
    from datetime import timedelta

    from tests.unit.test_research_control_store import START

    _approve(tmp_path, project_id=project_id)
    store = ControlStore(tmp_path)
    cid = str(store.research_case_summary(project_id)["active_contract_id"])
    acceptance_sha = hashlib.sha256(b"retired rule D0 acceptance").hexdigest()
    run_id = hashlib.sha256(f"retired rule D0 run {cid}".encode()).hexdigest()[:16]
    manifest = {"artifacts": {"d0_acceptance.json": {"sha256": acceptance_sha}}}
    monkeypatch.setattr(ControlStore, "_require_research_run", lambda self, run_id, **_: run_id)
    monkeypatch.setattr(ControlStore, "_require_passing_d0_run", lambda self, **_: manifest)
    store.transition_research_phase(
        project_id,
        to_phase="pilot",
        contract_id=cid,
        actor="owner:local-confirmation",
        reason="Approved synthetic fixture",
        next_action="Run D0",
        responsibility="codex",
        at=START + timedelta(minutes=7),
    )
    store.record_research_attempt(
        project_id,
        cid,
        kind="d0-synthetic-pilot",
        status="completed",
        config_fingerprint="a" * 64,
        budget_used={},
        run_id=run_id,
        details={
            "attempt_number": 1,
            "evidence_zone": "D0",
            "d0_acceptance_ref": {
                "artifact": "d0_acceptance.json",
                "content_sha256": acceptance_sha,
            },
        },
        at=START + timedelta(minutes=10),
    )
    store.transition_research_phase(
        project_id,
        to_phase="deep_research",
        contract_id=cid,
        actor="synthetic-test-agent",
        reason="Verified D0 mechanics",
        next_action="Reserve one synthetic native trial",
        responsibility="codex",
        at=START + timedelta(minutes=11),
    )


def test_rule_approval_requires_real_consumed_confirmation(tmp_path: Path) -> None:
    _approve(tmp_path)


@pytest.mark.parametrize(
    "field",
    [
        "schema",
        "rules_spec",
        "control_spec",
        "bars",
        "warmup_bars",
        "cutoff",
        "data_sha256",
        "economics",
        "price_unit",
        "horizon_bars",
        "authority",
    ],
)
def test_costed_request_changes_fail_before_effects(field: str) -> None:
    import json

    from alpha_cli._native_rule_economics import CostedRuleStudy, fixed_costed_study

    document = fixed_costed_study().to_dict()
    document[field] = "changed"
    with pytest.raises(DataError, match="data/cutoff/economics/version"):
        CostedRuleStudy(json.dumps(document, sort_keys=True, separators=(",", ":")))


@pytest.mark.parametrize("version", [0, 3, True, 1.0, "1"])
def test_rule_unknown_operator_versions_fail_closed(tmp_path: Path, version: object) -> None:
    from alpha_cli._native_rule_protocol import validate_rule_contract

    store = ControlStore(tmp_path)
    _, payload = _draft(store)
    protocol = cast(dict[str, Any], payload["protocol"])
    protocol["d0_operator"]["version"] = version
    with pytest.raises(DataError, match="version or binding"):
        validate_rule_contract(payload)


def test_real_discovery_is_blocked_without_reading_data() -> None:
    from alpha_cli._native_rule_protocol import real_discovery_readiness

    result = real_discovery_readiness(
        {"instrument": "BTCUSDT", "discovery_start": "2020", "discovery_end": "2022"}
    )
    assert result["status"] == "blocked"
    assert result["effects_started"] is False
    assert "snapshot_sha256" in cast(list[str], result["missing_fields"])
    assert "owner_frozen_contract" in cast(list[str], result["missing_fields"])


def test_reapproved_renamed_project_cannot_reset_trial_exposure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import timedelta

    import tests.unit.test_research_control_store as fixtures
    from tests.unit.test_research_control_store import START, _native_d1_job

    first_job = "99aa3c1e-854b-4c96-b91f-f023820f2851"
    second_job = "26fa5abb-a18f-40d0-bef5-05cb0573160a"
    second_project = "ad1357e3-4ddc-42fa-968a-aedc503324bb"
    root = tmp_path
    _pilot(root, monkeypatch)
    store = ControlStore(root)
    cid = str(store.research_case_summary(PROJECT_ID)["active_contract_id"])
    _, reservation = _native_d1_job(
        store, cid, job_id=first_job, started_at=START + timedelta(minutes=12)
    )
    assert store.get_job(first_job)["job_id"] == first_job
    with store._transaction(write=False) as connection:
        assert not connection.execute(
            "SELECT 1 FROM job_events WHERE job_id=? AND event_type LIKE 'native_%'",
            (first_job,),
        ).fetchall()
    before = store.research_case_summary(PROJECT_ID)["elapsed_budget"]
    store.record_research_attempt(
        PROJECT_ID,
        cid,
        kind="d1-deep-research",
        status="failed",
        config_fingerprint=str(reservation["config_fingerprint"]),
        budget_used={},
        error="Synthetic inert proposal stopped before any process claim",
        details={"attempt_number": 1, "evidence_zone": "D1"},
        launch_reservation_id=str(reservation["reservation_id"]),
        at=START + timedelta(minutes=13),
    )
    store.set_job_status(
        first_job,
        "failed",
        terminal_error="Synthetic no-process failure",
        at=START + timedelta(minutes=13),
    )
    store.transition_research_execution(
        PROJECT_ID,
        to_state="failed",
        contract_id=cid,
        actor="system",
        reason="Inert synthetic trial failed",
        next_action="Inspect retained charge",
        responsibility="owner",
        blocker="No process was started",
        recovery="No retry allowed",
        at=START + timedelta(minutes=14),
    )
    assert store.heavyweight_job_capacity()["active_count"] == 0
    assert store.research_case_summary(PROJECT_ID)["elapsed_budget"] == before
    _pilot(root, monkeypatch, project_id=second_project)
    second_cid = str(store.research_case_summary(second_project)["active_contract_id"])
    assert second_cid != cid
    with monkeypatch.context() as scoped:
        # Select the second synthetic project in the existing inert-job fixture helper.
        scoped.setattr(fixtures, "PROJECT_ID", second_project)
        with pytest.raises(DataError, match="one trial exposure"):
            _native_d1_job(
                store, second_cid, job_id=second_job, started_at=START + timedelta(minutes=12)
            )
    with store._transaction(write=False) as connection:
        assert not connection.execute(
            "SELECT 1 FROM job_events WHERE job_id=? AND event_type LIKE 'native_%'",
            (second_job,),
        ).fetchall()
    assert store.get_job(second_job)["job_id"] == second_job
    assert not (root / f"payload-{first_job}").exists()
    assert not (root / f"payload-{second_job}").exists()
    with store._transaction(write=False) as connection:
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM research_launch_reservations WHERE phase='deep_research'"
            ).fetchone()[0]
            == 1
        )


@pytest.mark.parametrize("costed", [False, True])
def test_qualified_installed_bytes_are_rechecked_before_admission(
    monkeypatch: pytest.MonkeyPatch, costed: bool, configured_rule_source: Path
) -> None:
    from alpha_cli._native_rule_environment import WORKER, measure_rule_environment

    runtime = WORKER / (".venv-economics-qualified" if costed else ".venv-rule-qualified")
    target = runtime / "lib/python3.12/site-packages/alpha_strategies/rules.py"
    original = Path.read_bytes

    def changed_read(path: Path) -> bytes:
        raw = original(path)
        return raw + b"\n# substituted bytes\n" if path == target else raw

    monkeypatch.setattr(Path, "read_bytes", changed_read)
    with pytest.raises(DataError, match="installed rule runtime bytes changed"):
        measure_rule_environment(costed)


def test_runtime_inventory_rejects_cache_and_symlink(tmp_path: Path) -> None:
    from alpha_cli._native_rule_environment import _files

    cached = tmp_path / "stale.pyc"
    cached.write_bytes(b"unqualified bytecode")
    with pytest.raises(DataError, match="unqualified bytecode"):
        _files(tmp_path)
    cached.unlink()
    (tmp_path / "linked.py").symlink_to(Path(__file__))
    with pytest.raises(DataError, match="package symlink"):
        _files(tmp_path)
