"""The packages form layers: each one imports only from those below it, also inside functions."""
import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1] / "src" / "clefcore"
LAYERS = (("score",), ("formats",), ("adapters",), ("editing", "history", "performance"), ("review",), ("interface",))
LEVEL = {name: level for level, names in enumerate(LAYERS) for name in names}
MODULES = sorted(p for name in LEVEL for p in (ROOT / name).glob("*.py"))


def imported(path):
    """(line, package) of every import of another clefcore package."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            if node.level == 2:
                names = [node.module] if node.module else [a.name for a in node.names]
            elif not node.level and (node.module or "").split(".")[0] == "clefcore":
                names = [node.module.partition(".")[2]] if "." in node.module else [a.name for a in node.names]
            else:
                continue
        elif isinstance(node, ast.Import):
            names = [a.name.partition(".")[2] for a in node.names if a.name.startswith("clefcore.")]
        else:
            continue
        yield from ((node.lineno, name.split(".")[0]) for name in names)


def test_every_package_has_a_layer():
    assert {p.parent.name for p in ROOT.glob("*/__init__.py")} == set(LEVEL)


@pytest.mark.parametrize("path", MODULES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_a_package_imports_only_from_the_layers_below(path):
    own = path.parent.name
    wrong = [f"line {line} imports {package}" for line, package in imported(path)
             if package in LEVEL and package != own and LEVEL[package] >= LEVEL[own]]
    assert not wrong, f"{own}/{path.name}: {'; '.join(wrong)}"
