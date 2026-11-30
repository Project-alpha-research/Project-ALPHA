"""`gate.py check` maps changed files to the tests worth running locally."""

import json
from pathlib import Path

import gate
import gate_select
import pytest

from tests.unit._harness_support import git


def _write(root: Path, rel: str, text: str = "") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("packages/alpha-data/src/alpha_data/pit.py", "alpha_data.pit"),
        ("packages/alpha-data/src/alpha_data/crypto/quality.py", "alpha_data.crypto.quality"),
        ("apps/alpha-cli/src/alpha_cli/__init__.py", "alpha_cli"),
        ("scripts/gate.py", "gate"),
        ("tests/unit/_harness_support.py", "tests.unit._harness_support"),
        ("tests/unit/test_x.py", None),
        ("tests/conftest.py", None),
        ("docs/README.md", None),
        ("workers/qlib/src/alpha_qlib_worker/x.py", None),
    ],
)
def test_module_name(path: str, expected: str | None) -> None:
    assert gate_select.module_name(path) == expected


@pytest.mark.parametrize(
    ("text", "module", "expected"),
    [
        ("import alpha_data.pit\n", "alpha_data.pit", True),
        ("from alpha_data.pit import PointInTimeReader\n", "alpha_data.pit", True),
        ("from alpha_data import pit, other\n", "alpha_data.pit", True),
        ("from alpha_data import (\n    other,\n    pit,\n)\n", "alpha_data.pit", True),
        ("from alpha_data.pit_extra import x\n", "alpha_data.pit", False),
        ("from alpha_data import pitfall\n", "alpha_data.pit", False),
        ("# from alpha_data import pit\n", "alpha_data.pit", False),
        ("import gate\n", "gate", True),
        ("from gate import doctor\n", "gate", True),
        ("from scripts import check_openapi_operations\n", "check_openapi_operations", True),
        ("import gate_components\n", "gate", False),
    ],
)
def test_imports_module(text: str, module: str, expected: bool) -> None:
    assert gate_select.imports_module(text, module) is expected


def test_changes_map_to_their_own_and_importing_tests(tmp_path: Path) -> None:
    _write(tmp_path, "tests/unit/test_pit.py", "from alpha_data.pit import read\n")
    _write(tmp_path, "tests/unit/test_other.py", "import alpha_core\n")
    _write(tmp_path, "tests/unit/test_edited.py", "def test_a():\n    pass\n")
    _write(tmp_path, "tests/unit/test_gate_x.py", "import gate\n")
    _write(tmp_path, "tests/bias_guards/test_guard.py", "from alpha_data.pit import read\n")
    selection = gate_select.select(
        tmp_path,
        [
            "packages/alpha-data/src/alpha_data/pit.py",
            "tests/unit/test_edited.py",
            "tests/unit/test_deleted.py",
            "scripts/gate.py",
            "docs/notes.md",
        ],
    )
    assert selection.always == gate_select.ALWAYS
    # The bias guard already runs as part of ALWAYS; deleted files are not passed to pytest.
    assert selection.mapped == (
        "tests/unit/test_edited.py",
        "tests/unit/test_gate_x.py",
        "tests/unit/test_pit.py",
    )
    assert selection.notes == ()


def test_unknown_base_runs_only_the_guards_and_last_failures(tmp_path: Path) -> None:
    _write(tmp_path, "tests/unit/test_a.py", "def test_a():\n    pass\n")
    _write(
        tmp_path,
        str(gate_select.LAST_FAILED),
        json.dumps(
            {
                "tests/unit/test_a.py::test_a": True,
                "tests/unit/test_gone.py::test_b": True,
                "tests/oracles/test_o.py::test_c": True,
            }
        ),
    )
    _write(tmp_path, "tests/oracles/test_o.py", "def test_c():\n    pass\n")
    selection = gate_select.select(tmp_path, None)
    assert selection.mapped == ()
    assert selection.last_failed == ("tests/unit/test_a.py::test_a",)
    assert selection.changed is None
    assert "comparison base unavailable" in selection.notes[0]
    assert selection.pytest_paths() == [*gate_select.ALWAYS, "tests/unit/test_a.py::test_a"]


def test_the_budget_weighs_unmeasured_files_at_the_median(tmp_path: Path) -> None:
    _write(tmp_path, "packages/pz/src/pz/__init__.py")
    _write(tmp_path, "packages/pz/src/pz/a.py")
    for name in ("test_a1", "test_a2", "test_a3"):
        _write(tmp_path, f"tests/unit/{name}.py", "import pz.a\n")
    measured = {"tests/unit/test_a1.py": 1500.0, "tests/x.py": 900.0, "tests/y.py": 1000.0}
    _write(tmp_path, "scripts/gate_test_durations.json", json.dumps({"seconds": measured}))
    selection = gate_select.select(tmp_path, ["packages/pz/src/pz/a.py"])
    assert selection.mapped == ("tests/unit/test_a1.py",)
    assert "2 test file(s)" in selection.notes[0]


def test_conftest_changes_are_reported_not_guessed(tmp_path: Path) -> None:
    selection = gate_select.select(tmp_path, ["tests/unit/conftest.py"])
    assert selection.mapped == ()
    assert "tests/unit/conftest.py changed" in selection.notes[0]


def test_check_runs_lint_types_and_selected_tests_and_writes_nothing(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ALPHA_GATE_BASE", raising=False)
    _write(repo, "tests/unit/test_new.py", "def test_new():\n    pass\n")
    calls: list[list[str]] = []

    def runner(command: list[str], **_: object) -> tuple[bool, float, str]:
        calls.append(command)
        return (command[2] != "lint-imports", 0.1, "contract broken")

    assert gate.run_check(repo, runner=runner) == 1
    names = [line.split(":")[0] for line in capsys.readouterr().out.splitlines()]
    assert names[:5] == [
        "[check] ruff check",
        "[check] ruff format",
        "[check] import contracts",
    ] + [
        "[check] mypy",
        "[check] pytest",
    ]
    pytest_command = next(call for call in calls if call[:3] == ["uv", "run", "pytest"])
    assert pytest_command[-len(gate_select.ALWAYS) - 1 :] == [
        *gate_select.ALWAYS,
        "tests/unit/test_new.py",
    ]
    assert "no:cacheprovider" not in pytest_command
    assert calls[3][:6] == list(gate.FULL_GATE_MYPY_COMMAND)
    assert git(repo, "status", "--porcelain") == "?? tests/"


def test_check_all_runs_the_fast_tier(repo: Path) -> None:
    calls: list[list[str]] = []

    def runner(command: list[str], **_: object) -> tuple[bool, float, str]:
        calls.append(command)
        return (True, 0.1, "")

    assert gate.run_check(repo, run_all=True, runner=runner) == 0
    assert calls[-2][-2:] == ["-m", gate.FAST_TIER_MARKERS]
    assert calls[-1] == list(gate.CONTEXT_COUPLING_COMMAND)


def test_check_cli_flags() -> None:
    args = gate.build_parser().parse_args(["check", "--all", "--base", "main"])
    assert args.all is True and args.base == "main"
    assert args.tests_only is False
    assert gate.build_parser().parse_args(["check", "--tests-only"]).tests_only is True


def test_check_tests_only_keeps_only_pytest(tmp_path: Path) -> None:
    paths = ["tests/unit/test_x.py"]
    assert [name for name, _ in gate.check_steps(tmp_path, paths, tests_only=True)] == ["pytest"]
    assert [name for name, _ in gate.check_steps(tmp_path, paths)] == [
        "ruff check",
        "ruff format",
        "import contracts",
        "mypy",
        "pytest",
        "context coupling",
    ]
    coupling = dict(gate.check_steps(tmp_path, paths, base="main"))["context coupling"]
    assert coupling == [*gate.CONTEXT_COUPLING_COMMAND, "--base", "main"]


def test_check_tests_only_runs_pytest_and_says_so(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[list[str]] = []

    def runner(command: list[str], **_: object) -> tuple[bool, float, str]:
        calls.append(command)
        return (True, 0.1, "")

    assert gate.run_check(repo, run_all=True, tests_only=True, runner=runner) == 0
    assert len(calls) == 1 and calls[0][:3] == ["uv", "run", "pytest"]
    assert "Lint and types were left to the static job" in capsys.readouterr().out


_FAILING_REPORT = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" errors="1" failures="1" tests="3">
<testcase classname="tests.unit.test_a" name="test_ok" time="0.1" />
<testcase classname="tests.unit.test_a.TestA" name="test_diff[case.one]" time="0.1">
<failure message="assert">long diff</failure></testcase>
<testcase classname="tests.unit.test_b" name="test_setup" time="0.1">
<error message="fixture">boom</error></testcase>
</testsuite></testsuites>
"""


def test_failing_test_ids_reads_failures_and_errors_in_report_order(tmp_path: Path) -> None:
    report = tmp_path / "report.xml"
    report.write_text(_FAILING_REPORT)
    assert gate.failing_test_ids(report) == [
        "tests/unit/test_a.py::TestA::test_diff[case.one]",
        "tests/unit/test_b.py::test_setup",
    ]


def test_failing_test_ids_names_a_collection_error_by_its_file(tmp_path: Path) -> None:
    report = tmp_path / "report.xml"
    report.write_text(
        '<testsuites><testsuite><testcase classname="" name="tests.unit.test_c">'
        "<error>ImportError</error></testcase></testsuite></testsuites>"
    )
    assert gate.failing_test_ids(report) == ["tests/unit/test_c.py"]


def test_failing_test_ids_is_empty_for_passing_missing_or_unreadable_reports(
    tmp_path: Path,
) -> None:
    passing = tmp_path / "passing.xml"
    passing.write_text(
        '<testsuites><testsuite><testcase classname="tests.unit.test_a" name="test_ok" />'
        "</testsuite></testsuites>"
    )
    broken = tmp_path / "broken.xml"
    broken.write_text("<testsuites><testcase")
    assert gate.failing_test_ids(passing) == []
    assert gate.failing_test_ids(tmp_path / "missing.xml") == []
    assert gate.failing_test_ids(broken) == []
    assert gate.failing_test_ids(tmp_path) == []


def _junit_path(command: list[str]) -> Path:
    return Path(next(arg for arg in command if arg.startswith("--junitxml="))[len("--junitxml=") :])


def test_check_names_every_failing_test_before_a_long_output_tail(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    reports: list[Path] = []
    diff = "E   " + "x" * 10_000

    def runner(command: list[str], **_: object) -> tuple[bool, float, str]:
        if command[:3] != ["uv", "run", "pytest"]:
            return (True, 0.1, "")
        reports.append(_junit_path(command))
        reports[-1].write_text(_FAILING_REPORT)
        return (False, 0.1, f"tests/unit/test_a.py::TestA::test_diff\n{diff}")

    assert gate.run_check(repo, run_all=True, runner=runner) == 1
    err = capsys.readouterr().err
    assert err.startswith(
        "FAILED tests/unit/test_a.py::TestA::test_diff[case.one]\n"
        "FAILED tests/unit/test_b.py::test_setup\n"
    )
    assert err.rstrip("\n").endswith(diff[-4000:])
    assert len(reports) == 1 and not reports[0].exists()


def test_a_passing_check_prints_no_test_names(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    reports: list[Path] = []

    def runner(command: list[str], **_: object) -> tuple[bool, float, str]:
        if command[:3] == ["uv", "run", "pytest"]:
            reports.append(_junit_path(command))
            reports[-1].write_text(_FAILING_REPORT.replace("failure", "x").replace("error", "y"))
        return (True, 0.1, "")

    assert gate.run_check(repo, run_all=True, runner=runner) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert "FAILED" not in captured.out
    assert len(reports) == 1 and not reports[0].exists()


def test_last_failures_survive_renamed_cases_and_drop_removed_tests(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "tests/unit/test_a.py",
        "class TestA:\n    def test_a(self, case):\n        pass\n",
    )
    _write(
        tmp_path,
        str(gate_select.LAST_FAILED),
        json.dumps(
            {
                "tests/unit/test_a.py::TestA::test_a[old case name]": True,
                "tests/unit/test_a.py::TestA::test_a[other]": True,
                "tests/unit/test_a.py::test_removed": True,
                "tests/unit/test_a.py": True,
            }
        ),
    )
    selection = gate_select.select(tmp_path, None)
    assert selection.last_failed == ("tests/unit/test_a.py::TestA::test_a",)
