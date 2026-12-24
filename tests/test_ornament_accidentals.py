"""The accidentals of the notes that an ornament plays above and below its own."""
import re

import pytest

from clefcore import Project
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.interface import ops
from clefcore.interface.ops import ClefcoreError


@pytest.fixture
def song(tmp_path):
    p = Project.new(str(tmp_path / "s.clef"), bars=1, parts="violin", tempo="60")
    p.write("b1 | 11: 1 G4 1/2; 3 A4 1/2")
    return p


def first(p):
    return ops._open(p.path).score.parts[0].events[0]


def again(p, tmp_path, change=lambda text: text):
    file = tmp_path / "t.musicxml"
    file.write_text(change(to_musicxml(ops._open(p.path).score)), encoding="utf-8")
    return file.read_text(encoding="utf-8"), *read_musicxml(file)


def pitches(p):
    rows = [n for n in p.view("playback")["playback"]["parts"][0]["notes"] if n["bar"] == 1 and n["pitch"] != 69 or n.get("ornament")]
    return [n["pitch"] for n in rows if n.get("ornament")]


@pytest.mark.parametrize("command, look, heard, words", [
    ("trill", {}, {67, 69}, "trill"), ("trill flat", {"accidental-above": "flat"}, {67, 68}, "trill with a flat above"),
    ("trill #", {"accidental-above": "sharp"}, {67, 70}, "with a sharp above"), ("prall b", {"accidental-above": "flat"}, {67, 68}, "upper mordent with a flat above"),
    ("mordent sharp", {"accidental-below": "sharp"}, {67, 66}, "mordent with a sharp below"),
    ("turn flat sharp", {"accidental-above": "flat", "accidental-below": "sharp"}, {68, 67, 66}, "turn with a flat above and a sharp below"),
    ("turn sharp below", {"accidental-below": "sharp"}, {69, 67, 66}, "turn with a sharp below"),
])
def test_an_accidental_is_heard_described_and_read_again(song, tmp_path, command, look, heard, words):
    song.edit([f"ornament b1.1 {command}"])
    assert dict(first(song).look) == look and set(pitches(song)) == heard and words in str(song.describe())
    xml, back, report = again(song, tmp_path)
    assert back.parts[0].events[0].look == first(song).look and not report.kept and xml.count("<accidental-mark") == len(look)
    commands = [x for x in ops.show_text(song.path, marks=True, long=True)["marks"].splitlines() if x.startswith("ornament")]
    assert len(commands) == bool(look)
    song.edit(["unmark b1.1 " + first(song).marks[0]])
    assert not first(song).look
    for line in commands:
        song.edit([line])
        assert dict(first(song).look) == look


def test_the_command_again_without_an_accidental_takes_it_away(song):
    song.edit(["ornament b1.1 turn flat sharp", "ornament b1.1 turn"])
    assert first(song).marks == ("turn",) and not first(song).look
    song.edit(["ornament b1.1 turn flat", "remove ornament-accidental b1.1"])
    assert first(song).marks == ("turn",) and not first(song).look
    for bad in ("ornament b1.1 trill flat sharp", "ornament b1.1 trill flat below", "ornament b1.1 trill loud", "ornament b1.1 turn flat sharp flat"):
        with pytest.raises(ClefcoreError):
            song.edit([bad])


@pytest.mark.parametrize("marks, look, kept", [
    ("<turn/><accidental-mark>flat</accidental-mark><accidental-mark>sharp</accidental-mark>", {"accidental-above": "flat", "accidental-below": "sharp"}, 0),
    ('<turn/><accidental-mark placement="below">sharp</accidental-mark>', {"accidental-below": "sharp"}, 0),
    ('<trill-mark/><wavy-line type="start"/><accidental-mark>flat-flat</accidental-mark>', {"accidental-above": "double-flat"}, 0),
    ("<trill-mark/><accidental-mark>quarter-flat</accidental-mark>", {}, 1),
    ("<trill-mark/><accidental-mark>flat</accidental-mark><accidental-mark>sharp</accidental-mark>", {"accidental-above": "flat"}, 1),
])
def test_what_files_hold(song, tmp_path, marks, look, kept):
    song.edit(["ornament b1.1 trill"])
    _, back, report = again(song, tmp_path, lambda t: t.replace("<trill-mark/>", marks))
    assert dict(back.parts[0].events[0].look) == look and sum(len(x) for x in [back.parts[0].events[0].heads[0].kept]) == kept
    file = tmp_path / "u.musicxml"
    file.write_text(to_musicxml(back), encoding="utf-8")
    assert len(re.findall("<accidental-mark", file.read_text(encoding="utf-8"))) == len(look) + kept
