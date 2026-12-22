"""Text is UTF-8 whatever the system's locale: in files, in pipes and from other programs."""
from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCES = sorted(p for d in ("src", "tools", "benchmarks", "tests") for p in (ROOT / d).rglob("*.py"))


def _without_encoding(tree):
    """Calls that read or write text and leave its encoding to the locale."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or any(k.arg in ("encoding", None) for k in node.keywords):
            continue
        method = isinstance(node.func, ast.Attribute)
        name = node.func.attr if method else getattr(node.func, "id", "")
        text = any(k.arg == "text" and getattr(k.value, "value", False) is True for k in node.keywords)
        mode = node.args[1].value if len(node.args) > 1 and isinstance(node.args[1], ast.Constant) else "r"
        if (method and name in ("read_text", "write_text")
                or (name == "fdopen" or name == "open" and not method) and "b" not in str(mode)
                or name in ("run", "Popen", "check_output") and text):
            yield node


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: str(p.relative_to(ROOT)))
def test_sources_are_utf8_and_name_the_encoding_of_text(path):
    tree = ast.parse(path.read_bytes().decode("utf-8"))
    assert [n.lineno for n in _without_encoding(tree)] == []


@pytest.mark.parametrize("encoding", ["cp1252", "ascii"])
def test_piped_commands_and_output_are_utf8(tmp_path, encoding):
    import clefcore
    env = {**os.environ, "PYTHONPATH": str(Path(clefcore.__file__).resolve().parents[1]),
           "PYTHONIOENCODING": encoding, "PYTHONUTF8": "0"}

    def run(*args, given=""):
        done = subprocess.run([sys.executable, "-m", "clefcore", *args], input=given.encode("utf-8"), cwd=tmp_path,
                              capture_output=True, env=env, timeout=60)
        return done.returncode, (done.stdout + done.stderr).decode("utf-8")
    line = 'text b1.1 "Übung ♭ 練習"'
    assert run("new", "a.clef", "--parts", "violin", "--bars", "1")[0] == 0
    assert run("edit", "a.clef", "-", given=line + "\n")[0] == 0
    code, out = run("show", "a.clef", "--marks")
    assert code == 0 and line in out.splitlines()
    code, out = run("show", "練習.clef")
    assert code == 6 and "no project file 練習.clef" in out
