"""The guides are run as a reader would run them: every block in order, and each answer shown is the real one."""
from __future__ import annotations

import contextlib
import io
import re
import shlex
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from clefcore import Project
from clefcore.interface.cli import main

DOCS = Path(__file__).resolve().parents[1] / "docs"


def run(text):
    """Run the code blocks of a text. A block without a language holds what the block before it printed, and a
    command may fail only when the text shows its error."""
    blocks = re.findall(r"^```(\w*)\n(.*?)^```", text, re.M | re.S)
    for i, (language, source) in enumerate(blocks):
        shown = blocks[i + 1][1] if blocks[i + 1:] and not blocks[i + 1][0] else ""
        out, codes = io.StringIO(), []
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            if language == "python":
                exec(compile(source, "guide", "exec"), {})
            elif language == "bash" and source.startswith("clefcore "):
                codes = [main(shlex.split(line)[1:]) for line in source.splitlines()]
        assert any(codes) == shown.startswith("error:"), source + out.getvalue()
        if shown:
            assert out.getvalue().rstrip() == shown.rstrip(), source
    return len(blocks)


def section(page, title):
    text = (DOCS / f"{page}.md").read_text(encoding="utf-8")
    return text.partition(f"\n## {title}\n")[2].partition("\n## ")[0].partition("<!-- pages -->")[0]


@pytest.mark.parametrize("title", ["Correct a score", "Edit many files"])
def test_workflows(title, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert run(section("Workflows", title))


def test_review_of_a_scan(tmp_path, monkeypatch):
    """The reading is prepared, with the two mistakes that the guide tells: a note missing and one wrong."""
    pytest.importorskip("verovio")
    pytest.importorskip("resvg_py")
    pytest.importorskip("PIL")
    from clefcore.adapters import omr
    monkeypatch.chdir(tmp_path)
    exec(re.search(r"```python\n(.*?)```", section("Workflows", "Correct a score"), re.S)[1], {})
    printed = Project.open("source.clef")
    printed.export("minuet.mid")
    printed.edit(["pitch b3.3+1/8:F#5 F5"])
    printed.export("read.musicxml")
    tree = ET.parse("read.musicxml")
    bar = tree.getroot().find("part").findall("measure")[1]
    bar.remove(bar.findall("note")[2])
    data = ET.tostring(tree.getroot())
    monkeypatch.setattr(omr, "recognise", lambda path: (data, {"pages": 1, "movements": 1, "warnings": [], "errors": []}))
    Path("scan.pdf").write_bytes(b"%PDF-1.4")
    assert run(section("Workflows", "Review a scan"))


def test_other_libraries(tmp_path, monkeypatch):
    for library in ("music21", "verovio", "partitura", "numpy", "resvg_py", "PIL"):
        pytest.importorskip(library)
    monkeypatch.chdir(tmp_path)
    assert run((DOCS / "Other-libraries.md").read_text(encoding="utf-8"))


def test_every_section_with_code_is_run():
    text = (DOCS / "Workflows.md").read_text(encoding="utf-8")
    assert re.findall(r"^## (.+)$", text, re.M) == ["Correct a score", "Review a scan", "Edit many files"]
