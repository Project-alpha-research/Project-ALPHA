"""Pick the tests `gate.py check` runs: research guards always, plus tests mapped from changes.

A changed test file selects itself. A changed package or app module selects the test files that
import it directly or through other modules (the grimp import graph), nearest first, while their
measured seconds fit ``SELECTION_BUDGET_SECONDS``. A changed script or test helper selects the
test files whose text imports it, as does every changed module when grimp cannot build the graph.
Last run's failures run again. The pull-request check in CI uses the same selection; every test
runs on main after the merge.
"""

from __future__ import annotations

import importlib
import json
import re
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

ALWAYS = (
    "tests/bias_guards",
    "tests/oracles",
    "tests/acceptance",
    # Fast whole-repository rules. A change far from them can break them, so the import mapping
    # misses them; each one broke main after a merge. Together they take about ten seconds.
    "tests/unit/test_code_size.py",
    "tests/unit/test_reference_page_budget.py",
    "tests/unit/test_reserved_date_one_home.py",
    "tests/unit/test_research_playbook.py",
    "tests/unit/test_filesystem_contract.py",
    "tests/unit/test_spine_spec.py",
    "tests/unit/test_capabilities.py",
    "tests/unit/test_status_page.py",
    "tests/unit/test_filesystem_completeness.py",
    "tests/unit/test_web_menu_groups.py",
    # Read baselines, semgrep rules or workflows, not imports; failed only in merge queue 2026-11.
    "tests/unit/test_code_size_baseline_true_up.py",
    "tests/unit/test_semgrep_one_home.py",
    "tests/unit/test_ci_test_shards.py",
    "tests/unit/test_ci_merge_queue_path_jobs.py",
    "tests/unit/test_ci_quick_tests_only.py",
    "tests/unit/test_ci_no_push_run.py",
    "tests/unit/test_ci_nightly_full_suite.py",
    "tests/unit/test_jscpd_baseline.py",
    "tests/unit/test_complexipy_snapshot.py",
    "tests/unit/test_import_cli_layers.py",
    # Guard, golden and drift tests that read source, docs, workflows, CSS or generated files
    # instead of importing what they guard, so no import maps a far change to them.
    "tests/unit/test_calendar_home_guard.py",
    "tests/unit/test_context_attach_guard.py",
    "tests/unit/test_options_forward_guard.py",
    "tests/unit/test_reference_read_structural_guard.py",
    "tests/unit/test_research_boundary.py",
    "tests/unit/test_research_reads_are_cut.py",
    "tests/unit/test_reserved_confirmation_surfaces.py",
    "tests/unit/test_no_workaround_comments.py",
    "tests/unit/test_follow_separation.py",
    "tests/unit/test_cli_registry.py",
    "tests/unit/test_checks_reference.py",
    "tests/unit/test_ci_backend_bootstrap.py",
    "tests/unit/test_docs_links.py",
    "tests/unit/test_context_names_exist.py",
    "tests/unit/test_docs_work_pointers_at_tag.py",
    "tests/unit/test_repo_awareness_drift.py",
    "tests/unit/test_overlay_tables_drift.py",
    "tests/unit/test_theme_drift.py",
    "tests/unit/test_web_owner_actions_drift.py",
    "tests/unit/test_documentation_truth.py",
    "tests/unit/test_setup_script.py",
    "tests/unit/test_acting_pages_hold_no_history.py",
)
SELECTION_BUDGET_SECONDS = 2400
LAST_FAILED = Path(".pytest_cache") / "v" / "cache" / "lastfailed"
_DURATIONS = Path("scripts") / "gate_test_durations.json"


@dataclass(frozen=True)
class Selection:
    """What to run and why; ``changed`` is None when the comparison base was unavailable."""

    always: tuple[str, ...]
    mapped: tuple[str, ...]
    last_failed: tuple[str, ...]
    changed: tuple[str, ...] | None
    notes: tuple[str, ...]

    def pytest_paths(self) -> list[str]:
        return [*self.always, *self.mapped, *self.last_failed]


def module_name(path: str) -> str | None:
    """Dotted import name for a changed Python file, or None when tests cannot import it."""
    posix = PurePosixPath(path)
    if posix.suffix != ".py":
        return None
    parts = list(posix.with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    if "src" in parts and parts[0] in {"packages", "apps"}:
        dotted = parts[parts.index("src") + 1 :]
    elif parts[0] == "scripts" and len(parts) == 2:
        dotted = parts[1:]
    elif parts[0] == "tests" and not parts[-1].startswith("test_") and parts[-1] != "conftest":
        dotted = parts
    else:
        return None
    return ".".join(dotted) if dotted else None


def imports_module(text: str, module: str) -> bool:
    """Whether ``text`` imports ``module`` (``import a.b``, ``from a.b``, ``from a import b``)."""
    parent, _, leaf = module.rpartition(".")
    # A script is importable as a top-level module and through the ``scripts`` package.
    spellings = [module] if parent else [module, f"scripts.{module}"]
    for name in spellings:
        if re.search(rf"^\s*(?:import|from)\s+{re.escape(name)}\b", text, re.MULTILINE):
            return True
    pattern = rf"^\s*from\s+{re.escape(parent or 'scripts')}\s+import\s+(\([^)]*\)|[^\n]*)"
    return any(
        re.search(rf"\b{re.escape(leaf)}\b", match.group(1))
        for match in re.finditer(pattern, text, re.MULTILINE)
    )


def _test_files(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in (root / "tests").rglob("test_*.py"))


def _is_test_file(path: str) -> bool:
    posix = PurePosixPath(path)
    return posix.parts[0] == "tests" and posix.name.startswith("test_") and posix.suffix == ".py"


def graph_distances(root: Path, modules: list[str]) -> tuple[dict[str, int], list[str]]:
    """Test file -> import steps from the nearest of ``modules`` (1: the test imports it).

    The grimp import graph covers the package and app sources and, as extra roots, the test
    folders without an ``__init__.py`` (``tests/unit`` is the root ``unit``). Also returns the
    modules the graph lacks (a deleted file). Raises when grimp cannot build the graph.
    """
    import grimp

    inits = [
        p for top in ("packages", "apps") for p in sorted(root.glob(f"{top}/*/src/*/__init__.py"))
    ]
    tests = root / "tests"
    folders = sorted(
        d.name
        for d in (tests.iterdir() if tests.is_dir() else ())
        if d.is_dir() and d.name.isidentifier() and not (d / "__init__.py").is_file()
        if next(d.rglob("test_*.py"), None) is not None
    )
    saved = list(sys.path)
    sys.path[:0] = [*dict.fromkeys(str(p.parent.parent) for p in inits), str(tests)]
    importlib.invalidate_caches()
    try:
        graph = grimp.build_graph(*sorted({p.parent.name for p in inits}), *folders, cache_dir=None)
    finally:
        sys.path[:] = saved
    present = graph.modules
    distance = {name: 0 for name in modules if name in present}
    queue = deque(distance)
    while queue:
        current = queue.popleft()
        for importer in graph.find_modules_that_directly_import(current):
            if importer not in distance:
                distance[importer] = distance[current] + 1
                queue.append(importer)
    found = {
        f"tests/{name.replace('.', '/')}.py": steps
        for name, steps in distance.items()
        if name.split(".")[0] in folders and name.rpartition(".")[2].startswith("test_")
    }
    return found, [name for name in modules if name not in present]


def _seconds(root: Path) -> dict[str, float]:
    """Measured seconds per test file: ``{"seconds": {file: seconds}}`` or the bare mapping."""
    try:
        recorded = json.loads((root / _DURATIONS).read_text())
    except (OSError, ValueError):
        return {}
    table = recorded.get("seconds", recorded) if isinstance(recorded, dict) else None
    if not isinstance(table, dict):
        return {}
    return {str(k): float(v) for k, v in table.items() if isinstance(v, int | float)}


def _last_failed(root: Path) -> list[str]:
    """Tests pytest recorded as failing last time that still exist, as ``file::function`` ids.

    The recorded id of a parametrised case (``test_x[case]``) stops existing when the case is
    renamed, and pytest then refuses the whole run. So each id is cut back to its function and
    kept only while the file still defines a function of that name.
    """
    try:
        recorded = json.loads((root / LAST_FAILED).read_text())
    except (OSError, ValueError):
        return []
    if not isinstance(recorded, dict):
        return []
    kept: set[str] = set()
    for node in recorded:
        file, _, rest = str(node).partition("::")
        function = rest.split("[", 1)[0]
        name = function.rsplit("::", 1)[-1]
        try:
            text = (root / file).read_text(errors="replace")
        except OSError:
            continue
        if name and re.search(rf"^\s*(?:async\s+)?def {re.escape(name)}\(", text, re.MULTILINE):
            kept.add(f"{file}::{function}")
    return sorted(kept)


def select(root: Path, changed: list[str] | None) -> Selection:
    """Map ``changed`` repository paths to test files; ``None`` means the base was unavailable."""
    notes: list[str] = []
    mapped: set[str] = set()
    modules: list[str] = []
    searched: list[str] = []  # scripts and test helpers: mapped by the text search
    if changed is None:
        notes.append("comparison base unavailable: ran the research guards and last failures only")
    else:
        for path in changed:
            if _is_test_file(path):
                if (root / path).is_file():
                    mapped.add(path)
            elif PurePosixPath(path).name == "conftest.py":
                notes.append(f"{path} changed: shared fixtures are left to CI (or run --all)")
            elif (name := module_name(path)) is not None:
                (searched if path.startswith(("scripts/", "tests/")) else modules).append(name)
    near: dict[str, int] = {}
    if modules:
        try:
            near, missing = graph_distances(root, modules)
        except Exception as error:  # noqa: BLE001  # grimp, import and syntax errors alike
            notes.append(f"grimp could not build the import graph ({error!r}); used a text search")
            missing = modules
        searched += missing
    if searched:
        for test in _test_files(root):
            if any(imports_module((root / test).read_text(errors="replace"), m) for m in searched):
                near[test] = 1
    always = set(ALWAYS)
    skip = tuple(f"{a}/" for a in always)
    seconds = _seconds(root)
    measured = sorted(seconds.values())
    unmeasured = measured[len(measured) // 2] if measured else 1.0  # the median file
    used = sum(seconds.get(f, unmeasured) for f in mapped)
    left = 0
    for test, _ in sorted(near.items(), key=lambda item: (item[1], item[0])):
        if test in mapped or test in always or test.startswith(skip):
            continue
        cost = seconds.get(test, unmeasured)
        if used + cost > SELECTION_BUDGET_SECONDS:
            left += 1
        else:
            used += cost
            mapped.add(test)
    if left:
        notes.append(
            f"{left} test file(s) that import the change are over the "
            f"{SELECTION_BUDGET_SECONDS}-second budget; CI runs them on main after the merge"
        )
    chosen = sorted(f for f in mapped if not f.startswith(skip))
    covered = (*chosen, *skip)
    failed = [node for node in _last_failed(root) if not node.startswith(covered)]
    return Selection(
        always=ALWAYS,
        mapped=tuple(chosen),
        last_failed=tuple(failed),
        changed=None if changed is None else tuple(changed),
        notes=tuple(notes),
    )
