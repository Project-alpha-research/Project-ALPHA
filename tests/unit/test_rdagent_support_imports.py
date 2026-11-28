"""The judge namespace finds the worker's discussion module whatever test ran before it."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.unit._rdagent_support import judge_namespace

WORKER_DIR = Path(__file__).resolve().parents[2] / "workers" / "rdagent"


def _is_worker_dir(entry: str) -> bool:
    try:
        return Path(entry or ".").resolve() == WORKER_DIR
    except (OSError, RuntimeError):
        return False


def test_judge_finds_discussion_after_leaked_top_level_import(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = importlib.util.spec_from_file_location("idea_families", WORKER_DIR / "idea_families.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "idea_families", module)
    spec.loader.exec_module(module)
    monkeypatch.setattr(sys, "path", [p for p in sys.path if not _is_worker_dir(p)])
    monkeypatch.delitem(sys.modules, "discussion", raising=False)
    monkeypatch.delitem(sys.modules, "workers.rdagent.discussion", raising=False)

    guard: Any = judge_namespace()["FamilyGuard"]
    tools: Any = guard.discussion_tools()

    assert callable(getattr(tools, "idea", None))
    assert callable(getattr(tools, "discuss", None))
