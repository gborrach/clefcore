"""A score at concert pitch: the drawing and the exported score are as they sound, and nothing else changes."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import pytest

from clefcore.editing.cleftext import show
from clefcore.editing.edit import EditError, apply_batch
from clefcore.editing.elements import elements
from clefcore.editing.overlay import overlay
from clefcore.formats.kern import to_kern
from clefcore.formats.midi import to_midi
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.interface import ops
from clefcore.review.changes import changes
from clefcore.review.compare import compare
from clefcore.review.views import views
from clefcore.score.concert import at_concert
from clefcore.score.join import join
from clefcore.score.model import from_dict, only_parts, to_dict
from clefcore.score.unfold import unfold
from clefcore.score.validate import errors, validate

from helpers import empty

MUSIC = ["add instrument clarinet-bb --id clarinet", "add instrument double-bass --id bass", "write clarinet.11 b1: D5/4 E5 F#5 G5 | A5/1",
         "write bass.11 b1: C3/1", 'chord symbol clarinet/b1.1 "D7"']


def make(*commands, start="flute"):
    return apply_batch(empty(bars=4, parts=(start,)), [*MUSIC, *commands]).score


def notes(score, part):
    """(pitch, printed accidental) of each note of a part in the file."""
    tree = ET.fromstring(to_musicxml(score))
    return [n.findtext("pitch/step") + {"1": "#", "-1": "b"}.get(n.findtext("pitch/alter"), "") + n.findtext("pitch/octave")
            for n in next(p for p in tree.iter("part") if p.get("id") == part).iter("note") if n.find("pitch") is not None]


def again(score, tmp_path):
    path = tmp_path / "a.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    back, report = read_musicxml(path)
    assert report.lossless, report.as_dict()
    return back


def test_the_example_of_the_issue():
    """A clarinet in B flat plays a sounding C5: D5 in the transposed score and in the part, C5 in the concert score."""
    score = make("concert-pitch on")
    assert notes(make(), "clarinet") == ["D5", "E5", "F#5", "G5", "A5"] and notes(score, "clarinet") == ["C5", "D5", "E5", "F5", "G5"]
    assert notes(only_parts(score, ["clarinet"]), "clarinet") == ["D5", "E5", "F#5", "G5", "A5"]
    assert notes(only_parts(score, ["clarinet", "flute"]), "clarinet") == ["C5", "D5", "E5", "F5", "G5"]


def test_only_the_drawing_and_the_export_change():
    plain, score = make(), make("concert-pitch on")
    assert to_midi(plain) == to_midi(score) and show(plain) == show(score) and score.parts == plain.parts and to_kern(plain) == to_kern(score)
    assert apply_batch(score, ["concert-pitch off"]).score == plain and from_dict(to_dict(score)) == score
    seen, before = views(score, ("notation", "graphics", "playback")), views(plain, ("notation", "graphics", "playback"))
    assert seen["notation"] == before["notation"] and seen["playback"] == before["playback"]
    drawn = seen["graphics"]
    assert drawn["concert_pitch"] is True and "concert_pitch" not in before["graphics"]
    clarinet = next(p for p in drawn["parts"] if p["id"] == "clarinet")
    assert [n["pitch"] for n in clarinet["notes"]][:3] == ["C5", "D5", "E5"] and clarinet["keys"] == next(p for p in drawn["parts"] if p["id"] == "flute")["keys"]
    assert clarinet["words_and_signs"][0]["value"] == "C7"
    assert apply_batch(score, ["pitch clarinet/b1.1:D5 E5"]).score.parts[1].events[0].heads[0].pitch.name == "E5"       # commands in written pitch


def test_the_file_says_it_and_is_read_again(tmp_path):
    score = make("concert-pitch on", "key b1 F")
    text = to_musicxml(score)
    assert "<defaults><concert-score/></defaults>" in text and "D7" not in text
    clarinet, bass = (re.search(rf'<part id="{x}">.*?</part>', text, re.S)[0] for x in ("clarinet", "bass"))
    assert "<for-part><part-transpose><diatonic>-1</diatonic><chromatic>-2</chromatic></part-transpose></for-part>" in clarinet
    assert "<transpose>" not in clarinet and "<fifths>-1</fifths>" in clarinet
    assert "<octave-change>-1</octave-change></transpose>" in bass and "for-part" not in bass      # an octave stays, as MusicXML says
    back = again(score, tmp_path)
    assert back.concert and show(back) == show(score) and to_midi(back) == to_midi(score) and back.keys == score.keys
    assert [(p.instrument, p.transpositions, p.clefs) for p in back.parts] == [(p.instrument, p.transpositions, p.clefs) for p in score.parts]
    assert not again(make(), tmp_path).concert


@pytest.mark.parametrize("key, written, drawn", [
    ("F#", ["Ab5", "Bb5", "C6"], ["F#5", "G#5", "A#5"]),       # A flat stands for G sharp on the clarinet
    ("Db", ["Eb5", "F5", "G5"], ["Db5", "Eb5", "F5"]), ("B", ["C#5", "D#5", "E#5"], ["B4", "C#5", "D#5"])])
def test_the_notes_follow_the_key_that_is_drawn(tmp_path, key, written, drawn):
    score = make("concert-pitch on", f"key b1 {key}", f"write clarinet.11 b1: {written[0]}/4 {written[1]} {written[2]}/2 | -", "remove chord clarinet/b1.1")
    assert notes(score, "clarinet")[:3] == drawn and to_midi(at_concert(score)) == to_midi(score)
    back = again(score, tmp_path)
    assert show(back) == show(score) and back.keys == score.keys


def test_a_change_of_instrument_within_the_part(tmp_path):
    score = make("change instrument clarinet/b2 clarinet-a", "change instrument clarinet/b3 flute", "write clarinet.11 b3: C5/1", "concert-pitch on")
    assert notes(score, "clarinet") == ["C5", "D5", "E5", "F5", "F#5", "C5"]
    back = again(score, tmp_path)
    part, mine = back.parts[1], score.parts[1]
    assert show(back) == show(score) and to_midi(back) == to_midi(score)
    assert [part.transposition_at(b.start) for b in back.bars] == [mine.transposition_at(b.start) for b in score.bars]
    assert part.changes == tuple((back.ticks(score.quarters(at)), name) for at, name in mine.changes)
    text = to_musicxml(make("concert-pitch on"))
    third = [m.end() for m in re.finditer("</note>", text[text.index('<part id="clarinet">'):])][1] + text.index('<part id="clarinet">')
    path = tmp_path / "middle.musicxml"
    path.write_text(text[:third] + "<attributes><for-part><part-transpose><diatonic>-2</diatonic><chromatic>-3</chromatic></part-transpose></for-part></attributes>" + text[third:],
                    encoding="utf-8")
    inside = read_musicxml(path)[0]                              # a new player's part in the middle of a bar
    assert to_midi(inside) == to_midi(make()) and [e.heads[0].pitch.name for e in inside.parts[1].events if e.heads][:4] == ["D5", "E5", "G5", "Ab5"]
    middle = make("change instrument clarinet/b2 clarinet-a", "transposition clarinet/b2 Eb", "concert-pitch on")
    assert to_midi(again(middle, tmp_path)) == to_midi(middle)


def test_a_low_instrument_is_read_in_the_bass_clef(tmp_path):
    score = apply_batch(empty(bars=2, parts=("bass-clarinet",)), ["write 11 b1: D4/4 E4 F#4 G4 | A4/1", "clef b2 treble", "concert-pitch on"]).score
    assert score.parts[0].clefs[0][2] == "treble" and at_concert(score).parts[0].clefs[0][2] == "bass"
    text = to_musicxml(score)
    assert "<for-part><part-clef><sign>G</sign>" in text and "<sign>F</sign>" in text and notes(score, score.parts[0].id)[0] == "C3"
    back = again(score, tmp_path)
    assert back.parts[0].clefs == score.parts[0].clefs and show(back) == show(score)
    mixed = apply_batch(score, ["clef b1.3 bass", "clef b2 treble"]).score
    back = again(mixed, tmp_path)
    assert [(back.quarters(at), s, c) for at, s, c in back.parts[0].clefs] == [(mixed.quarters(at), s, c) for at, s, c in mixed.parts[0].clefs]
    high = apply_batch(score, ["write 11 b1: D6/1 | E6/1"]).score
    assert at_concert(high).parts[0].clefs == high.parts[0].clefs


def test_a_file_that_does_not_say_how_the_player_reads_it(tmp_path):
    """Many programs write <concert-score> alone. The name of an instrument is not a transposition: the part stays as it sounds, and the report says so."""
    text = re.sub("<for-part>.*?</for-part>|<score-instrument.*?</score-instrument>", "", to_musicxml(make("concert-pitch on")))
    path = tmp_path / "a.musicxml"
    for name, transposing in (("Clarinet in B♭", True), ("B♭ Clarinet 1", True), ("Alto Saxophone", True), ("Solo", False), ("Solo Clarinet in B♭", False)):
        path.write_text(re.sub("<part-name>Clarinet[^<]*<", f"<part-name>{name}<", text), encoding="utf-8")
        score, report = read_musicxml(path)
        part = score.parts[1]
        assert score.concert and part.events[0].heads[0].pitch.name == "C5" and part.transposition_at(0) == (0, 0), name
        assert any("stays as it sounds" in n for n in report.notes) == transposing, name
    path.write_text(text, encoding="utf-8")
    score = read_musicxml(path)[0]
    given = apply_batch(score, [f"transposition {score.parts[1].id} Bb"]).score      # said by hand, as the report suggests
    assert given.parts[1].events[0].heads[0].pitch.name == "D5" and to_midi(given) == to_midi(score)


def test_it_is_a_choice_of_the_score_everywhere(tmp_path):
    score = make("concert-pitch on")
    assert unfold(apply_batch(score, ["repeat b1-b2"]).score)[0].concert
    assert [x.value for x in elements(score) if x.kind == "concert-pitch"] == ["on"]
    assert not apply_batch(score, ["remove concert-pitch"]).score.concert
    assert compare(score, make())["same"] and not compare(score, make(), kinds=("notes", "graphics"))["same"]
    assert changes(make(), score)["marks_added"] == ["concert-pitch on"] and changes(make(), score, ("notes",))["same"]
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=1, parts="clarinet-bb")
    ops.write(path, "11 b1: D5/1")
    ops.edit(path, ["concert-pitch on"])
    assert ops.info(path)["concert_pitch"] is True
    with pytest.raises(ops.ClefcoreError):
        ops.edit(path, ["concert-pitch off"], only_bars="b1")
    ops.export(path, str(tmp_path / "a.musicxml"))
    assert "<step>C</step>" in (tmp_path / "a.musicxml").read_text(encoding="utf-8")       # one part, and it is the whole score


def test_the_first_score_decides_when_two_become_one():
    on, off = make("concert-pitch on"), make()
    for put in (lambda a, b: join(a, b).score, lambda a, b: overlay(a, b).score):
        assert put(on, off).concert and not put(off, on).concert
        assert to_midi(put(on, off)) == to_midi(put(off, on))


def test_the_drawing_is_at_concert_pitch():
    pytest.importorskip("verovio")
    from clefcore.review.render import _to_draw, to_mei
    score = make("concert-pitch on", "key b1 F")
    assert not errors(validate(_to_draw(score))) and 'trans.semi="-2"' not in to_mei(score) and 'trans.semi="-2"' in to_mei(make("key b1 F"))


@pytest.mark.parametrize("command", ["concert-pitch", "concert-pitch clarinet", "concert-pitch on clarinet", "concert-pitch clarinet on"])
def test_refusals(command):
    with pytest.raises(EditError, match="on or off"):
        make(command)


def test_remove_where_there_is_none():
    with pytest.raises(EditError, match="not at concert pitch"):
        make("remove concert-pitch")
