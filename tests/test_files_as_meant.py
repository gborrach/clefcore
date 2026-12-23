"""What a MusicXML file means where the obvious reading of it is wrong: places, voices, ends of lines."""
from __future__ import annotations

from fractions import Fraction as Q

import pytest

from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.validate import errors, validate

STAFF = "<clef><sign>G</sign><line>2</line></clef>"
PIANO = "<staves>2</staves><clef number='1'><sign>G</sign><line>2</line></clef><clef number='2'><sign>F</sign><line>4</line></clef>"


def note(step, duration, voice=1, staff=None, octave=5, extra="", inside=""):
    return (f"<note>{inside}<pitch><step>{step}</step><octave>{octave}</octave></pitch><duration>{duration}</duration>"
            + (f"<voice>{voice}</voice>" if voice else "") + (f"<staff>{staff}</staff>" if staff else "") + extra + "</note>")


def back(duration):
    return f"<backup><duration>{duration}</duration></backup>"


def forward(duration):
    return f"<forward><duration>{duration}</duration></forward>"


def direction(body, staff=1, rest=""):
    return f"<direction><direction-type>{body}</direction-type>{rest}<staff>{staff}</staff></direction>"


def read(tmp_path, *bars, divisions=4, clefs=STAFF, software=""):
    made = f"<identification><encoding><software>{software}</software></encoding></identification>" if software else ""
    first = (f"<attributes><divisions>{divisions}</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type>"
             f"</time>{clefs}</attributes>")
    body = "".join(f'<measure number="{i + 1}">{first if not i else ""}{b}</measure>' for i, b in enumerate(bars))
    path = tmp_path / "a.musicxml"
    path.write_text(f"<score-partwise version='4.0'>{made}<part-list><score-part id='P1'><part-name>Piano</part-name></score-part></part-list>"
                    f"<part id='P1'>{body}</part></score-partwise>", encoding="utf-8")
    score, report = read_musicxml(path)
    assert not errors(validate(score)), errors(validate(score))
    path.write_text(to_musicxml(score), encoding="utf-8")
    again = read_musicxml(path)[0]
    assert [n for n in notes(again)] == notes(score) and spans(again) == spans(score)
    return score, report


def notes(score):
    return [(e.staff, e.voice, score.quarters(e.onset), score.quarters(e.duration), "+".join(str(h.pitch) for h in e.heads))
            for e in score.parts[0].events if e.heads]


def rests(score):
    return [(e.voice, score.quarters(e.onset), e.hidden) for e in score.parts[0].events if e.is_rest]


def spans(score):
    return [(s.kind, s.staff, score.quarters(s.start), score.quarters(s.end)) for s in score.parts[0].spans]


def test_a_gap_in_the_first_voice_prints_nothing(tmp_path):
    score, _ = read(tmp_path, note("C", 4) + forward(8) + note("D", 4), "<note><rest/><duration>4</duration></note>" + note("C", 12))
    assert rests(score) == [(1, 1, True), (1, 2, True), (1, 4, False)]


@pytest.mark.parametrize("software, sound, at", [("", "", 2), ("Finale 2014", "", 2), ("", ' sound="yes"', 3), ("MuseScore 4.5.2", "", 3)])
def test_an_offset_moves_a_tempo_only_when_the_file_says_so(tmp_path, software, sound, at):
    mark = ("<direction><direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>90</per-minute></metronome></direction-type>"
            f"<offset{sound}>4</offset><sound tempo='90'/></direction>")
    score, _ = read(tmp_path, note("C", 8) + mark + note("D", 8), software=software)
    assert [(score.quarters(t.at), t.bpm) for t in score.tempos] == [(at, 90)]


def test_a_metronome_mark_joins_the_words_at_its_place(tmp_path):
    words = "<direction><direction-type><words>Adagio</words></direction-type><sound tempo='72'/></direction>"
    mark = "<direction><direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>60</per-minute></metronome></direction-type><offset>3</offset></direction>"
    score, _ = read(tmp_path, words + mark + note("C", 16))
    assert [(t.bpm, t.text, t.playback_only) for t in score.tempos] == [(60, "Adagio", False)]


@pytest.mark.parametrize("start, stop, kind", [
    ("<pedal type='start' line='yes'/>", "<pedal type='stop' line='yes'/>", "pedal"),
    ("<octave-shift type='down' size='8' number='1'/>", "<octave-shift type='stop' size='8' number='1'/>", "8va"),
    ("<words>rit.</words></direction-type><direction-type><dashes type='start' number='1'/>", "<dashes type='stop' number='1'/>", "rit"),
    ("<wedge type='crescendo' number='1'/>", "<wedge type='stop' number='1'/>", "cresc")])
def test_a_line_can_end_before_it_starts_in_the_file_and_on_the_other_staff(tmp_path, start, stop, kind):
    score, report = read(tmp_path, note("C", 8, 1, 1) + direction(stop) + note("D", 8, 1, 1) + back(16)
                         + direction(start) + note("C", 16, 5, 2, 3), clefs=PIANO)
    assert spans(score) == [(kind, 1, 0, 2)] and report.lossless
    score, report = read(tmp_path, direction(start) + note("C", 16, 1, 1) + back(16) + note("C", 8, 5, 2, 3)
                         + direction(stop, 2) + note("D", 8, 5, 2, 3), clefs=PIANO)
    assert spans(score) == [(kind, 1, 0, 2)] and report.lossless


def test_two_dashed_lines_can_have_one_number(tmp_path):
    def line(words):
        return direction(f"<words>{words}</words></direction-type><direction-type><dashes type='start' number='1'/>")
    stop = direction("<dashes type='stop' number='1'/>")
    score, report = read(tmp_path, line("rit.") + note("C", 4) + line("cresc.") + note("C", 4) + stop + note("C", 4) + stop + note("C", 4))
    assert sorted(spans(score)) == [("cresc", 1, 1, 2), ("rit", 1, 0, 3)] and report.lossless


def test_a_pedal_pressed_again_ends_the_one_before(tmp_path):
    down = direction("<pedal type='start' line='no' sign='yes'/>")
    score, _ = read(tmp_path, down + note("C", 8) + down + note("C", 8) + direction("<pedal type='stop' line='no' sign='yes'/>"))
    assert spans(score) == [("pedal", 1, 0, 2), ("pedal", 1, 2, 4)]
    assert [dict(s.look).get("line") for s in score.parts[0].spans] == ["sign", "signs"]


def test_a_voice_beyond_four_takes_the_place_of_a_silent_one(tmp_path):
    bars = [note("C", 16, 1) + back(16) + note("A", 16, v, octave=4) for v in (2, 3, 4)]
    score, report = read(tmp_path, *bars, note("C", 16, 4) + back(16) + note("A", 16, 5, octave=3))
    assert [n[4] for n in notes(score) if n[2] == 12] == ["A3", "C5"] and report.lossless
    full = "".join(note(p, 16, v) + back(16) for v, p in enumerate("CDEFG", 1))
    assert any("more than four voices on staff 1" in x for x in read(tmp_path, full)[1].altered)


def test_notes_without_a_voice_that_overlap_are_two_voices(tmp_path):
    score, report = read(tmp_path, note("E", 16, None) + back(16) + note("C", 8, None) + note("D", 8, None))
    assert notes(score) == [(1, 1, 0, 4, "E5"), (1, 2, 0, 2, "C5"), (1, 2, 2, 2, "D5")] and report.lossless


def test_a_backup_can_lead_a_little_past_the_bar(tmp_path):
    score, report = read(tmp_path, note("C", 16), note("C", 16) + back(17) + note("E", 16, 2))
    assert notes(score)[-1] == (1, 2, 4, 4, "E5") and any("moved to its start" in x for x in report.notes)


def test_a_backup_into_the_bar_before_is_a_place_there(tmp_path):
    score, _ = read(tmp_path, note("C", 16) + back(16) + note("E", 8, 2), note("C", 16) + back(20) + note("G", 4, 2) + note("A", 16, 2))
    assert (1, 2, 3, 1, "G5") in notes(score)


def test_a_part_of_a_division_is_read(tmp_path):
    score, _ = read(tmp_path, note("C", "1.5") + note("D", "0.5") + direction("<dynamics><f/></dynamics>", rest="<offset>0.5</offset>")
                    + note("E", 2), divisions=1)
    assert [n[2:4] for n in notes(score)] == [(0, Q(3, 2)), (Q(3, 2), Q(1, 2)), (2, 2)]
    assert score.quarters(score.parts[0].directions[0].at) == Q(5, 2)


def test_a_second_staff_that_the_file_does_not_declare(tmp_path):
    score, report = read(tmp_path, note("C", 16, 1, 1) + back(16) + note("C", 16, 1, 2, 3))
    assert score.parts[0].staves == 2 and [n[4] for n in notes(score)] == ["C5", "C3"] and report.lossless


def test_a_key_and_a_meter_after_the_last_note_belong_to_the_next_bar(tmp_path):
    late = "<attributes><key><fifths>3</fifths></key><time><beats>2</beats><beat-type>4</beat-type></time></attributes>"
    score, report = read(tmp_path, note("C", 16) + late, note("C", 8))
    assert [(i, k.fifths) for i, k in score.keys] == [(0, 0), (1, 3)]
    assert [(i, m.text, m.hidden) for i, m in score.meters] == [(0, "4/4", False), (1, "2/4", False)] and report.lossless
    assert any("very end" in x for x in read(tmp_path, note("C", 16) + late)[1].notes)


def test_a_key_inside_a_bar_goes_to_a_bar_line_and_is_reported(tmp_path):
    def key(fifths):
        return f"<attributes><key><fifths>{fifths}</fifths></key></attributes>"
    score, report = read(tmp_path, note("C", 16), note("C", 8) + key(2) + note("D", 8))
    assert [(i, k.fifths) for i, k in score.keys] == [(0, 0), (1, 2)] and not report.lossless
    score, report = read(tmp_path, note("C", 8) + key(2) + note("D", 8), key(1) + note("C", 16))
    assert [(i, k.fifths) for i, k in score.keys] == [(0, 0), (1, 1)]


def test_a_sign_between_the_notes_of_a_chord_belongs_to_the_chord(tmp_path):
    score, _ = read(tmp_path, note("C", 8) + direction("<dynamics><f/></dynamics>") + note("E", 8, inside="<chord/>") + note("D", 8))
    assert [d.at for d in score.parts[0].directions] == [0]


def test_a_note_without_a_length_is_reported(tmp_path):
    score, report = read(tmp_path, note("C", 0) + note("D", 16))
    assert [n[4] for n in notes(score)] == ["D5"] and report.altered == ["a note without a length in bar 1 is dropped"]
