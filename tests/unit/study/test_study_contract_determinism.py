"""Cross-process and golden identity checks for study V1 contracts."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from alpha_research import ResearchArtifactRef
from alpha_study import FeatureInputRefV1, FeatureValueV1

ROOT = Path(__file__).parents[3]
HASH = "a" * 64
GOLDEN_FEATURE_SHA256 = "87b124fea6d77f913a616b70b55c68eb631f7b9456e09af216d7a09e7c0877bb"
GOLDEN_FEATURE_BYTES_SHA256 = "3d9f2e8d6893c8551750f776a29f4198d52309371476caedae91266a4cd56e1d"
GOLDEN_OPERATOR_SHA256 = "1e50b85c3c9f271661acd37b5acaa09ac38e61dad8cb0903cc02b762d5b6331f"
GOLDEN_OPERATOR_BYTES_SHA256 = "c8bb882774a36c3844059d296811ee5938d0a86119be535718117b24ffd41688"


def _feature() -> FeatureValueV1:
    base = datetime(2026, 1, 1, 12, tzinfo=UTC)
    source = FeatureInputRefV1(
        artifact=ResearchArtifactRef("bars", "table", "application/json", HASH, 10, 1),
        input_available_at=base,
        snapshot_id="snapshot-1",
        snapshot_manifest_sha256=HASH,
        provider="tiingo",
        data_family="daily_bars",
        frequency="1d",
        venue="XNAS",
    )
    return FeatureValueV1(
        feature_id="geometry.depth",
        role="geometry",
        value=1.5,
        value_type="float",
        observed_at=base + timedelta(hours=1),
        available_at=base + timedelta(hours=3),
        vintage_at=base,
        vintage_id="v1",
        sources=(source,),
        computation_sha256=HASH,
        unit="ratio",
        venue="XNAS",
    )


def _subprocess_bytes(*, seed: str, timezone: str) -> bytes:
    code = (
        "import json; "
        "from tests.unit.study.test_study_contract_determinism import _feature; "
        "print(json.dumps(_feature().to_dict(), sort_keys=True, "
        "separators=(',', ':'), allow_nan=False))"
    )
    environment = os.environ.copy()
    environment["PYTHONHASHSEED"] = seed
    environment["TZ"] = timezone
    return subprocess.check_output(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=environment,
    ).strip()


def _operator_subprocess_bytes(*, seed: str, timezone: str) -> bytes:
    code = (
        "import json; "
        "from alpha_study import OperatorRegistrationV1; "
        "value=OperatorRegistrationV1.from_registry('double_bottom.v1'); "
        "print(json.dumps(value.to_dict(), sort_keys=True, "
        "separators=(',', ':'), allow_nan=False))"
    )
    environment = os.environ.copy()
    environment["PYTHONHASHSEED"] = seed
    environment["TZ"] = timezone
    return subprocess.check_output([sys.executable, "-c", code], cwd=ROOT, env=environment).strip()


def test_study_contract_identity_is_golden_and_environment_independent() -> None:
    utc_bytes = _subprocess_bytes(seed="1", timezone="UTC")
    brisbane_bytes = _subprocess_bytes(seed="999", timezone="Australia/Brisbane")

    assert utc_bytes == brisbane_bytes
    payload = json.loads(utc_bytes)
    assert payload["content_sha256"] == GOLDEN_FEATURE_SHA256
    assert hashlib.sha256(utc_bytes).hexdigest() == GOLDEN_FEATURE_BYTES_SHA256


def test_registered_operator_identity_is_golden_and_environment_independent() -> None:
    utc_bytes = _operator_subprocess_bytes(seed="1", timezone="UTC")
    brisbane_bytes = _operator_subprocess_bytes(seed="999", timezone="Australia/Brisbane")

    assert utc_bytes == brisbane_bytes
    payload = json.loads(utc_bytes)
    assert payload["content_sha256"] == GOLDEN_OPERATOR_SHA256
    assert hashlib.sha256(utc_bytes).hexdigest() == GOLDEN_OPERATOR_BYTES_SHA256
