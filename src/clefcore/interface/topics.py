"""One entry of the guide at a time: an operation, an edit command or a chapter.

Everything comes from the declarations the interfaces are built from (operations.py), the edit
command reference (editing/reference.py) and the chapters of guide.md.
"""
from __future__ import annotations

import re
from difflib import get_close_matches

from ..editing import lookup
from ..editing.reference import ENTRIES, Command, details
from .operations import (AUTHOR_HELP, BY_NAME, BY_TOOL, COMMAND_FILE_HELP, EXIT_CODE_HELP, FILE_HELP, JSON_HELP, OPERATIONS,
                         Operation)
from .ops import ClefcoreError

# topic -> (heading in guide.md, summary); a chapter ends at the next heading
CHAPTERS = {
    "workflow": ("## Workflow", "from an empty project to an exported score"),
    "view-and-change": ("## See and change one thing", "what the project holds, and the command that changes each thing"),
    "free-meter": ("## Music without a meter", "no meter, a hidden meter, and cadenzas in small notes"),
    "bar-text": ("## Bar text (cleftext)", "how bars are written and read: voices, beats, notes, lengths, marks"),
    "writing-faster": ("## Writing faster", "many bars or commands in one call"),
    "addresses": ("## Edit commands (`clefcore edit FILE 'command' ...`)", "how to name bars, beats, notes and ranges"),
}
# other words for a topic, as one would ask for it
SYNONYMS = {**dict.fromkeys(("system-break", "page-break", "line-break", "break", "breaks", "new-line", "new-system", "new-page",
                             "layout"), "bar"),
            **dict.fromkeys(("draw", "image", "engraving", "musescore", "verovio"), "proof"), "picture": "render",
            **dict.fromkeys(("cadenza", "unmetered", "senza-misura", "hidden-meter", "no-meter"), "free-meter"),
            **dict.fromkeys(("percussion", "drum", "drums", "unpitched", "sounds"), "kit")}
KINDS = {"int": "integer", "number": "number", "bool": "boolean", "commands": "list of strings", "paths": "list of strings", "version": "integer or string"}


def _chapter(name: str) -> dict:
    from importlib.resources import files
    heading, summary = CHAPTERS[name]
    text = files("clefcore.interface").joinpath("guide.md").read_text(encoding="utf-8")
    body = text.partition(heading + "\n")[2]
    for end in ("\n## ", "<!-- edit-commands -->"):
        body = body.partition(end)[0]
    return {"kind": "chapter", "name": name, "summary": summary, "text": body.strip()}


def _arguments(op: Operation) -> list[dict]:
    """Every argument with its name on the command line and as an MCP argument (None: not there)."""
    out = []

    def add(cli, mcp, kind, help, required=False, default=None, values=()):
        entry = {"cli": cli if op.cli else None, "mcp": mcp if op.tool_name else None, "type": kind, "help": help,
                 "required": required}
        if values:
            entry["values"] = list(values)
        if default not in (None, ""):
            entry["default"] = default
        if entry["cli"] or entry["mcp"]:
            out.append(entry)

    if op.project:
        add("file", None, "string", op.extra.get("file_help", FILE_HELP), True)
    for p in op.params:
        flag = p.cli or (p.arg if p.positional else "--" + p.arg.replace("_", "-"))
        add(flag + (f", {p.short}" if p.short else ""), p.arg,
            KINDS.get(p.kind, "string"), p.help, p.required, p.default, p.values)
    if op.extra.get("command_file"):
        add("--file", None, "string", COMMAND_FILE_HELP)
    if op.extra.get("exit_code"):
        add("--exit-code", None, "boolean", EXIT_CODE_HELP)
    if op.author:
        add("--author", None, "string", AUTHOR_HELP)
    add("--json", None, "boolean", JSON_HELP, default=False)
    return out


def _usage(op: Operation) -> str:
    words = ["clefcore", op.name] + (["FILE"] if op.project else [])
    for p in op.params:
        if p.positional:
            name = (p.cli or p.arg).upper() + ("..." if p.kind in ("text", "commands", "paths") else "")
            words.append(f"[{name}]" if p.optional_positional else name)
    return " ".join(words + ["[OPTIONS]"])


def _operation(op: Operation) -> dict:
    return {"kind": "operation", "name": op.name, "summary": op.summary, "usage": _usage(op) if op.cli else None,
            "tool": op.tool_name, "arguments": _arguments(op), "answer": _answer(op), "examples": list(op.examples)}


def _answer(op: Operation) -> list[dict]:
    """The fields of the answer of an operation, from the description of every answer."""
    import json
    from importlib.resources import files
    known = json.loads(files("clefcore").joinpath("answers.schema.json").read_text(encoding="utf-8"))["$defs"]
    found = known["".join(word.capitalize() for word in op.name.split("-")) + "Answer"]
    if "$ref" in found:
        found = known[found["$ref"].rpartition("/")[2]]

    def holds(spec: dict) -> str:
        if "$ref" in spec:
            return "object"
        kind = spec.get("type", "boolean" if isinstance(spec.get("const"), bool) else "string")
        return " or ".join(kind) if isinstance(kind, list) else f"list of {holds(spec['items'])}s" if kind == "array" else kind
    return [{"name": name, "type": " or ".join(map(holds, spec["anyOf"])) if "anyOf" in spec else holds(spec), "help": spec["description"],
             "required": name in found["required"]} for name, spec in found["properties"].items() if name not in ("schema", "ok")]


def answer_line(fields: list[dict]) -> str:
    """The names of the fields of an answer in one line."""
    always, others = ([x["name"] for x in fields if x["required"] is here] for here in (True, False))
    return "answer: " + ", ".join(always) + ("; sometimes " + ", ".join(others) if others else "")


def _command(c: Command) -> dict:
    def pairs(items, key):
        return [{key: a, "help": b} for a, b in items]
    return {"kind": "edit command", "name": c.name, "summary": c.summary, "syntax": pairs(c.forms, "form"),
            "options": pairs(c.options, "option"), "values": pairs(c.values, "name"), "examples": list(c.examples),
            "notes": details(c.name)}


def _table(rows: list[tuple[str, str]]) -> list[str]:
    width = min(max((len(a) for a, _ in rows), default=0), 34)
    return [f"  {a:<{width}}  {b}".rstrip() for a, b in rows]


def _operation_text(e: dict) -> str:
    lines = [f"{e['name']} (operation): {e['summary']}"]
    lines.append(f"usage: {e['usage']}" if e["usage"] else f"not on the command line: {BY_NAME[e['name']].extra['on_command_line']}")
    lines.append(f"MCP tool: {e['tool']}" if e["tool"] else "MCP tool: none, command line only")
    rows = []
    for a in e["arguments"]:
        name = a["cli"] or a["mcp"]
        if a["cli"] and a["mcp"] and a["mcp"] != a["cli"].split(",")[0].lstrip("-").replace("-", "_"):
            name += f" (MCP: {a['mcp']})"
        text = a["help"] + (f"; one of: {', '.join(a['values'])}" if "values" in a else "")
        text += " (required)" if a["required"] else f" (default {a['default']})" if a.get("default") else ""
        rows.append((name, text))
    lines += ["arguments:"] + _table(rows) + [answer_line(e["answer"])]
    return "\n".join(lines + (["examples:"] + [f"  {x}" for x in e["examples"]] if e["examples"] else []))


def _command_text(e: dict) -> str:
    lines = [f"{e['name']} (edit command): {e['summary']}", "syntax:"]
    lines += _table([(x["form"], x["help"]) for x in e["syntax"]])
    for title, key, items in (("options:", "option", e["options"]), ("values:", "name", e["values"])):
        if items:
            lines += [title] + _table([(x[key], x["help"]) for x in items])
    lines += ["examples:"] + [f"  clefcore edit FILE {_quoted(x)}" for x in e["examples"]]
    return "\n".join(lines + ["notes:", "  " + e["notes"].replace("\n", "\n  ")])


def _quoted(command: str) -> str:
    return f"'{command}'" if "'" not in command else '"' + command + '"'


def names() -> list[str]:
    return [*CHAPTERS, *(op.name for op in OPERATIONS), *(n for n in ENTRIES if n not in BY_NAME)]


def explain(topic: str) -> dict:
    """Every entry with that name: `write`, say, is an operation and an edit command."""
    words = topic.strip().lower().split()
    name = words[0] if words else ""
    name = SYNONYMS.get("-".join(words[:2]), SYNONYMS.get(name, name))
    if len(words) > 1:                                   # "move to another part" is not the command move
        sure = [m for m in _search(topic) if m.sure]
        if sure and name not in [m.entry.name for m in sure]:
            if len(sure) > 1:
                return _matches(topic.strip(), sure)
            name = sure[0].entry.name
        elif words[0] in lookup.SAME and (found := _search(topic)):      # "hide a tempo" is about the tempo
            if len(found) > 1:
                return _matches(topic.strip(), found)
            name = found[0].entry.name
    op = BY_NAME.get(name) or BY_TOOL.get(name)
    entries = [_chapter(name)] if name in CHAPTERS else []
    if op:
        entries.append(_operation(op))
    if name in ENTRIES:
        entries.append(_command(ENTRIES[name]))
    if not entries:
        found = _search(topic) or _search(lookup.meant(topic))
        if len(found) != 1:
            return _matches(topic.strip(), found) if found else _raise(_unknown("topic", name))
        return explain(found[0].entry.name)
    render = {"chapter": lambda e: e["text"], "operation": _operation_text, "edit command": _command_text}
    return {"topic": name, "entries": entries, "text": "\n\n".join(render[e["kind"]](e) for e in entries)}


def _raise(error: ClefcoreError):
    raise error


def _search(words: str) -> list[lookup.Match]:
    """The entries that speak of these words: the one that they name, or the best few."""
    close = get_close_matches(words.strip().lower(), names(), 1, 0.8)
    chapters = [lookup.Entry("chapter", n, s, tuple((lookup.NOTE, line) for line in _chapter(n)["text"].splitlines())) for n, (_, s) in CHAPTERS.items()]
    operations = [lookup.Entry("operation", op.name, op.summary, tuple((lookup.MEANING, f"{p.arg}: {p.description}") for p in op.params)) for op in OPERATIONS]
    found = lookup.search(words, [*chapters, *lookup.commands(), *operations])
    sure = [m for m in found if m.sure]
    exact = any(re.search(rf"(?<![\w-]){re.escape(words.strip().lower())}(?![\w-])", m.line.lower()) for m in found)      # a value such as prall, not a slip
    return sure or ([] if close and not exact else found)


def _matches(words: str, found: list[lookup.Match]) -> dict:
    """No entry has that name: those that speak of it, each with the line that does."""
    rows = [{"kind": m.entry.kind, "name": m.entry.name, "summary": m.entry.summary, **({"line": m.line} if m.line else {})} for m in found]
    lines = [f"No entry is called {words!r}. These speak of it, the closest first:", ""]
    for r in rows:
        lines += [f"{r['name']} ({r['kind']}): {r['summary']}"] + ([f"    {r['line']}"] if "line" in r else [])
    lines += ["", f"`clefcore guide {rows[0]['name']}` explains the first."]
    return {"topic": words, "entries": [], "matches": rows, "text": "\n".join(lines)}


def listing() -> dict:
    """Every topic in one line each."""
    groups = (("chapter", "Chapters", [(n, s) for n, (_, s) in CHAPTERS.items()]),
              ("operation", "Operations (`clefcore NAME`, or the MCP tool of that name)",
               [(op.name, op.summary + ("" if op.cli else " (not on the command line)")) for op in OPERATIONS]),
              ("edit command", "Edit commands (`clefcore edit FILE 'NAME ...'`, or the MCP tool `edit`)",
               [(c.name, c.summary) for c in ENTRIES.values()]))
    lines = ["`clefcore guide NAME` (MCP: guide with topic) explains one of these.", ""]
    for _, title, rows in groups:
        lines += [title] + _table(rows) + [""]
    topics = [{"kind": kind, "name": n, "summary": s} for kind, _, rows in groups for n, s in rows]
    return {"topics": topics, "text": "\n".join(lines).rstrip()}


def _unknown(what: str, name: str) -> ClefcoreError:
    known = [n for n in names() if what == "topic" or n not in BY_NAME or BY_NAME[n].cli]
    close = get_close_matches(name.lower(), known, 3, 0.7)
    message = f"unknown {what} {name!r}" + (f"; did you mean {' or '.join(close)}?" if close else "")
    query = f"clefcore guide {close[0]}" if close else "clefcore guide --list"
    return ClefcoreError(2, message, suggestion=f"run `{query}`" + ("" if close else " for every name"),
                         closest=close, query=query)


def unknown_command(name: str) -> ClefcoreError:
    """The error for `clefcore NAME` when there is no such operation."""
    if name in ENTRIES:
        return ClefcoreError(2, f"{name} is an edit command: clefcore edit FILE '{ENTRIES[name].examples[0]}'",
                             suggestion=f"run `clefcore guide {name}`", closest=[name], query=f"clefcore guide {name}")
    if name in BY_NAME:
        return ClefcoreError(2, f"{name} is not on the command line: {BY_NAME[name].extra['on_command_line']}",
                             suggestion=f"run `clefcore guide {name}`", closest=[name], query=f"clefcore guide {name}")
    return _unknown("command", name)
