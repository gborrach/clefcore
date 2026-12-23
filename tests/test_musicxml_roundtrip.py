"""MusicXML written by clefcore reads back as the same music, and what a score cannot hold is reported."""
from __future__ import annotations

from clefcore.editing.edit import apply_batch, same_music
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.model import new_score
from clefcore.score.pitch import Key, parse_key, parse_meter


def _again(tmp_path, score):
    path = tmp_path / "again.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    return read_musicxml(path)


def _score(instruments=("piano",), lines=(), key="C", bars=2):
    score = new_score(parse_meter("4/4"), parse_key(key), bars=bars, instruments=instruments)
    return apply_batch(score, list(lines)).score


def test_spans_with_the_same_start_keep_their_order(tmp_path):
    score = _score(lines=["write b1 | R1: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4",
                          "cresc R/b1.1 b1.3", "cresc R/b1.1 b1.2", "slur R1/b1.1 b1.4", "slur R1/b1.1 b1.2"])
    again, _ = _again(tmp_path, score)
    assert same_music(score, again)


def test_nested_part_groups_keep_their_order(tmp_path):
    score = _score(("violin", "viola", "cello"), ["group violin cello bracket", "group viola cello square"])
    again, _ = _again(tmp_path, score)
    assert again.groups == score.groups and same_music(score, again)


def test_voice_numbers_of_each_staff_are_kept(tmp_path):
    score = _score(lines=["write b1 | L1: 1 C3 1 | L3: 1 G2 1/2; 3 r 1/2"])
    again, _ = _again(tmp_path, score)
    assert {(e.staff, e.voice) for e in again.parts[0].events if e.heads} == {(2, 1), (2, 3)}
    assert same_music(score, again)


def test_shared_voice_numbers_still_start_at_one(tmp_path):
    xml = ('<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Piano'
           '</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions>'
           '<key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><staves>2</staves>'
           '<clef number="1"><sign>G</sign><line>2</line></clef><clef number="2"><sign>F</sign><line>4</line></clef>'
           '</attributes><note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><voice>1</voice>'
           '<type>whole</type><staff>1</staff></note><backup><duration>4</duration></backup><note><pitch><step>C'
           '</step><octave>3</octave></pitch><duration>4</duration><voice>2</voice><type>whole</type><staff>2</staff>'
           '</note></measure></part></score-partwise>')
    path = tmp_path / "shared.musicxml"
    path.write_text(xml, encoding="utf-8")
    score, _ = read_musicxml(path)
    assert {(e.staff, e.voice) for e in score.parts[0].events} == {(1, 1), (2, 1)}


def test_one_key_a_bar_and_no_clef_after_the_end(tmp_path):
    score = _score()
    xml = to_musicxml(score)
    xml = xml.replace("</note>", "</note><attributes><key><fifths>3</fifths></key></attributes>", 1)
    end = xml.rindex("</measure>")
    xml = xml[:end] + '<attributes><clef><sign>F</sign><line>4</line></clef></attributes>' + xml[end:]
    path = tmp_path / "keys.musicxml"
    path.write_text(xml, encoding="utf-8")
    read, report = read_musicxml(path)
    assert read.keys == (*score.keys, (1, Key(3)))
    assert "a key change inside bar 1 is written at the start of the next bar" in report.altered
    assert any("clef change at the very end" in n for n in report.notes)
    assert all(at < read.end for at, _, _ in read.parts[0].clefs)


def test_keys_are_concert_when_every_part_transposes(tmp_path):
    score = _score(("clarinet-bb",), key="F")
    again, report = _again(tmp_path, score)
    assert again.keys == score.keys and same_music(score, again)
    assert "every part transposes; keys are read from the first part" in report.notes


def test_instruments_are_read_back_as_written(tmp_path):
    score = _score(("staff",), ['rename instrument staff "Trumpet in D"', "write b1 | R1: 1 C5 1"])
    again, report = _again(tmp_path, score)
    assert again.parts[0].instrument == "staff" and same_music(score, again)


def test_a_transposition_no_instrument_has_is_kept(tmp_path):
    xml = ('<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Trumpet in E'
           '</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions>'
           '<key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign>'
           '<line>2</line></clef><transpose><diatonic>2</diatonic><chromatic>4</chromatic></transpose></attributes>'
           '<note><pitch><step>A</step><alter>-1</alter><octave>4</octave></pitch><duration>4</duration>'
           '<type>whole</type></note></measure></part></score-partwise>')
    path = tmp_path / "e.musicxml"
    path.write_text(xml, encoding="utf-8")
    score, report = read_musicxml(path)
    part = score.parts[0]
    assert part.instrument == "trumpet-c" and part.transpositions == ((0, (2, 4)),)
    assert part.events[0].heads[0].pitch.name == "Ab4" and report.lossless       # as written


def test_voice_one_is_always_there(tmp_path):
    """Another voice may be written alone: voice 1 of its staff is then filled with rests."""
    score = _score(lines=["write b1 | L3: 1 G2 1/2; 3 r 1/2"])
    lane = [e for e in score.parts[0].events if (e.staff, e.voice) == (2, 1)]
    assert lane and all(not e.heads and not e.hidden for e in lane)
    assert sum(e.duration for e in lane if score.bar_of(e.onset) == 0) == score.bars[0].length
    xml = ('<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Flute'
           '</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions>'
           '<key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign>'
           '<line>2</line></clef></attributes><note><pitch><step>C</step><octave>5</octave></pitch><duration>4'
           '</duration><voice>3</voice><type>whole</type></note></measure></part></score-partwise>')
    path = tmp_path / "v3.musicxml"
    path.write_text(xml, encoding="utf-8")
    read, _ = read_musicxml(path)
    assert [(e.voice, bool(e.heads)) for e in read.parts[0].events] == [(1, True)]


def test_notes_with_and_without_notations_keep_ties_and_cues(tmp_path):
    xml = """<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Piano</part-name>
    </score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions>
    <time><beats>4</beats><beat-type>4</beat-type></time></attributes>
    <note><cue/><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><tie type="start"/><type>quarter</type></note>
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><tie type="stop"/><type>quarter</type>
    <notations><tied type="stop"/></notations><notations><fermata/></notations></note>
    <note><rest/><duration>2</duration><type>half</type></note></measure></part></score-partwise>"""
    path = tmp_path / "notations.musicxml"
    path.write_text(xml, encoding="utf-8")
    score, _ = read_musicxml(path)
    notes = [event for event in score.parts[0].events if event.heads]
    assert notes[0].heads[0].tie
    assert "cue" in notes[0].marks
    assert "fermata" in notes[1].marks


def test_layout_break_in_later_part_survives_import(tmp_path):
    xml = """<score-partwise version="4.0"><part-list>
    <score-part id="P1"><part-name>Violin</part-name></score-part>
    <score-part id="P2"><part-name>Flute</part-name></score-part></part-list>
    <part id="P1"><measure number="1"><attributes><divisions>1</divisions>
    <time><beats>4</beats><beat-type>4</beat-type></time></attributes>
    <note><rest measure="yes"/><duration>4</duration></note></measure>
    <measure number="2"><note><rest measure="yes"/><duration>4</duration></note></measure></part>
    <part id="P2"><measure number="1"><attributes><divisions>1</divisions>
    <time><beats>4</beats><beat-type>4</beat-type></time></attributes>
    <note><rest measure="yes"/><duration>4</duration></note></measure>
    <measure number="2"><print new-system="yes" new-page="yes"/>
    <note><rest measure="yes"/><duration>4</duration></note></measure></part></score-partwise>"""
    path = tmp_path / "layout.musicxml"
    path.write_text(xml, encoding="utf-8")
    score, _ = read_musicxml(path)
    assert score.bars[1].system_break and score.bars[1].page_break


def test_other_dynamics_follow_bars_without_changing_velocity(tmp_path):
    from clefcore.formats.midi import to_midi

    base = _score(lines=["write b2 | R1: 1 C5 1", "dyn R/b2.1 p"])
    path = tmp_path / "marks.musicxml"
    path.write_text(to_musicxml(base).replace("<p/>", "<other-dynamics>sempre </other-dynamics><p/>"
                                              "<other-dynamics> &amp; dolce</other-dynamics><other-dynamics/>"), encoding="utf-8")
    score, _ = read_musicxml(path)
    assert to_midi(score) == to_midi(base)
    moved = apply_batch(score, ["insert bars 1 before b2"]).score
    again, _ = _again(tmp_path, moved)
    assert [(d.kind, d.value, d.staff, d.at) for d in again.parts[0].directions if d.kind != "kept"] == [
        (kind, value, 1, again.bars[2].start) for kind, value in
        [("other-dynamics", "sempre "), ("dynamic", "p"), ("other-dynamics", " & dolce")]]
    left = apply_batch(again, ["remove dyn R/b3.1"]).score.parts[0].directions
    assert [d.kind for d in left] == ["kept"]             # the empty <other-dynamics/>, without the others


def test_directions_at_bar_boundaries_are_written_once():
    from dataclasses import replace
    from xml.etree import ElementTree as ET
    from clefcore.score.model import Direction

    score = _score(bars=3)
    part = score.parts[0]
    marks = (Direction(1, "text", 1, score.end, "end"),
             Direction(2, "text", 1, score.bars[1].start, "middle"),
             Direction(3, "text", 1, 0, "start"))
    xml = ET.fromstring(to_musicxml(score.with_part(replace(part, directions=marks))))
    assert [[w.text for w in bar.findall(".//words")] for bar in xml.findall("part/measure")] == [
        ["start"], ["middle"], ["end"]]
