"""Actual native worker with artificial data; never real-market research acceptance."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from alpha_cli import owner_auth
from alpha_cli._native_daily_rule_protocol import draft_daily_contract
from alpha_cli._native_daily_rule_study import (
    DailyRuleStudyV1,
    bind_daily_study,
    daily_rule_terms_proposal,
)
from alpha_cli._native_loop_admission import NativeLaunch
from alpha_cli._native_rule_artifacts import d0_fingerprint, publish_rule_run
from alpha_cli._native_rule_authority import RuleAuthority
from alpha_cli._native_rule_environment import (
    measure_rule_environment,
    rule_implementation_fingerprints,
)
from alpha_cli.control_store import ControlStore, research_case_revision
from alpha_cli.crypto_price_snapshot_query import query_binance_daily_price_snapshot
from alpha_cli.native_supervisor import (
    prepare_daily_workspace,
)
from alpha_core import DataError
from tests.unit.test_crypto_price_snapshot_query import _full_discovery_fixture
from tests.unit.test_native_rule_authority import configured_rule_source as configured_rule_source
from tests.unit.test_research_control_store import (
    PROJECT_ID,
    START,
    _d0_acceptance_ref,
)


def _reservations(store: ControlStore) -> list[dict[str, object]]:
    with store._transaction(write=False) as connection:
        return [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM research_launch_reservations ORDER BY reservation_id"
            ).fetchall()
        ]


def _case(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    source: Path,
    *,
    project_id: str = PROJECT_ID,
    study: DailyRuleStudyV1 | None = None,
    prepare_workspace: bool = True,
) -> tuple[ControlStore, str, NativeLaunch]:
    """Genuine disposable storage/query + test owner ceremony, no invented authority rows."""
    import alpha_cli.crypto_bulk_store as backend
    from alpha_cli._native_daily_rule_container import daily_container_profile

    if study is None:
        try:
            daily_container_profile()
        except DataError as error:
            # Same gating as an absent ALPHA_RDAGENT_SOURCE: a machine without the qualified
            # image cannot run these tests, which is reported as a skip, never a failure.
            pytest.skip(
                f"qualified daily container image required ({error}); see "
                "workers/rdagent/README.md and scripts/setup_rdagent.sh --with-daily-container"
            )
        bulk, snapshot, manifest_id = _full_discovery_fixture(root)
        config = root / "crypto" / "storage-config.json"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text('{"artificial_fixture":"callback-backed test volume"}')
        snapshots = root / "crypto" / "snapshots"
        snapshots.mkdir()
        (snapshots / (snapshot.snapshot_id + ".json")).write_text(json.dumps(snapshot.to_dict()))
        end = datetime(2023, 1, 1, tzinfo=UTC)
        query = query_binance_daily_price_snapshot(
            snapshot,
            bulk,
            normalized_manifest_ids=(manifest_id,),
            start=datetime(2020, 1, 1, tzinfo=UTC),
            end=end,
            available_by=end,
        )
        economics, resources = daily_rule_terms_proposal()
        study = bind_daily_study(
            query,
            snapshot_sha256=snapshot.snapshot_id,
            runtime_profile_sha256=measure_rule_environment(True),
            container_image_id=daily_container_profile()["image_id"],
            storage_config_sha256=hashlib.sha256(config.read_bytes()).hexdigest(),
            economics=economics,
            resources=resources,
            data_origin="artificial_fixture",
        )
        monkeypatch.setattr(backend, "configured_crypto_bulk_store", lambda selected: bulk)
    fingerprints = rule_implementation_fingerprints(True, daily_study=study)
    store = ControlStore(root)
    store.create_project(
        name="Artificial daily native lifecycle",
        hypothesis="Mechanics only",
        falsification_criterion="Reject changed bindings",
        project_id=project_id,
        at=START,
    )
    reference = store.create_research_source(
        project_id,
        title="Artificial fixture",
        locator="artificial:native-daily",
        provider="synthetic",
        access_mode="metadata_only",
        metadata={"data_origin": "artificial_fixture"},
        at=START,
    )
    pack = store.create_research_source_pack(
        project_id,
        source_ids=[str(reference["source_id"])],
        definition={"data_origin": "artificial_fixture"},
        at=START,
    )
    payload = draft_daily_contract(
        str(pack["pack_id"]),
        fingerprints,
        {
            "variants": 5,
            "wall_seconds": 60,
            "source_requests": 0,
            "rdagent_native_v1_model_calls": 0,
            "rdagent_native_v1_input_tokens": 0,
            "rdagent_native_v1_output_tokens": 0,
            "rdagent_native_v1_tool_calls": 0,
            "rdagent_native_v1_loop_steps": 5,
            "rdagent_native_v1_cpu_milliseconds": 60000,
        },
        study,
    )
    created = store.create_research_contract(
        project_id,
        scope="exploration",
        payload=payload,
        created_by="test-agent",
        author_kind="agent",
        at=START,
    )
    cid = str(created["contract_id"])
    for phase in ("triage", "exploration_review"):
        store.transition_research_phase(
            project_id,
            to_phase=cast(Any, phase),
            contract_id=cid,
            actor="test-agent",
            reason="Artificial fixture",
            next_action="Review",
            responsibility="owner",
            at=START,
        )
    request = {"contract_id": cid}
    binding = owner_auth.action_binding(
        data_dir=root,
        action_type="approve_exploration",
        project_id=project_id,
        artifact_hash=cid.removeprefix("rc_"),
        expected_case_revision=research_case_revision(store.research_case_summary(project_id)),
        consequence_summary="Artificial native mechanics only",
        reason="Test ceremony",
        payload=request,
    )
    envelope = owner_auth.local_confirmation_options(data_dir=root, binding=binding, now=START)
    owner_auth.verify_local_confirmation(
        data_dir=root,
        challenge_id=str(envelope["challenge_id"]),
        confirmation_token=str(envelope["confirmation_token"]),
        payload=request,
        now=START,
    )
    store.review_research_contract(
        project_id,
        cid,
        scope="exploration",
        decision="approve",
        actor="owner:local-confirmation",
        actor_kind="human",
        reason="Artificial fixture",
        at=START,
    )
    store.transition_research_phase(
        project_id,
        to_phase="pilot",
        contract_id=cid,
        actor="test-agent",
        reason="D0 mechanics",
        next_action="Run D0",
        responsibility="codex",
        at=START,
    )
    store.transition_research_execution(
        project_id,
        to_state="queued",
        contract_id=cid,
        actor="test-agent",
        reason="D0",
        next_action="Run D0",
        responsibility="codex",
        at=START,
    )
    fingerprint = d0_fingerprint(payload)
    reservation = store.reserve_d0_research_launch(
        project_id, cid, config_fingerprint=fingerprint, at=START
    )
    manifest = publish_rule_run(
        root,
        project_id=project_id,
        contract_id=cid,
        contract=payload,
        execution_fingerprint=fingerprint,
    )
    store.record_research_attempt(
        project_id,
        cid,
        kind="d0-synthetic-pilot",
        status="completed",
        config_fingerprint=fingerprint,
        budget_used={},
        run_id=manifest["run_id"],
        details={
            "attempt_number": 1,
            "evidence_zone": "D0",
            "d0_acceptance_ref": _d0_acceptance_ref(root, manifest["run_id"]),
        },
        launch_reservation_id=str(reservation["reservation_id"]),
        at=START,
    )
    store.transition_research_execution(
        project_id,
        to_state="idle",
        contract_id=cid,
        actor="test-agent",
        reason="D0 complete",
        next_action="Native",
        responsibility="codex",
        at=START,
    )
    store.transition_research_phase(
        project_id,
        to_phase="deep_research",
        contract_id=cid,
        actor="test-agent",
        reason="D0 complete",
        next_action="Native",
        responsibility="codex",
        at=START,
    )
    authority = RuleAuthority(root, project_id, cid)
    if prepare_workspace:
        prepare_daily_workspace(authority)
    launch = NativeLaunch(source, "INCONCLUSIVE", study=study, authority=authority)
    return store, cid, launch


@pytest.mark.skipif(sys.platform != "linux", reason="requires Linux qualified native profile")
def test_consumed_daily_approval_rejects_changed_execution_guards_before_new_launch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    configured_rule_source: Path,
) -> None:
    from alpha_cli import _native_rule_environment as environment

    root = tmp_path.resolve()
    store, cid, launch = _case(root, monkeypatch, configured_rule_source)
    before = _reservations(store)
    read_bytes = Path.read_bytes
    paths = (
        Path(environment.__file__).with_name("_native_daily_rule_container.py"),
        Path(environment.__file__).resolve().parents[4]
        / "workers/rdagent/daily_container_entry.py",
    )
    for changed in paths:

        def mutated(path: Path, target: Path = changed) -> bytes:
            original = read_bytes(path)
            return (
                original + b"\n# independent mutation of approved execution guard"
                if path == target
                else original
            )

        with monkeypatch.context() as patch:
            patch.setattr(Path, "read_bytes", mutated)
            with pytest.raises(DataError, match="code/runtime differs from exact owner approval"):
                NativeLaunch(
                    configured_rule_source,
                    "INCONCLUSIVE",
                    study=launch.study,
                    authority=RuleAuthority(root, PROJECT_ID, cid),
                )
        assert _reservations(ControlStore(root)) == before
