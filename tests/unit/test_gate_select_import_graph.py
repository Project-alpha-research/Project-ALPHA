"""`gate.py check` picks tests through the import graph, nearest first, within a time budget."""

import json
from pathlib import Path

import gate_select

ROOT = Path(__file__).resolve().parents[2]


def _write(root: Path, rel: str, text: str = "") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _package(root: Path, name: str) -> None:
    """A package whose module ``b`` imports module ``a``."""
    src = f"packages/{name}/src/{name}"
    _write(root, f"{src}/__init__.py")
    _write(root, f"{src}/a.py", "VALUE = 1\n")
    _write(root, f"{src}/b.py", f"from {name}.a import VALUE\n\nDOUBLE = VALUE * 2\n")
    _write(root, "tests/__init__.py")


def _durations(root: Path, seconds: dict[str, float]) -> None:
    _write(root, "scripts/gate_test_durations.json", json.dumps(seconds, indent=2))


def test_an_indirect_import_selects_the_test(tmp_path: Path) -> None:
    _package(tmp_path, "pa")
    _write(
        tmp_path,
        "tests/unit/test_b.py",
        "from pa.b import DOUBLE\n\n\ndef test_b() -> None:\n    assert DOUBLE == 2\n",
    )
    _durations(tmp_path, {"tests/unit/test_b.py": 0.1})
    selection = gate_select.select(tmp_path, ["packages/pa/src/pa/a.py"])
    assert "tests/unit/test_b.py" in selection.mapped


def test_the_budget_keeps_the_nearer_test_and_notes_the_rest(tmp_path: Path) -> None:
    _package(tmp_path, "pb")
    _write(
        tmp_path,
        "tests/unit/test_near.py",
        "from pb.a import VALUE\n\n\ndef test_near() -> None:\n    assert VALUE == 1\n",
    )
    _write(
        tmp_path,
        "tests/unit/test_far.py",
        "from pb.b import DOUBLE\n\n\ndef test_far() -> None:\n    assert DOUBLE == 2\n",
    )
    # Each file alone fits the 2400-second budget; both together do not.
    _durations(tmp_path, {"tests/unit/test_near.py": 2000.0, "tests/unit/test_far.py": 2000.0})
    selection = gate_select.select(tmp_path, ["packages/pb/src/pb/a.py"])
    assert "tests/unit/test_near.py" in selection.mapped
    assert "tests/unit/test_far.py" not in selection.mapped
    assert any("CI" in note for note in selection.notes), selection.notes


def test_a_change_to_strategies_base_selects_the_replayed_miss() -> None:
    selection = gate_select.select(ROOT, ["packages/alpha-strategies/src/alpha_strategies/base.py"])
    assert "tests/unit/test_reading_rule.py" in selection.mapped


def test_a_changed_test_file_still_selects_itself(tmp_path: Path) -> None:
    _package(tmp_path, "pc")
    _write(tmp_path, "tests/unit/test_edited.py", "def test_a() -> None:\n    pass\n")
    _durations(tmp_path, {"tests/unit/test_edited.py": 0.1})
    selection = gate_select.select(tmp_path, ["tests/unit/test_edited.py"])
    assert selection.mapped == ("tests/unit/test_edited.py",)
    assert selection.always == gate_select.ALWAYS
