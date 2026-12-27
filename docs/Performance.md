# Performance

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

Measure the speed of Clefcore on your computer and compare two versions.

## Results

<!-- clefcore:performance:start -->
<div align="center">

| Operation | Time | Peak Python memory |
|:---|---:|---:|
| Open a project | 55 ms | 19 MB |
| Open, edit and save a new version | 134 ms | 22 MB |
| Write 800 bars to an empty project | 458 ms | 26 MB |
| Validate the score | 18 ms | 5 MB |
| Transpose the whole score | 146 ms | 22 MB |
| Merge two edited versions | 28 ms | 10 MB |
| Read a MusicXML file | 238 ms | 15 MB |
| Generate MusicXML | 46 ms | 9 MB |
| Generate MIDI | 18 ms | 11 MB |

</div>

A piano score of 800 bars and 14,400 events. Times are medians of 7 runs. The memory peak is what
Python allocates during the operation, measured in a separate run with `tracemalloc`.
<!-- clefcore:performance:end -->

Measured on an Apple M5 with 16 GB of RAM, macOS 27.3.1 and Python 3.15.3.

## How it is built

Pure Python, standard library only, no compiled extension.

- **Integer ticks.** Positions and lengths are `int`, on the coarsest grid that holds the score exactly: 1 tick to a quarter note for quarters, 2 with eighths, 3 with triplet eighths. No float positions, no rounding drift.
- **Immutable score.** Frozen dataclasses. An edit rebuilds what it touches and shares the rest with the previous version.
- **Memoised checks.** In a voice of plain notes, identical bars are checked once, through an LRU cache.
- **Streaming import.** Partwise MusicXML is read in blocks and one measure at a time, without holding the whole tree.
- **Delta history.** A snapshot every 50 versions, RFC 6902 patches in between, a SHA-256 digest for each version. Opening a project leaves the patches unparsed.

## Run the benchmarks

The repository includes synthetic piano and orchestral benchmarks in
`benchmarks/`. Run them from the repository root with Python.

```bash
python benchmarks/run.py
python benchmarks/run.py --check
python benchmarks/run.py --analysis
python benchmarks/performance_table.py
python benchmarks/scenarios.py --scores piano --bars 150
```

The default scenarios are piano scores of 200 and 800 bars and an orchestra of
13 parts over 100 bars. Run one benchmark at a time. For a comparison, alternate
versions on the same machine and look for changes larger than the run-to-run spread.

## Benchmark modes

The default run measures core operations on generated scores, including batch
writing, opening, validation, editing and format conversion. It uses the best
of several timings for most repeated operations. `--sizes` selects
comma-separated piano bar counts, `--orchestra` sets the orchestral bar
count (0 skips it), and `--runs` controls repetitions. `--json FILE` saves
results.

`--check` compares results with `benchmarks/targets.json` and exits with
status 1 when a target is missed. Machine load and filesystem behavior affect
timings. Use a comparable environment when investigating changes.

`--analysis` measures phases separately and reports median time and median
absolute deviation. It requires at least seven runs and cannot be combined
with `--check`. Python allocation peaks and retained allocations are
measured with `tracemalloc` separately from timing. The peak covers allocations during
the operation. Retained memory is sampled after releasing its result and collecting garbage. Process peak RSS is collected in
a child process where supported and includes process overhead.

## Opening and editing

The `open` phase warms the file before timing a read of a stable project.
`open_after_write` retains the write-before-read measurement to expose
filesystem effects. The in-memory `edit` phase operates on a loaded score;
`edit_save` includes opening and saving a new version. `save` measures
project serialization separately.

## Table of results

`python benchmarks/performance_table.py` prints the table of [Results](#results) from analysis
results for the synthetic piano score. Add `--update` to replace it in this page. The table reports median times and peak Python allocations.
These measurements describe the benchmark workload and environment.

<!-- pages -->

---

← [Files](Files.md) · [Documentation](Home.md)
