# Reproducing performance measurements

Run `python benchmarks/run.py --check` for the established limits in
`targets.json`. Separately run `python benchmarks/run.py --analysis --runs 7
--json analysis.json` on an idle machine with the same interpreter, inputs,
filesystem and power settings. Compare median and median absolute deviation
(MAD) in milliseconds. Repeat a slowdown over 5% before drawing conclusions.
For complex optimizations aim for at least 10% lower median time or 20% lower
peak allocations on the target workload.

Run `python benchmarks/performance_table.py` to print the table of `docs/Performance.md`, or
add `--update` to replace only the marked block. Keep machine details outside
the markers. The script runs seven samples per phase on a seeded 800-bar
piano score with 14,400 events. The table shows a selection of the phases below, with the median
elapsed time and peak Python allocations in decimal MB from a separate tracing pass.
`run.py --analysis` reports every phase.

- **Project operations** include writing all bars to an existing empty project
  in one batch. Validation and saving start with a loaded project.
- **Score editing** starts in memory. Search returns all C4 matches, transpose
  raises the whole score by a major second, and copy replaces the last eight
  bars with the first eight. For smaller piano inputs, copy uses at most half
  the bars, rounded down. These phases require at least two bars. The
  multi-score operations below use the same size for each input.
- **Import and export** read MusicXML from disk and generate MusicXML and MIDI
  in memory without writing the output files.

Each phase restores its input outside the timed interval. Compare a warmed
file with the first read after rewriting identical bytes. Neither test evicts
the OS page cache. Save serializes a loaded project. Allocation tracing and
fresh-process peak RSS run separately. RSS includes interpreter and setup
and may be unavailable on some systems.

Piano sizes of at least two bars also set the length of a synthetic violin
chain. Remove ties starting in the middle, look up each attack in reverse
order with a prepared index, and export alternating 4/4 and 2/2 bars in C
and G. Each sample starts from the same immutable score. These measurements
are separate from the historical piano timings.

For an XML or MXL file, run this in an isolated interpreter at the
repository root with the package installed. Phase peaks in decimal MB
include objects still live from earlier phases. Never add them together.

```sh
python -c 'from benchmarks.analysis import import_allocations; print(import_allocations("score.mxl"))'
```

Run `python -m benchmarks.cache_retention first.clef second.clef` in a
fresh interpreter with Clefcore installed. Include distinct projects with
nested tuplets. Both passes open and serialize the same files in order.
Compare canonical digests for correctness, per-pass hits and misses for
reuse, and traced live bytes after collection for process-wide retention.
Retained allocations include other application state and reporting data.

Run `python -m benchmarks.notation_storage` for the optional-field and mark
mask experiment. Compare 14,400 single-head events with defaults and with
courtesy, fingering, velocity and two marks. Bytes per note cover the live
event and head representation, excluding shared input values. Timings
measure an immutable tenuto edit and conversion to project dictionaries.
The prototype includes unpacking for the existing serializer. This isolates
the compatibility cost. It does not change the public model or file format.


Compare scaling with `python benchmarks/run.py --analysis --sizes 100,200,400,800 --orchestra 0`.
The merge, diff, join and overlay phases use loaded piano scores with prepared bar
indexes. Two descendants carry independent dynamics in the first and last bars.
Merge combines both edits, diff compares the base to the first descendant,
join doubles the length and overlay doubles the parts. File I/O and input
preparation are outside the timed interval. Peak process RSS includes setup.

## What an agent spends

`python benchmarks/scenarios.py` makes nine scores, for piano, string quartet and orchestra with 150, 500 and 1000 bars, and measures
21 operations on each as calls to the MCP server: time, peak Python memory, and the tokens sent and received. Tokens are an estimate with a fixed
rule, good to compare two versions.

The scores hold chords, ties, triplets, grace notes, percussion, transposing instruments, changes of meter and key, repeats, lyrics,
slurs, dynamics and more. Nine checks look at what the operations leave behind, and the exit code is 1 when one fails.

```sh
python benchmarks/scenarios.py --json before.json
python benchmarks/scenarios.py --json after.json          # with the change
python benchmarks/scenarios.py --compare before.json after.json
```

`--scores piano --bars 150` measures one score, in a few seconds. The largest orchestra takes some minutes.
