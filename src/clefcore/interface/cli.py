"""`clefcore` command. Every command accepts --json and shares ops.py with the MCP server.

Exit codes: 0 ok, 1 invalid score, 2 bad input, 3 a defect of clefcore, 4 missing component, 5 conflict, 6 file error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from .. import __version__
from . import ops
from .operations import AUTHOR_HELP, BY_NAME, COMMAND_FILE_HELP, EXIT_CODE_HELP, FILE_HELP, JSON_HELP, OPERATIONS, call


def _read_input(values: list[str]) -> str:
    if values and values != ["-"]:
        return "\n".join(values)
    if values == ["-"] or not sys.stdin.isatty():
        return sys.stdin.read().removeprefix("\ufeff")        # the mark that some editors put first
    return ""


def _author(args) -> str:
    return args.author or os.environ.get("CLEFCORE_AUTHOR", "user")


class _CommandParser(argparse.ArgumentParser):
    """Allow flags before or between variadic inputs on all supported Python versions."""

    variadic = False

    def parse_known_args(self, args=None, namespace=None):
        if not self.variadic:
            return super().parse_known_args(args, namespace)
        # Intermixed parsing calls parse_known_args twice. Use a plain parser
        # for those passes, and keep the root parser with subcommands separate.
        parser = argparse.ArgumentParser(prog=self.prog, description=self.description,
                                         add_help=False, parents=[self])
        return parser.parse_known_intermixed_args(args, namespace)


def build_parser() -> argparse.ArgumentParser:
    """The `clefcore` parser, built from the table of operations (operations.py)."""
    parser = argparse.ArgumentParser(prog="clefcore", description="Write, edit, version and verify music scores. "
                                     "Start with `clefcore guide`, or `clefcore guide --list` for "
                                     "every command and edit command in one line each.")
    parser.add_argument("--version", action="version", version=f"clefcore {__version__}")
    sub = parser.add_subparsers(dest="command", parser_class=_CommandParser)
    for op in OPERATIONS:
        if not op.cli:
            continue
        p = sub.add_parser(op.name, help=op.summary, description=op.summary, epilog=_examples(op),
                           formatter_class=argparse.RawDescriptionHelpFormatter)
        p.add_argument("--json", action="store_true", help=JSON_HELP)
        if op.project:
            p.add_argument("file", help=op.extra.get("file_help", FILE_HELP))
        for param in op.params:
            _add_param(p, param)
        if op.extra.get("command_file"):
            p.add_argument("--file", dest="command_file", default="", help=COMMAND_FILE_HELP)
        if op.extra.get("exit_code"):
            p.add_argument("--exit-code", action="store_true", help=EXIT_CODE_HELP)
        if op.author:
            p.add_argument("--author", default="", help=AUTHOR_HELP)
    sub.add_parser("help", help="show the options of a command, or the syntax of an edit command").add_argument(
        "topic", nargs="?", default="", help="a command, e.g. export or slur (default: this overview)")
    server = sub.add_parser("mcp", help="run the MCP server on standard input and output")
    server.add_argument("--all-tools", action="store_true", help="list every tool from the start, not only the common ones")
    server.add_argument("--folder", default="", help="the only folder to read and write; file names are relative to it (default: any file)")
    return parser


def _examples(op) -> str:
    return "\n".join(["examples:", *(f"  {x}" for x in op.examples)])


TYPES = {"int": int, "number": float}
DIFFERENT = 7                                    # the exit code of `compare` and `diff` with --exit-code; those of errors are in ops.py


def _add_param(p: argparse.ArgumentParser, param) -> None:
    help_text = param.description.replace("%", "%%")
    if param.positional:
        name = param.cli or param.arg
        if param.kind in ("text", "commands", "ranges", "paths"):
            p.variadic = True
            p.add_argument(param.arg, nargs="*", help=help_text, metavar=name)
        else:
            p.add_argument(param.arg, nargs="?" if param.optional_positional else None, metavar=name,
                           type=TYPES.get(param.kind, str), default=param.default, help=help_text)
        return
    flags = [param.cli or "--" + param.arg.replace("_", "-")] + ([param.short] if param.short else [])
    if param.kind == "bool":
        p.add_argument(*flags, dest=param.arg, action="store_true", help=help_text)
    else:
        p.add_argument(*flags, dest=param.arg, type=TYPES.get(param.kind, str), default=param.default, help=help_text)


def run(args) -> dict:
    op = BY_NAME.get(args.command)
    if op is None:
        raise ops.ClefcoreError(2, "no command; see clefcore --help")
    values = {}
    for param in op.params:
        value = getattr(args, param.arg)
        if param.kind == "text":
            value = _read_input(value)
        elif param.kind == "commands":
            value = _read_commands(args, value)
        elif param.kind == "ranges":
            value = ",".join(value)
        elif param.kind == "paths":
            value = value or None
        values[param.arg] = value
    return call(op, getattr(args, "file", None), values, _author(args) if op.author else "")


def _read_commands(args, words: list[str]) -> list[str]:
    given = getattr(args, "command_file", "")
    if given and words:
        raise ops.ClefcoreError(2, "give the commands as words or in a --file, not both")
    if given and given != "-":
        try:
            with open(given, encoding="utf-8-sig") as f:
                text = f.read()
        except OSError as exc:
            raise ops.ClefcoreError(6, ops._file_error(exc)) from None
    elif words and words != ["-"]:
        text = "\n".join(words)
    else:
        text = _read_input(words)
    return text.splitlines()


def _sound_text(x: dict) -> str:
    return f"b{x['bar']} " + (" ".join(f"{k} {v}" for k, v in x.items() if k != "bar") or "auto")


def _changes(r: dict) -> list[str]:
    """The lines of `diff`: what went with a minus, what came with a plus."""
    out = []
    for b in r["bars"]:
        out += [f"- {x}" for x in b["before"].splitlines()] + [f"+ {x}" for x in b["after"].splitlines()]
    return out + [f"+ {m}" for m in r["marks_added"]] + [f"- {m}" for m in r["marks_removed"]]


def human(command: str, r: dict) -> str:
    if command == "show":
        return r["text"] + (("\n" + r["marks"]) if r.get("marks") else "")
    if command in ("guide", "describe"):
        return r["text"]
    if command == "info":
        lines = [f"version {r['version']}"] + [f"{k}: {v}" for k, v in r["meta"].items()]
        lines += [f"part {p['id']}: {p['name']} ({p['instrument']}, {p['staves']} "
                  f"{'staves' if p['staves'] > 1 else 'staff'}; {', '.join(p['clefs'])}{'; its own keys: ' + ', '.join(p['keys']) if p.get('keys') else ''}"
                  f"{'; transposition: ' + ', '.join(p['transposition']) if p.get('transposition') else ''}"
                  f"{'; sound: ' + ', '.join(_sound_text(x) for x in p['sound']) if p.get('sound') else ''})" for p in r["parts"]]
        lines.append(f"bars b{r['first_bar']}-b{r['last_bar']} ({r['bar_count']}{', with a pickup' if r['pickup'] else ''})"
                     + (f"; not counted: {', '.join(f'b{n}' for n in r['not_counted'])}" if r["not_counted"] else ""))
        lines += ["meters: " + ", ".join(r["meters"]), "keys: " + ", ".join(r["keys"])]
        if r["tempos"]:
            lines.append("tempos: " + ", ".join(r["tempos"]))
        return "\n".join(lines)
    if command == "import":
        rep = r["report"]
        lines = [f"created {r['file']} (version 0): parts {', '.join(r['parts'])}, {r['bar_count']} bars"]
        for key, title in (("not_represented", "not represented"), ("kept", "kept without being understood, and written back")):
            if rep[key]:
                lines.append(f"{title}: " + "; ".join(f"{k} (bars {', '.join(map(str, v[:8]))}{'…' if len(v) > 8 else ''})"
                                                      for k, v in rep[key].items()))
        lines += rep["notes"]
        return "\n".join(lines)
    if command == "new":
        return f"created {r['file']} (version 0): parts {', '.join(r['parts'])}, {r['bar_count']} bars\n{r['show']}"
    if command in ("write", "append", "edit"):
        if not r["changed"]:
            return "\n".join(["nothing changed: " + r.get("reason", "")] + [f"left out {x}: already in force" for x in r["left_out"]] + r.get("notes", []))
        where = f"bars {_ranges(r['bars'])}" if r["bars"] else "marks"
        shown = _changes(r["diff"]) if "diff" in r else []
        text = "\n".join(shown) if shown else r.get("preview", "")
        head = f"would change {where}:\n{text}" if r.get("dry_run") else f"version {r['version']}: changed {where}"
        return "\n".join([head] + ([] if r.get("dry_run") else shown) + [f"left out {x}: already in force" for x in r["left_out"]] + [f"dropped {x}" for x in r["dropped"]] + r.get("notes", []) + r["warnings"])
    if command == "compare":
        lines = list(r["structure"])
        for key, where in (("bars_missing", " of the reference"), ("bars_extra", "")):
            for x in r[key]:
                many = "-" in x["bars"]
                after = f", after b{x['after']}{'' if where else ' of the reference'}" if "after" in x else ", at the start"
                lines.append(f"{key[5:]}: bar{'s' * many} {x['bars']}{where}{after}"
                             + (f" (or {'others' if many else 'another'} of the equal bars {x['among']})" if "among" in x else ""))
        lines += [f"not paired: b{x['bars']} with b{x['reference_bars']} of the reference, since the bars differ in number and in their notes" for x in r["bars_unpaired"]]
        for b in r["bars"] + r["signs"]:
            items = [f"{k}: {'; '.join(v)}" for k, v in b.items() if k not in ("bar", "part", "reference_bar")]
            other = f" (reference b{b['reference_bar']})" if "reference_bar" in b else ""
            lines.append(f"b{b['bar']}{other}{b['part'] and ' ' + b['part']}: " + " | ".join(items))
        lines.append(f"{r['matched']} of {r['reference_notes']} reference notes matched; "
                     f"{r['score_notes']} notes in the score; note F1 {r['note_f1']}")
        lines += [f"not read from the {x}" for x in r["not_read"]]
        lines += [f"not compared: {x}" for x in r["not_compared"]]
        lines += r.get("notes", [])
        return (f"same {'in what was compared' if r['not_compared'] else 'as the reference'}\n" if r["same"] else "") + "\n".join(lines)
    if command == "align":
        lines = []
        for b in r["bars"]:
            items = []
            if b["missing"]:
                items.append("missing " + " ".join(f"{x['name']} ({x['part']})" for x in b["missing"]))
            if b["extra"]:
                items.append("extra " + " ".join(f"{x['name']} at {x['time']} s" for x in b["extra"]))
            if items:
                lines.append(f"b{b['bar']}: " + "; ".join(items))
        tempi = [b["tempo"] for b in r["bars"] if "tempo" in b]
        if tempi:
            lines.append(f"tempo {min(tempi):g}-{max(tempi):g} quarters a minute")
        if "agreement" in r:
            a = r["agreement"]
            lines.append(f"the match file's pairs found again: {a['found_again']} of {a['pairs_in_file']} ({a['share']})")
        if r.get("match"):
            lines.append(f"wrote {r['match']}")
        lines.append(f"{r['paired']} of {r['written_notes']} written notes paired with {r['played_notes']} played; "
                     f"{r['missing_count']} missing, {r['extra_count']} extra (recall {r['recall']}, precision {r['precision']})")
        return "\n".join(lines)
    if command == "fit":
        rows = [b for b in r["bars"] if "fit" in b]
        worst = sorted(rows, key=lambda b: b["fit"])[:10]
        lines = [f"b{b['bar']}: fit {b['fit']} (mean {b['mean_dev']} beats, largest {b['max_dev']})" for b in worst
                 if b["fit"] < 0.9]
        lines.append(f"mean fit {r['mean_fit']} over {len(rows)} bars" if rows else "no bar has three paired positions")
        return "\n".join(lines)
    if command == "performance":
        p = r["performance"]
        return "no performance stored" if not p else f"performance {p['name']}: {p['note_count']} notes, {p['seconds']} s"
    if command == "reference":
        ref = r["reference"]
        if not ref:
            return "no reference stored"
        head = f"reference {ref['name']}: {ref['bar_count']} bars, parts {', '.join(ref['parts'])} (sha256 {ref['sha256'][:12]})"
        return "\n".join([head, *r.get("notes", [])])
    if command == "apply-structure":
        what = ", ".join(r["changes"]) or "nothing"
        return "\n".join([f"would copy {what}" if r.get("dry_run") else f"version {r['version']}: copied {what}", *r.get("notes", [])])
    if command == "check":
        return "valid" + "".join("\n" + w for w in r["warnings"])
    if command == "repair":
        if not r["changed"]:
            return r["reason"]
        head = "would repair" if r.get("dry_run") else f"version {r['version']}: repaired"
        return head + ":\n" + "\n".join(
            f"  [{x['code']}] {x['where']}: {x['problem']} -> {x['fix']}" for x in r["repairs"])
    if command in ("render", "proof"):
        return "\n".join(["wrote " + ", ".join(r["files"]), *r.get("warnings", ())])
    if command == "export":
        return "wrote " + ", ".join(r["files"])
    if command == "log":
        return "\n".join(f"{v['version']:>4}  {v['time']}  {v['author']:<12} {v['message']}" for v in r["versions"])
    if command == "diff":
        out = _changes(r) or ["no differences" + (" in what was compared" if r["not_compared"] else "")]
        return "\n".join(out + [f"not compared: {x}" for x in r["not_compared"]])
    if command == "restore":
        return f"version {r['version']}: restored version {r['restored']}"
    if command in ("undo", "redo"):
        return f"version {r['version']}: back to the state of version {r['state_of']}"
    if command == "find":
        rows = [("  ".join(x for x in (h["kind"], h["address"], h["event"], h.get("id", "")) if x) if h["matched_by"] == ["kind"] else
                 f"{h['address']}  {h['event']}  ({', '.join(h['matched_by'])})") for h in r["found"]]
        return "\n".join(rows + [f"{r['count']} found"])
    if command == "summary":
        lines = []
        for p in r["parts"]:
            rng = f"{p['lowest']}-{p['highest']}" if p["lowest"] else "no notes"
            if p["lowest_sounding"] and p["lowest_sounding"] != p["lowest"]:
                rng += f" (sounding {p['lowest_sounding']}-{p['highest_sounding']})"
            empty = ", ".join(map(str, p["empty_bars"][:20])) or "none"
            lines.append(f"{p['id']}: {p['note_count']} notes, {p['rest_count']} rests, range {rng}, "
                         f"{p['out_of_range']} out of range; empty bars: {empty}; "
                         f"dynamics: {' '.join(p['dynamics']) or 'none'}")
        return "\n".join(lines)
    if command in ("merge", "revert", "join", "overlay", "unfold"):
        return _combined(command, r)
    if command == "tag":
        return f"tagged version {r['tagged']} as {r['tag']}"
    if command == "blame":
        return "\n".join(f"b{b['bar']:<4} v{b['version']:<4} {b.get('author', ''):<12} {b['message']}" for b in r["bars"])
    if command == "upgrade":
        n = r["upgraded_chunks"]
        return f"rewrote {n} history chunk{'s' if n != 1 else ''} in clefcore/2" if n else "already clefcore/2"
    if command == "compact":
        return f"merged {r['merged']} versions; {len(r['kept_versions'])} kept"
    if command == "flatten":
        return f"wrote {r['file']} from version {r['from_version']}"
    if command == "instruments":
        return "\n".join(f"{i['key']:<16} {i['name']}" for i in r["instruments"])
    return json.dumps(r, indent=2, ensure_ascii=False)


def _combined(command: str, r: dict) -> str:
    """What merge, revert, join, overlay and unfold did, in the words that write and edit use."""
    bars = r.get("bars")
    where = "" if bars is None else f": changed bars {_ranges(bars)}" if bars else ": no bar changed"
    count = f": {r['bar_count']} bars" if "bar_count" in r else ""
    if r.get("changed") is False:
        lines = ["nothing changed: " + r.get("reason", "")]
    elif r.get("dry_run"):
        lines = [f"would {command}" + (where or count)]
    elif "file" in r:
        lines = [f"wrote {r['file']} (version {r['version']})" + (where or count)]
    else:
        lines = [f"version {r['version']}" + (where or count)]
    lines += [f"conflict at bar {c['bar']}, left as it was: {c['detail']}" if "bar" in c else f"conflict: {c['detail']}"
              for c in r.get("conflicts", ())]
    if "join_bar" in r:
        for name, x in (("the second score", r), *((x["file"], x) for x in r.get("more", ()))):
            lines.append(f"{name} starts at b{x['join_bar']}")
            lines += [f"part {m['part']}: " + (f"continues {m['joins']}" if m["joins"] else "new") for m in x["mapping"]]
    lines += [f"part {x['part']}: {x['instrument']}, from the {x['source']} score" for x in r.get("instrumentation", ())]
    lines += [f"left out {x}: already in force" for x in r.get("left_out", ())]
    lines += [f"dropped {x}" for x in r.get("dropped", ())] + [str(x) for x in r.get("notes", ())]
    return "\n".join([*lines, *r.get("preview", "").splitlines()])


def _ranges(numbers: list[int]) -> str:
    from ..score.validate import _ranges as ranges
    return ranges(numbers)


def _fail(exc: ops.ClefcoreError, as_json: bool) -> int:
    if as_json:
        print(json.dumps(exc.to_dict(), ensure_ascii=False))
        return exc.code
    print(f"error: {exc}", file=sys.stderr)
    for e in exc.details.get("errors", []):
        print(f"  {e}", file=sys.stderr)
    for c in exc.details.get("conflicts", []):
        print(f"  bar {c['bar']}: {c['detail']}" if "bar" in c else f"  {c['kind']}: {c['detail']}", file=sys.stderr)
    return exc.code


def _utf8_pipes() -> None:
    """Read and write UTF-8 through pipes and redirected files, as in every other file; a terminal
    keeps its own encoding."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty() and stream.encoding.lower() != "utf-8":
            stream.reconfigure(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    _utf8_pipes()
    parser = build_parser()
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["help"]:                       # help X: the options of X, or an edit command's syntax
        topics = [x for x in argv[1:] if x != "--json"]
        if not topics or topics[0] in ("mcp", "help", "-h", "--help"):
            argv = topics[:1] if topics[:1] == ["mcp"] else []
            argv.append("--help")
        elif topics[0] in BY_NAME and BY_NAME[topics[0]].cli and "--json" not in argv:
            argv = [topics[0], "--help"]
        else:
            argv = ["guide", *argv[1:]]
    elif argv and not argv[0].startswith("-") and not (argv[0] == "mcp" or argv[0] in BY_NAME and BY_NAME[argv[0]].cli):
        from .topics import unknown_command
        return _fail(unknown_command(argv[0]), "--json" in argv)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        if exc.code and "--json" in argv:                 # argparse has explained it on standard error
            name = argv[0] if argv[0] in BY_NAME else ""
            print(json.dumps(ops.ClefcoreError(
                2, "the command line is not valid; standard error says why",
                suggestion=f"run `clefcore guide {name}`" if name else "run `clefcore guide --list`").to_dict()))
        raise
    if args.command is None:
        parser.print_help()
        return 0
    if args.command == "mcp":
        from .mcp import serve
        try:
            return serve(all_tools=args.all_tools, folder=args.folder)
        except ops.ClefcoreError as exc:                  # no such folder
            return _fail(exc, False)
    try:
        result = run(args)
    except ops.ClefcoreError as exc:
        return _fail(exc, args.json)
    except Exception as exc:                              # a defect of clefcore, not of the input
        import traceback
        traceback.print_exc()
        return _fail(ops.ClefcoreError(3, f"internal error: {type(exc).__name__}: {exc}",
                                       suggestion="report it with the command and the lines above"), args.json)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(human(args.command, result))
    return DIFFERENT if getattr(args, "exit_code", False) and not result["same"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
