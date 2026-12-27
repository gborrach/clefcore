"""A project in memory does what one in a file does, and makes no file."""
import copy
import json
import os
import pickle
import subprocess
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from test_same_everywhere import CALLS  # noqa: E402
from three import AUTHOR, METHODS, _timeless, inside, python  # noqa: E402

import clefcore  # noqa: E402
from clefcore import ClefcoreError, Project  # noqa: E402
from clefcore.interface.operations import BY_NAME  # noqa: E402

TUNE = "11 b1: C5/4 D5 E5 F5 | G5/1"


def tune(path=None) -> Project:
    song = Project.new(path, bars=2, parts="violin", author=AUTHOR)
    song.write(TUNE)
    return song


def test_every_operation_answers_as_with_a_file(tmp_path):
    """The session that uses each operation and argument, once with files and once with every project in memory."""
    disk, places = tmp_path / "disk", {}
    disk.mkdir()

    def project(name: str) -> Project:
        return places.setdefault(name, Project(author=AUTHOR))

    def in_memory(name: str, where: str, given: dict) -> dict | None:
        op, given = BY_NAME[name], {k: project(v) if isinstance(v, str) and v.endswith(".clef") else [project(x) for x in v] if k == "more" else v
                                    for k, v in given.items()}
        method = METHODS.get(name, name.replace("-", "_"))
        try:
            if name in ("new", "import"):
                made = getattr(Project, method)(**{**given, "path": given["path"].path}, author=AUTHOR)
                return made and None
            if name == "open":
                return None
            if op.project:
                return getattr(project(where), method)(**given)
            answer = getattr(Project, method)(**given, **({"author": AUTHOR} if op.author else {}))
        except ClefcoreError as exc:
            return exc.to_dict()
        return answer

    def named(value) -> str:
        """An answer without the names and the messages in which a file and a place in memory are told apart."""
        text = json.dumps(_timeless(value), ensure_ascii=False)
        for word in sorted({n for n in [*places, "in-memory.clef"]}, key=len, reverse=True):
            text = text.replace(word, "PROJECT")
        return text

    different, same = [], 0
    for name, given, *where in CALLS:
        with inside(disk):                                       # what is exported goes to a file, and the next calls read it
            before = {p.name for p in disk.iterdir()}
            on_disk = python(name, *(where or ["a.clef"]), given)
            mine = in_memory(name, *(where or ["a.clef"]), given)
        assert not {p for p in {p.name for p in disk.iterdir()} - before if p.startswith("in-memory")}, name
        if named(on_disk) != named(mine) and not (mine and on_disk and "no.clef" in str(given)):
            different.append((name, given, named(on_disk)[:300], named(mine)[:300]))
        same += bool(on_disk and on_disk["ok"] and mine == on_disk)
    assert different == [] and same > 60


def test_no_file_is_made(tmp_path):
    """The service of the issue: the bytes of a score come in, and the new bytes and the differences go out."""
    source = tmp_path / "in.musicxml"
    tune(tmp_path / "a.clef").export(source)
    script = """
import json, os, sys
data = open(sys.argv[1], "rb").read()
from clefcore import Project
wrong = []
def watch(event, args):
    if event == "open" and (args[1] and set(args[1]) & set("wax+") if isinstance(args[1], str) else args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)) or event in ("os.mkdir", "os.rename", "tempfile.mkstemp"):
        wrong.append((event, str(args[0])))
Project.from_bytes(data).to_bytes("musicxml")                      # Python writes the compiled modules the first time
sys.addaudithook(watch)
song = Project.from_bytes(data)
song.edit(["dyn b1.1 p"])
song.edit(["pitch b1.2:D5 A5"])
try:
    song.edit(["dyn b99.1 f"])
except Exception as exc:
    print(type(exc).__name__)
out = [song.to_bytes(f) for f in ("musicxml", "mxl", "midi", "kern", "cleft", "clef")]
print(json.dumps([wrong, song.diff(0)["marks_added"], song.compare(data)["same"], Project.from_bytes(out[0]).compare(song)["same"], len(song.log()["versions"])]))
"""
    done = subprocess.run([sys.executable, "-B", "-c", script, str(source)], capture_output=True, encoding="utf-8", cwd=tmp_path,
                          env={**os.environ, "PYTHONPATH": str(Path(clefcore.__file__).parents[1])})
    assert done.stderr == "" and done.stdout.splitlines() == ["ClefcoreError", '[[], ["dyn b1.1 p"], false, true, 3]']
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.clef", "in.musicxml"]


@pytest.mark.parametrize("format", ["musicxml", "mxl", "midi", "kern", "cleft"])
def test_the_bytes_are_those_of_the_exported_file(tmp_path, format):
    song = tune(tmp_path / "a.clef")
    song.export(tmp_path / "out", format=format, bars="1-2", unfold=True)
    data, written = song.to_bytes(format, bars="1-2", unfold=True), (tmp_path / "out").read_bytes()
    if format not in ("mxl", "midi"):                             # a file of text ends its lines as the system does
        written = written.replace(os.linesep.encode(), b"\n")
    assert data == written
    if format != "kern":                                          # nothing reads kern without music21
        assert Project.from_bytes(data).show()["text"] == song.show()["text"]


def test_a_project_goes_to_a_file_and_back_with_its_history(tmp_path):
    song = tune()
    song.tag("first")
    song.edit(["dyn b1.1 p"])
    kept = song.save(tmp_path / "kept.clef")
    assert kept.path == str(tmp_path / "kept.clef") and kept.log() == song.log() and kept.author == AUTHOR
    assert (tmp_path / "kept.clef").read_bytes() == song.to_bytes() == kept.to_bytes()
    song.undo()
    assert kept.show(marks=True)["marks"] and not song.show(marks=True)["marks"]                       # each goes its own way
    again = Project.from_bytes((tmp_path / "kept.clef").read_bytes())
    assert again.restore("first")["restored"] == 1 and again.imported is None
    with pytest.raises(ClefcoreError, match="exists already") as error:
        song.save(tmp_path / "kept.clef")
    assert error.value.code == 6


def test_two_projects_share_nothing():
    a, b = tune(), tune()
    c = Project.from_bytes(a.to_bytes())
    a.edit(["copy b1", "dyn b1.1 p"])
    assert b.info()["version"] == c.info()["version"] == 1 and not c.show(marks=True)["marks"]
    with pytest.raises(ClefcoreError, match="nothing is copied|clipboard|copy"):
        b.edit(["paste b2"])


@pytest.mark.parametrize("copied", [copy.deepcopy, lambda x: pickle.loads(pickle.dumps(x))])
def test_a_copy_goes_its_own_way(copied):
    song = tune()
    other = copied(song)
    other.edit(["dyn b1.1 p"])
    assert (song.info()["version"], other.info()["version"]) == (1, 2) and other.log()["versions"][1:] == song.log()["versions"]


def test_a_refused_edit_leaves_it_as_it_was():
    song = tune()
    before = song.to_bytes()
    for wrong in (["dyn b1.1 p", "dyn b9.1 f"], ["pitch b1.1 X5"]):
        with pytest.raises(ClefcoreError):
            song.edit(wrong)
    song.edit(["dyn b1.1 p"], dry_run=True)
    assert song.to_bytes() == before


def test_threads_that_edit_one_project_lose_nothing():
    song = Project.new(bars=8, parts="violin")

    def work(k: int) -> None:
        for bar in range(1, 9):
            song.edit([f'text b{bar}.{k + 1} "t{k}"'])
    threads = [threading.Thread(target=work, args=(k,)) for k in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert song.info()["version"] == 32 and song.find(kind="text")["count"] == 32


def test_what_import_said_is_kept():
    song = Project.from_bytes(tune().to_bytes("musicxml").replace(b"<type>whole</type>", b"<type>whole</type><notations><articulations><falloff/></articulations></notations>"))
    assert song.imported["lossless"] and song.imported["report"]["kept"] == {"falloff": [2]}
    assert tune().imported is None


@pytest.mark.parametrize("call, code, said", [
    (lambda: Project().show(), 6, "no score is in memory here yet"),
    (lambda: Project.from_bytes(b""), 2, "not a score"), (lambda: Project.from_bytes(b"\\x89PNG"), 2, "give any other kind as a file"),
    (lambda: Project.from_bytes("text"), 2, "bytes, not str"), (lambda: Project.from_bytes(b"<score-partwise>"), 2, "cannot read in-memory.musicxml"),
    (lambda: Project.from_bytes(b"PK\\x03\\x04"), 2, "cannot read in-memory.mxl"), (lambda: Project.from_bytes(tune().to_bytes()[:-200]), 6, "in-memory.clef is damaged"),
    (lambda: Project(b"<x/>"), 2, "from_bytes"), (lambda: Project.new(b"<x/>"), 2, "from_bytes"),
    (lambda: tune().to_bytes("pdf"), 2, "unknown format 'pdf'"), (lambda: tune().to_bytes(bars="1"), 2, "bars belongs to the other formats"),
    (lambda: tune().save("no-such-folder/a.clef"), 6, "no-such-folder does not exist"),
    (lambda: tune().align(b"MThd"), 2, "MIDI")])
def test_refusals(call, code, said):
    with pytest.raises(ClefcoreError, match=said) as error:
        call()
    assert error.value.code == code
