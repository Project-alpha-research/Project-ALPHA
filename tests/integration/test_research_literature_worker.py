"""The literature worker's launch boundary: closed argv, minimal environment, cache handling."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest

from alpha_cli import literature_call
from alpha_core import DataError


def test_literature_worker_preserves_an_explicit_cache_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil
    import subprocess

    cache_dir = tmp_path / "configured-uv-cache"
    cache_dir.mkdir()
    monkeypatch.setenv("UV_CACHE_DIR", str(cache_dir))
    monkeypatch.setenv("ALPHA_TIINGO_API_KEY", "SECRET_SENTINEL")
    monkeypatch.setenv("HOME", str(tmp_path / "home-not-for-child"))
    captured_env: dict[str, str] = {}

    class _Completed:
        returncode = 0
        stdout = '{"ok":true}'
        stderr = ""

    def fake_run(_argv: list[str], **kwargs: object) -> _Completed:
        captured_env.update(cast(dict[str, str], kwargs["env"]))
        return _Completed()

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(shutil, "which", lambda _name: "/usr/bin/uv")

    assert literature_call._run_literature_worker(["probe"]) == {"ok": True}

    assert captured_env["UV_CACHE_DIR"] == str(cache_dir)
    assert set(captured_env) == {
        "LANG",
        "LC_ALL",
        "PATH",
        "PYTHONPATH",
        "UV_CACHE_DIR",
        "UV_NO_CONFIG",
        "UV_OFFLINE",
    }
    assert captured_env["PYTHONPATH"].endswith("workers/literature/src")
    assert "ALPHA_TIINGO_API_KEY" not in captured_env
    assert "HOME" not in captured_env
    assert cache_dir.is_dir()


def test_literature_worker_rejects_an_unusable_explicit_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    cache_file = tmp_path / "not-a-cache-directory"
    cache_file.write_text("fixture", encoding="utf-8")
    monkeypatch.setenv("UV_CACHE_DIR", str(cache_file))
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: pytest.fail("worker started with an invalid explicit cache"),
    )

    with pytest.raises(DataError, match="UV_CACHE_DIR.*writable directory"):
        literature_call._run_literature_worker(["probe"])


def test_literature_worker_cleans_temporary_cache_after_subprocess_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import shutil
    import subprocess
    import tempfile

    monkeypatch.delenv("UV_CACHE_DIR", raising=False)
    cache_dirs: list[Path] = []

    class _Failed:
        returncode = 1
        stdout = ""
        stderr = "synthetic worker failure"

    def fake_run(_argv: list[str], **kwargs: object) -> _Failed:
        cache_dir = Path(cast(dict[str, str], kwargs["env"])["UV_CACHE_DIR"])
        assert cache_dir.is_dir()
        assert cache_dir.is_relative_to(Path(tempfile.gettempdir()))
        cache_dirs.append(cache_dir)
        return _Failed()

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(shutil, "which", lambda _name: "/usr/bin/uv")

    with pytest.raises(DataError, match="synthetic worker failure"):
        literature_call._run_literature_worker(["probe"])

    assert len(cache_dirs) == 1
    assert not cache_dirs[0].exists()


def test_literature_worker_requires_checked_out_module_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    cli_root = tmp_path / "apps" / "alpha-cli" / "src" / "alpha_cli"
    cli_root.mkdir(parents=True)
    worker_dir = tmp_path / "workers" / "literature"
    worker_dir.mkdir(parents=True)
    (worker_dir / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    monkeypatch.setattr(literature_call, "__file__", str(cli_root / "literature_call.py"))
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: pytest.fail("worker started without checked-out source"),
    )

    with pytest.raises(DataError, match="literature worker source is unavailable"):
        literature_call._run_literature_worker(["probe"])


def test_literature_worker_safe_path_ignores_a_caller_directory_module(
    tmp_path: Path,
) -> None:
    import os
    import subprocess
    import sys

    caller = tmp_path / "caller"
    caller.mkdir()
    (caller / "literature_worker.py").write_text(
        "raise AssertionError('caller module shadowed the worker')\n", encoding="utf-8"
    )
    worker_source = tmp_path / "worker" / "src"
    package = worker_source / "literature_worker"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    main_path = package / "__main__.py"
    main_path.write_text(
        "from pathlib import Path\nprint(Path(__file__).resolve())\n", encoding="utf-8"
    )
    completed = subprocess.run(
        [sys.executable, "-P", "-m", "literature_worker"],
        cwd=caller,
        env={"PATH": os.defpath, "PYTHONPATH": str(worker_source)},
        capture_output=True,
        check=False,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert Path(completed.stdout.strip()) == main_path.resolve()
