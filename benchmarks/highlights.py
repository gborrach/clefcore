"""Print the README performance table. Add --update to refresh just its marked block."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
START = "<!-- clefcore:highlights:start -->"
END = "<!-- clefcore:highlights:end -->"
RUNS = 7
BARS = 800
ROWS = (
    ("open", "Open an existing project"),
    ("validate", "Validate the score"),
    ("edit", "Edit and validate in memory"),
    ("edit_save", "Open, edit and save a new version"),
    ("export_xml", "Export MusicXML"),
    ("import_xml", "Import MusicXML"),
    ("export_midi", "Export MIDI"),
)


def render(results: dict) -> str:
    lines = [
        f"**Piano · {BARS} bars · {BARS * 18:,} events**",
        "",
        "| Operation | Median time | Peak Python memory |",
        "|:---|---:|---:|",
    ]
    for key, label in ROWS:
        row = results[key]
        lines.append(f"| {label} | {row['ms']['median']:.1f} ms | {row['python_peak_MB']:.1f} MB |")
    lines.extend([
        "",
        f"Times are medians of {RUNS} runs. Each memory peak measures Python allocations",
        "during that operation in a separate run with `tracemalloc`.",
    ])
    return "\n".join(lines)


def update(path: Path, table: str) -> None:
    text = path.read_text(encoding="utf-8")
    before, _, rest = text.partition(START)
    _, end, after = rest.partition(END)
    if not end or text.count(START) != 1 or text.count(END) != 1:
        raise ValueError("Expected one pair of ordered Highlights markers in README.md")
    path.write_text(f"{before}{START}\n{table}\n{END}{after}", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true", help="also update README.md")
    args = parser.parse_args()
    output = subprocess.check_output([
        sys.executable, str(HERE / "run.py"), "--analysis", "--sizes", str(BARS),
        "--orchestra", "0", "--runs", str(RUNS),
    ], text=True)
    table = render(json.loads(output)[f"piano-{BARS}"])
    if args.update:
        update(HERE.parent / "README.md", table)
    print(table)


if __name__ == "__main__":
    main()
