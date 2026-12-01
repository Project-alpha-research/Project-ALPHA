"""Guard readability: no product function may pass cognitive complexity 60 (complexipy).

The installed complexipy runs with the real ``[tool.complexipy]`` table of ``pyproject.toml``.
Today's offenders are recorded in ``complexipy-snapshot.json``; the tool passes them while they
do not get worse and fails a new function above the limit. Compared with the snapshot on
``origin/main`` no entry may be added or raised, except a pure move. The rule:
docs/reference/invariants/engineering.md (Readability (complexipy)).
"""

import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[2]
SNAPSHOT_REL = "complexipy-snapshot.json"
SNAPSHOT = ROOT / SNAPSHOT_REL
MAIN_REF = "origin/main"
LIMIT = 60

Entries = dict[tuple[str, str], int]


def _config() -> dict[str, object]:
    table = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]
    config = table["complexipy"]
    assert isinstance(config, dict)
    return config


def _complexipy(cwd: Path, cache: Path) -> subprocess.CompletedProcess[str]:
    """Run the installed complexipy in ``cwd``; its config file there sets paths and limit."""
    exe = shutil.which("complexipy", path=str(Path(sys.executable).parent)) or shutil.which(
        "complexipy"
    )
    assert exe, "complexipy is not installed: run `uv sync --locked`"
    return subprocess.run(
        [exe, "--plain", "--cache-dir", str(cache)],
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
    )


def _git(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=ROOT, check=False, capture_output=True)


def parse_snapshot(text: str | bytes) -> Entries:
    """Complexity by (path, function), failing loud unless the snapshot has the tool's shape."""
    entries: Entries = {}
    for file in json.loads(text):
        path = file["path"]
        assert isinstance(path, str), f"{SNAPSHOT_REL}: a path must be text"
        for function in file["functions"]:
            name, complexity = function["name"], function["complexity"]
            assert isinstance(name, str) and type(complexity) is int, (
                f"{SNAPSHOT_REL}: {path} needs named functions with whole complexities"
            )
            assert (path, name) not in entries, f"{SNAPSHOT_REL}: {path} {name} is listed twice"
            entries[path, name] = complexity
    return entries


def snapshot_growth(previous: Entries, current: Entries) -> list[str]:
    """Entries ``current`` adds to or raises above ``previous``.

    An added entry passes as a pure move when a removed entry has the same function name and
    the same complexity; each removed entry covers one move.
    """
    removed = sorted(key for key in previous if key not in current)
    errors = []
    for (path, name), complexity in sorted(current.items()):
        if (path, name) in previous:
            if complexity > previous[path, name]:
                errors.append(
                    f"{path} {name}: raised from {previous[path, name]} to {complexity} "
                    f"in {SNAPSHOT_REL}"
                )
            continue
        moved = next(
            (old for old in removed if old[1] == name and previous[old] == complexity), None
        )
        if moved is None:
            errors.append(f"{path} {name}: added to {SNAPSHOT_REL}; simplify the code instead")
        else:
            removed.remove(moved)
    return errors


def test_config_holds_the_fixed_limit_and_never_rerecords() -> None:
    config = _config()
    assert config["max-complexity-allowed"] == LIMIT, (
        f"[tool.complexipy] max-complexity-allowed must stay {LIMIT}; changing it is an owner step"
    )
    assert config.get("snapshot-create") is not True, "snapshot-create would re-record every run"
    assert config.get("snapshot-ignore") is not True, "snapshot-ignore would drop the snapshot"


def test_repository_passes_and_the_snapshot_is_not_rewritten(tmp_path: Path) -> None:
    recorded = SNAPSHOT.read_bytes()
    try:
        result = _complexipy(ROOT, tmp_path / "cache")
    finally:
        rewritten = SNAPSHOT.read_bytes()
        if rewritten != recorded:
            SNAPSHOT.write_bytes(recorded)
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr
    assert rewritten == recorded, (
        f"complexipy dropped improved functions from {SNAPSHOT_REL}: re-record it with "
        "`complexipy --snapshot-create` and commit the smaller file"
    )


def _fixture_tree(tmp_path: Path, source: str) -> Path:
    """A temp tree with the real table as complexipy.toml, a clean snapshot and one file."""
    tree = tmp_path / "tree"
    config = _config()
    paths = config["paths"]
    assert isinstance(paths, list)
    for folder in paths:
        (tree / folder).mkdir(parents=True)
    (tree / "complexipy.toml").write_text(
        "".join(f"{key} = {json.dumps(value)}\n" for key, value in config.items()),
        encoding="utf-8",
    )
    (tree / SNAPSHOT_REL).write_text("[]", encoding="utf-8")
    (tree / "packages" / "fixture.py").write_text(source, encoding="utf-8")
    return tree


def _nested_ifs(depth: int) -> str:
    """A function of cognitive complexity depth * (depth + 1) / 2: each if nests one deeper."""
    lines = ["def tangled(x):"]
    lines += [f"{'    ' * (level + 1)}if x > {level}:" for level in range(depth)]
    lines += [f"{'    ' * (depth + 1)}return x", "    return 0"]
    return "\n".join(lines) + "\n"


def test_a_new_function_above_the_limit_fails_and_is_named(tmp_path: Path) -> None:
    source = _nested_ifs(12)  # complexity 78
    result = _complexipy(_fixture_tree(tmp_path, source), tmp_path / "cache")
    assert result.returncode != 0, result.stdout + result.stderr
    assert "tangled 78" in result.stdout, result.stdout


def test_a_simple_new_function_passes(tmp_path: Path) -> None:
    source = (
        "def simple(items, flag):\n"
        "    if flag:\n"
        "        return None\n"
        "    for item in items:\n"
        "        if item:\n"
        "            return item\n"
        "    if not items:\n"
        "        return None\n"
        "    return None\n"
    )
    result = _complexipy(_fixture_tree(tmp_path, source), tmp_path / "cache")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "simple 5" in result.stdout, result.stdout


def test_snapshot_never_grows_against_main() -> None:
    """Editing the snapshot to admit a worse function fails: nothing added or raised since main."""
    base = _git("merge-base", "HEAD", MAIN_REF)
    assert base.returncode == 0, (
        f"cannot find the merge base with {MAIN_REF} (run `git fetch origin`): "
        + base.stderr.decode(errors="replace")
    )
    commit = base.stdout.decode().strip()
    listed = _git("ls-tree", commit, "--", SNAPSHOT_REL)
    assert listed.returncode == 0, listed.stderr.decode(errors="replace")
    if not listed.stdout.strip():
        return  # main has no snapshot yet: this change introduces it
    shown = _git("show", f"{commit}:{SNAPSHOT_REL}")
    assert shown.returncode == 0, shown.stderr.decode(errors="replace")
    errors = snapshot_growth(parse_snapshot(shown.stdout), parse_snapshot(SNAPSHOT.read_bytes()))
    assert not errors, "\n".join(errors)


def test_snapshot_growth_names_added_and_raised_entries() -> None:
    previous: Entries = {("a.py", "f"): 70, ("a.py", "g"): 80}
    current: Entries = {("a.py", "f"): 71, ("a.py", "g"): 75, ("b.py", "h"): 61}
    assert snapshot_growth(previous, current) == [
        f"a.py f: raised from 70 to 71 in {SNAPSHOT_REL}",
        f"b.py h: added to {SNAPSHOT_REL}; simplify the code instead",
    ]


def test_snapshot_growth_allows_a_pure_move_once() -> None:
    previous: Entries = {("a.py", "f"): 70}
    assert snapshot_growth(previous, {("b.py", "f"): 70}) == []
    assert snapshot_growth(previous, {("b.py", "f"): 70, ("c.py", "f"): 70}) == [
        f"c.py f: added to {SNAPSHOT_REL}; simplify the code instead"
    ]
    assert snapshot_growth(previous, {("b.py", "f"): 71}) == [
        f"b.py f: added to {SNAPSHOT_REL}; simplify the code instead"
    ]
    assert snapshot_growth(previous, {("b.py", "g"): 70}) == [
        f"b.py g: added to {SNAPSHOT_REL}; simplify the code instead"
    ]
