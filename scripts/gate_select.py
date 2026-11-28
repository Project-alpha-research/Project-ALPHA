"""Pick the tests `gate.py check` runs: research guards always, plus tests mapped from changes.

A changed test file selects itself. A changed module selects the test files that import it,
directly or through other modules of the import graph, nearest first, until the measured seconds
reach ``BUDGET_SECONDS``. Last run's failures run again. The pull-request check in CI uses the
same selection; every test runs on main after the merge.
"""

from __future__ import annotations

import ast
import json
import re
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
    "tests/unit/test_reserved_date_one_home.py",
    "tests/unit/test_research_playbook.py",
    "tests/unit/test_filesystem_contract.py",
    "tests/unit/test_spine_spec.py",
    "tests/unit/test_capabilities.py",
    "tests/unit/test_status_page.py",
    "tests/unit/test_filesystem_completeness.py",
    "tests/unit/test_web_menu_groups.py",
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
    "tests/unit/test_docs_work_pointers_at_tag.py",
    "tests/unit/test_repo_awareness_drift.py",
    "tests/unit/test_overlay_tables_drift.py",
    "tests/unit/test_theme_drift.py",
    "tests/unit/test_web_owner_actions_drift.py",
    "tests/unit/test_documentation_truth.py",
    "tests/unit/test_setup_script.py",
)
BUDGET_SECONDS = 2400.0
DURATIONS_FILE = Path("scripts") / "gate_test_durations.json"
LAST_FAILED = Path(".pytest_cache") / "v" / "cache" / "lastfailed"
_SOURCE_GLOBS = ("packages/*/src/**/*.py", "apps/*/src/**/*.py", "scripts/*.py", "tests/**/*.py")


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


def imported_modules(text: str, module: str, is_package: bool, known: set[str]) -> set[str]:
    """The ``known`` modules that source ``text`` of ``module`` imports, with their parent packages.

    Every import counts, also one inside a function or ``if TYPE_CHECKING``. A script imported
    through the ``scripts`` package counts as the top-level script.
    """
    package = module if is_package else module.rpartition(".")[0]
    found: set[str] = set()
    try:
        tree = ast.parse(text)
    except SyntaxError:  # ruff, the first check step, reports the broken file
        return found
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".") if package else []
                parts = parts[: len(parts) - node.level + 1]
                base = ".".join([*parts, base] if base else parts)
            names = [base, *(f"{base}.{alias.name}" for alias in node.names)]
        for name in names:
            name = name.removeprefix("scripts.")
            while name:
                if name in known:
                    found.add(name)
                name = name.rpartition(".")[0]
    found.discard(module)
    return found


def _test_files(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in (root / "tests").rglob("test_*.py"))


def _is_test_file(path: str) -> bool:
    posix = PurePosixPath(path)
    return posix.parts[0] == "tests" and posix.name.startswith("test_") and posix.suffix == ".py"


def _distances(root: Path, modules: list[str]) -> dict[str, int]:
    """Test file -> import steps from the nearest changed module (1: the test imports it)."""
    files: dict[str, tuple[Path, bool]] = {}
    for pattern in _SOURCE_GLOBS:
        for path in root.glob(pattern):
            rel = path.relative_to(root).as_posix()
            if (name := module_name(rel)) is not None:
                files[name] = (path, path.name == "__init__.py")
    known = {*files, *modules}  # a deleted module still selects the tests that import it
    importers: dict[str, set[str]] = {}
    for name, (path, is_package) in files.items():
        for target in imported_modules(_read(path), name, is_package, known):
            importers.setdefault(target, set()).add(name)
    distance = dict.fromkeys(modules, 0)
    queue = deque(modules)
    while queue:
        current = queue.popleft()
        for importer in importers.get(current, ()):
            if importer not in distance:
                distance[importer] = distance[current] + 1
                queue.append(importer)
    found: dict[str, int] = {}
    for test in _test_files(root):
        text = _read(root / test)
        steps = [distance[m] for m in imported_modules(text, "", False, known) if m in distance]
        if steps:
            found[test] = min(steps) + 1
    return found


def _read(path: Path) -> str:
    return path.read_text(errors="replace")


def _seconds(root: Path) -> dict[str, float]:
    """Measured seconds per test file (``{"seconds": {...}}`` or a flat mapping)."""
    try:
        recorded = json.loads((root / DURATIONS_FILE).read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(recorded, dict):
        return {}
    table = recorded.get("seconds", recorded)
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
                modules.append(name)
    always = set(ALWAYS)
    skip = tuple(f"{a}/" for a in always)
    seconds = _seconds(root)
    known = sorted(seconds.values())
    default = known[len(known) // 2] if known else 1.0
    used = sum(seconds.get(f, default) for f in mapped)
    near = _distances(root, modules) if modules else {}
    left: list[str] = []
    for test, _ in sorted(near.items(), key=lambda item: (item[1], item[0])):
        if test in mapped or test in always or test.startswith(skip):
            continue
        cost = seconds.get(test, default)
        if used + cost > BUDGET_SECONDS:
            left.append(test)
            continue
        used += cost
        mapped.add(test)
    if left:
        notes.append(
            f"{len(left)} farther test file(s) import the change but are over the "
            f"{BUDGET_SECONDS:.0f}-second budget; CI runs them on main after the merge"
        )
    chosen = sorted(f for f in mapped if f not in always and not f.startswith(skip))
    covered = (*chosen, *skip)
    failed = [node for node in _last_failed(root) if not node.startswith(covered)]
    return Selection(
        always=ALWAYS,
        mapped=tuple(chosen),
        last_failed=tuple(failed),
        changed=None if changed is None else tuple(changed),
        notes=tuple(notes),
    )
