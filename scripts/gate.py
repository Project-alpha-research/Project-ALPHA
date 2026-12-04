"""Local engineering checks for Project ALPHA.

CI on the pull request is the merge gate; nothing here proves or records that a tree passed.
This module holds the fast local check, the CI component runner entry point, the harness
weakening scanner, the harness doctor and the quant-rigor sweeps CI and nightly jobs call.

Top level is stdlib-only so hook shims can import it before ``uv sync`` has ever run;
pydantic models (scripts/harness_models.py) are imported lazily where they are needed.

CLI:
    python3 scripts/gate.py check [--all] [--base REF]  # fast local check (~3 min)
    python3 scripts/gate.py component NAME [--shard I/N]  # one CI job's steps, as CI runs them
    python3 scripts/gate.py changes [--all]    # which conditional CI jobs a change needs
    python3 scripts/gate.py coverage --shards N [--base REF]  # combine shards, gate changed lines
    python3 scripts/gate.py durations JUNIT... [--output F]  # per-file seconds for shard balance
    python3 scripts/gate.py preflight [--json] # read-only environment readiness report
    python3 scripts/gate.py orient [--json]    # source orientation (same as scripts/fs.py orient)
    python3 scripts/gate.py lint-harness       # weakening scanner vs .claude/harness-baseline.json
    python3 scripts/gate.py baseline           # rewrite that baseline (reviewed in the PR)
    python3 scripts/gate.py doctor [--json]    # verify the harness wiring itself
    python3 scripts/gate.py mutate [MODULES|--all] [--json --write-baseline --require-measured]
    python3 scripts/gate.py semgrep [--changed] # .semgrep/alpha.yml banned constructs
    python3 scripts/gate.py determinism        # byte-stability tests twice under perturbed env
    python3 scripts/gate.py raise-cov [--fail] # `raise` lines in quant modules no test reached
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# `python -I` leaves the script's folder off sys.path; the lazy sibling imports need it.
sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent),) if p not in sys.path]

STATE_DIR = Path(".alpha") / "state"
BASELINE_FILE = Path(".claude") / "harness-baseline.json"

FULL_GATE_MYPY_COMMAND = ("uv", "run", "mypy", "packages", "apps", "tests")

# claude_hooks.py subcommands; doctor verifies every one is wired in settings.json.
HOOK_NAMES = (
    "pre-file-guard",
    "pre-mcp-guard",
    "pre-owner-action-guard",
    "session-start",
    "post-edit-documents",
)

_QUANT_NAME_RE = re.compile(
    r"(dsr|psr|pbo|deflated|bootstrap|reality_check|spa|montecarlo|"
    r"walkforward|cpcv|multiple_testing|overfitting)"
)
_QUANT_SRC_PREFIXES = ("packages/alpha-validation/src/", "packages/alpha-research/src/")

EnvRunner = Callable[..., tuple[bool, float, str]]


# ---------------------------------------------------------------------------
# git plumbing


def _git(root: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if check and result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def repo_root(start: Path | None = None, *, timeout: float | None = None) -> Path:
    """Resolve the enclosing repository root (worktree-correct) from cwd."""
    where = start or Path.cwd()
    out = subprocess.run(
        ["git", "-C", str(where), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=True,
        timeout=timeout,
    )
    return Path(out.stdout.strip())


def _status_entries(root: Path) -> list[tuple[str, bool]]:
    """``(path, untracked)`` for every changed or untracked working-tree entry."""
    status = _git(root, "status", "--porcelain=v2", "-z", "--untracked-files=all")
    entries: list[tuple[str, bool]] = []
    records = iter(status.split("\0"))
    for entry in records:
        if not entry:
            continue
        kind = entry[0]
        if kind == "?":
            entries.append((entry[2:], True))
        elif kind in {"1", "2", "u"}:
            fields = {"1": 8, "2": 9, "u": 10}[kind]
            entries.append((entry.split(" ", fields)[fields], False))
            if kind == "2":
                entries.append((next(records), False))
    return entries


def scoped_changed_paths(root: Path, matcher: Callable[[str], bool]) -> list[str]:
    """Working-tree paths (tracked-changed or untracked) accepted by ``matcher``."""
    return sorted({path for path, _ in _status_entries(root) if matcher(path)})


# ---------------------------------------------------------------------------
# path tiers


def _posix(path: str) -> str:
    return path.replace("\\", "/")


def matches_quant(path: str) -> bool:
    """Statistical source code requiring academic verification before Stop."""
    posix = _posix(path)
    if posix.startswith(_QUANT_SRC_PREFIXES):
        return posix.endswith(".py")
    if posix.startswith("packages/") and "/src/" in posix and posix.endswith(".py"):
        return bool(_QUANT_NAME_RE.search(posix.rsplit("/", 1)[-1]))
    return False


# ---------------------------------------------------------------------------
# state files


def _state_dir(root: Path) -> Path:
    directory = root / STATE_DIR
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def read_json(path: Path) -> dict[str, Any] | None:
    try:
        loaded = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return loaded if isinstance(loaded, dict) else None


def first_json_object(text: str) -> str | None:
    """The outermost ``{...}`` slice of ``text`` (fenced or not), or ``None``."""
    body = text.strip()
    start, end = body.find("{"), body.rfind("}")
    if start < 0 or end <= start:
        return None
    return body[start : end + 1]


def write_json_atomic(path: Path, obj: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, path)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# weakening scanner


def harness_metrics(root: Path) -> dict[str, Any]:
    """Explicit safety configuration; file/contract counts are not behavioral evidence."""
    settings = read_json(root / ".claude" / "settings.json") or {}
    permissions = settings.get("permissions") or {}
    deny = sorted(str(rule) for rule in permissions.get("deny") or [])
    hook_events = sorted(str(k) for k in (settings.get("hooks") or {}))
    pyproject = (root / "pyproject.toml").read_text() if (root / "pyproject.toml").is_file() else ""
    # The one coverage floor in pyproject: since the global floor was retired it is the
    # changed-line floor under [tool.diff_cover].
    fail_under = 0
    match = re.search(r"^fail_under\s*=\s*(\d+)", pyproject, re.MULTILINE)
    if match:
        fail_under = int(match.group(1))
    strict_markers = "--strict-markers" in pyproject
    suppressions = 0
    for base in ("packages/alpha-validation/src", "packages/alpha-research/src"):
        directory = root / base
        if not directory.is_dir():
            continue
        for file in directory.rglob("*.py"):
            text = file.read_text(errors="replace")
            suppressions += text.count("# noqa") + text.count("# type: ignore")
    return {
        "schema_version": 2,
        "deny_rules": deny,
        "hook_events": hook_events,
        "coverage_fail_under": fail_under,
        "strict_markers": strict_markers,
        "quant_suppressions": suppressions,
    }


def lint_harness(root: Path) -> list[str]:
    """Return regressions of the current tree against the committed baseline."""
    baseline = read_json(root / BASELINE_FILE)
    if baseline is None:
        return [f"{BASELINE_FILE} missing — run `gate.py baseline`"]
    current = harness_metrics(root)
    problems: list[str] = []
    for rule in set(baseline.get("deny_rules", [])) - set(current["deny_rules"]):
        problems.append(f"deny rule removed: {rule}")
    for event in set(baseline.get("hook_events", [])) - set(current["hook_events"]):
        problems.append(f"hook event unwired: {event}")
    if current["coverage_fail_under"] < int(baseline.get("coverage_fail_under", 0)):
        problems.append(
            f"coverage fail_under lowered: {baseline.get('coverage_fail_under')} -> "
            f"{current['coverage_fail_under']}"
        )
    if baseline.get("strict_markers") and not current["strict_markers"]:
        problems.append("--strict-markers disabled")
    if current["quant_suppressions"] > int(baseline.get("quant_suppressions", 0)):
        problems.append(
            f"quant-module suppressions grew: {baseline.get('quant_suppressions')} -> "
            f"{current['quant_suppressions']} (# noqa / # type: ignore)"
        )
    ci = root / ".github" / "workflows" / "ci.yml"
    if ci.is_file():
        text = ci.read_text()
        if re.search(r"pytest[^\n]*(--maxfail|\s-x\b)", text):
            problems.append("CI pytest uses -x/--maxfail (hides later failures)")
    return problems


def write_baseline(root: Path) -> None:
    """Rewrite the committed baseline; the change is reviewed in the pull request like any other."""
    from harness_models import HarnessBaseline

    baseline = HarnessBaseline.model_validate(harness_metrics(root))
    write_json_atomic(root / BASELINE_FILE, baseline.model_dump())


# ---------------------------------------------------------------------------
# gate execution


def _env_runner(cmd: list[str], **kwargs: Any) -> tuple[bool, float, str]:
    """The one subprocess wrapper: (ok, seconds, combined output); never raises."""
    started = time.monotonic()
    # A separate owner can reap Linux orphans without stealing pytest/app wait statuses.
    command = cmd
    if sys.platform == "linux" and cmd[:3] == ["uv", "run", "pytest"]:
        owner = Path(__file__).resolve().with_name("run_owned_test.py")
        limit = kwargs.pop("timeout", None)
        timeout_args = [] if limit is None else ["--timeout", str(limit)]
        command = [sys.executable, str(owner), *timeout_args, "--", *cmd]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False, **kwargs)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return (False, time.monotonic() - started, f"{type(exc).__name__}: {exc}")
    output = (result.stdout + result.stderr).strip()
    return (result.returncode == 0, time.monotonic() - started, output)


HARNESS_SCRIPTS = (
    "scripts/run_owned_test.py",
    "scripts/gate.py",
    "scripts/gate_components.py",
    "scripts/gate_doctor.py",
    "scripts/gate_preflight.py",
    "scripts/gate_select.py",
    "scripts/git_guard.py",
    "scripts/wheel_smoke.py",
    "scripts/check_semgrep_contracts.py",
    "scripts/check_context_coupling.py",
    "scripts/fs.py",
    "scripts/fs_orient.py",
    "scripts/fs_search.py",
    "scripts/commands_reference.py",
    "scripts/status.py",
    "scripts/capabilities.py",
    "scripts/claude_hooks.py",
    "scripts/harness_awareness.py",
    "scripts/harness_models.py",
    "scripts/harness_quant.py",
    "scripts/mutation_sweep.py",
    "scripts/mutation_legacy.py",
    "scripts/mutation_fragment.py",
    "scripts/check_mutation_report.py",
    ".claude/statusline.py",
)


CHECK_PYTEST_MARKERS = "not network and not slow_oracle"
FAST_TIER_MARKERS = "not platform and not network and not slow_oracle"
# A deleted or renamed file must not leave a context page naming it (check_context_coupling.py).
CONTEXT_COUPLING_COMMAND = ("uv", "run", "python", "scripts/check_context_coupling.py")


def _pytest_workers() -> str:
    """``ALPHA_GATE_WORKERS`` when set, else half the CPUs, at least one and at most three."""
    value = os.environ.get("ALPHA_GATE_WORKERS")
    if value is None:
        return str(max(1, min(3, (os.cpu_count() or 2) // 2)))
    if not (value.isascii() and value.isdigit() and int(value) >= 1):
        raise ValueError(f"ALPHA_GATE_WORKERS must be a whole number of 1 or more, not {value!r}")
    return value


def check_steps(
    root: Path,
    test_paths: list[str] | None,
    *,
    tests_only: bool = False,
    base: str | None = None,
    junit_report: Path | None = None,
) -> list[tuple[str, list[str]]]:
    """The fast local check; ``test_paths`` None runs the whole fast tier instead of a selection.

    ``tests_only`` keeps only the pytest step: the CI ``static`` job already runs the others.
    ``base`` is passed on to the context coupling step, which resolves it as this check does.
    ``junit_report`` is where the pytest step writes its JUnit XML report, if anywhere.
    """
    harness_files = [rel for rel in HARNESS_SCRIPTS if (root / rel).is_file()]
    pytest = ["uv", "run", "pytest", "-q", "-n", _pytest_workers()]
    if junit_report is not None:
        pytest.append(f"--junitxml={junit_report}")
    if test_paths is None:
        pytest += ["-m", FAST_TIER_MARKERS]
    else:
        pytest += ["-m", CHECK_PYTEST_MARKERS, *test_paths]
    if tests_only:
        return [("pytest", pytest)]
    return [
        ("ruff check", ["uv", "run", "ruff", "check", "."]),
        ("ruff format", ["uv", "run", "ruff", "format", "--check", "."]),
        ("import contracts", ["uv", "run", "lint-imports"]),
        # One mypy run: pyproject's strict config covers the harness scripts too.
        ("mypy", [*FULL_GATE_MYPY_COMMAND, *harness_files]),
        ("pytest", pytest),
        ("context coupling", [*CONTEXT_COUPLING_COMMAND, *(["--base", base] if base else [])]),
    ]


def failing_test_ids(report: Path) -> list[str]:
    """Node ids of the failed and errored tests in a pytest JUnit XML report, in report order.

    A missing or unreadable report gives none: the output tail is still printed after them.
    """
    import xml.etree.ElementTree as ET

    try:
        cases = list(ET.parse(report).getroot().iter("testcase"))
    except (OSError, ET.ParseError):
        return []
    ids: list[str] = []
    for case in cases:
        if case.find("failure") is None and case.find("error") is None:
            continue
        name, parts = case.get("name") or "", (case.get("classname") or "").split(".")
        if parts == [""]:  # a collection error: pytest names it by the dotted module only
            test_id = name.replace(".", "/") + ".py"
        else:
            modules = [i for i, part in enumerate(parts) if part.startswith("test_")]
            cut = modules[-1] + 1 if modules else len(parts)
            path = "/".join(parts[:cut]) + ".py"
            test_id = "::".join([path, *parts[cut:], name])
        if test_id not in ids:
            ids.append(test_id)
    return ids


def run_check(
    root: Path,
    *,
    run_all: bool = False,
    base: str | None = None,
    tests_only: bool = False,
    runner: EnvRunner | None = None,
) -> int:
    """Run every check step, print one line each, then a plain-English summary. Writes nothing."""
    import gate_components  # deferred: gate_components imports gate
    import gate_select

    run = runner or _env_runner
    selection = None
    if not run_all:
        changed = gate_components.comparison_context(root, base)["paths"]
        selection = gate_select.select(root, changed)
    failed: list[str] = []
    started = time.monotonic()
    test_paths = None if selection is None else selection.pytest_paths()
    with tempfile.TemporaryDirectory(prefix="alpha-check-") as scratch:
        report = Path(scratch) / "pytest-junit.xml"
        steps = check_steps(root, test_paths, tests_only=tests_only, base=base, junit_report=report)
        for name, command in steps:
            ok, seconds, output = run(command, cwd=root)
            failing = [] if ok or name != "pytest" else failing_test_ids(report)
            report.unlink(missing_ok=True)
            print(f"[check] {name}: {'PASS' if ok else 'FAIL'} ({seconds:.1f}s)", flush=True)
            if not ok:
                failed.append(name)
                for test_id in failing:
                    print(f"FAILED {test_id}", file=sys.stderr)
                print(output[-4000:], file=sys.stderr)
    elapsed = time.monotonic() - started
    if selection is None:
        scope = "the whole fast test tier"
    else:
        changed_count = "unknown" if selection.changed is None else len(selection.changed)
        scope = (
            f"the research guards plus {len(selection.mapped)} test file(s) mapped from "
            f"{changed_count} changed path(s) and {len(selection.last_failed)} last failure(s)"
        )
    if tests_only:
        scope += ". Lint and types were left to the static job"
    for note in () if selection is None else selection.notes:
        print(f"[check] note: {note}")
    if failed:
        print(f"[check] FAILED in {elapsed:.0f}s: {', '.join(failed)}. Tests run: {scope}.")
        return 1
    print(
        f"[check] All checks passed in {elapsed:.0f}s. Tests run: {scope}. "
        "CI runs everything on the pull request."
    )
    return 0


# ---------------------------------------------------------------------------
# quant-tier module selection (W5); the sweeps themselves live in scripts/harness_quant.py

SEMGREP_RULES = Path(".semgrep") / "alpha.yml"


def quant_source_modules(root: Path, paths: list[str] | None = None) -> list[str]:
    """Quant-tier SOURCE modules (default: those changed in the working tree). Tests excluded."""
    candidates = paths if paths is not None else scoped_changed_paths(root, matches_quant)
    return sorted(
        p
        for p in candidates
        if matches_quant(p)
        and "/src/" in p
        and not p.rsplit("/", 1)[-1].startswith("__")
        and (root / p).is_file()
    )


def all_quant_source_modules(root: Path) -> list[str]:
    files = [
        str(p.relative_to(root)).replace(os.sep, "/")
        for prefix in _QUANT_SRC_PREFIXES
        for p in sorted((root / prefix).rglob("*.py"))
        if (root / prefix).is_dir()
    ]
    return quant_source_modules(root, files)


# ---------------------------------------------------------------------------
# CLI


def _reexec_with_pydantic(root: Path) -> None:
    """Re-exec under the project venv when pydantic is unavailable.

    ``baseline`` validates with pydantic, but the stdlib-only commands
    must keep working when invoked as plain ``python3``.
    """
    try:
        import pydantic  # noqa: F401

        return
    except ImportError:
        pass
    venv_python = root / ".venv" / "bin" / "python"
    if venv_python.exists() and Path(sys.executable).resolve() != venv_python.resolve():
        os.execv(str(venv_python), [str(venv_python), *sys.argv])
    raise SystemExit(
        "pydantic unavailable and no project venv found — run via: "
        "uv run python scripts/gate.py ..."
    )


def _shard_spec(value: str) -> tuple[int, int]:
    """``I/N`` with 1 <= I <= N, as a CI matrix names its shard."""
    index, _, total = value.partition("/")
    try:
        shard = (int(index), int(total))
    except ValueError:
        raise argparse.ArgumentTypeError(f"shard must look like 2/4, got {value!r}") from None
    if not 1 <= shard[0] <= shard[1]:
        raise argparse.ArgumentTypeError(f"shard index must be within 1..N, got {value!r}")
    return shard


def build_parser() -> argparse.ArgumentParser:
    """The full CLI parser (built apart from ``main`` so every subcommand is testable)."""
    parser = argparse.ArgumentParser(prog="gate", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    check_p = sub.add_parser("check", help="fast local check: lint, types, mapped tests")
    check_p.add_argument("--all", action="store_true", help="run the whole fast test tier")
    check_p.add_argument("--base", default=None, help="comparison base (default origin/main)")
    check_p.add_argument(
        "--tests-only", action="store_true", help="run only the tests (CI static runs the rest)"
    )
    preflight_p = sub.add_parser("preflight", help="read-only environment readiness report")
    preflight_p.add_argument("--json", action="store_true")
    component_p = sub.add_parser("component", help="one CI job's steps, as CI runs them")
    component_p.add_argument(
        "name",
        choices=(
            "afml",
            "backend",
            "backend-static",
            "backend-tests",
            "backend-quant",
            "frontend",
            "frontend-full",
            "literature",
            "qlib",
        ),
    )
    component_p.add_argument(
        "--shard", type=_shard_spec, default=None, help="backend-tests only: I/N, 1-based"
    )
    changes_p = sub.add_parser("changes", help="which conditional CI jobs the change needs")
    changes_p.add_argument("--all", action="store_true", help="select every job (push to main)")
    coverage_p = sub.add_parser("coverage", help="combine shard coverage; gate changed lines")
    coverage_p.add_argument("--shards", type=int, required=True)
    coverage_p.add_argument("--base", default=None, help="gate changed lines against this ref")
    coverage_p.add_argument("--summary", type=Path, default=None, help="append a Markdown report")
    durations_p = sub.add_parser("durations", help="per-file test seconds from JUnit reports")
    durations_p.add_argument("reports", nargs="+", type=Path)
    durations_p.add_argument("--output", type=Path, default=None, help="write this JSON file")
    orient_p = sub.add_parser("orient")
    orient_p.add_argument("--component")
    orient_p.add_argument("--json", action="store_true")
    sub.add_parser("lint-harness")
    sub.add_parser("baseline", help="rewrite .claude/harness-baseline.json from the tree")
    doctor_p = sub.add_parser("doctor")
    doctor_p.add_argument("--json", action="store_true")
    mutate_p = sub.add_parser("mutate")
    mutate_p.add_argument("modules", nargs="*", help="quant modules (default: changed in tree)")
    mutate_p.add_argument("--all", action="store_true", help="every quant-tier source module")
    mutate_p.add_argument("--json", action="store_true")
    mutate_p.add_argument("--write-baseline", action="store_true", help="record measured rates")
    mutate_p.add_argument("--timeout", type=float, default=1800.0, help="seconds per module")
    mutate_p.add_argument(
        "--require-measured",
        action="store_true",
        help="fail when a module cannot be measured (the pull-request gate)",
    )
    semgrep_p = sub.add_parser("semgrep")
    semgrep_p.add_argument("--changed", action="store_true", help="only changed .py files")
    sub.add_parser("determinism")
    raise_p = sub.add_parser("raise-cov")
    raise_p.add_argument("--fail", action="store_true", help="exit 1 on any uncovered raise")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "preflight":
        sys.dont_write_bytecode = True
        from gate_preflight import render_report, root_resolution_failure_report, run_preflight

        try:
            root = repo_root(timeout=10)
        except (OSError, subprocess.SubprocessError) as exc:
            code, report = root_resolution_failure_report(Path.cwd(), exc)
        else:
            code, report = run_preflight(root)
        print(json.dumps(report, indent=2, sort_keys=True) if args.json else render_report(report))
        return code
    root = repo_root()
    if args.command == "baseline":
        _reexec_with_pydantic(root)
    if args.command == "check":
        return run_check(root, run_all=args.all, base=args.base, tests_only=args.tests_only)
    if args.command == "component":
        from gate_components import run_component

        if args.shard is not None and args.name != "backend-tests":
            print("--shard applies only to backend-tests", file=sys.stderr)
            return 2
        return run_component(root, args.name, shard=args.shard)
    if args.command == "coverage":
        from gate_components import run_coverage

        return run_coverage(root, shards=args.shards, base=args.base, summary=args.summary)
    if args.command == "durations":
        from gate_components import file_durations

        text = json.dumps({"seconds": file_durations(args.reports)}, indent=1, sort_keys=True)
        if args.output is None:
            print(text)
        else:
            args.output.write_text(text + "\n")
        return 0
    if args.command == "changes":
        from gate_components import ci_changes, comparison_context

        selected = ci_changes(root, comparison_context(root), run_all=args.all)
        # One `name=true|false` line each: the format GitHub reads from $GITHUB_OUTPUT.
        for name, needed in sorted(selected.items()):
            print(f"{name}={'true' if needed else 'false'}")
        return 0
    if args.command == "orient":
        from fs_orient import orientation, render_orientation

        payload = orientation(root, component=args.component)
        print(json.dumps(payload, sort_keys=True) if args.json else render_orientation(payload))
        return 0
    if args.command == "lint-harness":
        problems = lint_harness(root)
        for problem in problems:
            print(f"[harness-lint] FAIL {problem}", file=sys.stderr)
        if not problems:
            print("[harness-lint] ok — no guardrail regressions vs baseline")
        return 1 if problems else 0
    if args.command == "baseline":
        write_baseline(root)
        print(f"harness baseline rewritten at {BASELINE_FILE}; commit it for review.")
        return 0
    if args.command == "doctor":
        from gate_doctor import doctor, format_machine_section

        code, report = doctor(root)
        if args.json:
            print(json.dumps(report, indent=2, sort_keys=True))
            return code
        for check_row in report["checks"]:
            marker = "ok " if check_row["ok"] else "FAIL"
            print(f"[doctor] {marker} {check_row['name']} — {check_row['detail']}")
        for line in format_machine_section(report["machine"]):
            print(line)
        return code
    if args.command == "mutate":
        from harness_quant import MUTATION_BASELINE_FILE, mutate, write_mutation_baseline

        modules = all_quant_source_modules(root) if args.all else (args.modules or None)
        code, report = mutate(
            root, modules, timeout=args.timeout, require_measured=args.require_measured
        )
        if args.json:
            print(json.dumps(report, indent=2, sort_keys=True))
        else:
            for rel, entry in report["modules"].items():
                print(f"[mutate] {entry['status']:<8} {rel} {entry}")
            if not report["modules"]:
                print("[mutate] no quant-tier source modules to mutate")
        for rel, entry in report["modules"].items():
            status = str(entry.get("status", ""))
            if args.require_measured and status.startswith("unavailable:"):
                cause = status.removeprefix("unavailable:").strip() or "no output"
                print(
                    f"[mutate] FAIL {rel}: the mutation gate could not measure this module, so "
                    f"it cannot pass. Cause: {cause}",
                    file=sys.stderr,
                )
        if args.write_baseline:
            write_mutation_baseline(root, report)
            print(f"mutation baseline written at {MUTATION_BASELINE_FILE}; commit it for review.")
        return code
    if args.command == "semgrep":
        from harness_quant import semgrep

        return semgrep(root, changed_only=args.changed)
    if args.command == "determinism":
        from harness_quant import determinism

        ok, detail = determinism(root)
        print(f"[determinism] {'ok' if ok else 'FAIL'} {detail}")
        return 0 if ok else 1
    if args.command == "raise-cov":
        from harness_quant import raise_cov

        uncovered, total = raise_cov(root)
        for site in uncovered:
            print(f"[raise-cov] uncovered {site}")
        print(f"[raise-cov] {len(uncovered)} of {total} raise sites in quant modules unreached")
        return 1 if (args.fail and uncovered) else 0
    return 2  # pragma: no cover - argparse enforces choices


if __name__ == "__main__":
    raise SystemExit(main())
