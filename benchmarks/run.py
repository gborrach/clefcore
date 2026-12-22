"""Performance benchmarks for clefcore.

Builds synthetic scores, times the main operations and measures peak memory, with the standard
library only. `--check` compares the results with targets.json and exits 1 when one is missed.

    python benchmarks/run.py                      # piano 200 and 800 bars, orchestra 13 x 100, start
    python benchmarks/run.py --sizes 200 --json out.json
    python benchmarks/run.py --check
    python benchmarks/run.py --analysis           # separate phase medians, MAD and memory (7+ runs)

In standard mode times are the best of a few runs, in milliseconds; memory is the peak of opening a project and
applying one edit, in MB (tracemalloc).
"""
from __future__ import annotations

import argparse
import gc
import json
import random
import sys
import tempfile
import time
import tracemalloc
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from clefcore.interface import ops  # noqa: E402
from clefcore.editing.edit import apply_batch  # noqa: E402
from clefcore.formats.midi import to_midi  # noqa: E402
from clefcore.formats.musicxml import to_musicxml  # noqa: E402
from clefcore.formats.musicxml_reader import read_musicxml  # noqa: E402
from clefcore.history.project import Project  # noqa: E402
from clefcore.editing.cleftext import show  # noqa: E402
from clefcore.score.validate import validate  # noqa: E402

PITCHES = ["C4", "D4", "E4", "F4", "G4", "A4", "B4", "C5", "D5", "E5"]


def piano_bar(n: int, rng: random.Random) -> str:
    """Sixteenths in the right hand, half-note chords in the left: 18 events a bar."""
    rh = "; ".join(f"{1 + k // 4}{'+' + str(k % 4) + '/16' if k % 4 else ''} {rng.choice(PITCHES)} 1/16"
                   for k in range(16))
    return f"b{n} | R1: {rh} | L1: 1 C3+G3 1/2; 3 G2+D3 1/2"


def orchestra_bar(n: int, parts: list[str], rng: random.Random) -> str:
    """Quarter notes in every part: 4 events a bar and part."""
    blocks = []
    for p in parts:
        notes = "; ".join(f"{k + 1} {rng.choice(PITCHES[3:])} 1/4" for k in range(4))
        blocks.append(f"{p}.11: {notes}")
    return f"b{n} | " + " | ".join(blocks)


ORCHESTRA = ["flute", "oboe", "clarinet-bb", "bassoon", "horn", "trumpet-bb", "trombone", "tuba", "timpani",
             "violin", "viola", "cello", "double-bass"]


def best(f, runs: int) -> float:
    times = []
    for _ in range(runs):
        gc.collect()
        start = time.perf_counter()
        f()
        times.append(time.perf_counter() - start)
    return round(min(times) * 1000, 1)


def scenario(name: str, folder: Path, bars: int, kind: str, runs: int) -> dict:
    rng = random.Random(1)
    path = str(folder / f"{name}.clef")
    if kind == "piano":
        ops.new(path, bars=bars, parts="piano")
        lines = [piano_bar(n, rng) for n in range(1, bars + 1)]
        edits = {"edit: dyn": ["dyn b10.1 p"],
                 "edit: transpose one bar": ["transpose b30 up M2"], "edit: copy and paste": ["copy b1-b2", "paste b40"],
                 "edit: write one bar": [f"write {piano_bar(50, rng)}"]}
    else:
        ops.new(path, bars=bars, parts=",".join(ORCHESTRA))
        ids = [p["id"] for p in ops.info(path)["parts"]]
        lines = [orchestra_bar(n, ids, rng) for n in range(1, bars + 1)]
        edits = {"edit: dyn": [f"dyn {ids[0]}/b10.1 p"], "edit: transpose one bar": ["transpose b30 up M2"],
                 "edit: copy and paste": ["copy b1-b2", "paste b40"]}
    out: dict = {}
    start = time.perf_counter()
    ops.write(path, "\n".join(lines))
    out["write all bars (one batch)"] = round((time.perf_counter() - start) * 1000, 1)
    project = Project.open(path)
    score = project.score
    out["events"] = sum(len(p.events) for p in score.parts)
    out["file KB"] = Path(path).stat().st_size // 1024
    out["open project"] = best(lambda: Project.open(path), runs)
    out["validate"] = best(lambda: validate(replace(score)), runs)     # a new Score: nothing reused
    out["show all"] = best(lambda: show(score), runs)
    out["show one bar (ops)"] = best(lambda: ops.show_text(path, "b10"), runs)
    for label, commands in edits.items():
        out[label] = best(lambda c=commands: apply_batch(replace(score), c), runs)
    checked = replace(score)
    validate(checked)                     # in one process, a score already checked keeps its checks
    out["edit: dyn, score already checked"] = best(lambda: apply_batch(checked, edits["edit: dyn"]), runs)
    out["edit with save (ops)"] = best(lambda: ops.edit(path, ["dyn b5.1 mf" if kind == "piano" else
                                                               "transpose b5 up M2"]), 1)
    xml = to_musicxml(score)
    out["export MusicXML"] = best(lambda: to_musicxml(score), runs)
    out["export MIDI"] = best(lambda: to_midi(score), runs)
    xml_path = folder / f"{name}.musicxml"
    xml_path.write_text(xml, encoding="utf-8")
    out["import MusicXML"] = best(lambda: read_musicxml(xml_path), 1)
    gc.collect()
    tracemalloc.start()
    p = Project.open(path)
    apply_batch(p.score, ["dyn b3.1 p" if kind == "piano" else f"dyn {score.parts[0].id}/b3.1 p"])
    out["memory MB"] = round(tracemalloc.get_traced_memory()[1] / 1e6, 1)
    tracemalloc.stop()
    return out


def cold_start(runs: int) -> float:
    """Starting the `clefcore` command: a new interpreter importing the CLI, minus a bare interpreter."""
    import subprocess
    src = str(Path(__file__).resolve().parents[1] / "src")
    env = {"PYTHONPATH": src}
    run = lambda code: subprocess.run([sys.executable, "-c", code], check=True, env=env)  # noqa: E731
    return round(best(lambda: run("import clefcore.interface.cli"), runs) - best(lambda: run("pass"), runs), 1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default="200,800", help="piano bar counts")
    ap.add_argument("--orchestra", type=int, default=100, help="orchestra bar count (0: skip)")
    ap.add_argument("--runs", type=int, default=None)
    ap.add_argument("--json", help="write the results here")
    ap.add_argument("--check", action="store_true", help="compare with benchmarks/targets.json")
    ap.add_argument("--analysis", action="store_true", help="measure phase medians, dispersion and memory separately")
    a = ap.parse_args()
    if a.runs is None:
        a.runs = 7 if a.analysis else 3
    if a.analysis:
        if a.check:
            ap.error("--analysis cannot be combined with --check")
        if a.runs < 7:
            ap.error("--analysis requires at least 7 runs")
        if __package__:
            from .analysis import analyze
        else:
            from analysis import analyze
        results = {}
        with tempfile.TemporaryDirectory() as d:
            for n in (int(x) for x in a.sizes.split(",") if x):
                results[f"piano-{n}"] = analyze(Path(d), n, a.runs, "piano", piano_bar, orchestra_bar, ORCHESTRA)
            if a.orchestra:
                results[f"orchestra-{a.orchestra}"] = analyze(Path(d), a.orchestra, a.runs, "orchestra", piano_bar, orchestra_bar, ORCHESTRA)
        output = json.dumps(results, indent=2)
        print(output)
        if a.json:
            Path(a.json).write_text(output, encoding="utf-8")
        return 0
    results = {}
    with tempfile.TemporaryDirectory() as d:
        for n in (int(x) for x in a.sizes.split(",") if x):
            results[f"piano-{n}"] = scenario(f"piano-{n}", Path(d), n, "piano", a.runs)
        if a.orchestra:
            results[f"orchestra-13x{a.orchestra}"] = scenario("orchestra", Path(d), a.orchestra, "orchestra", a.runs)
    results["start"] = {"start the command (import)": cold_start(a.runs)}
    names = list(results)
    rows = list(dict.fromkeys(r for row in results.values() for r in row))
    print(f"{'':<28}" + "".join(f"{n:>20}" for n in names))
    for r in rows:
        print(f"{r:<28}" + "".join(f"{results[n].get(r, ''):>20}" for n in names))
    if a.json:
        Path(a.json).write_text(json.dumps(results, indent=1), encoding="utf-8")
    if a.check:
        targets = json.loads((Path(__file__).parent / "targets.json").read_text(encoding="utf-8"))
        missed = [f"{s} {k}: {results[s][k]} > {v}" for s, row in targets.items() if s in results
                  for k, v in row.items() if results[s].get(k, 0) > v]
        print("\n" + ("\n".join(missed) if missed else "all targets met"))
        return 1 if missed else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
