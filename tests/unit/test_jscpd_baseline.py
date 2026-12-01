"""Guard against copied code: a new copied block of Python or TypeScript fails (jscpd).

The installed jscpd runs with the real ``.jscpd.json`` over ``packages`` and ``apps``. Today's
clones are recorded by content fingerprint in ``.jscpd-baseline.json``; a clone not in it fails
(``failOnNewClones`` 0). Compared with the baseline on ``origin/main`` no fingerprint may be added
or its count raised; a pure move keeps its fingerprint. The rule:
docs/reference/invariants/engineering.md (Copied code (jscpd)).
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
CONFIG_REL = ".jscpd.json"
BASELINE_REL = ".jscpd-baseline.json"
BASELINE = ROOT / BASELINE_REL
SCAN_PATHS = ("packages", "apps")
MAIN_REF = "origin/main"

Fingerprints = dict[str, int]


def _config() -> dict[str, object]:
    config = json.loads((ROOT / CONFIG_REL).read_text(encoding="utf-8"))
    assert isinstance(config, dict), f"{CONFIG_REL} must be a JSON object"
    return config


def _jscpd(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the installed jscpd in ``cwd``; the ``.jscpd.json`` there sets the rules."""
    exe = shutil.which("jscpd", path=str(Path(sys.executable).parent)) or shutil.which("jscpd")
    assert exe, "jscpd is not installed: run `uv sync --locked`"
    return subprocess.run(
        [exe, *SCAN_PATHS, "--reporters", "console", "--no-colors", *args],
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
    )


def _git(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=ROOT, check=False, capture_output=True)


def parse_baseline(text: str | bytes) -> Fingerprints:
    """Clone count by fingerprint, failing loud unless the baseline has the tool's shape."""
    data = json.loads(text)
    assert isinstance(data, dict) and data.get("version") == 1, (
        f"{BASELINE_REL} must be a version 1 jscpd baseline"
    )
    fingerprints = data["fingerprints"]
    assert isinstance(fingerprints, dict), f"{BASELINE_REL}: 'fingerprints' must be a map"
    bad = [key for key, count in fingerprints.items() if type(count) is not int or count < 1]
    assert not bad, f"{BASELINE_REL}: fingerprints need positive whole counts: {bad}"
    return fingerprints


def baseline_growth(previous: Fingerprints, current: Fingerprints) -> list[str]:
    """Fingerprints ``current`` adds to or raises above ``previous``."""
    errors = []
    for key, count in sorted(current.items()):
        if key not in previous:
            errors.append(f"{key}: added to {BASELINE_REL}; remove the copy instead")
        elif count > previous[key]:
            errors.append(f"{key}: raised from {previous[key]} to {count} in {BASELINE_REL}")
    return errors


def test_config_fails_on_any_new_clone_against_the_baseline() -> None:
    config = _config()
    assert config["failOnNewClones"] == 0, (
        f"{CONFIG_REL} failOnNewClones must stay 0; changing it is an owner step"
    )
    assert config["baseline"] == BASELINE_REL
    assert (config["minTokens"], config["minLines"]) == (50, 5)
    assert config["format"] == ["python", "typescript", "tsx"]
    assert "updateBaseline" not in config, "updateBaseline would re-record every run"


def test_repository_has_no_new_clone_and_the_baseline_is_not_rewritten() -> None:
    recorded = BASELINE.read_bytes()
    try:
        result = _jscpd(ROOT)
    finally:
        rewritten = BASELINE.read_bytes()
        if rewritten != recorded:
            BASELINE.write_bytes(recorded)
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr
    assert rewritten == recorded, f"jscpd rewrote {BASELINE_REL}"


def _block(name: str) -> str:
    """A function whose 15-line body is the same for every ``name``: one copied block."""
    body = [
        f"    {var} = values[{index}] * {index + 2} + offset - len(values) // {index + 1}"
        for index, var in enumerate("abcdefghijklmno")
    ]
    return f"def {name}(values, offset):\n" + "\n".join(body) + "\n    return a + o\n"


def test_a_new_copied_block_fails_and_a_clean_tree_passes(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    for folder in SCAN_PATHS:
        (tree / folder).mkdir(parents=True)
    shutil.copyfile(ROOT / CONFIG_REL, tree / CONFIG_REL)
    (tree / "packages" / "clean.py").write_text(_block("original"), encoding="utf-8")
    recorded = _jscpd(tree, "--update-baseline")
    assert recorded.returncode == 0, recorded.stdout + recorded.stderr
    assert parse_baseline((tree / BASELINE_REL).read_bytes()) == {}

    clean = _jscpd(tree)
    assert clean.returncode == 0, clean.stdout + clean.stderr

    (tree / "packages" / "first.py").write_text("\n\n" + _block("first"), encoding="utf-8")
    (tree / "apps" / "second.py").write_text(_block("second"), encoding="utf-8")
    copied = _jscpd(tree)
    assert copied.returncode == 1, copied.stdout + copied.stderr
    assert "new clones not in the baseline" in copied.stdout + copied.stderr


def test_baseline_never_grows_against_main() -> None:
    """Editing the baseline to admit a copy fails: no fingerprint added or raised since main."""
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
    errors = baseline_growth(parse_baseline(shown.stdout), parse_baseline(BASELINE.read_bytes()))
    assert not errors, "\n".join(errors)


def test_baseline_growth_names_added_and_raised_fingerprints() -> None:
    previous: Fingerprints = {"aa": 1, "bb": 2, "cc": 1}
    current: Fingerprints = {"aa": 2, "bb": 1, "dd": 1}
    assert baseline_growth(previous, current) == [
        f"aa: raised from 1 to 2 in {BASELINE_REL}",
        f"dd: added to {BASELINE_REL}; remove the copy instead",
    ]


@pytest.mark.parametrize(
    "text",
    [
        '{"version": 2, "fingerprints": {}}',
        '{"version": 1, "fingerprints": []}',
        '{"version": 1, "fingerprints": {"aa": 0}}',
        '{"version": 1, "fingerprints": {"aa": 1.0}}',
        '{"version": 1, "fingerprints": {"aa": true}}',
    ],
)
def test_malformed_baseline_fails_loud(text: str) -> None:
    with pytest.raises(AssertionError):
        parse_baseline(text)
