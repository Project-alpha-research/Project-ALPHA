"""Guard product files an agent cannot hold in its head.

Files may have at most 800 lines and functions at most 80 lines. Longer ones that already existed
are recorded at their size in ``tests/fixtures/code-size-baseline.json``, which only shrinks as
oversized code is split or shortened: every entry must equal the current size, and compared with
the baseline on ``origin/main`` no entry may be raised or added, except for code that was already
over the limit at the merge base, at no smaller size, and for an entry that follows a pure move of
identical code to a new key. Tests are not measured. The rule:
docs/reference/invariants/engineering.md (Code size).
"""

import ast
import json
import subprocess
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import TypedDict, cast

import pytest

ROOT = Path(__file__).parents[2]
BASELINE_REL = "tests/fixtures/code-size-baseline.json"
BASELINE = ROOT / BASELINE_REL
MAIN_REF = "origin/main"
FILE_LIMIT = 800
FUNCTION_LIMIT = 80
PRODUCT_ROOTS = {"packages", "apps", "workers", "tools", "scripts"}


class Baseline(TypedDict):
    files: dict[str, int]
    functions: dict[str, int]


def definitions(tree: ast.AST) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    """Every function definition by qualified name, including nested scopes.

    A second definition with the same qualified name (a property setter, an ``if``/``else``
    pair) is keyed ``name#2``, a third ``name#3``, in source order, so each is measured.
    """
    found: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}

    def visit(node: ast.AST, scope: tuple[str, ...]) -> None:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            scope = (*scope, node.name)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = base = ".".join(scope)
                occurrence = 1
                while name in found:
                    occurrence += 1
                    name = f"{base}#{occurrence}"
                found[name] = node
        for child in ast.iter_child_nodes(node):
            visit(child, scope)

    visit(tree, ())
    return found


def measure_source(source: str, filename: str = "<source>") -> tuple[int, dict[str, int]]:
    """Return the line count and qualified function sizes (keys as in ``definitions``)."""
    functions: dict[str, int] = {}
    for name, node in definitions(ast.parse(source, filename=filename)).items():
        assert node.end_lineno is not None
        functions[name] = node.end_lineno - node.lineno + 1
    return len(source.splitlines()), functions


def _git(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=ROOT, check=False, capture_output=True)


@cache
def measure_tree() -> tuple[dict[str, int], dict[str, int]]:
    """Measure tracked product Python files once per session."""
    listed = _git("ls-files", "-z", "--", "*.py")
    assert listed.returncode == 0, listed.stderr.decode(errors="replace")
    files: dict[str, int] = {}
    functions: dict[str, int] = {}
    for name in listed.stdout.decode("utf-8").split("\0"):
        if not name:
            continue
        path = Path(name)
        if (
            path.parts[0] not in PRODUCT_ROOTS
            or {"tests", "test"}.intersection(path.parts[:-1])
            or path.name == "conftest.py"
        ):
            continue
        lines, sizes = measure_source((ROOT / path).read_text(encoding="utf-8"), name)
        files[name] = lines
        functions.update({f"{name}::{key}": size for key, size in sizes.items()})
    return files, functions


def parse_baseline(text: str | bytes) -> Baseline:
    """The baseline, failing loud unless it is two maps of names to whole line counts."""
    data = json.loads(text)
    assert isinstance(data, dict) and set(data) == {"files", "functions"}, (
        f"{BASELINE_REL} must hold exactly the maps 'files' and 'functions'"
    )
    for kind in ("files", "functions"):
        entries = data[kind]
        assert isinstance(entries, dict), f"{BASELINE_REL}: '{kind}' must be a map"
        bad = [
            name
            for name, size in entries.items()
            if not isinstance(name, str) or type(size) is not int or size < 1
        ]
        assert not bad, f"{BASELINE_REL}: '{kind}' entries need positive whole sizes: {bad}"
    return cast(Baseline, data)


@cache
def read_baseline() -> Baseline:
    return parse_baseline(BASELINE.read_text(encoding="utf-8"))


def _new_offenders(measured: dict[str, int], recorded: dict[str, int], limit: int) -> list[str]:
    return [
        f"{name} ({size} lines): split it below {limit:,} lines; "
        "the baseline never takes new entries"
        for name, size in sorted(measured.items())
        if size > limit and name not in recorded
    ]


def test_no_new_file_over_the_limit() -> None:
    files, _ = measure_tree()
    errors = _new_offenders(files, read_baseline()["files"], FILE_LIMIT)
    assert not errors, "\n".join(errors)


def test_no_new_function_over_the_limit() -> None:
    _, functions = measure_tree()
    errors = _new_offenders(functions, read_baseline()["functions"], FUNCTION_LIMIT)
    assert not errors, "\n".join(errors)


def test_baseline_entries_are_ceilings() -> None:
    """An entry is a ceiling: code may not grow past it.

    A shrink or deletion edits the entry too: tests/unit/test_code_size_baseline_true_up.py.
    """
    files, functions = measure_tree()
    baseline = read_baseline()
    errors = []
    for recorded, measured, limit in (
        (baseline["files"], files, FILE_LIMIT),
        (baseline["functions"], functions, FUNCTION_LIMIT),
    ):
        for name, previous in sorted(recorded.items()):
            current = measured.get(name)
            if current is not None and current > max(previous, limit):
                errors.append(f"{name} ({current} lines): it may not grow past {previous}")
    assert not errors, "\n".join(errors)


def test_baseline_never_grows_against_main() -> None:
    """Editing the baseline to admit growth fails: no entry is raised since main.

    An added entry passes only for code already over the limit at the merge base, at no smaller
    size, or as a pure move: the code at the merge base equals the working tree.
    """
    base = _git("merge-base", "HEAD", MAIN_REF)
    assert base.returncode == 0, (
        f"cannot find the merge base with {MAIN_REF} (run `git fetch origin`): "
        + base.stderr.decode(errors="replace")
    )
    commit = base.stdout.decode().strip()
    listed = _git("ls-tree", commit, "--", BASELINE_REL)
    assert listed.returncode == 0, listed.stderr.decode(errors="replace")
    if not listed.stdout.strip():
        return  # main has no baseline yet: this change introduces it
    shown = _git("show", f"{commit}:{BASELINE_REL}")
    assert shown.returncode == 0, shown.stderr.decode(errors="replace")
    previous = parse_baseline(shown.stdout)

    def read_old(path: str) -> bytes | None:
        old = _git("show", f"{commit}:{path}")
        return old.stdout if old.returncode == 0 else None

    def read_new(path: str) -> bytes | None:
        new = ROOT / path
        return new.read_bytes() if new.is_file() else None

    errors = baseline_growth(
        previous, read_baseline(), same_code_between(read_old, read_new), size_in(read_old)
    )
    assert not errors, "\n".join(errors)


class _WithoutImports(ast.NodeTransformer):
    def visit_Import(self, node: ast.Import) -> None:
        return None

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        return None


def code_dump(source: bytes | None, key: str) -> str | None:
    """The ``ast.dump`` of the code under a baseline key, or None when it is absent or unparsable.

    A function key ``path::qualname`` dumps its def node (decorators, name, arguments, body); a
    file key dumps the module with every import statement removed. Default options: no lines.
    """
    if source is None:
        return None
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    _, function_key, qualname = key.partition("::")
    if not function_key:
        return ast.dump(_WithoutImports().visit(tree))
    node = definitions(tree).get(qualname)
    return None if node is None else ast.dump(node)


def same_code_between(
    read_old: Callable[[str], bytes | None], read_new: Callable[[str], bytes | None]
) -> Callable[[str, str], bool]:
    """Whether the code under ``old_key`` before equals the code under ``new_key`` now."""

    def same_code(old_key: str, new_key: str) -> bool:
        old = code_dump(read_old(old_key.partition("::")[0]), old_key)
        return old is not None and old == code_dump(read_new(new_key.partition("::")[0]), new_key)

    return same_code


def size_in(read: Callable[[str], bytes | None]) -> Callable[[str], int | None]:
    """The size of the code under a baseline key in the tree ``read`` gives, or None if absent."""

    def size(key: str) -> int | None:
        path, _, qualname = key.partition("::")
        source = read(path)
        if source is None:
            return None
        lines, functions = measure_source(source.decode("utf-8"), path)
        return functions.get(qualname) if qualname else lines

    return size


def baseline_growth(
    previous: Baseline,
    current: Baseline,
    same_code: Callable[[str, str], bool] = lambda old_key, new_key: False,
    size_before: Callable[[str], int | None] = lambda key: None,
) -> list[str]:
    """Entries ``current`` adds to or raises above ``previous``.

    An added entry records existing code, and passes, when that code was already over the limit at
    the merge base (``size_before(key)``) at no smaller size.

    An added entry is a pure move, and passes, when a key of the same kind that ``previous`` has
    and ``current`` has not holds the same code (``same_code(old_key, new_key)``) at no smaller
    size. Each removed key covers one move.
    """
    errors = []
    pairs = (
        (previous["files"], current["files"], FILE_LIMIT),
        (previous["functions"], current["functions"], FUNCTION_LIMIT),
    )
    for before, after, limit in pairs:
        removed = sorted(set(before) - set(after))
        for name, size in sorted(after.items()):
            if name not in before:
                old_size = size_before(name)
                if old_size is not None and old_size > limit and size <= old_size:
                    continue
                moved_from = next(
                    (old for old in removed if size <= before[old] and same_code(old, name)), None
                )
                if moved_from is None:
                    errors.append(f"{name}: added to {BASELINE_REL}; split the code instead")
                else:
                    removed.remove(moved_from)
            elif size > before[name]:
                errors.append(f"{name}: raised from {before[name]} to {size} in {BASELINE_REL}")
    return errors


def test_baseline_growth_names_added_and_raised_entries() -> None:
    previous: Baseline = {"files": {"a.py": 1600}, "functions": {"a.py::f": 200}}
    current: Baseline = {"files": {"a.py": 1700, "b.py": 1501}, "functions": {"a.py::f": 190}}
    assert baseline_growth(previous, current) == [
        f"a.py: raised from 1600 to 1700 in {BASELINE_REL}",
        f"b.py: added to {BASELINE_REL}; split the code instead",
    ]


_BODY = "    x = 1\n    return x\n"


def _same_code_in(old: dict[str, str], new: dict[str, str]) -> Callable[[str, str], bool]:
    """``same_code`` over in-memory trees: path to source before, and after, the change."""

    def reader(tree: dict[str, str]) -> Callable[[str], bytes | None]:
        return lambda path: tree[path].encode() if path in tree else None

    return same_code_between(reader(old), reader(new))


def test_identical_function_moved_to_another_file_keeps_its_entry() -> None:
    previous: Baseline = {"files": {}, "functions": {"a.py::f": 200}}
    current: Baseline = {"files": {}, "functions": {"b.py::f": 200}}
    same_code = _same_code_in(
        {"a.py": "import os\n\n@cache\ndef f(a, b=2):\n" + _BODY},
        {"b.py": "import sys\n\n\n@cache\ndef f(a, b=2):\n" + _BODY},
    )
    assert baseline_growth(previous, current, same_code) == []


def test_same_name_with_a_different_body_is_refused() -> None:
    previous: Baseline = {"files": {}, "functions": {"a.py::f": 200}}
    current: Baseline = {"files": {}, "functions": {"b.py::f": 200}}
    same_code = _same_code_in(
        {"a.py": "def f(a):\n" + _BODY}, {"b.py": "def f(a):\n" + _BODY + "    x = 2\n"}
    )
    assert baseline_growth(previous, current, same_code) == [
        f"b.py::f: added to {BASELINE_REL}; split the code instead"
    ]


def test_added_entry_with_no_removed_entry_is_refused() -> None:
    previous: Baseline = {"files": {"a.py": 1600}, "functions": {"a.py::f": 200}}
    current: Baseline = {"files": {"a.py": 1600}, "functions": {"a.py::f": 200, "b.py::f": 200}}
    source = "def f(a):\n" + _BODY
    same_code = _same_code_in({"a.py": source}, {"a.py": source, "b.py": source})
    assert baseline_growth(previous, current, same_code) == [
        f"b.py::f: added to {BASELINE_REL}; split the code instead"
    ]


def test_raise_is_refused_even_with_identical_code() -> None:
    previous: Baseline = {"files": {"a.py": 1600}, "functions": {}}
    current: Baseline = {"files": {"a.py": 1601}, "functions": {}}
    same_code = _same_code_in({"a.py": "x = 1\n"}, {"a.py": "x = 1\n"})
    assert baseline_growth(previous, current, same_code) == [
        f"a.py: raised from 1600 to 1601 in {BASELINE_REL}"
    ]


def test_whole_file_moved_with_changed_import_lines_keeps_its_entry() -> None:
    previous: Baseline = {"files": {"old/a.py": 1600}, "functions": {}}
    current: Baseline = {"files": {"new/a.py": 1600}, "functions": {}}
    body = "def f(a):\n" + _BODY
    same_code = _same_code_in(
        {"old/a.py": "from old import helper\nimport os\n\n" + body},
        {"new/a.py": "from new.place import helper\n\n" + body},
    )
    assert baseline_growth(previous, current, same_code) == []


def test_moved_file_with_a_changed_statement_or_unparsable_code_is_refused() -> None:
    previous: Baseline = {"files": {"old/a.py": 1600, "old/b.py": 1600}, "functions": {}}
    current: Baseline = {"files": {"new/a.py": 1600, "new/b.py": 1600}, "functions": {}}
    same_code = _same_code_in(
        {"old/a.py": "x = 1\n", "old/b.py": "def broken(:\n"},
        {"new/a.py": "x = 2\n", "new/b.py": "def broken(:\n"},
    )
    assert baseline_growth(previous, current, same_code) == [
        f"new/a.py: added to {BASELINE_REL}; split the code instead",
        f"new/b.py: added to {BASELINE_REL}; split the code instead",
    ]


def test_moved_entry_may_not_grow_and_each_removed_key_covers_one_move() -> None:
    previous: Baseline = {"files": {}, "functions": {"a.py::f": 200}}
    current: Baseline = {"files": {}, "functions": {"b.py::f": 200, "c.py::f": 200}}
    source = "def f(a):\n" + _BODY
    same_code = _same_code_in({"a.py": source}, {"b.py": source, "c.py": source})
    assert baseline_growth(previous, current, same_code) == [
        f"c.py::f: added to {BASELINE_REL}; split the code instead"
    ]
    grown: Baseline = {"files": {}, "functions": {"b.py::f": 201}}
    assert baseline_growth(previous, grown, same_code) == [
        f"b.py::f: added to {BASELINE_REL}; split the code instead"
    ]


def _sized(lines: int, name: str = "f") -> str:
    """One function that is the whole file: ``lines`` lines long."""
    return f"def {name}():\n" + "    x = 1\n" * (lines - 1)


def _size_before_in(old: dict[str, str]) -> Callable[[str], int | None]:
    """``size_before`` over an in-memory merge-base tree: path to source."""
    return size_in(lambda path: old[path].encode() if path in old else None)


@pytest.mark.parametrize("recorded", [(801, 81), (900, 90)])
def test_code_over_the_limit_at_the_merge_base_may_be_recorded(recorded: tuple[int, int]) -> None:
    file_size, function_size = recorded
    previous: Baseline = {"files": {}, "functions": {}}
    current: Baseline = {"files": {"a.py": file_size}, "functions": {"b.py::f": function_size}}
    size_before = _size_before_in({"a.py": _sized(900), "b.py": _sized(90)})
    assert baseline_growth(previous, current, size_before=size_before) == []


def test_an_entry_for_code_new_since_the_merge_base_is_refused() -> None:
    previous: Baseline = {"files": {}, "functions": {}}
    current: Baseline = {
        "files": {"new.py": 801, "short.py": 801, "grown.py": 902},
        "functions": {"new.py::f": 81, "short.py::f": 81, "grown.py::f": 91, "other.py::f": 81},
    }
    # short.py was at the limits, not over them; grown.py was over, but is longer now.
    size_before = _size_before_in(
        {
            "short.py": _sized(80) + "x = 1\n" * 720,
            "grown.py": _sized(90) + "x = 1\n" * 811,
            "other.py": _sized(90, "g"),
        }
    )
    assert baseline_growth(previous, current, size_before=size_before) == [
        f"{name}: added to {BASELINE_REL}; split the code instead"
        for name in (
            "grown.py",
            "new.py",
            "short.py",
            "grown.py::f",
            "new.py::f",
            "other.py::f",
            "short.py::f",
        )
    ]


def test_a_raised_entry_is_refused_even_when_the_merge_base_code_is_that_long() -> None:
    previous: Baseline = {"files": {}, "functions": {"a.py::f": 85}}
    current: Baseline = {"files": {}, "functions": {"a.py::f": 90}}
    size_before = _size_before_in({"a.py": _sized(90)})
    assert baseline_growth(previous, current, size_before=size_before) == [
        f"a.py::f: raised from 85 to 90 in {BASELINE_REL}"
    ]


@pytest.mark.parametrize(
    "text",
    [
        '{"files": {"a.py": NaN}, "functions": {}}',
        '{"files": {"a.py": 1600.0}, "functions": {}}',
        '{"files": {"a.py": true}, "functions": {}}',
        '{"files": {"a.py": "1600"}, "functions": {}}',
        '{"files": {}}',
        '{"files": {}, "functions": [], "extra": {}}',
    ],
)
def test_malformed_baseline_fails_loud(text: str) -> None:
    with pytest.raises(AssertionError):
        parse_baseline(text)


def test_measure_nested_function() -> None:
    source = "def outer():\n    def inner():\n        pass\n    return inner\n"
    assert measure_source(source) == (4, {"outer": 4, "outer.inner": 2})


def test_measure_method() -> None:
    source = "class Example:\n    def method(self):\n        pass\n"
    assert measure_source(source) == (3, {"Example.method": 2})


def test_measure_async_function() -> None:
    source = "async def fetch():\n    return 1\n"
    assert measure_source(source) == (2, {"fetch": 2})


def test_measure_excludes_decorators() -> None:
    source = "@decorate\n@another(\n    1,\n)\ndef decorated():\n    pass\n"
    assert measure_source(source) == (6, {"decorated": 2})


def test_measure_counts_each_same_name_definition() -> None:
    source = (
        "class Example:\n"
        "    @property\n"
        "    def value(self):\n"
        "        result = 1\n"
        "        return result\n"
        "    @value.setter\n"
        "    def value(self, new):\n"
        "        pass\n"
        "if condition:\n"
        "    def choice():\n"
        "        pass\n"
        "else:\n"
        "    def choice():\n"
        "        result = 1\n"
        "        return result\n"
    )
    assert measure_source(source) == (
        15,
        {"Example.value": 3, "Example.value#2": 2, "choice": 2, "choice#2": 3},
    )


def test_measure_names_the_file_that_does_not_parse() -> None:
    with pytest.raises(SyntaxError) as raised:
        measure_source("def broken(:\n", "pkg/broken.py")
    assert raised.value.filename == "pkg/broken.py"
