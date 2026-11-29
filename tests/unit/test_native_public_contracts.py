"""Public synthetic fixtures only: fail-closed verifier contracts of the native rule modules.

Nothing here is a qualified native runtime, source pin or rule profile. Every fixture is
synthetic, so a passing check proves only that the verifier refuses or accepts these exact
bytes.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from alpha_cli import _native_rule_environment
from alpha_cli._native_rule_environment import measure_rule_environment
from alpha_core import DataError

POSITIONS = ("alpha-core", "alpha-patterns", "alpha-strategies")
COSTED = (*POSITIONS, "alpha-backtest", "alpha-data")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write(path: Path, data: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return _sha(data)


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


class SyntheticRuntime:
    """A synthetic, unqualified rule runtime; its digest says nothing about qualification."""

    def __init__(self, root: Path, *, costed: bool, profile_costed: bool | None = None) -> None:
        self.root = root
        self.worker = root / "workers" / "rdagent"
        self.costed = costed
        self.runtime = self.worker / (
            ".venv-economics-qualified" if costed else ".venv-rule-qualified"
        )
        as_costed = costed if profile_costed is None else profile_costed
        sources: dict[str, dict[str, dict[str, str]]] = {}
        for name in COSTED if as_costed else POSITIONS:
            module = name.replace("-", "_")
            package = root / "packages" / name
            source_files = {
                f"src/{module}/__init__.py": _write(
                    package / "src" / module / "__init__.py", f"# {name}\n".encode()
                ),
                "pyproject.toml": _write(
                    package / "pyproject.toml", f'[project]\nname = "{name}"\n'.encode()
                ),
            }
            sources[name] = {"source_files": source_files}
        site_files = {
            "synthetic_dep/__init__.py": _write(
                self.runtime / "lib/python3.12/site-packages/synthetic_dep/__init__.py",
                b"VALUE = 1\n",
            )
        }
        lock = "economics-requirements.lock" if costed else "rule-requirements.lock"
        self.profile: dict[str, Any] = {
            "schema": "AlphaRuleWorkerProfileV1",
            "profile": "costed" if as_costed else "positions",
            "sources": sources,
            "site_files": site_files,
            "requirements_sha256": _write(self.worker / lock, b"synthetic-lock==1\n"),
            "root_lock_sha256": _write(root / "uv.lock", b"# synthetic root lock\n"),
        }
        _write(self.runtime / "bin/python", b"synthetic interpreter bytes\n")
        _write(self.runtime / "pyvenv.cfg", b"home = /synthetic\n")
        self.write_profile(self.profile)

    def write_profile(self, profile: dict[str, Any]) -> None:
        _write(self.runtime / "rule-profile.json", json.dumps(profile).encode())

    def expected_digest(self) -> str:
        identity = {
            "profile": _sha((self.runtime / "rule-profile.json").read_bytes()),
            "python": _sha((self.runtime / "bin/python").read_bytes()),
            "pyvenv": _sha((self.runtime / "pyvenv.cfg").read_bytes()),
        }
        return _sha(_canonical(identity))


@pytest.fixture
def synthetic_rule_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[..., SyntheticRuntime]:
    """Public synthetic fixtures only; nothing here is a qualified rule runtime or profile."""

    def build(*, costed: bool = False, profile_costed: bool | None = None) -> SyntheticRuntime:
        runtime = SyntheticRuntime(tmp_path, costed=costed, profile_costed=profile_costed)
        monkeypatch.setattr(_native_rule_environment, "WORKER", runtime.worker)
        # Confinement: the verifier can only reach the synthetic tree, never a real profile.
        patched = vars(_native_rule_environment)["WORKER"]
        assert patched == runtime.worker and patched.parents[1] == tmp_path
        return runtime

    return build


def _symlink_in_place(path: Path) -> None:
    real = path.with_name(path.name + ".real")
    path.rename(real)
    path.symlink_to(real, target_is_directory=real.is_dir())


def _edit_profile(**changes: object) -> Callable[[SyntheticRuntime], None]:
    def apply(runtime: SyntheticRuntime) -> None:
        runtime.write_profile({**runtime.profile, **changes})

    return apply


def _drop_source(runtime: SyntheticRuntime) -> None:
    sources = dict(runtime.profile["sources"])
    sources.pop("alpha-patterns")
    runtime.write_profile({**runtime.profile, "sources": sources})


def _append(relative: str) -> Callable[[SyntheticRuntime], None]:
    def apply(runtime: SyntheticRuntime) -> None:
        path = runtime.root / relative
        path.write_bytes(path.read_bytes() + b"# changed\n")

    return apply


def _site_bytecode(runtime: SyntheticRuntime) -> None:
    _write(runtime.runtime / "lib/python3.12/site-packages/synthetic_dep/cache.pyc", b"\0")


SITE_FILE = (
    "workers/rdagent/.venv-rule-qualified/lib/python3.12/site-packages/synthetic_dep/__init__.py"
)


@pytest.mark.parametrize(
    "mutate,message",
    [
        (
            lambda r: _symlink_in_place(r.runtime),
            "rule runtime requires a fresh isolated environment",
        ),
        (
            lambda r: _symlink_in_place(r.runtime / "rule-profile.json"),
            "rule runtime metadata symlink is unsupported",
        ),
        (
            lambda r: _symlink_in_place(r.runtime / "pyvenv.cfg"),
            "rule runtime metadata symlink is unsupported",
        ),
        (_edit_profile(profile="costed"), "unknown fixed rule import profile"),
        (_drop_source, "unknown fixed rule import profile"),
        (_edit_profile(schema="AlphaRuleWorkerProfileV0"), "installed rule runtime bytes changed"),
        (_append(SITE_FILE), "installed rule runtime bytes changed"),
        (_site_bytecode, "rule runtime contains unqualified bytecode"),
        (
            _append("packages/alpha-core/src/alpha_core/__init__.py"),
            "rule source package bytes changed",
        ),
        (_append("packages/alpha-strategies/pyproject.toml"), "rule source package bytes changed"),
        (_append("workers/rdagent/rule-requirements.lock"), "rule dependency lock changed"),
        (_append("uv.lock"), "approved root dependency lock changed"),
    ],
)
def test_rule_environment_refuses_each_single_change(
    synthetic_rule_runtime: Callable[..., SyntheticRuntime],
    mutate: Callable[[SyntheticRuntime], None],
    message: str,
) -> None:
    runtime = synthetic_rule_runtime()
    assert measure_rule_environment() == runtime.expected_digest()  # valid before the change
    mutate(runtime)
    with pytest.raises(DataError, match=re.escape(message)):
        measure_rule_environment()


def test_rule_environment_identity_tracks_its_measured_bytes(
    synthetic_rule_runtime: Callable[..., SyntheticRuntime],
) -> None:
    runtime = synthetic_rule_runtime()
    first = measure_rule_environment()
    assert first == runtime.expected_digest() == measure_rule_environment()
    (runtime.runtime / "pyvenv.cfg").write_bytes(b"home = /synthetic/other\n")
    assert measure_rule_environment() == runtime.expected_digest() != first


def test_costed_rule_environment_is_its_own_profile(
    synthetic_rule_runtime: Callable[..., SyntheticRuntime],
) -> None:
    runtime = synthetic_rule_runtime(costed=True)
    assert measure_rule_environment(costed=True) == runtime.expected_digest()
    runtime.write_profile({**runtime.profile, "profile": "positions"})
    with pytest.raises(DataError, match="unknown fixed rule import profile"):
        measure_rule_environment(costed=True)


def test_positions_profile_is_refused_as_costed(
    synthetic_rule_runtime: Callable[..., SyntheticRuntime],
) -> None:
    synthetic_rule_runtime(costed=True, profile_costed=False)
    with pytest.raises(DataError, match="unknown fixed rule import profile"):
        measure_rule_environment(costed=True)

