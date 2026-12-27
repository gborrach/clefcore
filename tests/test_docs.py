"""Check repository documentation offline, without installing packages or running benchmarks."""
import json
import re
import runpy
import shlex
from pathlib import Path

import pytest

from clefcore import Project
from clefcore.interface.cli import main
from clefcore.interface.mcp import Server

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
PAGES = sorted(DOCS.glob("*.md")) + [ROOT / "README.md", ROOT / "CONTRIBUTING.md"]


@pytest.mark.parametrize("page", PAGES, ids=lambda path: path.name)
def test_local_links_and_anchors(page):
    text = page.read_text(encoding="utf-8")
    assert text.count("```") % 2 == 0
    assert "[[" not in text
    for link in re.finditer(r'\]\(([^)]+)\)|(?:src|srcset|href)="([^"]+)"', text):
        url = link[1] or link[2]
        if "://" in url:
            continue
        path, _, fragment = url.partition("#")
        target = page.parent / path if path else page
        assert target.is_file(), url
        if fragment:
            headings = re.findall(r"^#+ (.+)$", target.read_text(encoding="utf-8"), re.M)
            assert fragment in {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}, url


def test_bar_text_example(tmp_path):
    text = (DOCS / "Bar-text.md").read_text(encoding="utf-8")
    waltz, marks = (text.split("```")[i].strip() for i in (1, 3))
    for name, line, meter in (("waltz", waltz, "3/4"), ("marks", marks, "4/4")):
        project = Project.new(tmp_path / f"{name}.clef", bars=1, parts="piano", meter=meter)
        project.write(line)
        assert project.show()["text"].strip() == line


def test_protocol_example(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    text = (DOCS / "MCP.md").read_text(encoding="utf-8")
    messages = text.split("```sh\n")[1].split("```")[0].splitlines()[1:-1]
    server = Server()
    for message in messages:
        reply = server.handle(json.loads(message))
        if reply is not None:
            assert "result" in reply and not reply["result"].get("isError"), reply
    assert "C5" in server.call("show", {})["text"]


@pytest.mark.parametrize("page", ["Commands", "CLI", "Import-export",
                                  "Python-API", "Examples", "Embedding"])
def test_documented_workflows(page, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    path = DOCS / f"{page}.md"
    text = path.read_text(encoding="utf-8")
    executed = 0
    for lang, source in re.findall(r"^```(\w*)\n(.*?)^```", text, re.M | re.S):
        if lang == "python":
            scope = {}
            exec(compile(source, str(path), "exec"), scope)
            if page == "Examples":
                assert scope["score"].check()["ok"]
            executed += 1
        elif lang in {"bash", "sh"} and source.startswith("clefcore "):
            for line in source.splitlines():
                args = shlex.split(line)
                assert args[0] == "clefcore"
                capsys.readouterr()
                assert main(args[1:]) == 0, line
                output = capsys.readouterr().out
                if args[1] == "compare":
                    assert json.loads(output)["same"]
                executed += 1
        elif lang == "json":
            json.loads(source)
    assert executed


LINK = re.compile(r'\]\(([^)]+)\)|(?:src|srcset|href)="([^"]+)"')


def test_readme_reads_without_a_network():
    """Its images and pages are files of the repository, and of the source archive."""
    links = [a or b for a, b in LINK.findall((ROOT / "README.md").read_text(encoding="utf-8"))]
    files = [link.split("#")[0] for link in links if not link.startswith(("https://", "#"))]
    assert files and [f for f in files if not (ROOT / f).is_file()] == []
    assert [link for link in links if "/clefcore/main/docs" in link or "/blob/main/docs" in link] == []


def test_readme_links_resolve_from_package_description():
    description = runpy.run_path(str(ROOT / "setup.py"))["description"]()
    for url in (a or b for a, b in LINK.findall(description)):
        assert url.startswith(("https://", "#")), url
        for prefix in ("https://raw.githubusercontent.com/gborrach/clefcore/main/",
                       "https://github.com/gborrach/clefcore/blob/main/"):
            if url.startswith(prefix):
                assert (ROOT / url.removeprefix(prefix).split("#")[0]).is_file(), url


@pytest.mark.parametrize("page", sorted(DOCS.glob("*.md")), ids=lambda p: p.stem)
def test_nothing_follows_the_page_links(page):
    footer = page.read_text(encoding="utf-8").partition("<!-- pages -->")[2]
    assert footer and "\n#" not in footer


def test_the_guide_and_the_format_table_name_everything():
    from clefcore.interface import ops
    from clefcore.interface.operations import BY_NAME, OPERATIONS
    guide = ops.guide()["text"]
    assert [op.name for op in OPERATIONS if op.cli and f"clefcore {op.name}" not in guide] == []
    table = (DOCS / "Import-export.md").read_text(encoding="utf-8").lower()
    export = next(p for p in BY_NAME["export"].params if p.arg == "format")
    assert [f for f in export.values if not re.search(rf"^\|[^|]*\b{f}\b", table, re.M)] == []


def test_tables_are_centred_with_the_side_of_each_column():
    """Inside a centred block, a column without a side would centre its text too."""
    pages = [*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md")]
    for page in pages:
        text = re.sub(r"^```.*?^```", "", page.read_text(encoding="utf-8"), flags=re.M | re.S)
        for table in re.finditer(r"(?:^\|.*\n)+", text, re.M):
            sides = table[0].splitlines()[1].strip("|").split("|")
            assert all(":" in side for side in sides), (page.name, sides)
            assert text[:table.start()].endswith('<div align="center">\n\n'), (page.name, table[0][:60])
            assert text[table.end():].startswith("\n</div>\n"), (page.name, table[0][:60])
