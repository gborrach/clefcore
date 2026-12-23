"""The README and the guides are run as a reader would run them: every block in order, and each answer shown is the real one."""
from __future__ import annotations

import contextlib
import io
import json
import re
import shlex
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from clefcore import Project
from clefcore.interface.cli import main

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def run(text):
    """Run the code blocks of a text. A block without a language holds what the block before it printed, and a
    command may fail only when the text shows its error."""
    blocks = re.findall(r"^```(\w*)\n(.*?)^```", text, re.M | re.S)
    for i, (language, source) in enumerate(blocks):
        shown = blocks[i + 1][1] if blocks[i + 1:] and not blocks[i + 1][0] else ""
        out, codes = io.StringIO(), []
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            if language == "json":
                json.loads(source)
            elif language == "python":
                exec(compile(source, "guide", "exec"), {})
            elif language == "bash" and source.startswith("clefcore "):
                codes = [main(shlex.split(line)[1:]) for line in source.splitlines()]
        assert any(codes) == shown.startswith("error:"), source + out.getvalue()
        if shown:
            assert _timeless(out.getvalue()) == _timeless(shown), source
    return len(blocks)


def _timeless(text):
    return re.sub(r"\d{4}-\d\d-\d\dT[\d:]+Z", "TIME", text).rstrip()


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


@pytest.mark.parametrize("page", ["Getting-started", "Invariants", "History", "Views"])
def test_pages(page, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert run((DOCS / f"{page}.md").read_text(encoding="utf-8"))


def test_every_page_follows_the_one_before():
    """The links at the foot of the pages make one line through all of them, and the home page lists each."""
    page, seen = "Home", []
    while page:
        seen.append(page)
        foot = (DOCS / f"{page}.md").read_text(encoding="utf-8").partition("<!-- pages -->")[2]
        before = re.search(r"← \[[^]]+\]\(([\w-]+)\.md\)", foot)
        assert (before[1] if before else "Home") == (seen[-2] if len(seen) > 1 else "Home"), page
        after = re.search(r"\[[^]]+\]\(([\w-]+)\.md\) →", foot)
        page = after[1] if after else ""
    assert sorted(seen) == sorted(p.stem for p in DOCS.glob("*.md"))
    listed = re.findall(r"^\| \[[^]]+\]\(([\w-]+)\.md\) \|", (DOCS / "Home.md").read_text(encoding="utf-8"), re.M)
    assert sorted([*listed, "Home"]) == sorted(seen)


def test_figures_can_be_drawn_again():
    import runpy
    for library in ("verovio", "resvg_py", "PIL"):
        pytest.importorskip(library)
    figures = runpy.run_path(str(ROOT / "tools/generate_figures.py"))
    with tempfile.TemporaryDirectory() as folder:
        figures["draw_all"](Path(folder))
        drawn = {p.name for p in Path(folder).iterdir()}
    assert drawn == {p.name for p in (ROOT / "docs/assets/figures").glob("*.png")}


def test_every_section_with_code_is_run():
    text = (DOCS / "Workflows.md").read_text(encoding="utf-8")
    assert re.findall(r"^## (.+)$", text, re.M) == ["Correct a score", "Review a scan", "Edit many files"]


def test_readme(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert run((ROOT / "README.md").read_text(encoding="utf-8"))
    assert Project.open("song.clef").log()["version"] == 2                 # the refused batch left no version


def test_the_readme_and_the_home_page_say_the_same_about_other_programs():
    title = "Scope"
    readme, home = (page.read_text(encoding="utf-8").partition(f"## {title}\n")[2].partition("## ")[0]
                    for page in (ROOT / "README.md", DOCS / "Home.md"))
    table = [line for line in readme.splitlines() if line.startswith("|")]
    assert len(table) > 5 and table == [line for line in home.splitlines() if line.startswith("|")]
    extras = set(re.findall(r"`\[(\w+)\]`", "".join(table)))
    declared = re.search(r"\[project.optional-dependencies\]\n(.*?)\n\n", (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.S)
    assert extras == set(re.findall(r"^(\w+) = ", declared[1], re.M)) - {"test"}
