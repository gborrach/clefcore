"""Refresh marked Markdown reference tables from the public command catalog."""
from __future__ import annotations

import argparse
import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clefcore.editing.catalog import ROWS  # noqa: E402
from clefcore.interface.api import Project  # noqa: E402
from clefcore.interface.mcp import TOOLS  # noqa: E402
from clefcore.interface.operations import OPERATIONS  # noqa: E402

START = "<!-- reference:start -->"
END = "<!-- reference:end -->"


def centred(lines: list[str]) -> str:
    """A table in the middle of the page, as the tables written by hand."""
    return "\n".join(['<div align="center">', "", *lines, "", "</div>"])


def commands() -> str:
    sections = []
    for title, entries in ROWS:
        lines = ["| Action | Examples and behaviour |", "|:---|:---|"]
        for label, _, example in entries:
            lines.append(f"| {label} | {example} |")
        sections.append(f"## {title}\n\n{centred(lines)}")
    return "\n\n".join(sections)


def cli() -> str:
    lines = ["| Command | Arguments and options | Purpose |", "|:---|:---|:---|"]
    for op in OPERATIONS:
        if not op.cli:
            continue
        args = ["file"] if op.project else []
        for p in op.params:
            if p.positional:
                arg = p.cli or p.arg
                if p.kind in ("commands", "text"):
                    arg += "..."
                args.append(f"[{arg}]" if p.optional_positional else arg)
            else:
                args.append(p.cli or "--" + p.arg.replace("_", "-"))
                if p.short:
                    args.append(p.short)
        if op.extra.get("command_file"):
            args.append("--file")
        if op.author:
            args.append("--author")
        flags = " ".join(f"`{arg}`" for arg in args) or "—"
        lines.append(f"| `{op.name}` | {flags} | {op.summary} |")
    lines.append("| `help` | `[topic]` | Show the options of a command, or the syntax of an edit command |")
    lines.append("| `mcp` | `--all-tools` `--folder` | Start the [MCP server](MCP.md) over stdio; with `--all-tools` it lists every tool from the start, and with `--folder` it uses the files of one folder only |")
    return centred(lines)


def python_api() -> str:
    summaries = {op.fn.__name__: op.summary for op in OPERATIONS}
    summaries.update(open="open an existing project", show="read bars as text",
                     import_file="create a project by importing a score",
                     info="inspect parts, bars, meters, keys and tempos",
                     export="write the score to a file, inferring the format unless format is set",
                     reference="store or inspect a reference score, or remove it with clear=True",
                     performance="store or inspect a performance, or remove it with clear=True",
                     from_bytes="create a project in memory from the content of a file: MusicXML, MXL, MIDI, .cleft, or .clef with its history",
                     to_bytes="the content of the file that `export` would write, or with `clef` of the project with its history",
                     save="write the project with its history to a new file, and return the project in that file")
    lines = ["| Method | Purpose |", "|:---|:---|"]
    for name in vars(Project):
        if name.startswith("_"):
            continue
        signature = inspect.signature(getattr(Project, name))
        params = [p.replace(annotation=inspect.Parameter.empty) for key, p in signature.parameters.items() if key != "self"]
        args = signature.replace(parameters=params, return_annotation=inspect.Signature.empty)      # with * before the options
        lines.append(f"| `{name}{args}` | {summaries[name]} |")
    return centred(lines)


def names() -> str:
    """Each operation in the three interfaces, and the arguments that the command line calls differently."""
    methods = {"import": "import_file"}
    elsewhere = {"compare-files": "`compare`, with two files", "open": "each command names the project"}
    lines = ["| Python | Command line | MCP | Another name on the command line |", "|:---|:---|:---|:---|"]
    found = set()
    for op in OPERATIONS:
        python = methods.get(op.name, op.name.replace("-", "_"))
        found.add(python)
        other = [f"`{p.arg}`: `{p.cli}`" for p in op.params if p.cli and p.cli.lstrip("-").replace("-", "_") != p.arg]
        lines.append(f"| `{python}` | {f'`{op.name}`' if op.cli else elsewhere.get(op.name, '—')} | {f'`{op.tool_name}`' if op.tool_name else '—'} | {', '.join(other) or '—'} |")
    lines += [f"| `{name}` | — | — | — |" for name in vars(Project) if not name.startswith("_") and name not in found]
    lines += ["| — | `help` | — | — |", "| — | `mcp` | — | — |", "| `Tools` calls every tool | — | `run_read`, `run_write` | — |"]
    return centred(lines)


def mcp() -> str:
    lines = ["| Tool | Required | Optional |", "|:---|:---|:---|"]
    for tool in TOOLS:
        schema = tool["inputSchema"]
        fields = [[], []]
        for name, spec in schema["properties"].items():
            kind = spec["type"]
            kind = "string[]" if kind == "array" else " or ".join(kind) if isinstance(kind, list) else kind
            fields[int(name not in schema["required"])].append(f"`{name}` ({kind})")
        required, optional = (", ".join(group) or "—" for group in fields)
        lines.append(f"| `{tool['name']}` | {required} | {optional} |")
    return centred(lines)


def replace_reference(text: str, table: str) -> str:
    before, _, rest = text.partition(START)
    _, end, after = rest.partition(END)
    if not end or text.count(START) != 1 or text.count(END) != 1:
        raise ValueError("Expected one ordered pair of reference markers")
    return f"{before}{START}\n\n{table}\n\n{END}{after}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report stale pages without writing")
    args = parser.parse_args()
    stale = False
    for name, render in REFERENCES.items():
        path = ROOT / "docs" / name
        original = path.read_text(encoding="utf-8")
        updated = replace_reference(original, render())
        if original != updated:
            if args.check:
                print(f"Out of date: {name}", file=sys.stderr)
                stale = True
            else:
                path.write_text(updated, encoding="utf-8")
    return int(stale)


REFERENCES = {"Commands.md": commands, "CLI.md": cli, "Python-API.md": python_api, "MCP.md": mcp, "Embedding.md": names}

if __name__ == "__main__":
    sys.exit(main())
