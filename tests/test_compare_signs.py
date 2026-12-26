"""`compare` lists the signs and texts that are missing or extra, and never calls two scores the same without saying what it left out."""
from dataclasses import replace

import pytest
from clefcore.formats.musicxml import to_musicxml
from clefcore.history.project import Project
from clefcore.interface import ops
from clefcore.interface.cli import main
from clefcore.interface.mcp import Server
from clefcore.review.compare import compare
from clefcore.review.kinds import GRAPHICS, KINDS, PLAYBACK
from clefcore.score.kept import KEPT
from clefcore.score.model import Direction, Group

from helpers import piece, song


@pytest.fixture
def pair(tmp_path):
    """A project and the MusicXML file of the same score."""
    path, xml = str(tmp_path / "a.clef"), tmp_path / "a.musicxml"
    Project.create(path, piece())
    xml.write_text(to_musicxml(piece()), encoding="utf-8")
    return path, str(xml)


def test_the_same_score_is_the_same(pair):
    r = ops.compare(*pair)
    assert (r["same"], r["signs"], r["structure"], r["not_compared"]) == (True, [], [], [])


CHANGES = [
    ("remove slur piano.R1/b1.1", 1, "piano", ["slur R/b1.1 to b1.3"], []),
    ("dyn piano.R/b1.1 f", 1, "piano", ["dyn R/b1.1 p"], ["dyn R/b1.1 f"]),
    ("mark piano.R1/b1.1 marcato", 1, "piano", [], ["marcato R/b1.1"]),
    ("mark piano.R1/b2.1 fermata", 2, "piano", [], ["fermata R/b2.1"]),
    ('lyrics piano.R1/b1.1 "la"', 1, "piano", [], ['lyrics R/b1.1 "la"']),
    ("chord symbol piano.R/b2.1 Cm7", 2, "piano", [], ["chord symbol R/b2.1 Cm7"]),
    ("grace piano.R1/b1.1 C5", 1, "piano", [], ["acciaccatura R/b1.1:C5 1/8"]),
    ("clef piano.L/b1.1 treble", 1, "piano", ["clef L/b1.1 bass"], ["clef L/b1.1 treble"]),
    ("tempo b1.1 90 1/4", 1, "", ['tempo b1.1 96 1/4 "Andante"'], ["tempo b1.1 90 1/4"]),
    ("barline b1 double", 1, "", [], ["barline b1 double"]),
]


@pytest.mark.parametrize("command, bar, part, missing, extra", CHANGES, ids=[c[0] for c in CHANGES])
def test_a_changed_sign_is_missing_or_extra(pair, command, bar, part, missing, extra):
    path, xml = pair
    ops.edit(path, [command])
    r = ops.compare(path, xml)
    assert not r["same"] and r["note_f1"] == 1.0 and r["bars"] == []
    assert r["signs"] == [{"bar": bar, "part": part, **({"missing": missing} if missing else {}), **({"extra": extra} if extra else {})}]


def test_a_changed_text_is_in_the_structure(pair):
    path, xml = pair
    ops.edit(path, ['meta title "Other"'])
    r = ops.compare(path, xml)
    assert not r["same"] and r["structure"] == ['title: score "Other", reference "Test"']


@pytest.mark.parametrize("command, word", [("stem piano.R1/b1.1 up", "graphics"), ("bar b2 system-break on", "graphics"), ("sound piano volume 40", "playback")])
def test_what_is_not_listed_is_named(pair, command, word, capsys):
    """The look and the sound are not listed as signs, but the answer says that they differ."""
    path, xml = pair
    ops.edit(path, [command])
    r = ops.compare(path, xml)
    assert r["same"] and [x.split(":")[0] for x in r["not_compared"]] == [word]
    assert main(["compare", path, xml]) == 0
    out = capsys.readouterr().out
    assert out.startswith("same in what was compared\n") and f"not compared: {word}:" in out


def test_the_same_notes_written_in_another_way_are_named(tmp_path):
    paths = [str(tmp_path / name) for name in ("a.clef", "b.clef")]
    for path, text in zip(paths, ("11 b1: C5/2 D5", "11 b1: C5~/4 C5 D5/2")):
        ops.new(path, bars=1, parts="violin")
        ops.write(path, text)
    r = ops.compare(*paths)
    assert r["same"] and [x.split(":")[0] for x in r["not_compared"]] == ["writing"]
    r = ops.compare(*paths, kind="all")
    assert not r["same"] and r["not_compared"] == [] and r["note_f1"] == 1.0
    assert r["signs"] == [{"bar": 1, "part": "violin", "missing": ["11 b1: C5~/4 C5 D5/2"], "extra": ["11 b1: C5/2 D5"]}]


def test_voices_with_other_numbers_have_the_same_signs(tmp_path):
    paths = [str(tmp_path / name) for name in ("a.clef", "b.clef")]
    for path, voice in zip(paths, "12"):
        ops.new(path, bars=1, parts="violin")
        ops.write(path, f"1{voice} b1: C5/2(stacc) D5")
        ops.edit(path, [f"slur 1{voice}/b1.1 b1.3"])
    r = ops.compare(*paths)
    assert r["same"] and r["signs"] == []


def test_midi_has_no_signs_to_miss(tmp_path):
    path, mid = str(tmp_path / "a.clef"), str(tmp_path / "a.mid")
    ops.new(path, bars=1, parts="violin")
    ops.write(path, "11 b1: C5/2 D5")
    ops.edit(path, ["slur 11/b1.1 b1.3", "dyn b1.1 p"])
    ops.export(path, mid)
    r = ops.compare(path, mid)
    assert r["same"] and r["signs"] == [] and r["not_compared"] == ["notation: dynamics, slurs"]


@pytest.mark.parametrize("kind", ["notes", "notation", "all"])
def test_midi_has_no_look_and_no_sound_to_compare(tmp_path, kind):
    """They are named where the score has them, whether or not they were asked for."""
    path, mid = str(tmp_path / "a.clef"), str(tmp_path / "a.mid")
    ops.new(path, bars=1, parts="violin")
    ops.write(path, "11 b1: C5/2 D5")
    ops.export(path, mid)
    asked = [PLAYBACK, GRAPHICS] if kind == "all" else []
    assert ops.compare(path, mid, kind=kind)["not_compared"] == asked
    ops.edit(path, ["sound violin volume 40", "stem 11/b1.1 up"])
    assert ops.compare(path, mid, kind=kind)["not_compared"] == [PLAYBACK, GRAPHICS]


@pytest.mark.parametrize("make", [piece, song])
@pytest.mark.parametrize("kind", ["notes", "notation", "playback", "graphics", "all"])
def test_a_score_is_the_same_as_its_own_export(tmp_path, make, kind):
    path, xml = str(tmp_path / "a.clef"), tmp_path / "a.musicxml"
    Project.create(path, make())
    xml.write_text(to_musicxml(make()), encoding="utf-8")
    r = ops.compare(path, str(xml), kind=kind)
    assert (r["same"], r["not_compared"]) == (True, [])


def test_movements_that_count_their_bars_from_one():
    """Two bars with the same number stay apart: each sign is in the row of its own movement."""
    score = piece()
    again = replace(score, bars=(score.bars[0], replace(score.bars[1], number=1)))
    bare = replace(again, parts=(replace(again.parts[0], spans=(), directions=()), *again.parts[1:]))
    rows = [r for r in compare(again, bare)["signs"] if r["part"] == "piano"]
    assert [r["bar"] for r in rows] == [1, 1]
    assert "slur R/b1.1 to b1.3" in rows[0]["extra"] and 'text R/b1.1 "dolce"' in rows[1]["extra"]


@pytest.mark.parametrize("fewer_first", [True, False])
def test_another_number_of_parts_is_a_difference(fewer_first):
    """The parts that both have are compared, whichever score has more."""
    score = piece()
    fewer = replace(score, parts=score.parts[:1])
    r = compare(*((fewer, score) if fewer_first else (score, fewer)), kinds=KINDS)
    assert not r["same"] and any("parts" in x for x in r["structure"])
    assert not [x for x in r["signs"] if x["part"] == "piano"]


def test_the_answer_over_mcp_says_what_was_not_compared(pair):
    path, xml = pair
    ops.edit(path, ["stem piano.R1/b1.1 up"])
    server = Server(all_tools=True)
    server.call("open", {"path": path})
    for name, given in (("compare", {"reference": xml}), ("diff", {"a": 0, "kind": "notation"})):
        answer = server.call(name, given)
        assert answer["not_compared"] == [GRAPHICS]


def test_notes_alone_leave_the_signs_aside(pair, capsys):
    path, xml = pair
    ops.edit(path, ["remove slur piano.R1/b1.1", 'meta title "Other"'])
    r = ops.compare(path, xml, kind="notes")
    assert r["same"] and r["signs"] == [] and r["not_compared"] == ["notation: slurs, texts of the score"]
    assert main(["compare", path, xml, "--kind", "notes"]) == 0
    assert "not compared: " in capsys.readouterr().out


def test_a_grace_note_that_is_no_longer_a_cue(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=1, parts="violin")
    ops.write(path, "11 b1: gG5/8 C5/1")
    plain = Project.open(path).score
    part = plain.parts[0]
    cue = replace(plain, parts=(replace(part, events=tuple(replace(e, marks=("cue",)) if e.grace else e for e in part.events)),))
    r = compare(plain, cue)
    assert not r["same"] and [x.endswith(" cue") for x in r["signs"][0]["missing"]] == [True]


def test_the_order_and_the_numbers_of_a_file_are_no_difference(tmp_path):
    """Part groups in another order, and a bracket that another program numbers in another way."""
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=1, parts="violin,viola,cello")
    ops.write(path, "violin.11 b1: C5/1")
    a = Project.open(path).score
    groups = (Group("violin", "cello"), Group("violin", "viola", "brace"))
    assert compare(replace(a, groups=groups), replace(a, groups=groups[::-1]))["same"]

    def bracket(number, end="up"):
        part = a.parts[0]
        element = f'<direction><direction-type><bracket type="start" line-end="{end}" number="{number}" /></direction-type></direction>'
        return replace(a, parts=(replace(part, directions=(Direction(99, KEPT, 1, 0, element),)), *a.parts[1:]))
    assert compare(bracket(1), bracket(2))["same"]
    assert not compare(bracket(1), bracket(1, "down"))["same"]


ON_REQUEST = [
    ("stem piano.R1/b1.1 up", "graphics", 1, "piano", "stem R/b1.1 up"),
    ("bar b2 system-break on", "graphics", 2, "", "bar b2 system-break on"),
    ("place dyn piano.R/b1.1 above", "graphics", 1, "piano", "placement of dyn R/b1.1 above"),
    ("sound piano volume 40", "playback", 1, "piano", "sound b1.1 volume 40"),
]


@pytest.mark.parametrize("command, kind, bar, part, text", ON_REQUEST, ids=[c[0] for c in ON_REQUEST])
def test_the_look_and_the_sound_on_request(pair, command, kind, bar, part, text):
    path, xml = pair
    ops.edit(path, [command])
    for asked in (kind, f"notation, {kind}"):
        r = ops.compare(path, xml, kind=asked)
        assert not r["same"] and r["signs"] == [{"bar": bar, "part": part, "extra": [text]}]
    assert ops.compare(path, xml)["same"]


def test_a_tempo_is_heard_too(pair):
    path, xml = pair
    ops.edit(path, ["tempo b1.1 90 1/4", "remove slur piano.R1/b1.1"])
    r = ops.compare(path, xml, kind="playback")
    assert [x["extra"] for x in r["signs"]] == [["tempo b1.1 90 1/4"]] and r["not_compared"] == ["notation: slurs"]


def test_an_unknown_kind_is_refused(pair):
    with pytest.raises(ops.ClefcoreError, match="no kind of difference 'sound'; use notes, notation, playback, graphics, all") as error:
        ops.compare(*pair, kind="sound")
    assert error.value.code == 2
