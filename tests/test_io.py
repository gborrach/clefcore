"""Project history, MusicXML export, CLI and MCP."""
import io
import json
import os
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

from clefcore.interface import ops
from clefcore.interface.cli import main
from clefcore.editing.edit import apply_batch
from clefcore.interface.mcp import TOOLS, Server, serve
from clefcore.interface.operations import LISTED
from clefcore.score.model import event_id, id_text, new_score
from clefcore.formats.musicxml import to_musicxml
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.history.project import CHUNK, Project, ProjectError
from clefcore.editing.cleftext import show_marks

PIECE = [
    "write b1 | R1: 1 D5 1/4 stacc; 2 B4+D5 1/8; 2+1/8 C5~ 1/8; 3 C5 1/4; 4 F5 1/4 | L1: 1 G2 1/2.; 4 r 1/4",
    "write b2 | R1: 1 A4 1/12; 1+1/12 B4 1/12; 1+1/6 C5 1/12; 2 gC5 1/8; 2 B4 1/2. | R2: 1 F4 1/2; 3 E4 1/2"
    " | L1: 1 R 1",
    "dyn b1.1 p", "slur R1/b1.1 b1.3", "cresc b1.1 b2.1", "pedal L/b1.1 b1.4", 'tempo b1 96 "Andante"',
    'text b2.1 "dolce"', "rehearsal b2 A", "barline b2 final", "add instrument clarinet-bb --id cl",
    "write b1 | cl.11: 1 E5 1", "write b2 | cl.11: 1 F#5 1/2; 3 r 1/2",
]


def piece():
    s = new_score(parse_meter("4/4"), parse_key("G"), 2, ("piano",), meta={"title": "Test", "composer": "Nobody"})
    return apply_batch(s, PIECE).score


# ---- project and history ---------------------------------------------------------------------

def test_history_versions_diff_and_restore(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=2, parts="violin")
    ops.write(path, "b1 | 11: 1 C5 1\nb2 | 11: 1 D5 1")
    ops.edit(path, ["dyn b1.1 f"])
    r = ops.edit(path, ["pitch b2.1:D5 E5"])
    assert r["version"] == 3 and r["bars"] == [2]
    d = ops.diff(path, 1, 3)
    assert d["bars"] == [{"bar": 2, "before": "11 b2: D5/1", "after": "11 b2: E5/1"}]
    assert d["marks_added"] == ["dyn b1.1 f"]
    ops.restore(path, 1)
    assert ops.show_text(path, long=True)["text"] == ops.show_text(path, version=1, long=True)["text"]
    assert [v["version"] for v in ops.log(path)["versions"]] == [4, 3, 2, 1, 0]


def test_failed_edit_leaves_the_file_untouched(tmp_path):
    path = tmp_path / "a.clef"
    ops.new(str(path), bars=1, parts="violin")
    before = path.read_bytes()
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.edit(str(path), ["dyn b1.1 p", "write b1 | 11: 1 C5 1/4"])
    assert exc.value.code == 1 and path.read_bytes() == before


def test_many_versions_cross_chunks_and_materialise(tmp_path):
    path = tmp_path / "a.clef"
    project = Project.create(path, new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",)))
    s = project.score
    pitches = ["C5", "D5", "E5", "F5", "G5"]
    for k in range(CHUNK + 5):
        s = apply_batch(s, [f"write b1 | 11: 1 {pitches[k % 5]} 1"]).score if k % 5 or k == 0 else \
            apply_batch(s, [f"write b1 | 11: 1 {pitches[k % 5]} 1/2; 3 A4 1/2"]).score
        project.commit(s, "test", f"v{k}", [], [1])
    again = Project.open(path)
    assert len(again.chunks) == 2 and again.version == CHUNK + 5
    for n in (0, 1, CHUNK - 1, CHUNK, CHUNK + 5):
        again.state(n)


def test_damaged_project_is_refused(tmp_path):
    path = tmp_path / "a.clef"
    ops.new(str(path), bars=1)
    with zipfile.ZipFile(path) as z:
        files = {n: z.read(n) for n in z.namelist()}
    files["score.json"] = files["score.json"].replace(b'"next_id":', b'"next_id":9', 1)
    with zipfile.ZipFile(path, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)
    with pytest.raises(ProjectError):
        Project.open(path)


def test_project_files_are_deterministic_apart_from_times(tmp_path):
    a, b = tmp_path / "a.clef", tmp_path / "b.clef"
    for p in (a, b):
        ops.new(str(p), bars=2, parts="piano")
        ops.write(str(p), "b1 | R1: 1 C5 1")
    with zipfile.ZipFile(a) as za, zipfile.ZipFile(b) as zb:
        assert za.read("score.json") == zb.read("score.json")


# ---- MusicXML --------------------------------------------------------------------------------

def test_musicxml_is_well_formed_and_deterministic():
    text = to_musicxml(piece())
    assert text == to_musicxml(piece())
    root = ET.fromstring(text.split("\n", 2)[2])
    assert root.tag == "score-partwise" and len(root.findall("part")) == 2
    piano, clarinet = root.findall("part")
    assert piano.find("measure/attributes/staves").text == "2"
    assert clarinet.find("measure/attributes/transpose/chromatic").text == "-2"
    assert clarinet.find("measure/attributes/key/fifths").text == "3"   # G major sounds; A major written
    for measure in piano.findall("measure"):
        for note in measure.findall("note"):
            assert note.find("voice") is not None


def test_musicxml_reimports_into_music21_with_the_same_notes():
    music21 = pytest.importorskip("music21")
    score = music21.converter.parse(to_musicxml(piece()), format="musicxml")
    parts = score.parts
    upper = [(n.measureNumber, float(n.offset), n.pitch.nameWithOctave if n.isNote else "chord",
              float(n.duration.quarterLength))
             for n in parts[0].recurse().notes if n.isNote and n.duration.quarterLength]
    assert upper[:3] == [(1, 0.0, "D5", 1.0), (1, 1.5, "C5", 0.5), (1, 2.0, "C5", 1.0)]
    triplet = [n for n in parts[0].recurse().notes if n.measureNumber == 2 and n.duration.tuplets]
    assert len(triplet) == 3
    assert any(n.duration.isGrace for n in parts[0].recurse().notes)
    clarinet = [n for n in score.parts if "Clarinet" in (n.partName or "")][0]
    assert [n.pitch.nameWithOctave for n in clarinet.recurse().notes] == ["E5", "F#5"]
    assert any(isinstance(x, music21.dynamics.Dynamic) for x in parts[0].recurse())


# ---- CLI and MCP -----------------------------------------------------------------------------

def test_cli_exit_codes_and_json(tmp_path, capsys):
    path = str(tmp_path / "a.clef")
    assert main(["new", path, "--parts", "violin", "--bars", "1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"]
    assert main(["write", path, "b1 | 11: 1 C5 1/4"]) == 1                  # invalid score
    assert main(["edit", path, "dyn b1.1 loud"]) == 2                        # bad input
    assert main(["show", str(tmp_path / "missing.clef")]) == 6                # file error
    assert main(["export", path, str(tmp_path / "a.pdf")]) == 2
    assert main(["write", path, "--fill", "b1 | 11: 1 C5 1/4", "--json"]) == 0
    out = capsys.readouterr().out.strip().splitlines()[-1]
    assert json.loads(out)["version"] == 1
    assert main(["export", path, str(tmp_path / "a.musicxml")]) == 0
    assert (tmp_path / "a.musicxml").read_text(encoding="utf-8").startswith("<?xml")


def test_catalog_lists_every_edit_verb_once():
    from clefcore.editing.catalog import ROWS, verbs
    from clefcore.editing.edit import COMMANDS
    listed = [v for _, rows in ROWS for _, vs, _ in rows for v in vs]
    assert len(listed) == len(set(listed))
    assert verbs() == set(COMMANDS) | {"write", "append"}


def test_operations_table_drives_cli_and_mcp():
    from clefcore.interface.cli import build_parser
    from clefcore.interface.mcp import TOOLS
    from clefcore.interface.operations import OPERATIONS
    names = {t["name"] for t in TOOLS}
    assert names == {op.tool_name for op in OPERATIONS if op.tool_name}
    sub = next(a for a in build_parser()._actions if a.__class__.__name__ == "_SubParsersAction")
    assert set(sub.choices) == {op.name for op in OPERATIONS if op.cli} | {"mcp", "help"}


def test_guide_documents_every_command():
    text = ops.guide()["text"]
    from clefcore.editing.edit import COMMANDS
    for verb in COMMANDS:
        assert f"`{verb}" in text or f" {verb} " in text, verb


def test_mcp_matches_cli(tmp_path):
    path = str(tmp_path / "a.clef")
    server = Server(author="agent:test")
    lines = [json.dumps(m) for m in [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "new", "arguments": {
            "path": path, "parts": "violin", "bars": 1}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "write", "arguments": {
            "text": "b1 | 11: 1 C5 1"}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "edit", "arguments": {
            "commands": ["dyn b1.1 loud"]}}},
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "show", "arguments": {"bars": 3}}},
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "show", "arguments": {}}},
    ]]
    out = io.StringIO()
    serve(io.StringIO("\n".join(lines) + "\n"), out)
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    assert [r["id"] for r in replies] == [1, 2, 3, 4, 5, 6, 7]
    assert {t["name"] for t in replies[1]["result"]["tools"]} == {*LISTED, "run"}
    body = lambda r: json.loads(r["result"]["content"][0]["text"])  # noqa: E731
    assert body(replies[3])["version"] == 1
    assert replies[4]["result"]["isError"] and body(replies[4])["exit_code"] == 2
    assert replies[5]["result"]["isError"] and body(replies[5])["error"] == "bars must be a string"
    assert body(replies[6])["text"] == ops.show_text(path)["text"]
    assert server.project is None  # serve() uses its own server


def test_bars_extend_on_write(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=1, parts="flute")
    ops.write(path, "b3 | 11: 1 C5 1")
    assert ops.info(path)["bar_count"] == 3


def test_bad_versions_bars_and_parts_are_clean_errors(tmp_path, capsys):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=2)
    assert main(["show", path, "--at", "999"]) == 2
    assert main(["show", path, "b99"]) == 2
    assert main(["show", path, "--part", "nope"]) == 2
    lines = [json.dumps(m) for m in [
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "open", "arguments": {"path": path}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "show", "arguments": {"version": 999}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "show", "arguments": [1]}},
        {"jsonrpc": "2.0", "id": 4, "method": "ping"},
    ]]
    out = io.StringIO()
    serve(io.StringIO("\n".join(lines) + "\n"), out)
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    assert [r["id"] for r in replies] == [1, 2, 3, 4]
    assert replies[1]["result"]["isError"] and "error" in replies[2]


def test_musicxml_carries_lyrics_groups_repeats_and_jumps():
    music21 = pytest.importorskip("music21")
    from test_core import song
    sc = music21.converter.parse(to_musicxml(song()), format="musicxml")
    soprano = sc.parts[0]
    lyrics = [(n.lyrics[0].text, n.lyrics[0].syllabic) for n in soprano.recurse().notes if n.lyrics]
    assert lyrics[:4] == [("Hap", "begin"), ("py", "end"), ("birth", "begin"), ("day", "end")]
    kinds = {type(x).__name__ for x in soprano.recurse()}
    assert {"Repeat", "RepeatBracket", "Segno", "Fine", "DaCapoAlFine"} <= kinds
    assert any(type(x).__name__ == "StaffGroup" for x in sc.recurse())


# ---- native MusicXML reader ------------------------------------------------------------------

def test_export_then_import_is_lossless(tmp_path):
    from test_core import song
    from clefcore.formats.musicxml_reader import read_musicxml
    from clefcore.editing.cleftext import show, show_marks
    for s in (piece(), song()):
        path = tmp_path / "x.musicxml"
        path.write_text(to_musicxml(s), encoding="utf-8")
        again, report = read_musicxml(path)
        assert report.lossless and show(again) == show(s) and show_marks(again) == show_marks(s)
        assert dict(again.meta) == dict(s.meta) and again.keys == s.keys and again.meters == s.meters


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
    assert ops.show_text(str(tmp_path / "a.clef"), long=True)["text"] == "b1 | 11: 1 G4 1/4; 2 A4 1/8; 2+1/8 r 1/8"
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


# ---- notated MIDI ----------------------------------------------------------------------------

def test_midi_round_trip_keeps_pitches_rhythms_and_parts(tmp_path):
    from clefcore.formats.midi import read_midi, to_midi
    from clefcore.editing.cleftext import show
    s = piece()
    path = tmp_path / "x.mid"
    path.write_bytes(to_midi(s))
    again, report = read_midi(path)
    assert [p.instrument for p in again.parts] == ["piano", "clarinet-bb"]
    clarinet = show(again, part=again.parts[1].id)
    assert "1 E5 1" in clarinet and "1 F#5 1/2" in clarinet       # written pitch comes back
    piano = show(again, 1, 2, part="piano")
    assert "D5" in piano and "1/12" in piano                      # triplets survive exactly
    assert again.tempos[0].bpm == 96 and again.keys[0][1].fifths == 1


def test_midi_files_read_by_music21():
    music21 = pytest.importorskip("music21")
    from clefcore.formats.midi import to_midi
    sc = music21.converter.parseData(to_midi(piece()), format="midi") if hasattr(music21.converter, "parseData") \
        else music21.midi.translate.midiStringToStream(to_midi(piece()))
    pitches = [n.pitch.midi for n in sc.recurse().notes if n.isNote]
    assert 74 in pitches                                           # D5 of the first bar


def test_midi_pitch_spelling_selects_sharps_or_flats_by_key_signature():
    from clefcore.formats.midi import spell
    from clefcore.score.pitch import Key
    assert spell(66, Key(1)).name == "F#4" and spell(70, Key(-1)).name == "Bb4"
    assert spell(61, Key(-3)).name == "Db4" and spell(61, Key(2)).name == "C#4"


def test_compare_finds_seeded_errors(tmp_path):
    from clefcore.formats.midi import to_midi
    ref = tmp_path / "ref.mid"
    path = str(tmp_path / "a.clef")
    Project.create(path, piece())
    ref.write_bytes(to_midi(piece()))
    assert not ops.compare(path, str(ref))["same"]                 # it holds the notes of the ornaments
    ref.write_bytes(to_midi(piece(), ornaments=False))
    same = ops.compare(path, str(ref))
    assert same["same"] and same["note_f1"] == 1.0
    ops.edit(path, ["pitch b1.1:D5 E5", "delete b1.3:C5"])
    diff = ops.compare(path, str(ref))
    bar1 = next(b for b in diff["bars"] if b["bar"] == 1 and b["part"] == "piano")
    assert bar1["extra"] == ["b1.1:E5"] and any(m.startswith("b1.1:D5") for m in bar1["missing"])
    assert diff["note_f1"] < 1.0 and not diff["same"]
    xml = tmp_path / "ref.musicxml"
    xml.write_text(to_musicxml(piece()), encoding="utf-8")
    ops.edit(path, ["pitch b1.4:F5 E#5"])
    spelled = ops.compare(path, str(xml))
    assert any("spelled E#5" in s for b in spelled["bars"] for s in b.get("spelling", []))


def test_compare_reports_the_bars_whose_written_notes_differ(tmp_path):
    """A note tied across a bar line is cut at the bar line: a changed bar does not drag in the
    bar a tie joins it to, and a tie that alone changed is reported where it starts."""
    def project(name, bars):
        path = str(tmp_path / name)
        ops.new(path, bars=3, parts="violin")
        ops.write(path, "\n".join(bars))
        return path
    a = project("a.clef", ["b1 | 11: 1 C5 1/2; 3 E5~ 1/2", "b2 | 11: 1 E5 1/4; 2 F5 1/4; 3 G5 1/2",
                           "b3 | 11: 1 C5~ 1/2; 3 C5 1/2"])
    b = project("b.clef", ["b1 | 11: 1 C5 1/2; 3 E5 1/2", "b2 | 11: 1 F#5 1/4; 2 G5 1/4; 3 A5 1/2",
                           "b3 | 11: 1 C5 1/2; 3 C5 1/2"])
    diff = ops.compare(a, b)
    assert sorted({x["bar"] for x in diff["bars"]}) == [2, 3]


def test_kern_export_reads_back_in_music21():
    music21 = pytest.importorskip("music21")
    from clefcore.formats.kern import kern_pitch, recip, to_kern
    from clefcore.score.pitch import parse_pitch
    from fractions import Fraction as F
    assert [kern_pitch(parse_pitch(p)) for p in ("C4", "C5", "B3", "C2", "F#4", "Bb3")] == \
        ["c", "cc", "B", "CC", "f#", "B-"]
    assert [recip(F(x)) for x in ("1", "3/2", "1/3", "4", "2/3")] == ["4", "4.", "12", "1", "6"]
    text = to_kern(piece())
    score = music21.converter.parse(text, format="humdrum")
    midi = sorted(n.pitch.midi for n in score.recurse().notes if n.isNote)
    assert 74 in midi and len(midi) >= 10


def test_tags_blame_and_flatten(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=2, parts="violin")
    ops.write(path, "b1 | 11: 1 C5 1")
    ops.tag(path, "draft")
    ops.write(path, "b2 | 11: 1 D5 1")
    assert [b["version"] for b in ops.blame(path)["bars"]] == [1, 2]
    assert ops.restore(path, "draft")["restored"] == 1
    assert "D5" not in ops.show_text(path, long=True)["text"]
    with pytest.raises(ops.ClefcoreError):
        ops.tag(path, "12")
    ops.flatten(path, str(tmp_path / "clean.clef"))
    assert ops.log(str(tmp_path / "clean.clef"))["versions"][0]["version"] == 0
    assert ops.show_text(str(tmp_path / "clean.clef"), long=True)["text"] == ops.show_text(path, long=True)["text"]


# ---- [import] extra (music21) -----------------------------------------------------------------

def test_abc_write_and_kern_import(tmp_path):
    pytest.importorskip("music21")
    from clefcore.formats.kern import to_kern
    s = new_score(parse_meter("3/4"), parse_key("G"), 2, ("flute",))
    r = apply_batch(s, ['write b1-b2 abc: "B2 d2 g2 | f4 d2"'])
    from clefcore.editing.cleftext import show
    assert show(r.score) == "b1 | 11: 1 B4 1/4; 2 D5 1/4; 3 G5 1/4\nb2 | 11: 1 F#5 1/2; 3 D5 1/4"
    krn = tmp_path / "x.krn"
    krn.write_text(to_kern(r.score), encoding="utf-8")
    out = ops.import_file(str(krn), str(tmp_path / "k.clef"))
    assert "G5" in ops.show_text(str(tmp_path / "k.clef"), long=True)["text"] and out["report"]["notes"][0].startswith("read")


def test_python_facade_concert_view_and_apply_structure(tmp_path):
    from clefcore import Project as Facade
    song = Facade.new(str(tmp_path / "a.clef"), meter="4/4", key="G", bars=2, parts="piano,clarinet-bb")
    song.write("b1 | clarinet.11: 1 D5 1\nb2 | clarinet.11: 1 E5 1")
    assert "1 C5 1" in song.show("b1", concert=True, long=True)["text"] and "1 D5 1" in song.show("b1", long=True)["text"]
    ref = tmp_path / "ref.musicxml"
    ref.write_text(to_musicxml(piece()), encoding="utf-8")
    other = Facade.new(str(tmp_path / "b.clef"), meter="4/4", key="C", bars=2, parts="piano,clarinet-bb")
    r = other.apply_structure(str(ref))
    assert {"keys", "tempo marks", "rehearsal marks", "bar lines and repeats"} <= set(r["changes"])
    assert other.info()["keys"] == ["b1 G"]
    with pytest.raises(ops.ClefcoreError):
        Facade.new(str(tmp_path / "c.clef"), bars=3).apply_structure(str(ref))


# ---- regressions -----------------------------------------------------------------------------

def test_review_two_findings(tmp_path):
    from clefcore.formats.kern import to_kern
    from clefcore.formats.midi import read_midi, to_midi
    from clefcore.formats.musicxml_reader import read_musicxml
    from clefcore.editing.cleftext import show, show_marks
    # 1. MIDI import splits the hands per note
    s = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 1, ("piano",)),
                    ["write b1 | R1: 1 F#5 1 | L1: 1 B2 1"]).score
    (tmp_path / "m.mid").write_bytes(to_midi(s))
    assert show(read_midi(tmp_path / "m.mid")[0]) == "b1 | R1: 1 F#5 1 | L1: 1 B2 1"
    # 2. short bars that the file marks implicit stay short bars (no meter change)
    s = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 4, ("flute",)), ["meter b2 2/4", "meter b4 4/4"]).score
    xml = to_musicxml(s, ids=False).replace('<measure number="2">', '<measure number="2" implicit="yes">').replace(
        '<measure number="3">', '<measure number="3" implicit="yes">').replace(
        "<attributes><time><beats>2</beats><beat-type>4</beat-type></time></attributes>", "")
    (tmp_path / "i.musicxml").write_text(xml, encoding="utf-8")
    again = read_musicxml(tmp_path / "i.musicxml")[0]
    assert [(i, m.text) for i, m in again.meters] == [(0, "4/4"), (3, "4/4")] and [b.length for b in again.bars] == [4, 2, 2, 4]
    assert again.meters[1][1].forced                       # the file prints it, although it is in force
    # 3. elision keeps the syllabic of its last part
    s = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 1, ("voice",)),
                    ["write b1 | 11: 1 C5 1/2; 3 D5 1/2", 'lyrics b1.1 "Sun‿a- men"']).score
    (tmp_path / "e.musicxml").write_text(to_musicxml(s), encoding="utf-8")
    again = read_musicxml(tmp_path / "e.musicxml")[0]
    assert show_marks(again) == show_marks(s) == 'lyrics 11/b1.1 "Sun‿a- men"'
    # 5-6. kern: rests in empty bars of a voice, transposition interpretation
    s = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano", "clarinet-bb")),
                    ["write b1 | piano.R2: 1 C5 1", "write b1 | clarinet.11: 1 D5 1"]).score
    text = to_kern(s)
    assert "*ITrd1c2" in text and "1r" in text
    # 7. whitespace in names is normalised
    (tmp_path / "n.musicxml").write_text(to_musicxml(s).replace("<part-name>Piano</part-name>",
                                                                "<part-name>Pia&#13;no  I</part-name>"), encoding="utf-8")
    assert read_musicxml(tmp_path / "n.musicxml")[0].parts[0].name == "Pia no I"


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


def test_abc_shorter_than_its_range_is_refused():
    pytest.importorskip("music21")
    from clefcore.editing.edit import EditError
    s = new_score(parse_meter("3/4"), parse_key("G"), 3, ("flute",))
    with pytest.raises(EditError):
        apply_batch(s, ['write b1-b3 abc: "B2 d2 g2 | f4 d2"'])


def test_compact_keeps_tags_and_recent_versions(tmp_path, monkeypatch):
    import clefcore.history.project as projmod
    monkeypatch.setattr(projmod, "CHUNK", 4)
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=12, parts="violin")
    for k in range(1, 12):
        ops.write(path, f"b{k} | 11: 1 C5 1")
        if k == 3:
            ops.tag(path, "early")
    text = ops.show_text(path, long=True)["text"]
    r = ops.compact(path, keep_last=3)
    assert r["kept_versions"] == [0, 3, 9, 10, 11] and r["merged"] == 7
    assert ops.show_text(path, long=True)["text"] == text
    assert "C5" in ops.show_text(path, version=3, long=True)["text"] and "b5 | 11: 1 C5" not in ops.show_text(path, version=3, long=True)["text"]
    with pytest.raises(ops.ClefcoreError, match="merged"):
        ops.show_text(path, version=5, long=True)
    assert [b["version"] for b in ops.blame(path, "b4-b5")["bars"]] == [9, 9]
    ops.write(path, "b12 | 11: 1 D5 1")
    assert ops.log(path)["versions"][0]["version"] == 12 and "D5" in ops.show_text(path, version=12, long=True)["text"]
    ops.restore(path, "early")
    assert ops.show_text(path, long=True)["text"] == ops.show_text(path, version=3, long=True)["text"]


def test_explicit_tuplets_round_trip_through_musicxml(tmp_path):
    from clefcore.formats.musicxml_reader import read_musicxml
    from clefcore.editing.cleftext import show_marks
    s = new_score(parse_meter("6/8"), parse_key("C"), 1, ("flute",))
    s = apply_batch(s, ["write b1 | 11: 1 C5 3/16; 2+1/16 D5 3/16; 4 E5 3/8", "tuplet 2:3 b1.1 b1.2+1/16"]).score
    (tmp_path / "d.musicxml").write_text(to_musicxml(s), encoding="utf-8")
    again, report = read_musicxml(tmp_path / "d.musicxml")
    assert report.lossless and show_marks(again) == show_marks(s)
    assert again.parts[0].tuplets[0].actual == 2


def test_musicxml_ids_are_unique_stable_and_valid(tmp_path):
    import re

    from clefcore.editing.edit import apply_batch
    s = piece()
    xml = to_musicxml(s)
    found = re.findall(r'<(?:measure|note)\b[^>]*\bid="([^"]+)"', xml)
    heads = [id_text("n", h.id) for p in s.parts for e in p.events for h in e.heads]
    rests = [event_id(e) for p in s.parts for e in p.events if not e.heads]
    assert len(found) == len(set(found)) and set(heads + rests) <= set(found)
    assert f'id="{s.parts[0].id}-b1"' in xml
    edited = apply_batch(s, ["dyn piano.R/b1.1 p"]).score         # ids survive an edit that keeps the notes
    assert re.findall(r'<note\b[^>]*\bid="([^"]+)"', to_musicxml(edited)) == \
        re.findall(r'<note\b[^>]*\bid="([^"]+)"', xml)
    assert not re.findall(r'<(?:measure|note)\b[^>]*\bid=', to_musicxml(s, ids=False))


def test_hairpin_at_barline_writes_stop_in_previous_measure(tmp_path):
    from clefcore.formats.musicxml_reader import read_musicxml
    from clefcore.editing.edit import same_music
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano",))
    s = apply_batch(s, ["write b1 | R1: 1 C5 1/2; 3 D5 1/2 | L1: 1 C3 1",
                        "write b2 | R1: 1 E5 1 | L1: 1 D3 1",
                        "cresc R/b1.1 b2.1", "dim L/b1.1 b2.1", "dim R/b2.1 b2.3"]).score
    xml = to_musicxml(s)
    measures = ET.fromstring(xml).findall("part/measure")
    starts = measures[0].findall("direction/direction-type/wedge")
    assert [w.get("type") for w in starts].count("stop") == 2
    assert len({w.get("number") for w in starts if w.get("type") != "stop"}) == 2
    assert measures[1].find("direction/direction-type/wedge").get("type") == "diminuendo"
    path = tmp_path / "wedge.musicxml"
    path.write_text(xml, encoding="utf-8")
    actual, _ = read_musicxml(path)
    assert same_music(s, actual)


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


def test_system_and_page_breaks_survive_project_and_musicxml(tmp_path):
    from clefcore.formats.musicxml_reader import read_musicxml
    from clefcore.editing.edit import same_music
    path = str(tmp_path / "layout.clef")
    ops.new(path, bars=4, parts="violin,cello")
    ops.edit(path, ["bar b2 system-break on", "bar b3 page-break on", "bar b3 system-break on"])
    s = Project.open(path).score
    assert s.bars[1].system_break and s.bars[2].page_break and s.bars[2].system_break
    assert "bar b2 system-break on" in show_marks(s)
    xml = to_musicxml(s)
    root = ET.fromstring(xml)
    for part in root.findall("part"):
        assert part.findall("measure")[1].find("print").get("new-system") == "yes"
        assert part.findall("measure")[2].find("print").get("new-page") == "yes"
    file = tmp_path / "layout.musicxml"
    file.write_text(xml, encoding="utf-8")
    again, _ = read_musicxml(file)
    assert same_music(s, again)
    ops.edit(path, ["bar b3 page-break off", "insert bars 1 before b2"])
    edited = Project.open(path).score
    assert edited.bars[2].system_break and edited.bars[3].system_break and not edited.bars[3].page_break


def test_canonical_bytes_match_saved_score_and_history(tmp_path):
    import hashlib
    from clefcore.score.model import canonical, score_hash

    score = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",), meta={"title": "Étude ♫"})
    path = tmp_path / "unicode.clef"
    project = Project.create(path, score)

    def check():
        expected = canonical(project.score).encode("utf-8")
        with zipfile.ZipFile(path) as archive:
            assert archive.read("score.json") == expected
        assert project.index[-1]["hash"] == hashlib.sha256(expected).hexdigest() == score_hash(project.score)
        assert score_hash(Project.open(path).score) == score_hash(project.score)

    check()
    updated = apply_batch(score, ["write b1 | 11: 1 C5 1"]).score
    project.commit(updated, "test", "write", [], [1])
    check()
    project.save()
    check()


def test_variadic_cli_arguments_allow_interleaved_flags():
    from clefcore.interface.cli import build_parser

    parser = build_parser()
    args = parser.parse_args(["write", "a.clef", "--fill", "first", "--json", "second"])
    assert args.text == ["first", "second"] and args.fill and args.json
    assert parser.parse_args(["edit", "a.clef", "--dry-run", "first", "second"]).commands == ["first", "second"]
    assert parser.parse_args(["append", "a.clef", "11", "--from", "b2", "-"]).text == ["-"]
    assert parser.parse_args(["write", "a.clef", "--fill"]).text == []
