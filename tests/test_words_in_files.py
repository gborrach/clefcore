"""Texts, verses, chord symbols and figures of MusicXML files that programs write in their own ways, and tablature."""
from __future__ import annotations

import pytest

from clefcore.editing.edit import apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.review.views import views
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate


def note(step, duration=4, extra="", inside="", staff="", octave=5):
    return (f"<note>{inside}<pitch><step>{step}</step><octave>{octave}</octave></pitch><duration>{duration}</duration><voice>1</voice>"
            f"{staff}{extra}</note>").replace("<duration>0</duration>", "")


def lyric(text, number=""):
    return f"<lyric{number}><syllabic>single</syllabic><text>{text}</text></lyric>"


def read(tmp_path, body, head="", attributes=""):
    path = tmp_path / "a.musicxml"
    path.write_text(f"<score-partwise>{head}<part-list><score-part id='P1'><part-name>Guitar</part-name></score-part></part-list><part id='P1'>"
                    "<measure number='1'><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>"
                    f"{attributes}</attributes>{body}</measure></part></score-partwise>", encoding="utf-8")
    score, report = read_musicxml(path)
    assert not errors(validate(score)), errors(validate(score))
    path.write_text(to_musicxml(score), encoding="utf-8")
    assert not errors(validate(read_musicxml(path)[0]))
    return score, report


def credit(text, more, page="1"):
    return f"<credit page='{page}'><credit-words {more}>{text}</credit-words></credit>"


def test_a_title_that_the_file_does_not_name(tmp_path):
    texts = (credit("Score", "font-size='12'") + credit("In C major", "font-size='14' justify='center' default-y='90'")
             + credit("Prelude", "font-size='24' justify='center' default-y='100'") + credit("© 2004 Someone", "justify='right'")
             + credit("J. S. Bach", "font-size='12' justify='right'") + credit("Later", "font-size='30' justify='center'", "2"))
    score, report = read(tmp_path, note("C"), texts)
    assert (score.meta_value("title"), score.meta_value("composer")) == ("Prelude", "J. S. Bach")
    assert any("taken from the texts of the first page" in x for x in report.notes)
    score, report = read(tmp_path, note("C"), "<movement-title>Air</movement-title>" + texts)
    assert (score.meta_value("title"), score.meta_value("composer")) == ("Air", "") and not any("first page" in x for x in report.notes)


@pytest.mark.parametrize("numbers, verses, lost", [
    ((" number='part1verse2'", " number='part1verse1'"), (2, 1), {}), ((" number='1'", " number='chorus'"), (1, 2), {"verse named chorus": [1]}),
    ((" number='chorus'", " number='1'"), (2, 1), {"verse named chorus": [1]}), ((" name='refrain'", ""), (2, 1), {"verse named refrain": [1]})])
def test_verses_with_names(tmp_path, numbers, verses, lost):
    score, report = read(tmp_path, note("C", 2, lyric("one", numbers[0])) + note("D", 2, lyric("two", numbers[1])))
    assert tuple(e.lyrics[0].verse for e in score.parts[0].events) == verses and report.not_represented == lost


def test_each_note_of_a_chord_can_have_a_verse(tmp_path):
    score, report = read(tmp_path, note("C", 4, lyric("one", " number='1'")) + note("E", 4, lyric("two", " number='2'"), "<chord/>"))
    assert [(x.verse, x.text) for x in score.parts[0].events[0].lyrics] == [(1, "one"), (2, "two")] and report.lossless


def test_grace_notes_that_the_score_cannot_hold_do_not_stop_the_import(tmp_path):
    score, report = read(tmp_path, note("D", 0, lyric("la"), "<grace/>") + "<note><grace/><rest/><voice>1</voice></note>" + note("C"))
    assert len(score.parts[0].events) == 2 and set(report.not_represented) == {"lyric on a grace note", "rest as a grace note"}


@pytest.mark.parametrize("chromatic, steps", [(-2, -1), (-3, -2), (-7, -4), (-9, -5), (-14, -8), (3, 2)])
def test_a_transposition_without_its_steps(tmp_path, chromatic, steps):
    score, _ = read(tmp_path, note("C"), attributes=f"<transpose><chromatic>{chromatic}</chromatic></transpose>")
    assert score.parts[0].transposition_at(0) == (steps, chromatic) and views(score, ("notation",))


def test_transpositions_that_differ_between_the_staves_are_reported(tmp_path):
    both = ("<staves>2</staves><transpose number='1'><diatonic>0</diatonic><chromatic>0</chromatic></transpose>"
            "<transpose number='2'><diatonic>0</diatonic><chromatic>0</chromatic><octave-change>-1</octave-change></transpose>")
    assert "transposition of one staff" in read(tmp_path, note("C"), attributes=both)[1].not_represented


def test_a_key_that_is_neither_major_nor_minor_is_reported(tmp_path):
    assert read(tmp_path, note("C"), attributes="<key><fifths>1</fifths><mode>none</mode></key>")[1].not_represented == {"mode none": [1]}


TAB = ("<staves>2</staves><clef number='1'><sign>G</sign><line>2</line><clef-octave-change>-1</clef-octave-change></clef>"
       "<clef number='2'><sign>TAB</sign><line>5</line></clef>")


def test_a_tablature_of_the_same_notes_is_left_out(tmp_path):
    def staff(n, step="E"):
        return note(step, 4, staff=f"<staff>{n}</staff>", octave=3)
    back = "<backup><duration>4</duration></backup>"
    dynamic = "<direction><direction-type><dynamics><{}/></dynamics></direction-type><staff>{}</staff></direction>"
    score, report = read(tmp_path, dynamic.format("p", 1) + staff(1) + back + dynamic.format("p", 2) + staff(2),
                         attributes=TAB + "<staff-details number='2'><staff-lines>6</staff-lines><capo>2</capo></staff-details>")
    assert score.parts[0].staves == 1 and len(score.parts[0].directions) == 1 and score.parts[0].instrument == "guitar"
    assert len(views(score, ("playback",))["playback"]["parts"][0]["notes"]) == 1 and any("tablature" in x for x in report.notes)
    score, _ = read(tmp_path, staff(1) + back + staff(2, "G"), attributes=TAB)
    assert score.parts[0].staves == 2


def harmony(kind, step="<root-step>E</root-step>"):
    return f"<harmony><root>{step}</root>{kind}</harmony>"


@pytest.mark.parametrize("kind, value, spelling, lost", [
    ('<kind text="7alt">none</kind>', "E", "7alt", ["harmony kind 7alt"]), ('<kind text="7alt"></kind>', "E", "7alt", ["harmony kind 7alt"]),
    ('<kind text="m7"></kind>', "Em7", "", []), ('<kind text="N.C.">none</kind>', "N.C.", "", []), ("<kind>none</kind>", "N.C.", "", [])])
def test_a_chord_that_the_format_has_no_kind_for(tmp_path, kind, value, spelling, lost):
    score, report = read(tmp_path, harmony(kind) + note("C"))
    chord = score.parts[0].directions[0]
    assert (chord.value, dict(chord.look).get("spelling", "")) == (value, spelling) and list(report.not_represented) == lost


def test_an_accidental_alone_is_a_figure(tmp_path):
    figures = "<figured-bass><figure><figure-number>6</figure-number></figure><figure><prefix>sharp</prefix></figure></figured-bass>"
    score, report = read(tmp_path, figures + note("C"))
    assert score.parts[0].directions[0].value == "6 #" and report.lossless
    assert "<figure><prefix>sharp</prefix></figure>" in to_musicxml(score)
    made = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 1, ("cello",)), ["figured-bass b1.1 #"]).score
    assert made.parts[0].directions[0].value == "#"


def test_allargando_is_played(tmp_path):
    def mark(body):
        return f"<direction><direction-type>{body}</direction-type></direction>"
    score, _ = read(tmp_path, mark("<words>allarg.</words></direction-type><direction-type><dashes type='start' number='1'/>")
                    + note("C") + mark("<dashes type='stop' number='1'/>"))
    line, = score.parts[0].spans
    assert (line.kind, line.text) == ("rall", "allarg.")
