"""The benchmarks run with the present code. Nothing is timed against a limit here."""
import json
import runpy
import sys
from pathlib import Path

RUN = Path(__file__).resolve().parents[1] / "benchmarks" / "run.py"


def test_every_phase_runs(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "path", [str(RUN.parent), *sys.path])
    import analysis
    monkeypatch.setattr(analysis, "peak_rss", lambda *a: None)          # it starts a process for each phase
    monkeypatch.setattr(sys, "argv", ["run.py", "--analysis", "--sizes", "4", "--orchestra", "2", "--runs", "7", "--json", str(tmp_path / "r.json")])
    try:
        runpy.run_path(str(RUN), run_name="__main__")
    except SystemExit as exc:
        assert not exc.code
    results = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert {"open", "edit_save", "save", "merge", "export_midi"} <= set(results["piano-4"])
    assert len(results) >= 2
