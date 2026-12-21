"""Optional phase measurements. Timing, allocation tracing and RSS run separately."""
from __future__ import annotations

import gc
import multiprocessing
import random
import statistics
import sys
import time
import tracemalloc
from dataclasses import replace
from pathlib import Path


def summarize(samples):
    """Report median and median absolute deviation in the input units."""
    median = statistics.median(samples)
    return {"median": median, "mad": statistics.median(abs(x - median) for x in samples)}


def measure(operation, restore, runs):
    times = []
    for _ in range(runs):
        restore()
        gc.collect()
        start = time.perf_counter()
        operation()
        times.append((time.perf_counter() - start) * 1000)
    restore()
    gc.collect()
    tracemalloc.start()
    try:
        result = operation()
        _, peak = tracemalloc.get_traced_memory()
        del result
        gc.collect()
        current, _ = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {"ms": summarize(times), "python_peak_MB": peak / 1e6, "python_retained_MB": current / 1e6}


def stress_score(bars):
    """One sustained pitch across equal-length bars with alternating signatures."""
    from clefcore.editing.edit import apply_batch
    from clefcore.score.model import new_score
    from clefcore.score.pitch import parse_key, parse_meter

    if bars < 2:
        raise ValueError("a chain requires at least two bars")
    meters = (parse_meter("4/4"), parse_meter("2/2"))
    keys = (parse_key("C"), parse_key("G"))
    score = new_score(meters[0], keys[0], bars, ("violin",))
    lines = [f"write b{i} 11: 1 C5{'~' if i < bars else ''} 1" for i in range(1, bars + 1)]
    score = apply_batch(score, lines).score
    return replace(score, meters=tuple((i, meters[i % 2]) for i in range(bars)),
                   keys=tuple((i, keys[i % 2]) for i in range(bars)))


def phase(name, path, xml_path, lines):
    from clefcore.interface import ops
    from clefcore.editing.edit import apply_batch
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.formats.musicxml_reader import read_musicxml
    from clefcore.formats.midi import to_midi
    from clefcore.history.project import Project
    from clefcore.score.validate import validate

    if name in ("open", "open_after_write"):
        return lambda: Project.open(path)
    if name == "write_batch":
        return lambda: ops.write(str(path), "\n".join(lines))
    if name in ("edit", "edit_save"):
        score = Project.open(path).score
        address = f"{score.parts[0].id}/b1.1"
        if name == "edit":
            return lambda: apply_batch(score, [f"dyn {address} mf"])
        return lambda: ops.edit(str(path), [f"dyn {address} mf"])
    if name == "save":
        project = Project.open(path)
        return project.save
    if name == "validate":
        score = Project.open(path).score
        return lambda: validate(replace(score))
    if name == "export_xml":
        score = Project.open(path).score
        return lambda: to_musicxml(score)
    if name == "import_xml":
        return lambda: read_musicxml(xml_path)
    if name == "export_midi":
        score = Project.open(path).score
        return lambda: to_midi(score)
    if name in ("find", "transpose", "copy"):
        from clefcore.editing.query import find
        score = Project.open(path).score
        if name == "find":
            return lambda: find(score, pitch="C4")
        bars = len(score.bars)
        if name == "transpose":
            command = f"transpose b1-b{bars} up M2"
        else:
            count = min(8, bars // 2)
            command = f"copy b1-b{count} to b{bars - count + 1}"
        return lambda: apply_batch(score, [command]).score
    if name in ("merge", "diff", "join", "overlay"):
        from clefcore.editing.merge import three_way, diff
        from clefcore.editing.join import join
        from clefcore.editing.overlay import overlay
        base = Project.open(path).score
        a = apply_batch(base, ["dyn b1 p"]).score
        b = apply_batch(base, [f"dyn b{len(lines)} f"]).score
        for score in (base, a, b):
            score.bar_events(score.parts[0].id)
        return {"merge": lambda: three_way(base, a, b), "diff": lambda: diff(base, a),
                "join": lambda: join(a, b), "overlay": lambda: overlay(a, b)}[name]
    if name in ("untie_chain", "indexed_lookups", "changing_signatures"):
        from clefcore.editing.edit import _events_at, parse_address
        score = stress_score(len(lines))
        if name == "untie_chain":
            command = f"untie b{len(lines) // 2 + 1}.1:C5 --chain"
            return lambda: apply_batch(score, [command]).score
        if name == "changing_signatures":
            return lambda: to_musicxml(score)
        score.bar_events(score.parts[0].id)
        addresses = [parse_address(f"b{i}.1:C5") for i in range(len(lines), 0, -1)]
        return lambda: sum(len(_events_at(score, a)) for a in addresses)
    raise ValueError(name)


def prepare_phase(name, path, xml_path, lines, baseline):
    """Use a stable file for open. Preserve the old write-before-read test separately."""
    path.write_bytes(baseline)
    operation = phase(name, path, xml_path, lines)
    if name == "open":
        operation()  # First read after rewriting can wait on the filesystem.
        return operation, lambda: None
    return operation, lambda: path.write_bytes(baseline)


def _rss_worker(connection, name, path, xml_path, lines, baseline):
    try:
        operation, restore = prepare_phase(name, Path(path), Path(xml_path), lines, baseline)
        restore()
        gc.collect()
        result = operation()
        try:
            import resource
            rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            peak = rss * (1 if sys.platform == "darwin" else 1024) / 1e6
        except ImportError:
            peak = None
        connection.send((True, peak))
        del result
    except Exception as exc:
        connection.send((False, repr(exc)))
    finally:
        connection.close()


def peak_rss(name, path, xml_path, lines, baseline):
    context = multiprocessing.get_context("spawn")
    reader, writer = context.Pipe(duplex=False)
    process = context.Process(target=_rss_worker, args=(writer, name, str(path), str(xml_path), lines, baseline))
    process.start()
    writer.close()
    try:
        ok, value = reader.recv()
    finally:
        reader.close()
        process.join()
    if not ok:
        raise RuntimeError(value)
    return value


def cache_stats():
    from clefcore.score import model
    return {name: fn.cache_info()._asdict() for name in ("id_number", "_t", "_fraction")
            if (fn := getattr(model, name, None)) is not None and hasattr(fn, "cache_info")}


def analyze(folder, bars, runs, kind, piano_bar, orchestra_bar, orchestra):
    from clefcore.interface import ops
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.history.project import Project

    if runs < 1:
        raise ValueError("runs must be positive")
    path = folder / f"analysis-{kind}-{bars}.clef"
    xml_path = path.with_suffix(".musicxml")
    rng = random.Random(1)
    ops.new(str(path), bars=bars, parts="piano" if kind == "piano" else ",".join(orchestra))
    ids = [p["id"] for p in ops.info(str(path))["parts"]]
    lines = [piano_bar(n, rng) if kind == "piano" else orchestra_bar(n, ids, rng)
             for n in range(1, bars + 1)]
    empty_baseline = path.read_bytes()
    ops.write(str(path), "\n".join(lines))
    baseline = path.read_bytes()
    score = Project.open(path).score
    xml_path.write_text(to_musicxml(score), encoding="utf-8")
    results = {}
    phases = ["open", "open_after_write", "write_batch", "edit", "edit_save", "save", "validate",
              "export_xml", "import_xml", "export_midi"]
    if kind == "piano" and bars >= 2:
        phases.extend(("find", "transpose", "copy", "untie_chain", "indexed_lookups", "changing_signatures", "merge", "diff", "join", "overlay"))
    for name in phases:
        phase_baseline = empty_baseline if name == "write_batch" else baseline

        operation, restore = prepare_phase(name, path, xml_path, lines, phase_baseline)
        results[name] = measure(operation, restore, runs)
        results[name]["process_peak_RSS_MB"] = peak_rss(name, path, xml_path, lines, phase_baseline)
    path.write_bytes(baseline)
    results["cache_info"] = cache_stats()
    return results


def import_allocations(path):
    """Trace partwise XML or MXL in isolation. Peaks include live earlier phases."""
    from clefcore.formats.musicxml_reader import ImportReport, _Reader, load_root, _INDEXES
    from clefcore.score.validate import validate

    if tracemalloc.is_tracing():
        raise RuntimeError("run import profiling without another allocation tracer")
    peaks = {}
    tracemalloc.start()
    try:
        root = load_root(path)
        if root.tag != "score-partwise":
            raise ValueError("expected partwise MusicXML")
        peaks["parse"] = tracemalloc.get_traced_memory()[1]
        tracemalloc.reset_peak()
        score = _Reader(root, ImportReport()).read()
        peaks["build"] = tracemalloc.get_traced_memory()[1]
        del root
        _INDEXES.clear()
        tracemalloc.reset_peak()
        validate(score)
        peaks["validate"] = tracemalloc.get_traced_memory()[1]
    finally:
        _INDEXES.clear()
        tracemalloc.stop()
    return {key: value / 1e6 for key, value in peaks.items()}
