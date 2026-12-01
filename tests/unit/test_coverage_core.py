"""Coverage measures with Python's sys.monitoring tracer, without branch data."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[2]


def _coverage_run() -> dict[str, object]:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    run: dict[str, object] = config["tool"]["coverage"]["run"]
    return run


def test_coverage_uses_the_sysmon_core() -> None:
    assert _coverage_run().get("core") == "sysmon"


def test_coverage_does_not_ask_for_branches() -> None:
    # On Python 3.12 sys.monitoring has no branch events: branch = true would make coverage
    # warn and fall back to the slower ctrace core.
    assert _coverage_run().get("branch") is not True
