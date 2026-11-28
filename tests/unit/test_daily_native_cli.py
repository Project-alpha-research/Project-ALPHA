"""Public daily CLI wiring with artificial data; no real-market acceptance or user approval."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from alpha_cli import research_cmds
from alpha_cli._native_daily_rule_protocol import daily_operator, sha, study_from_contract
from alpha_cli.control_store import ControlStore
from alpha_cli.main import app
from tests.unit.test_native_daily_rule_admission import _contract
from tests.unit.test_native_daily_rule_lifecycle import _case, _reservations
from tests.unit.test_native_rule_authority import configured_rule_source as configured_rule_source
from tests.unit.test_research_control_store import PROJECT_ID


def test_daily_d0_dispatch_publishes_closed_mechanics_with_its_bound_hash(tmp_path: Path) -> None:
    payload = _contract(tmp_path)
    expected = sha(
        {"runtime": "DailyRuleD0V1", "operator": daily_operator(study_from_contract(payload))}
    )
    assert research_cmds._validate_registered_d0_contract(payload) == daily_operator(
        study_from_contract(payload)
    )
    assert research_cmds._registered_d0_execution_fingerprint(payload) == expected
    manifest = research_cmds._run_registered_d0_pilot(
        tmp_path,
        project_id=PROJECT_ID,
        contract_id="rc_" + "e" * 64,
        contract=payload,
    )
    assert manifest["command"] == "research_daily_rule_pilot_v1"
    assert manifest["execution_fingerprint"] == expected
    assert manifest["evidence_zone"] == "D0"
    assert manifest["real_market_evidence"] is False
    assert manifest["data_origin"] == "artificial_fixture"
    assert manifest["scientific_acceptance"] == "not_admitted"
    assert set(manifest["artifacts"]) == {"baseline.json", "control.json", "d0_acceptance.json"}


@pytest.mark.parametrize("crowding", [False, True])
def test_existing_non_daily_d0_dispatch_and_hash_are_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, crowding: bool
) -> None:
    payload = {
        "protocol": {
            "d0_operator": {"name": "bybit_btcusdt_crowding_reversal" if crowding else "legacy"}
        }
    }
    validator = "validate_crypto_d0_contract" if crowding else "validate_d0_pilot_contract"
    fingerprinter = "crypto_d0_execution_fingerprint" if crowding else "d0_execution_fingerprint"
    runner = "run_crypto_crowding_pilot" if crowding else "run_synthetic_pilot"
    calls: list[tuple[str, object]] = []

    def validate(value: object) -> dict[str, object]:
        calls.append(("validate", value))
        return {"selected": validator}

    def fingerprint(value: object) -> str:
        calls.append(("fingerprint", value))
        return "unchanged-hash"

    def run(root: Path, **kwargs: object) -> dict[str, Any]:
        calls.append(("run", (root, kwargs)))
        return {"selected": runner}

    monkeypatch.setattr(research_cmds, validator, validate)
    monkeypatch.setattr(research_cmds, fingerprinter, fingerprint)
    monkeypatch.setattr(research_cmds, runner, run)
    assert research_cmds._validate_registered_d0_contract(payload) == {"selected": validator}
    assert research_cmds._registered_d0_execution_fingerprint(payload) == "unchanged-hash"
    assert research_cmds._run_registered_d0_pilot(
        tmp_path, project_id=PROJECT_ID, contract_id="contract", contract=payload
    ) == {"selected": runner}
    assert calls == [
        ("validate", payload),
        ("fingerprint", payload),
        (
            "run",
            (tmp_path, {"project_id": PROJECT_ID, "contract_id": "contract", "contract": payload}),
        ),
    ]


def test_public_daily_pilot_uses_real_confirmation_and_closed_d0(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, configured_rule_source: Path
) -> None:
    class StopBeforeReservation(Exception):
        pass

    reserve = ControlStore.reserve_d0_research_launch

    def stop(*args: Any, **kwargs: Any) -> Any:
        raise StopBeforeReservation

    # Reuse the genuine fixture owner ceremony, stopping immediately before its internal D0
    # reservation so the public command, rather than the fixture helper, performs that stage.
    monkeypatch.setattr(ControlStore, "reserve_d0_research_launch", stop)
    with pytest.raises(StopBeforeReservation):
        _case(tmp_path, monkeypatch, configured_rule_source)
    monkeypatch.setattr(ControlStore, "reserve_d0_research_launch", reserve)
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    result = CliRunner().invoke(app, ["research", "run", "pilot", PROJECT_ID, "--json"])
    assert result.exit_code == 0, result.output
    response = json.loads(result.output)
    assert response["manifest"]["command"] == "research_daily_rule_pilot_v1"
    assert response["manifest"]["real_market_evidence"] is False
    assert response["case"]["phase"] == "deep_research"
    assert (
        response["attempt"]["config_fingerprint"] == response["manifest"]["execution_fingerprint"]
    )
    assert len(_reservations(ControlStore(tmp_path))) == 1


def test_daily_draft_command_and_native_entry_modules_are_gone() -> None:
    result = CliRunner().invoke(app, ["research", "--help"])
    assert result.exit_code == 0, result.output
    assert "draft-daily" not in result.output
    assert "draft" in result.output
    for module in ("alpha_cli.daily_native_cmds", "alpha_cli._native_rule_completion"):
        assert importlib.util.find_spec(module) is None, module
