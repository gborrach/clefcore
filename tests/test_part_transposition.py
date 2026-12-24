"""The transposition a part has of its own (docs/Model.md)."""
from __future__ import annotations

import pytest

from clefcore.editing.edit import EditError, apply_batch
from clefcore.editing.merge import apply_patch, diff
from clefcore.editing.overlay import overlay
from clefcore.formats.kern import to_kern
from clefcore.formats.midi import parse_smf, to_midi
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.formats.textformat import from_document, to_document
from clefcore.interface import ops
from clefcore.review.views import views
from clefcore.score.join import join
from clefcore.score.model import excerpt, from_dict, to_dict
from clefcore.score.unfold import unfold
from clefcore.editing.cleftext import show
from clefcore.score.validate import errors, validate

from helpers import edited, empty, melody, read_back

NOTES = ["write b1 | 11: 1 C5 1", "write b3 | 11: 1 C5 1"]


def part(instrument="trumpet-c", *commands, bars=4):
    return edited(empty(bars=bars, parts=(instrument,)), *commands)


def written(score):
    return [h.pitch.name for e in score.parts[0].events for h in e.heads]


def heard(score):
    return [n[2] for t in parse_smf(to_midi(score))[1] for n in t.notes]


def rows(score):
    return [(score.bars[score.bar_of(at)].number, t) for at, t in score.parts[0].transpositions]


@pytest.mark.parametrize("instrument, words, transposition, name", [
    ("trumpet-c", "Eb", (2, 3), "Trumpet in E♭"), ("trumpet-c", "F", (3, 5), "Trumpet in F"),
    ("trumpet-c", "A", (-2, -3), "Trumpet in A"), ("trumpet-bb", "E", (2, 4), "Trumpet in E"),
    ("horn", "Eb", (-5, -9), "Horn in E♭"), ("horn", "G", (-3, -5), "Horn in G"), ("horn", "C", (-7, -12), "Horn in C"),
    ("horn", "Bb", (-1, -2), "Horn in B♭"), ("horn", "down M9", (-8, -14), "Horn in B♭"),
    ("clarinet-bb", "D", (1, 2), "Clarinet in D"), ("horn", "sounding", (0, 0), "Horn in F"),
])
def test_a_transposition_by_name_or_interval(instrument, words, transposition, name):
    before = part(instrument, *NOTES)
    pid = before.parts[0].id
    s = edited(before, f"transposition {pid} {words}")
    assert s.parts[0].transposition_at(0) == transposition and s.parts[0].name == name
    assert heard(s) == heard(before)                                  # what sounds stays
    off = edited(s, f"transposition {pid} off")
    assert off.parts[0].transpositions == () and written(off) == written(before)


def test_from_a_bar_on_the_written_notes_stay():
    s = part("trumpet-c", *NOTES, "transposition trumpet/b3 Eb")
    assert rows(s) == [(3, (2, 3))] and written(s) == ["C5", "C5"] and heard(s) == [72, 75]
    assert rows(edited(s, "transposition trumpet/b4 off")) == [(3, (2, 3)), (4, (0, 0))]


def test_a_part_without_a_transposition_sounds_as_written():
    s = part("trumpet-c", *NOTES)
    assert heard(s) == [72, 72] and s.parts[0].transposition_at(0) == (0, 0)
    assert "transpositions" not in to_document(s)["parts"][0]
    assert part("trumpet-c", "transposition trumpet C").parts[0].transpositions == ()      # nothing of its own


@pytest.mark.parametrize("command", ["transposition trumpet H", "transposition trumpet/b1.2 Eb", "transposition trumpet Eb4",
                                     "transposition trumpet up", "transposition trumpet down M30", "transposition flute Eb"])
def test_what_it_refuses(command):
    with pytest.raises(EditError):
        apply_batch(part(), [command])


def test_files_keep_it(tmp_path):
    s = part("trumpet-c", *NOTES, "transposition trumpet Eb", "transposition trumpet/b3 F", "key b1 D")
    assert from_dict(to_dict(s)) == s and from_document(to_document(s)) == s
    path = tmp_path / "a.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    back, report = read_musicxml(path)
    assert report.lossless and back.keys == s.keys and heard(back) == heard(s)
    assert back.parts[0].transpositions == s.parts[0].transpositions and back.parts[0].instrument == "trumpet-c"
    kern = to_kern(s).splitlines()
    assert [x for x in kern if "*ITr" in x] == ["*ITrd-2c-3", "*ITrd-3c-5"]


@pytest.mark.parametrize("name, instrument", [("Horn in Eb", "horn"), ("Bass Clarinet in A", "bass-clarinet"),
                                              ("Contratenor", "tenor"), ("Piccolo Trumpet in A", "trumpet-c"), ("Unknown", "alto-sax")])
def test_import_reads_the_instrument_a_part_names(tmp_path, name, instrument):
    xml = to_musicxml(part("horn", *NOTES, "transposition horn Eb"))
    path = tmp_path / "a.musicxml"
    path.write_text(xml.replace("<virtual-library>clefcore</virtual-library>", "")
                    .replace("<part-name>Horn in E♭</part-name>", f"<part-name>{name}</part-name>"), encoding="utf-8")
    back, _ = read_musicxml(path)
    assert back.parts[0].instrument == instrument and back.parts[0].transposition_at(0) == (-5, -9)
    assert written(back) == written(part("horn", *NOTES, "transposition horn Eb"))


@pytest.mark.parametrize("command, expected", [
    ("insert bars 1 before b2", [(4, (2, 3))]), ("delete bars b2", [(2, (2, 3))]), ("delete bars b3", [(3, (2, 3))]),
    ("delete bars b3-b4", []), ("add pickup 1/4", [(3, (2, 3))]), ("meter b1 2/4", [(5, (2, 3))]),
    ("meter b1 5/4 --pad-bars", [(3, (2, 3))]),
])
def test_it_follows_its_bars(command, expected):
    assert rows(edited(part("trumpet-c", NOTES[0], "transposition trumpet/b3 Eb"), command)) == expected


def test_a_change_of_instrument_ends_it():
    s = part("trumpet-c", *NOTES, "transposition trumpet Eb", "change instrument trumpet/b3 trumpet-bb")
    assert [s.parts[0].transposition_at(b.start) for b in s.bars] == [(2, 3)] * 2 + [(-1, -2)] * 2
    s = edited(s, "transposition trumpet/b3 A")
    assert s.parts[0].transposition_at(s.bars[3].start) == (-2, -3)
    whole = part("trumpet-c", *NOTES, "transposition trumpet Eb")
    flute = edited(whole, "change instrument trumpet flute")
    assert flute.parts[0].transpositions == () and flute.parts[0].name == "Flute" and heard(flute) == heard(whole)
    concert = edited(whole, "change instrument trumpet concert")
    assert concert.parts[0].transpositions == () and heard(concert) == heard(whole)


def test_chord_symbols_follow_the_written_notes():
    s = edited(part("trumpet-c", *NOTES), "chord symbol b1.1 Eb7", "transposition trumpet Eb")
    assert s.parts[0].directions[0].value == "C7" and written(s)[0] == "A4"


def test_excerpt_unfold_join_overlay_paste_and_patch():
    s = part("trumpet-c", *NOTES, "transposition trumpet/b3 Eb")
    tail = excerpt(s, 3, 4)
    assert tail.parts[0].transposition_at(0) == (2, 3) and heard(tail) == [75]
    assert heard(unfold(edited(s, "repeat b1-b3"))[0]) == [72, 75, 72, 75]
    plain = part("trumpet-c", *NOTES)
    both = join(s, plain).score
    assert heard(both) == [72, 75, 72, 72] and [n for n, _ in rows(both)] == [3, 5]
    assert heard(join(plain, tail).score) == [72, 72, 75]
    assert heard(overlay(plain, s).score) == [72, 72, 72, 75]
    assert heard(edited(s, "copy b1", "paste b3")) == [72, 72]            # pasted at the sound it had
    assert apply_patch(plain, diff(plain, s)) == s and apply_patch(s, diff(plain, s), True) == plain


def test_info_and_views_tell_how_the_part_sounds(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=4, parts="trumpet-c,horn,piano")
    ops.edit(path, ["transposition trumpet Eb", "transposition trumpet/b3 off"])
    parts = ops.info(path)["parts"]
    assert parts[0]["transposition"] == ["b1 C4 sounds Eb4", "b3 C4 sounds C4"]
    assert parts[1]["transposition"] == ["b1 C4 sounds F3"] and "transposition" not in parts[2]
    s = part("trumpet-c", *NOTES, "transposition trumpet Eb")
    text, image = (views(s, (k,))[k]["parts"][0] for k in ("notation", "graphics"))
    assert text["notes"][0]["pitch"] == "C5" and image["notes"][0]["pitch"] == "A4" and image["keys"] == [{"bar": 1, "sharps": 3}]
    assert text["transposition"] == [{"address": "b1.1", "written": "C4", "sounding": "Eb4"}]


@pytest.mark.parametrize("command, second", [
    ("change instrument clarinet/b3 clarinet-a", ("clarinet-a", "Clarinet in A")),
    ("transposition clarinet/b3 A", ("clarinet-bb", "Clarinet in A")),
])
def test_musicxml_declares_each_instrument_of_a_part(tmp_path, command, second):
    s = part("clarinet-bb", *NOTES, command, "change instrument clarinet/b4 clarinet-bb")
    xml = to_musicxml(s)
    assert xml.count("<score-instrument ") == 2 and f"<instrument-name>{second[1]}</instrument-name>" in xml
    names = [line.split('"')[1] for line in xml.split("<instrument id=")[1:]]
    assert names == [f"clarinet-I{k}" for k in (1, 1, 2, 1)]                  # one bar each
    assert xml.count('<instrument-change id="clarinet-I2">') == xml.count('<instrument-change id="clarinet-I1">') == 1
    path = tmp_path / "a.musicxml"
    path.write_text(xml, encoding="utf-8")
    back, report = read_musicxml(path)
    assert report.lossless and heard(back) == heard(s) == [70, 69]
    assert [back.parts[0].instrument_at(b.start) for b in back.bars] == [s.parts[0].instrument_at(b.start) for b in s.bars]


def test_one_instrument_needs_no_name_on_its_notes():
    assert "<instrument " not in to_musicxml(part("trumpet-c", *NOTES, "transposition trumpet Eb"))


def test_concert_pitch_keeps_instrument_and_playback(tmp_path):
    from clefcore.formats.midi import to_midi
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.formats.musicxml_reader import read_musicxml

    s = edited(melody(), "change instrument violin clarinet-bb", "chord symbol b1.1 D")
    concert = edited(s, "change instrument violin concert")
    assert "C5" in show(concert, 1, 1)
    assert concert.parts[0].directions[0].value == "C"
    assert to_midi(s) == to_midi(concert)
    assert edited(concert, "change instrument violin concert") == concert
    path = tmp_path / "concert.musicxml"
    path.write_text(to_musicxml(concert), encoding="utf-8")
    assert "<transpose>" not in path.read_text(encoding="utf-8")
    restored, _ = read_musicxml(path)
    assert restored.parts[0].instrument == "clarinet-bb-concert"
    assert edited(concert, "change instrument violin clarinet-bb").parts == s.parts
    with pytest.raises(EditError):
        edited(s, "change instrument violin concert extra")


def again(tmp_path, s):
    _, out, _ = read_back(tmp_path, s)
    assert not errors(validate(out))
    return out


def test_a_transposition_that_changes_inside_a_bar(tmp_path):
    transpose = "<attributes><transpose><diatonic>-1</diatonic><chromatic>-2</chromatic></transpose></attributes>"
    note = lambda d: f"<note><pitch><step>C</step><octave>5</octave></pitch><duration>{d}</duration><voice>1</voice></note>"  # noqa: E731
    (tmp_path / "in.musicxml").write_text(
        '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Clarinet</part-name></score-part></part-list><part id="P1">'
        '<measure number="1"><attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>'
        f'{note(8)}{transpose}{note(8)}</measure><measure number="2">{note(16)}</measure></part></score-partwise>', encoding="utf-8")
    first, _ = read_musicxml(str(tmp_path / "in.musicxml"))
    second = again(tmp_path, first)
    sounds = lambda s: [h.pitch.midi + s.parts[0].transposition_at(e.onset)[1] for e in s.parts[0].events for h in e.heads]  # noqa: E731
    assert sounds(first) == sounds(second) == [72, 70, 70]
    assert [s.quarters(at) for s in (first, second) for at in {at for at, _ in (*s.parts[0].changes, *s.parts[0].transpositions)} if at] == [2, 2]
