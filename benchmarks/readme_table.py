"""Print the table of results of docs/Performance.md. Add --update to refresh just its marked block."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
START = "<!-- clefcore:performance:start -->"
END = "<!-- clefcore:performance:end -->"
RUNS = 7
BARS = 800
ROWS = (
    ("open", "Open a project"),
    ("edit_save", "Open, edit and save a new version"),
    ("write_batch", f"Write {BARS} bars to an empty project"),
    ("validate", "Validate the score"),
    ("transpose", "Transpose the whole score"),
    ("merge", "Merge two edited versions"),
    ("import_xml", "Read a MusicXML file"),
    ("export_xml", "Generate MusicXML"),
    ("export_midi", "Generate MIDI"),
)


def render(results: dict) -> str:
    lines = ['<div align="center">', "", "| Operation | Time | Peak Python memory |", "|:---|---:|---:|"]
    for key, label in ROWS:
        row = results[key]
        lines.append(f"| {label} | {row['ms']['median']:.0f} ms | {row['python_peak_MB']:.0f} MB |")
    lines.extend([
        "", "</div>", "",
        f"A piano score of {BARS} bars and {BARS * 18:,} events. Times are medians of {RUNS} runs. The memory peak is what",
        "Python allocates during the operation, measured in a separate run with `tracemalloc`.",
    ])
    return "\n".join(lines)


def update(path: Path, table: str) -> None:
    text = path.read_text(encoding="utf-8")
    before, _, rest = text.partition(START)
    _, end, after = rest.partition(END)
    if not end or text.count(START) != 1 or text.count(END) != 1:
        raise ValueError("Expected one pair of ordered performance markers in the page")
    path.write_text(f"{before}{START}\n{table}\n{END}{after}", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true", help="also update docs/Performance.md")
    args = parser.parse_args()
    output = subprocess.check_output([
        sys.executable, str(HERE / "run.py"), "--analysis", "--sizes", str(BARS),
        "--orchestra", "0", "--runs", str(RUNS),
    ], text=True, encoding="utf-8")
    table = render(json.loads(output)[f"piano-{BARS}"])
    if args.update:
        update(HERE.parent / "docs" / "Performance.md", table)
    print(table)


if __name__ == "__main__":
    main()
