"""The README picture script writes five real PNG files from made-up data."""

from __future__ import annotations

import importlib.util
from pathlib import Path

NAMES = (
    "result-price-trades.png",
    "result-equity-drawdown.png",
    "result-against-random.png",
    "result-event-study.png",
    "result-rdagent-quick-test.png",
)


def test_script_writes_five_png_files(tmp_path: Path) -> None:
    path = Path(__file__).resolve().parents[2] / "scripts/readme_figures.py"
    spec = importlib.util.spec_from_file_location("readme_figures", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.main(["--out", str(tmp_path)])
    for name in NAMES:
        data = (tmp_path / name).read_bytes()
        assert data.startswith(b"\x89PNG\r\n\x1a\n"), name
        assert 5_000 <= len(data) <= 400_000, (name, len(data))
