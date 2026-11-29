"""The pull-request quick job runs only tests; the static job still runs lint and types.

The workflow is read as text (as in ``test_ci_backend_bootstrap.py``): PyYAML is not a declared
dependency of the root project.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _job_runs(name: str) -> list[str]:
    """The ``run:`` lines of one top-level job in ci.yml, in order."""
    lines = (ROOT / ".github/workflows/ci.yml").read_text().splitlines()
    start = lines.index(f"  {name}:")
    end = next(
        (
            i
            for i in range(start + 1, len(lines))
            if lines[i].startswith("  ") and not lines[i].startswith("   ") and lines[i].strip()
        ),
        len(lines),
    )
    return [line.split("run: ", 1)[1] for line in lines[start:end] if "run: " in line]


def test_quick_job_runs_only_the_selected_tests() -> None:
    runs = _job_runs("quick")
    assert runs, "the quick job has no run step"
    assert "gate.py check --tests-only" in runs[-1]


def test_static_job_still_runs_lint_and_types() -> None:
    assert any("gate.py component backend-static" in run for run in _job_runs("static"))
