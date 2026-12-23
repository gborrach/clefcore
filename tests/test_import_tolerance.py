"""Files as other programs write them: rounded tuplet lengths, pickups, printed bar numbers, cue
notes, chord symbols and slurs that end in another staff or voice."""
from __future__ import annotations

import re
from fractions import Fraction as Q

import pytest

from clefcore.review.compare import sounding_notes
from clefcore.editing.edit import apply_batch
from clefcore.formats.midi import read_midi, to_midi
from clefcore.score.model import new_score
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.pitch import MusicError, parse_key, parse_meter
from clefcore.editing.cleftext import show, show_marks
from clefcore.score.validate import errors, validate

HEAD = """<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1">
<part-name>Piano</part-name></score-part></part-list><part id="P1">"""
TAIL = "</part></score-partwise>"


def read(tmp_path, measures: str, name="a.musicxml"):
    path = tmp_path / name
    path.write_text(HEAD + measures + TAIL, encoding="utf-8")
    return read_musicxml(path)


def attrs(divisions=1, beats=4, staves=1):
    clefs = '<clef number="1"><sign>G</sign><line>2</line></clef>' + (
        '<clef number="2"><sign>F</sign><line>4</line></clef>' if staves == 2 else "")
    return (f"<attributes><divisions>{divisions}</divisions><key><fifths>0</fifths></key><time><beats>{beats}</beats>"
            f"<beat-type>4</beat-type></time>" + (f"<staves>{staves}</staves>" if staves > 1 else "")
            + clefs + "</attributes>")


def note(step, duration, type_, voice=1, staff=1, extra="", tmod="", notations=""):
    return (f"<note>{extra}<pitch><step>{step}</step><octave>5</octave></pitch><duration>{duration}</duration>"
            f"<voice>{voice}</voice><type>{type_}</type>{tmod}<staff>{staff}</staff>"
            + (f"<notations>{notations}</notations>" if notations else "") + "</note>")


TRIPLET = "<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>"


def test_rounded_triplet_lengths_are_read_as_written(tmp_path):
    # divisions 256 cannot hold a third of a quarter: exporters write 85, 85 and 86
    dotted_half = lambda step, voice: note(step, 768, "half", voice=voice).replace("</type>", "</type><dot/>")  # noqa: E731
    body = (attrs(256) + note("C", 85, "eighth", tmod=TRIPLET) + note("D", 85, "eighth", tmod=TRIPLET)
            + note("E", 86, "eighth", tmod=TRIPLET) + dotted_half("F", 1)
            + "<backup><duration>1024</duration></backup>"
            + note("C", 256, "quarter", voice=2) + dotted_half("D", 2))
    s, report = read(tmp_path, f'<measure number="1">{body}</measure>')
    assert not errors(validate(s))
    assert [s.quarters(e.duration) for e in s.parts[0].events if e.voice == 1] == [Q(1, 3)] * 3 + [Q(3)]
    # the second voice starts at the exact bar start, after a <backup> over rounded lengths
    assert [s.quarters(e.onset) for e in s.parts[0].events if e.voice == 2 and e.heads] == [0, 1]


def test_a_13_in_12_group_of_32nds_is_valid(tmp_path):
    tmod = "<time-modification><actual-notes>13</actual-notes><normal-notes>12</normal-notes></time-modification>"
    notes = "".join(note("C", 118 if k % 6 else 119, "32nd", tmod=tmod) for k in range(13))
    s, _ = read(tmp_path, f'<measure number="1">{attrs(1024, 2)}{notes}'
                          f'{note("D", 512, "eighth")}</measure>')
    assert not errors(validate(s))
    assert [(t.actual, t.normal, s.quarters(t.end - t.start)) for t in s.parts[0].tuplets] == [(13, 12, Q(3, 2))]
    assert "<actual-notes>13</actual-notes><normal-notes>12</normal-notes>" in to_musicxml(s)


def test_a_pickup_rest_is_written_with_its_value(tmp_path):
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",), pickup=Q(1))
    s = apply_batch(s, ["write b1 | 11: 1 C5 1"]).score
    xml = to_musicxml(s)
    pickup = xml[xml.index('<measure number="0"'):xml.index("</measure>")]
    assert '<rest measure="yes"/>' not in pickup and "<type>quarter</type>" in pickup
    path = tmp_path / "p.musicxml"
    path.write_text(xml, encoding="utf-8")
    again, _ = read_musicxml(path)
    assert [b.length for b in again.bars] == [b.length for b in s.bars] and show(again) == show(s)


def test_a_short_first_bar_printed_as_1_keeps_its_number(tmp_path):
    first = f'<measure number="1">{attrs(1)}{note("C", 1, "quarter")}</measure>'
    second = f'<measure number="2">{note("D", 4, "whole")}</measure>'
    s, _ = read(tmp_path, first + second)
    assert [b.number for b in s.bars] == [1, 2] and s.has_pickup
    assert not errors(validate(s))
    xml = to_musicxml(s)
    assert re.search(r'<measure number="1"[ >]', xml) and 'implicit="yes"' not in xml
    s = apply_batch(s, ["transpose b2 up M2"]).score
    assert "E5" in show(s).splitlines()[1]
    with pytest.raises(MusicError):
        apply_batch(s, ["add pickup 1/4"])
    with pytest.raises(MusicError):
        apply_batch(s, ["insert bars 1 before b1"])
    # a pickup marked implicit, or printed 0, is still bar 0
    s0, _ = read(tmp_path, first.replace('number="1"', 'number="1" implicit="yes"') + second, "b.musicxml")
    assert [b.number for b in s0.bars] == [0, 1]


def test_cue_notes_are_kept_and_not_played(tmp_path):
    body = (attrs(1) + note("C", 1, "quarter") + note("D", 1, "quarter", extra="<cue/>")
            + note("E", 2, "half", extra="<cue/>"))
    s, report = read(tmp_path, f'<measure number="1">{body}</measure>')
    assert "cue" not in report.not_represented and not errors(validate(s))
    assert [e.marks for e in s.parts[0].events] == [(), ("cue",), ("cue",)]
    assert [n[1] for n in sounding_notes(s, 0)] == [72]
    xml = to_musicxml(s)
    assert xml.count("<cue/>") == 2 and '<type size="cue">' in xml
    path = tmp_path / "m.mid"
    path.write_bytes(to_midi(s))
    assert sum(len(e.heads) for p in read_midi(path)[0].parts for e in p.events) == 1
    s = apply_batch(s, ["unmark b1.2 cue", "mark b1.1 cue"]).score
    assert [e.marks for e in s.parts[0].events] == [("cue",), (), ("cue",)]


def test_chord_symbols(tmp_path):
    s = new_score(parse_meter("4/4"), parse_key("F"), 2, ("piano",))
    s = apply_batch(s, ["write b1 | R1: 1 F4 1 | L1: 1 F2 1", "write b2 | R1: 1 G4 1 | L1: 1 C3 1",
                        "chord symbol b1.1 F", "chord symbol b1.3 Dm7", "chord symbol b2.1 Bb7/D", "chord symbol b2.3 N.C."]).score
    marks = show_marks(s)
    assert all(f"chord symbol {x}" in marks for x in ("R/b1.1 F", "R/b1.3 Dm7", "R/b2.1 Bb7/D", "R/b2.3 N.C."))
    s2 = apply_batch(s, ["chord symbol b1.1 Fmaj7"]).score                   # replaces the symbol there
    assert "chord symbol R/b1.1 Fmaj7" in show_marks(s2) and "chord symbol R/b1.1 F\n" not in show_marks(s2) + "\n"
    assert "chord symbol R/b1.1" not in show_marks(apply_batch(s, ["remove chord symbol b1.1"]).score)
    with pytest.raises(MusicError):
        apply_batch(s, ["chord symbol b1.1 H7"])
    path = tmp_path / "c.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    again, report = read_musicxml(path)
    assert report.lossless and show_marks(again) == marks
    # an added degree is read into the symbol: Dm7 with an added ninth becomes Dm7add9
    xml = path.read_text(encoding="utf-8").replace('<kind text="m7">minor-seventh</kind>',
                                   '<kind text="m7">minor-seventh</kind><degree><degree-value>9</degree-value>'
                                   '<degree-alter>0</degree-alter><degree-type>add</degree-type></degree>')
    path.write_text(xml, encoding="utf-8")
    again, report = read_musicxml(path)
    assert report.lossless and "chord symbol R/b1.3 Dm7add9" in show_marks(again)


def test_a_slur_can_end_in_another_staff_or_voice(tmp_path):
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano",))
    s = apply_batch(s, ["write b1 | R1: 1 C5 1/2; 3 D5 1/2 | L1: 1 C3 1/2; 3 G3 1/2",
                        "write b2 | R1: 1 E5 1 | L1: 1 C3 1", "slur R1/b1.1 L1/b1.3"]).score
    (slur,) = s.parts[0].spans
    assert slur.end_lane == (2, 1) and "slur R1/b1.1 L1/b1.3" in show_marks(s)
    path = tmp_path / "s.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    again, report = read_musicxml(path)
    assert report.lossless and show_marks(again) == show_marks(s)
    # rewriting the bar of its last note drops the slur instead of refusing the batch
    rewritten = apply_batch(s, ["write b1 | L1: 1 C3 1"]).score
    assert not rewritten.parts[0].spans
    # replaying the marks rebuilds it
    replay = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano",)),
                         ["write " + line for line in show(s).splitlines()] + show_marks(s).splitlines()).score
    assert show_marks(replay) == show_marks(s)


def test_rounded_lengths_kept_at_finer_divisions_and_normal_type(tmp_path):
    # a file converted from one with rounded lengths: 3347/10080 for a third of a quarter, and a
    # 13:12 group of 32nds written as 13 in the time of 6 16ths
    t = ("<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes>"
         "<normal-type>eighth</normal-type></time-modification>")
    q13 = ("<time-modification><actual-notes>13</actual-notes><normal-notes>6</normal-notes>"
           "<normal-type>16th</normal-type></time-modification>")
    body = (attrs(10080, 3) + note("C", 3347, "eighth", tmod=t) + note("D", 3347, "eighth", tmod=t)
            + note("E", 3386, "eighth", tmod=t)
            + "".join(note("F", 1162 if k % 4 else 1171, "32nd", tmod=q13) for k in range(13))
            + note("G", 5040, "eighth"))
    s, report = read(tmp_path, f'<measure number="1">{body}</measure>')
    assert not errors(validate(s))
    assert [s.quarters(e.duration) for e in s.parts[0].events][:3] == [Q(1, 3)] * 3
    assert [(t.actual, t.normal) for t in s.parts[0].tuplets] == [(13, 12)]
    assert any("read as written" in n for n in report.notes)


def test_a_slur_that_ends_and_restarts_on_one_note(tmp_path):
    stop_start = '<slur type="stop" number="1"/><slur type="start" number="1"/>'
    start_stop = '<slur type="start" number="1"/><slur type="stop" number="1"/>'   # the order some files use
    for name, both in (("a.musicxml", stop_start), ("b.musicxml", start_stop)):
        body = (attrs(1) + note("C", 1, "quarter", notations='<slur type="start" number="1"/>')
                + note("D", 1, "quarter", notations=both) + note("E", 1, "quarter")
                + note("F", 1, "quarter", notations='<slur type="stop" number="1"/>'))
        s, report = read(tmp_path, f'<measure number="1">{body}</measure>', name)
        assert [(s.quarters(x.start), s.quarters(x.end)) for x in s.parts[0].spans] == [(0, 1), (1, 3)] and report.lossless


def test_a_quarter_inside_an_eighth_triplet_with_normal_type(tmp_path):
    # 3:2 with normal-type eighth on a quarter means a quarter inside an eighth triplet
    t = ("<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes>"
         "<normal-type>eighth</normal-type></time-modification>")
    body = attrs(256, 1) + note("B", 170, "quarter", tmod=t) + note("E", 86, "eighth", tmod=t)
    s, _ = read(tmp_path, f'<measure number="1">{body}</measure>')
    assert not errors(validate(s))
    assert [s.quarters(e.duration) for e in s.parts[0].events] == [Q(2, 3), Q(1, 3)]


def piano_bar():
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano",))
    return apply_batch(s, ["write b1 | R1: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4 | R2: 1 G4 1 "
                           "| L1: 1 C3 1/4; 2 D3 1/4; 3 E3 1/4; 4 F3 1/4",
                           "write b2 | R1: 1 G5 1 | L1: 1 G3 1"]).score


def test_a_slur_from_the_lower_staff_up_survives_a_round_trip(tmp_path):
    # the writer lists staff 1 first, so this slur's stop comes before its start in the file
    s = apply_batch(piano_bar(), ["slur L1/b1.1 R1/b1.3"]).score
    path = tmp_path / "up.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    again, report = read_musicxml(path)
    assert show_marks(again) == show_marks(s) == "slur L1/b1.1 R1/b1.3" and report.lossless


def test_swapping_or_joining_voices_keeps_where_a_slur_ends():
    s = apply_batch(piano_bar(), ["slur R1/b1.1 L1/b1.3"]).score
    swapped = apply_batch(s, ["swap voices R1 R2 in b1"]).score
    assert [(x.staff, x.voice, x.end_lane) for x in swapped.parts[0].spans] == [(1, 2, (2, 1))]
    s = apply_batch(piano_bar(), ["write b1 | R2: 1 G4 1/4; 2 A4 1/4; 3 B4 1/4; 4 C5 1/4",
                                  "slur R2/b1.1 L1/b1.3"]).score
    joined = apply_batch(s, ["join voices R1 R2 in b1"]).score
    assert [(x.staff, x.voice, x.end_lane) for x in joined.parts[0].spans] == [(1, 1, (2, 1))]


def test_pasting_a_slur_between_staves_maps_both_ends():
    s = apply_batch(piano_bar(), ["slur R1/b1.1 L1/b1.3", "copy b1", "paste b2"]).score
    assert sorted((x.start, x.end_lane) for x in s.parts[0].spans) == [(0, (2, 1)), (4, (2, 1))]
    assert all(not x.end_voice for x in s.parts[0].spans)        # stored only where it differs


def test_deleting_a_pickup_printed_as_1_renumbers_from_1(tmp_path):
    bars = f'<measure number="1">{attrs(1)}{note("C", 1, "quarter")}</measure>' + "".join(
        f'<measure number="{n}">{note("D", 4, "whole")}</measure>' for n in (2, 3, 4))
    s, _ = read(tmp_path, bars)
    assert [b.number for b in apply_batch(s, ["delete bars b1"]).score.bars] == [1, 2, 3]
    assert [b.number for b in apply_batch(s, ["delete bars b1-b2"]).score.bars] == [1, 2]
    assert [b.number for b in apply_batch(s, ["delete bars b3"]).score.bars] == [1, 2, 3]


def test_a_tie_from_a_cue_note_has_no_half_tie():
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = apply_batch(s, ["write b1 | 11: 1 C5~ 1/2; 3 C5 1/2", "mark b1.1 cue"]).score
    xml = to_musicxml(s)
    assert "<tie " not in xml and xml.count("<tied ") == 2


def test_a_slur_on_an_inner_note_of_a_chord(tmp_path):
    # some exporters put a slur's stop on whichever note of the chord it was drawn to
    body = (attrs(1) + note("C", 2, "half", notations='<slur type="start" number="1"/>')
            + note("D", 2, "half") + note("F", 2, "half", extra="<chord />",
                                          notations='<slur type="stop" number="1"/>'))
    s, report = read(tmp_path, f'<measure number="1">{body}</measure>')
    assert [(x.start, x.end) for x in s.parts[0].spans] == [(0, 2)] and report.lossless


@pytest.mark.parametrize("name,key,steps,semitones,octave", [
    ("D Horn 1", "horn-d", -6, -10, 0), ("D Trumpet 2", "trumpet-d", 1, 2, 0),
    ("Bb (basso) Horn 3", "horn-bb-basso", -1, -2, -1),
    ("Bass Clarinet", "bass-clarinet", -1, -2, -1),
    ("Horn in F", "horn", -4, -7, 0),
])
def test_brass_transposition_preserves_written_and_sounding_pitch(tmp_path, name, key, steps, semitones, octave):
    xml = HEAD.replace("Piano", name) + f"""<measure number="1"><attributes><divisions>1</divisions>
        <key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time>
        <transpose><diatonic>{steps}</diatonic><chromatic>{semitones}</chromatic>
        <octave-change>{octave}</octave-change></transpose></attributes>
        <note><pitch><step>D</step><octave>5</octave></pitch><duration>4</duration></note></measure>""" + TAIL
    path = tmp_path / "written.musicxml"
    path.write_text(xml, encoding="utf-8")
    s, report = read_musicxml(path)
    assert not report.altered and s.parts[0].instrument == key
    assert s.parts[0].events[0].heads[0].pitch.name == "D5"
    assert sounding_notes(s, 0)[0][1] == 74 + semitones + 12 * octave
    text = to_musicxml(s)
    assert "<fifths>0</fifths>" in text
    path.write_text(text, encoding="utf-8")
    restored, _ = read_musicxml(path)
    assert sounding_notes(restored, 0) == sounding_notes(s, 0)
    assert to_midi(s) == to_midi(restored)


def test_absolute_onsets_across_pickup_and_irregular_measure(tmp_path):
    measures = (
        f'<measure number="0" implicit="yes">{attrs(1)}{note("C", 1, "quarter")}</measure>'
        f'<measure number="1">{note("D", 2, "half")}</measure>'
        f'<measure number="2">{note("E", 4, "whole")}</measure>'
    )
    score, _ = read(tmp_path, measures)
    path = tmp_path / "roundtrip.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    restored, _ = read_musicxml(path)
    for result in (score, restored):
        assert [result.quarters(b.start) for b in result.bars] == [0, 1, 3]
        assert [result.quarters(e.onset) for e in result.parts[0].events if e.heads] == [0, 1, 3]


def test_shorter_chord_member_keeps_its_own_sounding_duration(tmp_path):
    a = note("C", 4, "whole")
    b = note("E", 2, "half", extra="<chord/>")
    score, report = read(tmp_path, f'<measure number="1">{attrs()}{a}{b}</measure>')
    assert not errors(validate(score))
    assert sorted((h.pitch.name, score.quarters(e.duration))
                  for e in score.parts[0].events for h in e.heads) == [("C5", 4), ("E5", 2)]
    assert report.lossless
    path = tmp_path / "roundtrip.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    restored, _ = read_musicxml(path)
    assert sounding_notes(restored, 0) == sounding_notes(score, 0)


def test_longer_chord_member_still_has_an_explicit_diagnostic(tmp_path):
    a = note("C", 2, "half")
    b = note("E", 4, "whole", extra="<chord/>")
    score, report = read(tmp_path, f'<measure number="1">{attrs()}{a}{b}</measure>')
    assert any("different lengths" in item for item in report.altered)
    assert not errors(validate(score))


def test_inconsistent_short_tied_member_keeps_connected_notation(tmp_path):
    a = note("C", 4, "whole")
    b = note("E", 2, "half", extra="<chord/>").replace(
        "<voice>", '<tie type="start"/><voice>')
    target = note("E", 4, "whole").replace("<voice>", '<tie type="stop"/><voice>')
    score, report = read(tmp_path, f'<measure number="1">{attrs()}{a}{b}</measure>'
                         f'<measure number="2">{target}</measure>')
    assert any("different lengths" in item for item in report.altered)
    assert any(h.tie for e in score.parts[0].events for h in e.heads if h.pitch.name == "E5")
    assert not errors(validate(score))


def test_whole_decimals_are_read(tmp_path):
    bar = "<measure number=\"1\">" + attrs() + note("C", 2, "half") + "{}" + note("D", 2, "half") + "</measure>"
    mark = "<direction><direction-type><dynamics><p/></dynamics></direction-type><offset>{}</offset></direction>"
    plain, decimal = bar.format(mark.format("-1")), bar.format(mark.format("-0.9"))
    decimal = decimal.replace("<duration>2<", "<duration>2.0<").replace("<divisions>1<", "<divisions>1.0<")
    assert decimal.count(".0<") == 3
    assert read(tmp_path, decimal)[0] == read(tmp_path, plain)[0]


@pytest.mark.parametrize("old, new, message", [
    ("<duration>2<", "<duration>2.5<", "a <duration> of 2.5 is not a whole number"),
    ("<duration>2<", "<duration>x<", "cannot read a value as MusicXML"),
])
def test_a_length_that_cannot_be_read_is_refused(tmp_path, old, new, message):
    text = "<measure number=\"1\">" + attrs() + note("C", 2, "half") + note("D", 2, "half") + "</measure>"
    with pytest.raises(MusicError, match=message):
        read(tmp_path, text.replace(old, new))
