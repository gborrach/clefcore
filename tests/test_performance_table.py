"""The table of results uses synthetic results so tests never time the machine."""
import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "benchmarks" / "performance_table.py"


def test_print_matches_the_block_of_the_page_and_preserves_manual_details(tmp_path, monkeypatch, capsys):
    script = tmp_path / "benchmarks" / SCRIPT.name
    script.parent.mkdir()
    script.write_bytes(SCRIPT.read_bytes())
    module = runpy.run_path(str(script))
    data = {key: {"ms": {"median": 12.34}, "python_peak_MB": 1.23}
            for key, _ in module["ROWS"]}
    data["machine"] = "private hostname"
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: json.dumps({"piano-800": data}))
    path = tmp_path / "docs" / "Performance.md"
    path.parent.mkdir()
    before = f"## Results\n\n{module['START']}\n"
    after = f"{module['END']}\n\nManual machine description.\n"
    original = before + "old\n" + after
    path.write_text(original, encoding="utf-8")
    for args in ([], ["--update"], ["--update"]):
        monkeypatch.setattr(sys, "argv", [str(script), *args])
        module["main"]()
        printed = capsys.readouterr().out
        assert printed.count("| 12 ms | 1 MB |") == len(module["ROWS"])
        assert printed.count("| Operation |") == 1
        assert "800 bars and 14,400 events" in printed
        assert "private hostname" not in printed
        assert path.read_text(encoding="utf-8") == (before + printed + after if args else original)


def test_invalid_markers_leave_the_page_intact(tmp_path):
    module = runpy.run_path(str(SCRIPT))
    path = tmp_path / "Performance.md"
    start, end = module["START"], module["END"]
    for text in ("unmarked", end + start, start + start + end):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError):
            module["update"](path, "table")
        assert path.read_text(encoding="utf-8") == text
