"""Write what follows from src/clefcore/answers.schema.json, the description of every answer: the types for Python (src/clefcore/answers.py)
and the tables of docs/Answers.md."""
from __future__ import annotations

import argparse
import json
import keyword
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src/clefcore/answers.schema.json"
START, END = "<!-- reference:start -->", "<!-- reference:end -->"
PYTHON = {"string": "str", "integer": "int", "number": "float", "boolean": "bool", "null": "None"}
WORDS = {"string": "text", "integer": "whole number", "number": "number", "boolean": "true or false", "null": "null"}
HEADER = '''"""The answers of Clefcore as types: `EditAnswer` for `Project.edit`, `CompareAnswer` for `Project.compare`, and so on.

    from clefcore.answers import CompareAnswer

An answer is a plain dictionary. Later versions may add fields. Written by tools/generate_answers.py from answers.schema.json, which other
languages can read: change that file, and run the tool.
"""
from __future__ import annotations

from typing import Any, Literal, TypedDict
'''


def _name(ref: str) -> str:
    return ref.rpartition("/")[2]


def python(spec: dict) -> str:
    """The type of a field in Python."""
    if "$ref" in spec:
        return _name(spec["$ref"])
    if "anyOf" in spec:
        return " | ".join(python(x) for x in spec["anyOf"])
    if "const" in spec:
        return f"Literal[{spec['const']!r}]"
    if isinstance(spec.get("type"), list):
        return " | ".join(PYTHON[x] for x in spec["type"])
    if spec.get("type") == "array":
        return f"list[{python(spec['items'])}]"
    if spec.get("type") == "object":
        return f"dict[str, {python(spec['additionalProperties'])}]"
    return PYTHON[spec["type"]] if "type" in spec else "Any"


def words(spec: dict) -> str:
    """The type of a field for a reader."""
    if "$ref" in spec:
        return f"[{_name(spec['$ref'])}](#{_name(spec['$ref']).lower()})"
    if "anyOf" in spec:
        return " or ".join(words(x) for x in spec["anyOf"])
    if "const" in spec:
        return f"`{json.dumps(spec['const'])}`"
    if isinstance(spec.get("type"), list):
        return " or ".join(WORDS[x] for x in spec["type"])
    if spec.get("type") == "array":
        return f"list of {words(spec['items'])}"
    if spec.get("type") == "object":
        return f"object of {words(spec['additionalProperties'])}"
    return WORDS[spec["type"]] if "type" in spec else "any value"


def _class(name: str, base: str, fields: dict, total: bool, doc: str) -> list[str]:
    if any(keyword.iskeyword(f) or not f.isidentifier() for f in fields):               # `from` cannot be written as a name
        assert base == "TypedDict" and total, f"{name}: put the fields that are Python words among those that are always there"
        rows = [f'    "{f}": "{python(spec)}",  # {spec["description"]}' for f, spec in fields.items()]
        return [f'{name} = TypedDict("{name}", {{', *rows, "})"]
    rows = [f"    {f}: {python(spec)}  # {spec['description']}" for f, spec in fields.items()]
    return [f"class {name}({base}{'' if total else ', total=False'}):", *([f'    """{doc}"""'] if doc else []), *rows]


def types(schema: dict) -> str:
    blocks = [HEADER.rstrip("\n")]
    for name, d in schema["$defs"].items():
        if "$ref" in d:
            blocks.append(f"{name} = {_name(d['$ref'])}")
            continue
        always = {f: x for f, x in d["properties"].items() if f in d.get("required", ())}
        others = {f: x for f, x in d["properties"].items() if f not in always}
        if any(map(keyword.iskeyword, others)):                                         # all of them in one, each with its help
            rows = [f'    "{f}": "{python(spec)}",  # {spec["description"]}' for f, spec in others.items()]
            blocks.append("\n".join(_class(f"_{name}", "TypedDict", always, True, "")))
            blocks.append("\n".join([f'_{name}More = TypedDict("_{name}More", {{', *rows, "}, total=False)"]))
            blocks.append(f'class {name}(_{name}, _{name}More):\n    """{d["description"]}"""')
        elif others and always:
            blocks.append("\n".join(_class(f"_{name}", "TypedDict", always, True, "")))
            blocks.append("\n".join(_class(name, f"_{name}", others, False, d["description"])))
        else:
            blocks.append("\n".join(_class(name, "TypedDict", always or others, bool(always), d["description"])))
    return "\n\n\n".join(blocks) + "\n"


def tables(schema: dict) -> str:
    out = []
    for name, d in schema["$defs"].items():
        out += [f"### {name}", ""]
        if "$ref" in d:
            out += [f"The same as [{_name(d['$ref'])}](#{_name(d['$ref']).lower()}).", ""]
            continue
        out += [d["description"], "", '<div align="center">', "", "| Field | Holds | Meaning |", "|:---|:---|:---|"]
        for f, spec in d["properties"].items():
            if name.endswith("Answer") and f in ("schema", "ok"):
                continue
            out.append(f"| `{f}`{'' if f in d.get('required', ()) else ' (not always)'} | {words(spec)} | {spec['description']} |")
        out += ["", "</div>", ""]
    return "\n".join(out).rstrip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report files that are out of date without writing")
    args = parser.parse_args()
    schema = json.loads(SOURCE.read_text(encoding="utf-8"))
    page = ROOT / "docs/Answers.md"
    before, _, rest = page.read_text(encoding="utf-8").partition(START)
    made = {ROOT / "src/clefcore/answers.py": types(schema), page: f"{before}{START}\n\n{tables(schema)}\n\n{END}{rest.partition(END)[2]}"}
    stale = [path for path, text in made.items() if not path.exists() or path.read_text(encoding="utf-8") != text]
    for path in stale:
        if args.check:
            print(f"Out of date: {path.name}", file=sys.stderr)
        else:
            path.write_text(made[path], encoding="utf-8")
    return int(args.check and bool(stale))


if __name__ == "__main__":
    sys.exit(main())
