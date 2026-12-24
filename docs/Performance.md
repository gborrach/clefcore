# Performance

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

The repository includes synthetic piano and orchestral benchmarks in
`benchmarks/`. Run them from the repository root with Python.

```bash
python benchmarks/run.py
python benchmarks/run.py --check
python benchmarks/run.py --analysis
python benchmarks/readme_table.py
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

## README table

`python benchmarks/readme_table.py` prints the README table from analysis
results for the synthetic piano score. Add `--update` to replace the marked
[README block](../README.md#performance). The table reports median times and peak Python allocations.
These measurements describe the benchmark workload and environment.

<!-- pages -->

---

← [Files](Files.md) · [Documentation](Home.md)
