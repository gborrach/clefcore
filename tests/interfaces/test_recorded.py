"""The interfaces as they are now are recorded in interfaces.json, so that no change goes unseen. A wanted change is recorded with

    python tests/interfaces/test_recorded.py

with every extra installed.
"""
import inspect
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import clefcore  # noqa: E402
from clefcore import Project  # noqa: E402
from clefcore.editing.catalog import verbs  # noqa: E402
from clefcore.editing.elements import KINDS  # noqa: E402
from clefcore.editing.reference import ENTRIES  # noqa: E402
from clefcore.interface.cli import build_parser  # noqa: E402
from clefcore.interface.mcp import SHOWN, TOOLS  # noqa: E402
from clefcore.review.views import KINDS as VIEWS  # noqa: E402

PATH = Path(__file__).with_name("interfaces.json")


def _python() -> dict:
    out = {}
    for name in dir(Project):
        if not name.startswith("_"):
            out[name] = {p.name: {"by": "name" if p.kind is p.KEYWORD_ONLY else "position",
                                  **({} if p.default is p.empty else {"default": p.default}), "type": str(p.annotation) if p.annotation is not p.empty else "Project or path"}
                         for p in inspect.signature(getattr(Project, name)).parameters.values() if p.name != "self"}
    return out


def _command_line() -> dict:
    parser = build_parser()
    commands = next(a.choices for a in parser._actions if a.dest == "command")
    return {name: {" ".join(a.option_strings) or f"{a.metavar or a.dest}": {"many": True} if a.nargs == "*" else {"left out": True} if a.nargs == "?" else {}
                   for a in p._actions if a.dest != "help"} for name, p in commands.items()}


def _tools() -> dict:
    return {t["name"]: {"required": t["inputSchema"]["required"],
                        "arguments": {n: {k: v for k, v in x.items() if k != "description"} for n, x in t["inputSchema"]["properties"].items()}}
            for t in TOOLS}


def current() -> dict:
    return {"python": {"names": ["ClefcoreError", "Project", "__version__"], "methods": _python()}, "command line": _command_line(), "tools": _tools(), "listed tools": [t["name"] for t in SHOWN],
            "edit commands": {name: [form for form, _ in entry.forms] for name, entry in sorted(ENTRIES.items())},
            "elements": sorted(KINDS), "views": list(VIEWS)}


def with_answers() -> dict:
    import tempfile

    from test_same_everywhere import session
    with tempfile.TemporaryDirectory() as folder:
        found = session(Path(folder))
    return {**current(), "answers": {name: {path: " or ".join(sorted(types)) for path, types in sorted(paths.items())} for name, paths in sorted(found.items())}}


def _written() -> dict:
    return json.loads(PATH.read_text(encoding="utf-8"))


def lost(old, new, where: str = "") -> list[str]:
    """What went or changed between two records; additions are left out."""
    if isinstance(old, dict) and isinstance(new, dict):
        return [x for k in old for x in ([f"{where}/{k} is gone"] if k not in new else lost(old[k], new[k], f"{where}/{k}"))]
    if isinstance(old, list) and isinstance(new, list):
        if where.endswith("/required"):
            return [] if set(new) <= set(old) else [f"{where} asks for more: {sorted(set(new) - set(old))}"]
        return [f"{where}: {x!r} is gone" for x in old if x not in new]
    return [] if old == new else [f"{where} was {old!r} and is {new!r}"]


def test_nothing_recorded_goes_or_changes_unseen():
    old = _written()
    del old["answers"]                                           # test_same_everywhere.py makes the calls
    assert not lost(old, json.loads(json.dumps(current())))


def test_what_is_new_is_recorded():
    new = json.loads(json.dumps(current()))
    assert {k: v for k, v in _written().items() if k != "answers"} == new, "run python tests/interfaces/test_recorded.py"


def test_the_names_of_the_package():
    assert clefcore.Project is Project and issubclass(clefcore.ClefcoreError, Exception) and clefcore.__version__
    assert verbs() <= set(ENTRIES)


def test_a_loss_is_seen():
    old = {"a": {"x": {"type": "string"}}, "kinds": ["slur"], "t": {"required": ["p"]}}
    assert not lost(old, {**old, "b": 1, "kinds": ["dyn", "slur"], "t": {"required": []}})
    assert lost(old, {"a": {}, "kinds": [], "t": {"required": ["p", "q"]}}) == ["/a/x is gone", "/kinds: 'slur' is gone", "/t/required asks for more: ['q']"]
    assert lost(old, {**old, "a": {"x": {"type": "integer"}}}) == ["/a/x/type was 'string' and is 'integer'"]


if __name__ == "__main__":
    found = with_answers()
    if PATH.exists():
        print("\n".join(["gone or changed, for the changelog:", *gone]) if (gone := lost(_written(), json.loads(json.dumps(found)))) else "nothing went or changed")
    PATH.write_text(json.dumps(found, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
