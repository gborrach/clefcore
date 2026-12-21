"""Lightweight checks for optional benchmark helpers."""
import importlib.util
from pathlib import Path

import pytest


def _analysis():
    path = Path(__file__).resolve().parents[1] / "benchmarks" / "analysis.py"
    spec = importlib.util.spec_from_file_location("benchmark_analysis", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_summary_uses_median_absolute_deviation():
    assert _analysis().summarize([1, 2, 3, 4, 100]) == {"median": 3, "mad": 1}


def test_measure_restores_before_each_sample_and_memory_pass():
    calls = []
    result = _analysis().measure(lambda: calls.append("run"), lambda: calls.append("restore"), 2)
    assert calls == ["restore", "run"] * 3
    assert result["ms"]["median"] >= 0
    assert result["python_peak_MB"] >= 0


@pytest.mark.parametrize("args", [["--check"], ["--runs", "6"]])
def test_analysis_rejects_incompatible_options(monkeypatch, args):
    import runpy
    import sys

    script = Path(__file__).resolve().parents[1] / "benchmarks" / "run.py"
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr(sys, "argv", [str(script), "--analysis", *args])
    with pytest.raises(SystemExit) as error:
        runpy.run_path(str(script), run_name="__main__")
    assert error.value.code == 2


def test_analysis_phases_use_valid_project_commands(tmp_path):
    from clefcore.interface import ops
    from clefcore.history.project import Project

    phase = _analysis().phase
    path = tmp_path / "test.clef"
    ops.new(str(path), bars=1, parts="violin,flute")
    lines = ["b1 | violin.11: 1 C5 1 | flute.11: 1 D5 1"]
    phase("write_batch", path, None, lines)()
    before = Project.open(path).version
    phase("edit", path, None, lines)()
    assert Project.open(path).version == before
    phase("edit_save", path, None, lines)()
    assert Project.open(path).version == before + 1


@pytest.mark.parametrize("name, expected", [
    ("open", ["write", "read", "read", "read"]),
    ("open_after_write", ["write", "write", "read", "write", "read"]),
])
def test_open_phases_distinguish_unchanged_and_rewritten_input(monkeypatch, name, expected):
    analysis = _analysis()
    calls = []

    class Input:
        def write_bytes(self, data):
            calls.append("write")

    monkeypatch.setattr(analysis, "phase", lambda *args: lambda: calls.append("read"))
    operation, restore = analysis.prepare_phase(name, Input(), None, [], b"score")
    for _ in range(2):
        restore()
        operation()
    assert calls == expected


def test_stress_workloads_are_repeatable_and_preserve_inputs():
    from clefcore.score.validate import validate, errors

    analysis = _analysis()
    with pytest.raises(ValueError):
        analysis.stress_score(1)
    score = analysis.stress_score(8)
    assert not errors(validate(score))
    assert sum(h.tie for e in score.parts[0].events for h in e.heads) == 7
    lines = [""] * 8
    untie = analysis.phase("untie_chain", None, None, lines)
    assert untie() == untie()
    assert not any(h.tie for e in untie().parts[0].events for h in e.heads)
    assert analysis.phase("indexed_lookups", None, None, lines)() == 8
    xml = analysis.phase("changing_signatures", None, None, lines)()
    assert xml.count("<key>") == xml.count("<time>") == 8


def test_import_allocations_separates_phases_and_stops_tracing(tmp_path):
    import tracemalloc
    from clefcore.formats.musicxml import to_musicxml

    analysis = _analysis()
    path = tmp_path / "score.musicxml"
    path.write_text(to_musicxml(analysis.stress_score(3)), encoding="utf-8")
    peaks = analysis.import_allocations(path)
    assert set(peaks) == {"parse", "build", "validate"} and min(peaks.values()) > 0
    path.write_text("<unexpected/>", encoding="utf-8")
    with pytest.raises(ValueError):
        analysis.import_allocations(path)
    assert not tracemalloc.is_tracing()


def test_cache_workload_reopens_each_project_without_changing_files(tmp_path):
    import runpy
    from clefcore.history.project import Project

    sample = runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks/cache_retention.py"))["sample"]
    with pytest.raises(ValueError):
        sample([])
    paths = [tmp_path / f"{n}.clef" for n in (2, 4)]
    for i, path in enumerate(paths):
        Project.create(path, _analysis().stress_score(i + 2))
    original = [path.read_bytes() for path in paths]
    first, second = sample(paths)
    assert first["canonical_sha256"] == second["canonical_sha256"]
    assert [path.read_bytes() for path in paths] == original


def test_multi_project_workloads_do_real_work_without_writing(tmp_path):
    from clefcore.interface import ops
    from clefcore.score.validate import validate, errors
    path = tmp_path / "base.clef"
    ops.new(str(path), bars=3, parts="piano")
    before = path.read_bytes()
    phase = _analysis().phase
    def run(name):
        return phase(name, path, None, range(3))()
    assert run("diff").changes
    assert run("merge").changed == (1, 3)
    joined, overlaid = run("join"), run("overlay")
    assert joined.valid and len(joined.score.bars) == 6
    assert overlaid.valid and len(overlaid.score.parts) == 2
    assert not errors(validate(joined.score)) and not errors(validate(overlaid.score))
    assert path.read_bytes() == before


@pytest.mark.parametrize("bars", [2, 5, 20])
def test_piano_editing_phases_are_repeatable_and_keep_the_project_unchanged(tmp_path, bars):
    from clefcore.interface import ops

    path = tmp_path / "piano.clef"
    ops.new(str(path), bars=bars, parts="piano")
    lines = [f"b{i} | R1: 1 {'C4' if i <= bars // 2 else 'G4'} 1" for i in range(1, bars + 1)]
    ops.write(str(path), "\n".join(lines))
    before = path.read_bytes()
    phase = _analysis().phase
    search = phase("find", path, None, lines)
    assert [hit["bar"] for hit in search()] == list(range(1, bars // 2 + 1))
    for name in ("transpose", "copy"):
        operation = phase(name, path, None, lines)
        result = operation()
        assert operation() == result
        notes = [e.heads[0].pitch.name for e in result.parts[0].events if e.heads]
        if name == "transpose":
            assert notes == ["D4"] * (bars // 2) + ["A4"] * (bars - bars // 2)
        else:
            count = min(8, bars // 2)
            assert notes == ["C4"] * (bars // 2) + ["G4"] * (bars - bars // 2 - count) + ["C4"] * count
    assert path.read_bytes() == before
