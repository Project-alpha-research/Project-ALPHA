"""Portable artificial daily case shared by other daily contract tests; no market study.

The profile/source/image measurements are deterministic external-runtime test ports. The frozen
study, normalized query, immutable snapshots, consumed owner confirmation, D0 receipt, typed
NativeLaunch and ControlStore transactions are the real code.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from alpha_cli._native_daily_rule_study import DailyRuleStudyV1
from alpha_cli._native_loop_admission import NativeLaunch
from alpha_cli.control_store import ControlStore
from tests.unit import test_native_daily_rule_lifecycle as lifecycle


@dataclass(frozen=True)
class PortableCase:
    root: Path
    store: ControlStore
    contract_id: str
    runtime_profile: Path
    launch: NativeLaunch


@pytest.fixture
def portable_case(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> PortableCase:
    import alpha_cli._native_daily_rule_container as container
    import alpha_cli._native_loop_admission as admission
    import alpha_cli._native_rule_environment as runtime

    source = tmp_path / "artificial-runtime-port"
    source.mkdir()
    profile = source / "profile.json"
    profile.write_text('{"schema":"ArtificialRuntimeMeasurementPortV1","revision":1}')

    def measure(costed: bool = False) -> str:
        assert costed is True
        return hashlib.sha256(profile.read_bytes()).hexdigest()

    def proposal(selected: Path, mode: str, study: object = None) -> str:
        assert selected == source and mode == "INCONCLUSIVE"
        assert isinstance(study, DailyRuleStudyV1)
        return hashlib.sha256(
            json.dumps(
                {
                    "profile": measure(True),
                    "study": study.content_sha256,
                    "implementation": runtime.rule_implementation_fingerprints(
                        True, daily_study=study
                    ),
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()

    for module in (runtime, lifecycle):
        monkeypatch.setattr(module, "measure_rule_environment", measure)
    monkeypatch.setattr(
        container,
        "daily_container_profile",
        lambda: {
            "image_id": "sha256:" + hashlib.sha256(b"artificial image identity port").hexdigest(),
        },
    )
    monkeypatch.setattr(admission, "measure_native_proposal", proposal)
    monkeypatch.setenv("ALPHA_RDAGENT_SOURCE", str(source))
    monkeypatch.setenv("ALPHA_DATA_DIR", str(tmp_path))
    store, contract_id, launch = lifecycle._case(tmp_path, monkeypatch, source)
    return PortableCase(tmp_path, store, contract_id, profile, launch)
