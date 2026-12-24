"""MusicXML files of other programs: what is read, what is reported, and the corpora that come with other packages."""
import zipfile
import os
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from clefcore.editing.cleftext import show_marks
from clefcore.history.project import Project
from clefcore.interface import ops
from clefcore.formats.musicxml import to_musicxml
from clefcore.editing.edit import apply_batch
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter

from helpers import empty, piece, read_text, score_of


def test_import_reports_what_it_cannot_represent(tmp_path):
    xml = """<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1">
    <part-name>Flute</part-name></score-part></part-list><part id="P1"><measure number="1">
    <attributes><divisions>2</divisions><key><fifths>1</fifths></key><time><beats>2</beats><beat-type>4</beat-type>
    </time><clef><sign>G</sign><line>2</line></clef></attributes>
    <harmony><root><root-step>G</root-step></root><kind>major</kind></harmony>
    <note><pitch><step>G</step><octave>4</octave></pitch><duration>2</duration><voice>1</voice><type>quarter</type>
    <notations><ornaments><delayed-turn/></ornaments></notations></note>
    <note><pitch><step>A</step><octave>4</octave></pitch><duration>1</duration><voice>1</voice><type>eighth</type></note>
    <print new-system="yes"/></measure></part></score-partwise>"""
    src = tmp_path / "a.xml"
    src.write_text(xml, encoding="utf-8")
    r = ops.import_file(str(src), str(tmp_path / "a.clef"))
    assert set(r["report"]["kept"]) == {"delayed-turn"} and r["lossless"]      # the chord symbol is read (below)
    assert ops.show_text(str(tmp_path / "a.clef"), long=True)["text"] == "b1 | 11: 1 G4 1/4; 2 A4 1/8; 2+1/8 s 1/8"
    assert "chord symbol b1.1 G" in show_marks(Project.open(str(tmp_path / "a.clef")).score)
    ops.import_file(str(src), str(tmp_path / "b.clef"), strict=True)               # what is kept is not lost
    src.write_text(xml.replace("<print ", '<sound time-only="1"/><print '), encoding="utf-8")
    with pytest.raises(ops.ClefcoreError):
        ops.import_file(str(src), str(tmp_path / "c.clef"), strict=True)


def test_import_reads_mxl(tmp_path):
    from clefcore.formats.musicxml_reader import read_musicxml
    from clefcore.score.validate import errors, validate
    path = tmp_path / "x.mxl"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="s.musicxml"/></rootfiles>'
                                             "</container>")
        z.writestr("s.musicxml", to_musicxml(piece()))
    score, report = read_musicxml(path)
    assert report.lossless
    assert not errors(validate(score))


def test_import_optional_musicxml_corpus():
    from clefcore.formats.musicxml_reader import read_musicxml
    from clefcore.score.validate import errors, validate
    root = os.environ.get("CLEFCORE_MUSICXML_CORPUS")
    if not root:
        pytest.skip("set CLEFCORE_MUSICXML_CORPUS to check additional scores")
    files = sorted(Path(root).rglob("*.musicxml"))
    assert files, f"No MusicXML files under {root}"
    for f in files:
        score, report = read_musicxml(f)
        assert not errors(validate(score)), f


@pytest.mark.parametrize("folder, minimum", [("musicxml/lilypondTestSuite", 0.95), ("corpus", 0.95)])
def test_import_of_music21_files(folder, minimum):
    """The MusicXML test suite and corpus shipped with music21, where it is installed (never copied here)."""
    music21 = pytest.importorskip("music21")
    from clefcore.formats.musicxml_reader import read_musicxml
    from clefcore.score.validate import errors, validate
    root = Path(music21.__file__).parent / folder
    files = sorted(p for p in root.rglob("*") if p.suffix in (".xml", ".mxl", ".musicxml"))[:200]
    valid = 0
    for f in files:
        try:
            score, _ = read_musicxml(f)
        except Exception:
            continue
        valid += not errors(validate(score))
    assert valid / len(files) >= minimum


def test_strict_import_refuses_repairs(tmp_path):
    xml = to_musicxml(apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 2, ("flute",)),
                                  ["write b1 | 11: 1 C5 1", "write b2 | 11: 1 D5 1"]).score)
    xml = xml.replace("<duration>", "<tie type=\"start\"/><duration>", 0)
    bad = xml.replace('<voice>1</voice><type>whole</type>', '<voice>1</voice><type>whole</type>', 1)
    bad = bad.replace("<step>C</step><octave>5</octave></pitch><duration>",
                      "<step>C</step><octave>5</octave></pitch><tie type=\"start\"/><duration>", 1)
    (tmp_path / "t.musicxml").write_text(bad, encoding="utf-8")
    r = ops.import_file(str(tmp_path / "t.musicxml"), str(tmp_path / "t.clef"))
    assert r["report"]["altered"] and not r["lossless"]
    with pytest.raises(ops.ClefcoreError):
        ops.import_file(str(tmp_path / "t.musicxml"), str(tmp_path / "u.clef"), strict=True)


def test_mid_measure_divisions_change_does_not_change_bar_length(tmp_path):
    from clefcore.formats.musicxml_reader import read_musicxml
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",))
    s = apply_batch(s, ["write b1 | 11: 1 C5 1/2; 3 D5 1/2", "write b2 | 11: 1 E5 1"]).score
    root = ET.fromstring(to_musicxml(s))
    measures = root.findall("part/measure")
    first, second = measures[0].findall("note")
    attrs = ET.Element("attributes")
    ET.SubElement(attrs, "divisions").text = "2"
    measures[0].insert(list(measures[0]).index(second), attrs)
    second.find("duration").text = "4"
    measures[1].find("note/duration").text = "8"
    path = tmp_path / "divisions.musicxml"
    ET.ElementTree(root).write(path)
    actual, _ = read_musicxml(path)
    assert [actual.quarters(b.length) for b in actual.bars] == [4, 4]
    assert actual.quarters(actual.parts[0].events[-1].onset) == 4


def test_short_bars_that_a_file_marks_implicit_stay_short(tmp_path):
    s = score_of("meter b2 2/4", "meter b4 4/4", parts=("flute",))
    xml = to_musicxml(s, ids=False).replace('<measure number="2">', '<measure number="2" implicit="yes">').replace(
        '<measure number="3">', '<measure number="3" implicit="yes">').replace(
        "<attributes><time><beats>2</beats><beat-type>4</beat-type></time></attributes>", "")
    again = read_text(tmp_path, xml)[0]
    assert [(i, m.text) for i, m in again.meters] == [(0, "4/4"), (3, "4/4")] and [b.length for b in again.bars] == [4, 2, 2, 4]
    assert again.meters[1][1].forced                       # the file prints it, although it is in force


def test_white_space_in_names_is_made_plain(tmp_path):
    xml = to_musicxml(empty(bars=1, parts=("piano",))).replace("<part-name>Piano</part-name>", "<part-name>Pia&#13;no  I</part-name>")
    assert "Pia&#13;no" in xml and read_text(tmp_path, xml)[0].parts[0].name == "Pia no I"
