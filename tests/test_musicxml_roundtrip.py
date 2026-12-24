"""MusicXML written by clefcore reads back as the same music, and what a score cannot hold is reported."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from clefcore.editing.edit import apply_batch, same_music
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.pitch import Key, parse_key, parse_meter
from clefcore.editing.cleftext import show_marks
from clefcore.score.model import event_id, id_text, new_score
from clefcore.history.project import Project
from clefcore.interface import ops

from helpers import empty, piece, read_back, score_of, song


def _again(tmp_path, score):
    path = tmp_path / "again.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    return read_musicxml(path)


def _score(instruments=("piano",), lines=(), key="C", bars=2):
    score = empty(key=key, bars=bars, parts=instruments)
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


def test_musicxml_carries_lyrics_groups_repeats_and_jumps():
    music21 = pytest.importorskip("music21")
    sc = music21.converter.parse(to_musicxml(song()), format="musicxml")
    soprano = sc.parts[0]
    lyrics = [(n.lyrics[0].text, n.lyrics[0].syllabic) for n in soprano.recurse().notes if n.lyrics]
    assert lyrics[:4] == [("Hap", "begin"), ("py", "end"), ("birth", "begin"), ("day", "end")]
    kinds = {type(x).__name__ for x in soprano.recurse()}
    assert {"Repeat", "RepeatBracket", "Segno", "Fine", "DaCapoAlFine"} <= kinds
    assert any(type(x).__name__ == "StaffGroup" for x in sc.recurse())


def test_export_then_import_is_lossless(tmp_path):
    from clefcore.formats.musicxml_reader import read_musicxml
    from clefcore.editing.cleftext import show, show_marks
    for s in (piece(), song()):
        path = tmp_path / "x.musicxml"
        path.write_text(to_musicxml(s), encoding="utf-8")
        again, report = read_musicxml(path)
        assert report.lossless and show(again) == show(s) and show_marks(again) == show_marks(s)
        assert dict(again.meta) == dict(s.meta) and again.keys == s.keys and again.meters == s.meters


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


def test_an_elision_keeps_the_syllabic_of_its_last_part(tmp_path):
    s = score_of("write b1 | 11: 1 C5 1/2; 3 D5 1/2", 'lyrics b1.1 "Sun‿a- men"', bars=1, parts=("voice",))
    again = read_back(tmp_path, s)[1]
    assert show_marks(again) == show_marks(s) == 'lyrics 11/b1.1 "Sun‿a- men"'
