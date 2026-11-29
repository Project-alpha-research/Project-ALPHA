"""One home per helper: the old copies a one-home semgrep rule excludes may only shrink.

Each rule in ``.semgrep/alpha.yml`` names the files that held a copy when it was added, one path
per line between ``# one-home exclusions <rule-id> begin`` and ``... end``. The list is read as
text (no yaml import). A new rule adds one row to ``RULES`` and one section to the fixture.
The rule: docs/reference/invariants/engineering.md (One home per helper).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
import semgrep_runner

ROOT = Path(__file__).resolve().parents[2]
MAIN_REF = "origin/main"
RULES_REL = ".semgrep/alpha.yml"
FIXTURE = ROOT / ".semgrep/fixtures/one_home.py.txt"
FRESH_PATH = "packages/alpha-data/src/alpha_data/_one_home_probe.py"
# uv's hint when it is offline and the pinned semgrep is not in its cache.
_UV_OFFLINE_MISS = "Packages were unavailable because the network was disabled"
# A call whose arguments nest at most two levels of parentheses.
_ARGS = r"(?:[^()]|\((?:[^()]|\([^()]*\))*\))*?"


@dataclass(frozen=True)
class OneHomeRule:
    rule_id: str
    marker: str  # coarse regex: a listed file whose text no longer matches holds no copy
    home: str  # repo-relative path of the one home
    section: str  # fixture section name (`# section: <name>`)


RULES = (
    OneHomeRule(
        "alpha-one-home-canonical-json",
        rf"""dumps\((?={_ARGS}sort_keys\s*=\s*True)(?={_ARGS}separators\s*=\s*\(\s*["'],["']\s*,\s*["']:["']\s*\))""",
        "packages/alpha-core/src/alpha_core/fingerprint.py",
        "alpha-one-home-canonical-json",
    ),
    OneHomeRule(
        "alpha-one-home-file-hash",
        rf"sha256\({_ARGS}\.read_bytes\(|file_digest\(|iter\(\s*lambda\s*:{_ARGS}\.read\(",
        "packages/alpha-core/src/alpha_core/fingerprint.py",
        "alpha-one-home-file-hash",
    ),
)


def _git(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=ROOT, check=False, capture_output=True)


def exclusions(text: str, rule_id: str) -> list[str] | None:
    """The repo-relative paths between the rule's markers; None when the markers are absent."""
    begin = f"# one-home exclusions {rule_id} begin"
    end = f"# one-home exclusions {rule_id} end"
    lines = [line.strip() for line in text.splitlines()]
    if begin not in lines:
        assert end not in lines, f"{rule_id}: end marker without begin marker"
        return None
    assert lines.count(begin) == 1 and lines.count(end) == 1, f"{rule_id}: markers must be unique"
    start, stop = lines.index(begin), lines.index(end)
    assert start < stop, f"{rule_id}: end marker before begin marker"
    paths = []
    for line in lines[start + 1 : stop]:
        match = re.fullmatch(r'-\s*"/([^"]+)"', line)
        assert match, f"{rule_id}: not one quoted absolute path per line: {line!r}"
        paths.append(match.group(1))
    return paths


def _current(rule_id: str) -> list[str]:
    listed = exclusions((ROOT / RULES_REL).read_text(encoding="utf-8"), rule_id)
    assert listed is not None, f"{rule_id}: no exclusion markers in {RULES_REL}"
    return listed


def _section(rule: OneHomeRule) -> tuple[int, int]:
    """1-based first and last line of the rule's fixture section."""
    lines = FIXTURE.read_text(encoding="utf-8").splitlines()
    heads = [i + 1 for i, line in enumerate(lines) if line.startswith("# section: ")]
    start = lines.index(f"# section: {rule.section}") + 1
    later = [head for head in heads if head > start]
    return start, (later[0] - 1 if later else len(lines))


def test_exclusion_parser_reads_only_the_marked_block() -> None:
    text = (
        '- "/x.py"\n  # one-home exclusions r begin\n  - "/a/b.py"\n  - "/c.py"\n'
        '  # one-home exclusions r end\n- "/y.py"\n'
    )
    assert exclusions(text, "r") == ["a/b.py", "c.py"]
    assert exclusions(text, "other") is None
    with pytest.raises(AssertionError):
        exclusions(text.replace('"/c.py"', "c.py"), "r")


def test_canonical_json_marker_matches_a_copy_only() -> None:
    marker = re.compile(RULES[0].marker)
    assert marker.search('json.dumps(f(g(x)), sort_keys=True, separators=(",", ":"))')
    assert marker.search('json.dumps(\n    x,\n    separators=(",", ":"),\n    sort_keys=True,\n)')
    assert not marker.search("json.dumps(x, sort_keys=True, indent=2)")
    assert not marker.search('json.dumps(x, separators=(",", ":"))\nsorted(y, sort_keys=True)')


def test_file_hash_marker_matches_a_copy_only() -> None:
    marker = re.compile(RULES[1].marker)
    assert marker.search("hashlib.sha256(path.read_bytes()).hexdigest()")
    assert marker.search('hashlib.sha256((root / "a.csv").read_bytes())')
    assert marker.search('hashlib.file_digest(handle, "sha256")')
    assert marker.search('for chunk in iter(lambda: handle.read(1024 * 1024), b""):')
    assert not marker.search("hashlib.sha256(data).hexdigest()\ntext = path.read_bytes()")


@pytest.mark.parametrize("rule", RULES, ids=lambda rule: rule.rule_id)
def test_exclusions_only_shrink(rule: OneHomeRule) -> None:
    """No exclusion line is added since the merge base with main; the first list is the record."""
    base = _git("merge-base", "HEAD", MAIN_REF)
    assert base.returncode == 0, (
        f"cannot find the merge base with {MAIN_REF} (run `git fetch origin`): "
        + base.stderr.decode(errors="replace")
    )
    commit = base.stdout.decode().strip()
    listed = _git("ls-tree", commit, "--", RULES_REL)
    assert listed.returncode == 0, listed.stderr.decode(errors="replace")
    if not listed.stdout.strip():
        return  # main has no rules file yet
    shown = _git("show", f"{commit}:{RULES_REL}")
    assert shown.returncode == 0, shown.stderr.decode(errors="replace")
    previous = exclusions(shown.stdout.decode(), rule.rule_id)
    if previous is None:
        return  # main has no such rule yet: this change records the first list
    added = sorted(set(_current(rule.rule_id)) - set(previous))
    assert not added, (
        f"{rule.rule_id}: exclusion lines added since {MAIN_REF}: {added}. "
        f"Use the one home ({rule.home}) instead of a new copy."
    )


@pytest.mark.parametrize("rule", RULES, ids=lambda rule: rule.rule_id)
def test_exclusions_are_not_stale(rule: OneHomeRule) -> None:
    """Every listed file exists and still holds a copy; the list is sorted with no repeats."""
    listed = _current(rule.rule_id)
    assert listed == sorted(set(listed)), f"{rule.rule_id}: exclusion lines must be sorted, unique"
    assert rule.home not in listed, f"{rule.rule_id}: the home is excluded outside the markers"
    marker = re.compile(rule.marker)
    stale = []
    for rel in listed:
        path = ROOT / rel
        if not path.is_file() or not marker.search(path.read_text(encoding="utf-8")):
            stale.append(rel)
    assert not stale, (
        f"{rule.rule_id}: these files hold no copy any more; delete their exclusion lines: {stale}"
    )


def semgrep_not_fetchable_offline(returncode: int, output: str) -> bool:
    """True only when uv could not fetch the pinned semgrep because its network is disabled."""
    return returncode != 0 and _UV_OFFLINE_MISS in " ".join(output.split())  # uv wraps lines


def test_only_an_offline_uv_cache_miss_skips_the_semgrep_run() -> None:
    miss = (
        "Because semgrep was not found in the cache and you require semgrep==1.181.0, ...\n"
        "hint: Packages were unavailable because the network\n      was disabled. When\n"
    )
    assert semgrep_not_fetchable_offline(1, miss)
    assert not semgrep_not_fetchable_offline(0, miss)
    assert not semgrep_not_fetchable_offline(7, "Invalid rule schema")
    assert not semgrep_not_fetchable_offline(1, "Failed to fetch: dns error")


def _findings(tree: Path, rule_id: str) -> dict[str, set[int]]:
    """The rule's finding lines per tree-relative file, from one scan of the whole tree.

    The tree is scanned as a directory, as ``gate.py semgrep`` scans the repository: a file named
    on the command line is an explicit target, and the rule's ``paths`` need not filter it.
    """
    result = semgrep_runner.run_semgrep(
        [
            "--config",
            str(ROOT / RULES_REL),
            "--metrics=off",
            "--disable-version-check",
            "--no-git-ignore",
            "--json",
            "--quiet",
            ".",
        ],
        cwd=tree,
        capture_output=True,
        text=True,
        timeout=600,
    )
    output = semgrep_runner.combine_output(result.stdout, result.stderr)
    if semgrep_not_fetchable_offline(result.returncode, output):
        pytest.skip(
            f"uv is offline and semgrep {semgrep_runner.SEMGREP_VERSION} is not in its cache: "
            "semgrep cannot run (CI has the network and runs this test)"
        )
    assert result.returncode == 0, f"Semgrep failed with exit code {result.returncode}: {output}"
    payload = json.loads(result.stdout or "")
    assert not payload.get("errors"), f"Semgrep failed: {payload['errors']}"
    found: dict[str, set[int]] = {}
    for entry in payload["results"]:
        if entry["check_id"].endswith(rule_id):
            rel = (tree / entry["path"]).resolve().relative_to(tree.resolve()).as_posix()
            found.setdefault(rel, set()).add(entry["start"]["line"])
    return found


@pytest.mark.skipif(shutil.which("uvx") is None, reason="uvx is not on PATH: semgrep cannot run")
@pytest.mark.parametrize("rule", RULES, ids=lambda rule: rule.rule_id)
def test_rule_fires_only_on_a_fresh_path(rule: OneHomeRule, tmp_path: Path) -> None:
    """A copy at a fresh path is flagged on exactly the `# finding` lines; the home is not."""
    first, last = _section(rule)
    lines = FIXTURE.read_text(encoding="utf-8").splitlines()
    expected = {
        number + 1 for number in range(first, last + 1) if lines[number - 1].strip() == "# finding"
    }
    assert expected, f"{rule.rule_id}: the fixture section has no `# finding` line"
    for target in (FRESH_PATH, rule.home):
        (tmp_path / target).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FIXTURE, tmp_path / target)
    found = _findings(tmp_path, rule.rule_id)
    assert found.get(FRESH_PATH, set()) == expected
    assert rule.home not in found, f"{rule.rule_id}: its home was flagged: {found[rule.home]}"
    assert found == {FRESH_PATH: expected}
