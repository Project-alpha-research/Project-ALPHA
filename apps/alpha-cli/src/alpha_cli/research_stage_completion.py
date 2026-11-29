"""D0, D1 and D2 stage completion: recover finished runs and record their results."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from alpha_cli._cli_json import emit as _emit
from alpha_cli._research_cmd_parts import _manifest_artifact_sha256, _post_d0_route
from alpha_cli.control_store import ControlStore
from alpha_cli.research_d1 import D1_ANALYSES_ARTIFACT, D1_EVIDENCE_ARTIFACT
from alpha_cli.research_d2 import D2_EVIDENCE_ARTIFACT
from alpha_core import DataError

_D1_NEXT_ACTION_AFTER = (
    "Owner reviews the D1 evidence, then drafts a confirmation contract or records an "
    "early decision."
)

_D2_NEXT_ACTION_AFTER = "Owner accepts, rejects, or revises the research conclusion."


def _recover_completed_d1(
    store: ControlStore,
    project_id: str,
    contract_id: str,
    payload: Mapping[str, object],
    case: Mapping[str, object],
    execution_state: str,
    *,
    json_out: bool,
) -> bool:
    latest_attempt_id = case.get("latest_attempt_id")
    if isinstance(latest_attempt_id, str) and isinstance(case.get("latest_run_id"), str):
        recovered = store.verified_research_attempt(project_id, latest_attempt_id)
        recovered_attempt = cast(dict[str, object], recovered["attempt"])
        recovered_manifest = cast(dict[str, object], recovered["manifest"])
        if (
            recovered_attempt.get("status") == "completed"
            and recovered_attempt.get("kind") == "d1-deep-research"
            and recovered_attempt.get("phase") == "deep_research"
            and recovered_attempt.get("contract_id") == contract_id
            and recovered_manifest.get("evidence_zone") == "D1"
        ):
            if execution_state in {"queued", "running"}:
                active_job_id = case.get("active_job_id")
                if isinstance(active_job_id, str):
                    active_job = store.get_job(active_job_id)
                    if active_job.get("status") in {"queued", "running"}:
                        raise DataError(
                            "completed D1 attempt is awaiting durable job reconciliation; "
                            "its owner host is unverified"
                        )
                store.transition_research_execution(
                    project_id,
                    to_state="idle",
                    contract_id=contract_id,
                    actor="system",
                    reason="recovered the completed immutable D1 run after interruption",
                    next_action=_D1_NEXT_ACTION_AFTER,
                    responsibility="owner",
                    checkpoint="d1:complete",
                )
            recovered_case = store.research_case_summary(project_id)
            _emit(
                {
                    "manifest": recovered_manifest,
                    "attempt": recovered_attempt,
                    "case": recovered_case,
                },
                json_out=json_out,
                fallback=(
                    f"recovered D1 run {recovered_manifest['run_id']}; owner review required"
                ),
            )
            return True

    return False


def _recover_completed_d2(
    store: ControlStore,
    project_id: str,
    contract_id: str,
    payload: Mapping[str, object],
    case: Mapping[str, object],
    execution_state: str,
    *,
    json_out: bool,
) -> bool:
    phase = str(case["phase"])
    latest_attempt_id = case.get("latest_attempt_id")
    if isinstance(latest_attempt_id, str) and isinstance(case.get("latest_run_id"), str):
        recovered = store.verified_research_attempt(project_id, latest_attempt_id)
        recovered_attempt = cast(dict[str, object], recovered["attempt"])
        recovered_manifest = cast(dict[str, object], recovered["manifest"])
        if (
            recovered_attempt.get("status") == "completed"
            and recovered_attempt.get("kind") == "sealed-confirmation"
            and recovered_attempt.get("phase") == "sealed_confirmation"
            and recovered_attempt.get("contract_id") == contract_id
            and recovered_manifest.get("evidence_zone") == "D2"
        ):
            # Finish the interrupted tail exactly once: consume -> owner decision ->
            # idle. Each step is skipped when the crash already got past it.
            if case.get("d2_state") == "authorized":
                store.transition_research_d2_state(
                    project_id,
                    contract_id,
                    to_state="consumed",
                    actor="system",
                    reason="recovered the completed immutable one-shot confirmation",
                )
            if phase == "sealed_confirmation":
                store.transition_research_phase(
                    project_id,
                    to_phase="research_decision",
                    contract_id=contract_id,
                    actor="system",
                    reason=(
                        "the one-shot D2 confirmation completed with mechanically verified evidence"
                    ),
                    next_action=_D2_NEXT_ACTION_AFTER,
                    responsibility="owner",
                )
            if execution_state in {"queued", "running"}:
                store.transition_research_execution(
                    project_id,
                    to_state="idle",
                    contract_id=contract_id,
                    actor="system",
                    reason="recovered the completed immutable D2 run after interruption",
                    next_action=_D2_NEXT_ACTION_AFTER,
                    responsibility="owner",
                    checkpoint="d2:complete",
                )
            recovered_case = store.research_case_summary(project_id)
            _emit(
                {
                    "manifest": recovered_manifest,
                    "attempt": recovered_attempt,
                    "case": recovered_case,
                },
                json_out=json_out,
                fallback=(
                    f"recovered D2 confirmation run {recovered_manifest['run_id']}; "
                    "owner decision required"
                ),
            )
            return True

    return False


def _recover_completed_d0(
    store: ControlStore,
    project_id: str,
    contract_id: str,
    payload: Mapping[str, object],
    case: Mapping[str, object],
    execution_state: str,
    *,
    json_out: bool,
) -> bool:
    latest_attempt_id = case.get("latest_attempt_id")
    if (
        execution_state in {"idle", "queued"}
        and isinstance(latest_attempt_id, str)
        and isinstance(case.get("latest_run_id"), str)
    ):
        recovered = store.verified_research_attempt(project_id, latest_attempt_id)
        recovered_attempt = cast(dict[str, object], recovered["attempt"])
        recovered_manifest = cast(dict[str, object], recovered["manifest"])
        if (
            recovered_attempt.get("status") == "completed"
            and recovered_attempt.get("kind") == "d0-synthetic-pilot"
            and recovered_attempt.get("phase") == "pilot"
            and recovered_attempt.get("contract_id") == contract_id
            and recovered_manifest.get("evidence_zone") == "D0"
        ):
            next_phase, next_action, responsibility = _post_d0_route(payload)
            if execution_state == "queued":
                store.transition_research_execution(
                    project_id,
                    to_state="idle",
                    contract_id=contract_id,
                    actor="system",
                    reason="recovered the completed immutable D0 run after interruption",
                    next_action=next_action,
                    responsibility=responsibility,
                    checkpoint="d0:complete",
                )
            store.transition_research_phase(
                project_id,
                to_phase=next_phase,
                contract_id=contract_id,
                actor="system",
                reason="recovered the verified completed D0 attempt after interruption",
                next_action=next_action,
                responsibility=responsibility,
            )
            recovered_case = store.research_case_summary(project_id)
            _emit(
                {
                    "manifest": recovered_manifest,
                    "attempt": recovered_attempt,
                    "case": recovered_case,
                },
                json_out=json_out,
                fallback=(
                    f"recovered D0 pilot {recovered_manifest['run_id']}; owner disposition required"
                ),
            )
            return True

    return False


def _record_completed_d1(
    store: ControlStore,
    project_id: str,
    contract_id: str,
    manifest: Mapping[str, Any],
    attempt_number: int,
    job_id: str,
    *,
    data_dir: Path,
) -> tuple[dict[str, object], dict[str, object]]:
    # The run is published and immutable. As with D0, a store write failure past this
    # point must never fabricate a failed attempt.
    run_id = str(manifest["run_id"])
    run_dir = data_dir / "runs" / run_id
    analyses = json.loads((run_dir / D1_ANALYSES_ARTIFACT).read_text(encoding="utf-8"))
    variants_used = int(analyses["measurements"]["budget"]["variants_used"])
    try:
        attempt = store.record_research_attempt(
            project_id,
            contract_id,
            kind="d1-deep-research",
            status="completed",
            config_fingerprint=str(manifest["execution_fingerprint"]),
            budget_used={"variants": variants_used},
            details={
                "attempt_number": attempt_number,
                "evidence_zone": "D1",
                "finding": (
                    "The frozen analysis plan executed on the discovery share; findings "
                    "were mechanically re-verified from raw measurements."
                ),
                "gate_packet_evidence_ref": {
                    "artifact": D1_EVIDENCE_ARTIFACT,
                    "content_sha256": _manifest_artifact_sha256(manifest, D1_EVIDENCE_ARTIFACT),
                },
            },
            run_id=run_id,
        )
    except Exception as record_error:
        raise DataError(
            f"the D1 deep run completed and published immutable run {run_id}, but "
            "recording its completed attempt failed; no failed attempt was fabricated. "
            "Inspect the control store, then re-run deep research: the identical run "
            f"republishes idempotently: {record_error}"
        ) from record_error
    store.append_job_result(job_id, {"run_id": run_id})
    store.set_job_status(job_id, "succeeded", result_run_id=run_id)
    store.transition_research_execution(
        project_id,
        to_state="idle",
        contract_id=contract_id,
        actor="system",
        reason="the D1 deep run completed and its immutable evidence was recorded",
        next_action=_D1_NEXT_ACTION_AFTER,
        responsibility="owner",
        checkpoint="d1:complete",
    )
    case = store.research_case_summary(project_id)

    return attempt, case


def _record_completed_d2(
    store: ControlStore,
    project_id: str,
    contract_id: str,
    manifest: Mapping[str, Any],
    attempt_number: int,
    job_id: str,
) -> tuple[dict[str, object], dict[str, object]]:
    # The run is published and immutable. As with D0/D1, a store write failure past
    # this point must never fabricate a failed attempt.
    run_id = str(manifest["run_id"])
    try:
        attempt = store.record_research_attempt(
            project_id,
            contract_id,
            kind="sealed-confirmation",
            status="completed",
            config_fingerprint=str(manifest["execution_fingerprint"]),
            budget_used={"variants": 1},
            details={
                "attempt_number": attempt_number,
                "evidence_zone": "D2",
                "real_market_evidence": True,
                "finding": (
                    "The frozen primary executed exactly once on the sealed "
                    "confirmation share; the classification was mechanically "
                    "re-verified from raw measurements."
                ),
                "gate_packet_evidence_ref": {
                    "artifact": D2_EVIDENCE_ARTIFACT,
                    "content_sha256": _manifest_artifact_sha256(manifest, D2_EVIDENCE_ARTIFACT),
                },
            },
            run_id=run_id,
        )
    except Exception as record_error:
        raise DataError(
            f"the one-shot confirmation completed and published immutable run {run_id}, "
            "but recording its completed attempt failed; no failed attempt was "
            "fabricated. Inspect the control store, then re-run confirmation: the "
            f"identical run republishes idempotently: {record_error}"
        ) from record_error
    store.transition_research_d2_state(
        project_id,
        contract_id,
        to_state="consumed",
        actor="system",
        reason="the sealed confirmation share was read exactly once by the frozen primary",
    )
    store.transition_research_phase(
        project_id,
        to_phase="research_decision",
        contract_id=contract_id,
        actor="system",
        reason="the one-shot D2 confirmation completed with mechanically verified evidence",
        next_action=_D2_NEXT_ACTION_AFTER,
        responsibility="owner",
    )
    store.append_job_result(job_id, {"run_id": run_id})
    store.set_job_status(job_id, "succeeded", result_run_id=run_id)
    store.transition_research_execution(
        project_id,
        to_state="idle",
        contract_id=contract_id,
        actor="system",
        reason="the one-shot confirmation completed and its immutable evidence was recorded",
        next_action=_D2_NEXT_ACTION_AFTER,
        responsibility="owner",
        checkpoint="d2:complete",
    )
    case = store.research_case_summary(project_id)

    return attempt, case


def _record_completed_d0(
    store: ControlStore,
    project_id: str,
    contract_id: str,
    manifest: Mapping[str, Any],
    attempt_number: int,
    payload: Mapping[str, object],
    reservation_id: str,
) -> tuple[dict[str, object], dict[str, object]]:
    # The pilot succeeded and its immutable run is published. From here on, a store
    # write failure must never be recorded as a pilot failure: fabricating a terminal
    # 'failed' attempt would falsify the append-only ledger and mis-checkpoint the case.
    try:
        attempt = store.record_research_attempt(
            project_id,
            contract_id,
            kind="d0-synthetic-pilot",
            status="completed",
            config_fingerprint=str(manifest["execution_fingerprint"]),
            budget_used={},
            details={
                "attempt_number": attempt_number,
                "evidence_zone": "D0",
                "finding": (
                    "D0 detector, point-in-time timing, null, and power fixtures passed; this "
                    "is not real-market evidence."
                ),
                "d0_acceptance_ref": {
                    "artifact": "d0_acceptance.json",
                    "content_sha256": _manifest_artifact_sha256(manifest, "d0_acceptance.json"),
                },
            },
            run_id=str(manifest["run_id"]),
            launch_reservation_id=reservation_id,
        )
    except Exception as record_error:
        raise DataError(
            f"the D0 pilot completed and published immutable run {manifest['run_id']}, but "
            "recording its completed attempt failed; no failed attempt was fabricated. "
            "Inspect the control store, then `alpha research resume` and re-run the pilot: "
            "the identical run republishes idempotently and the attempt is recorded on "
            f"success: {record_error}"
        ) from record_error
    next_phase, next_action, responsibility = _post_d0_route(payload)
    store.transition_research_execution(
        project_id,
        to_state="idle",
        contract_id=contract_id,
        actor="system",
        reason="the D0 pilot completed and its immutable run was recorded",
        next_action=next_action,
        responsibility=responsibility,
        checkpoint="d0:complete",
    )
    store.transition_research_phase(
        project_id,
        to_phase=next_phase,
        contract_id=contract_id,
        actor="codex",
        reason="D0 detector, null, topology, and power fixtures passed",
        next_action=next_action,
        responsibility=responsibility,
    )
    case = store.research_case_summary(project_id)

    return attempt, case
