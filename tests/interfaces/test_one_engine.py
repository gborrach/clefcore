"""Python, the command line and MCP only pass the arguments on: one function of ops.py does the work of an operation for all three."""
import ast
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from three import AUTHOR, METHODS, argv  # noqa: E402

from clefcore import Project  # noqa: E402
from clefcore.interface import api, cli, mcp, ops  # noqa: E402
from clefcore.interface.operations import OPERATIONS  # noqa: E402

SOURCES = Path(ops.__file__).parent
# what an interface takes from the packages below: only to write a text, never to work on a score
ALLOWED = {"api.py": set(), "mcp.py": set(), "mcp_text.py": set(), "cli.py": {"score.validate._ranges"}}
CHOICES = {"engine": "musescore", "align": "bar", "format": "midi", "kind": "graphics"}


class Reached(Exception):
    """The call arrived at the engine."""


def _value(p):
    """A value that is not the default."""
    if p.kind == "bool":
        return True
    if p.kind in ("commands", "paths"):
        return ["dyn b1.1 p", "key b1 D"]
    return 7 if p.kind in ("int", "number") else CHOICES.get(p.arg, "3")


def _engine_calls(op, monkeypatch, given):
    """The arguments with which each interface calls the function of the operation."""
    import inspect
    signature, calls = inspect.signature(op.fn), []

    def record(*args, **kwargs):
        bound = signature.bind(*args, **kwargs)
        bound.apply_defaults()
        calls.append(dict(bound.arguments))
        raise Reached
    monkeypatch.setattr(ops, op.fn.__name__, record)
    engine = op.fn
    object.__setattr__(op, "fn", record)
    try:
        method = METHODS.get(op.name, op.name.replace("-", "_"))
        author = {"author": AUTHOR} if op.author else {}
        with pytest.raises(Reached):
            getattr(Project("a.clef", **author), method)(**given) if op.project else getattr(Project, method)(**given, **author)
        if op.cli:
            with pytest.raises(Reached):
                cli.run(cli.build_parser().parse_args(argv(op.name, "a.clef", given)))
        if op.tool_name and op.name != "guide":                # its text speaks of tools there
            server = mcp.Server(AUTHOR)
            server.project = "a.clef"
            with pytest.raises(Reached):
                server.call(op.tool_name, given)
    finally:
        object.__setattr__(op, "fn", engine)
    return calls


@pytest.mark.parametrize("every", [True, False], ids=["every argument", "defaults"])
@pytest.mark.parametrize("op", OPERATIONS, ids=lambda op: op.name)
def test_every_interface_makes_the_same_call(op, every, monkeypatch):
    calls = _engine_calls(op, monkeypatch, {p.arg: _value(p) for p in op.params if every or p.required})
    assert len(calls) == 1 + bool(op.cli) + bool(op.tool_name and op.name != "guide")
    assert all(call == calls[0] for call in calls), calls


def test_the_functions_of_the_table_are_those_of_ops():
    assert all(getattr(ops, op.fn.__name__) is op.fn for op in OPERATIONS)


def _imports(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.level == 2 and node.module:
            yield from (f"{node.module}.{a.name}" for a in node.names)


@pytest.mark.parametrize("name", ALLOWED)
def test_an_interface_takes_nothing_from_the_engine_but_ops(name):
    assert set(_imports(SOURCES / name)) == ALLOWED[name]


def test_a_method_of_python_is_one_call():
    cls = next(n for n in ast.parse(Path(api.__file__).read_text(encoding="utf-8")).body if isinstance(n, ast.ClassDef))
    for f in cls.body:
        if isinstance(f, ast.FunctionDef) and f.name != "__init__":
            calls = [n for n in ast.walk(f) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                     and isinstance(n.func.value, ast.Name) and n.func.value.id == "ops"]
            assert len(calls) == 1 and len(f.body) - bool(ast.get_docstring(f)) <= 3, f.name       # a new project, the call, and the project given back
