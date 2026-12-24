"""Repairs for files that could not be read as valid scores (music21's corpus):
Finale's invisible playback notes, a rest that pads a full bar, lengths that cannot be written,
and slurs left without their notes."""
from __future__ import annotations

import re
from fractions import Fraction as Q

import pytest

from clefcore import ClefcoreError, Project
from clefcore.editing.cleftext import show, show_marks
from clefcore.editing.edit import apply_batch, same_music
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.look import drawn_staff
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate

HEAD = """<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1">
<part-name>Violin</part-name></score-part></part-list><part id="P1">"""
TAIL = "</part></score-partwise>"


def attrs(divisions):
    return (f"<attributes><divisions>{divisions}</divisions><key><fifths>0</fifths></key><time><beats>4</beats>"
            "<beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>")


def note(step, duration, type_=None, voice=1, invisible=False, notations=""):
    head = '<note print-object="no">' if invisible else "<note>"
    return (f"{head}<pitch><step>{step}</step><octave>5</octave></pitch><duration>{duration}</duration>"
            f"<voice>{voice}</voice>" + (f"<type>{type_}</type>" if type_ else "")
            + (f"<notations>{notations}</notations>" if notations else "") + "</note>")


def rest(duration, type_=None, voice=1, notations=""):
    return (f"<note><rest/><duration>{duration}</duration><voice>{voice}</voice>"
            + (f"<type>{type_}</type>" if type_ else "")
            + (f"<notations>{notations}</notations>" if notations else "") + "</note>")


def read(tmp_path, *measures):
    path = tmp_path / "a.musicxml"
    path.write_text(HEAD + "".join(f'<measure number="{k + 1}">{m}</measure>' for k, m in enumerate(measures)) + TAIL, encoding="utf-8")
    s, report = read_musicxml(path)
    assert not errors(validate(s)), errors(validate(s))
    return s, report


def test_invisible_notes_without_a_value_are_left_out_and_their_time_passes(tmp_path):
    # Finale writes the notes of a trill as invisible notes without <type>, for playback
    s, report = read(tmp_path, attrs(4) + note("C", 3, invisible=True) + note("D", 5, invisible=True)
                     + note("E", 8, "half"))
    assert [(e.onset, e.duration) for e in s.parts[0].events if e.heads] == [(2, 2)]
    assert any("playback notes" in n for n in report.notes)


def test_a_rest_that_pads_a_full_bar_is_dropped(tmp_path):
    full = attrs(1) + "".join(note(x, 1, "quarter") for x in "CDEF")
    s, report = read(tmp_path, full + rest(1), "".join(note(x, 1, "quarter") for x in "GABC"))
    assert [s.quarters(b.length) for b in s.bars] == [4, 4] and len(s.meters) == 1
    assert len([e for e in s.parts[0].events if e.heads]) == 8 and not report.lossless


def test_a_length_that_cannot_be_written_is_rounded_to_a_grid(tmp_path):
    # a note of 2966/768 quarters without <type>, then a 32nd: rounded to 64ths and tied
    s, report = read(tmp_path, attrs(768) + note("F", 2966) + note("F", 96, "32nd"))
    events = [e for e in s.parts[0].events if e.heads]
    q = s.quarters
    assert q(sum(e.duration for e in events[:-1])) == Q(31, 8) and \
        (q(events[-1].onset), q(events[-1].duration)) == (Q(31, 8), Q(1, 8))
    assert all(h.tie for e in events[:-2] for h in e.heads)
    assert any("rounded to 64ths" in n for n in report.notes) and not report.lossless


def test_a_gap_left_by_playback_notes_is_rounded_and_filled(tmp_path):
    # Haydn op. 1 no. 1 in music21's corpus: a 5/24 playback note before six 32nds
    body = (attrs(24) + note("B", 96, "whole") + "<backup><duration>96</duration></backup>"
            + "<forward><duration>72</duration></forward>" + note("A", 5, voice=2, invisible=True)
            + "".join(note(x, 3, "32nd", voice=2) for x in "BABABA") + "<forward><duration>1</duration></forward>")
    s, report = read(tmp_path, body)
    voice2 = [e for e in s.parts[0].events if e.voice == 2]
    assert s.quarters(sum(e.duration for e in voice2)) == 4 and len([e for e in voice2 if e.heads]) == 6
    assert any("rounded to" in n for n in report.notes)


def test_a_slur_that_starts_on_a_rest_is_kept_beside_the_notes(tmp_path):
    body = (attrs(1) + rest(1, "quarter", notations='<slur type="start" number="1"/>')
            + note("D", 1, "quarter", notations='<slur type="stop" number="1"/>') + note("E", 2, "half"))
    s, report = read(tmp_path, body)
    assert not s.parts[0].spans and report.lossless and report.kept == {"slur on a rest or a grace note after": [1]}
    again, _ = read_text(tmp_path, to_musicxml(s))
    assert same_music(again, s) and show_marks(s).count("# kept 11/b1") == 2
    gone = apply_batch(s, ["delete b1.2"])                      # a line that loses an end goes, and the answer says so
    assert "slur" not in show_marks(gone.score) and gone.dropped


def read_text(tmp_path, text):
    path = tmp_path / "again.musicxml"
    path.write_text(text, encoding="utf-8")
    return read_musicxml(path)


def test_two_slurs_on_rests_at_the_same_time_stay_apart(tmp_path):
    slur = lambda typ, n: f'<slur type="{typ}" number="{n}"/>'  # noqa: E731
    body = (attrs(1) + rest(1, "quarter", notations=slur("start", 1)) + note("C", 1, "quarter", notations=slur("start", 2))
            + note("D", 1, "quarter", notations=slur("stop", 1)) + rest(1, "quarter", notations=slur("stop", 2)))
    s, _ = read(tmp_path, body)
    again, _ = read_text(tmp_path, to_musicxml(s))
    assert same_music(again, s) and len(set(re.findall(r'<slur type="start" number="(.)"', to_musicxml(s)))) == 2


def test_a_kept_slur_shares_no_number_with_one_that_crosses_it_in_the_file(tmp_path):
    # voice 1 of bar 2 comes in the file before the end of the slur of voice 2 that starts in bar 1
    slur = lambda typ: f'<slur type="{typ}" number="1"/>'  # noqa: E731
    back = "<backup><duration>4</duration></backup>"
    s, _ = read(tmp_path, attrs(1) + note("C", 4, "whole") + back + note("D", 4, "whole", voice=2, notations=slur("start").replace("1", "2")),
                note("E", 2, "half") + note("F", 2, "half", notations=slur("start")) + back
                + rest(2, "half", voice=2, notations=slur("stop").replace("1", "2")) + note("G", 2, "half", voice=2),
                note("A", 4, "whole", notations=slur("stop")))
    again, report = read_text(tmp_path, to_musicxml(s))
    assert same_music(again, s) and len(s.parts[0].spans) == 1 and report.kept


def test_a_slur_from_a_note_to_the_grace_notes_after_it(tmp_path):
    slur = lambda typ: f'<slur type="{typ}" number="1"/>'  # noqa: E731
    after = (f'<note><grace steal-time-previous="50"/><pitch><step>B</step><octave>5</octave></pitch><voice>1</voice><type>eighth</type>'
             f'<notations>{slur("stop")}</notations></note>')
    s, report = read(tmp_path, attrs(1) + (note("C", 2, "half", notations=slur("start")) + after) * 2)
    again, _ = read_text(tmp_path, to_musicxml(s))
    assert same_music(again, s) and to_musicxml(s).count("<slur ") == 4 and report.kept
    assert to_musicxml(apply_batch(s, ["mark b1.1 stacc"]).score).count("<slur ") == 4


def test_a_slur_follows_notes_that_are_rounded(tmp_path):
    slur = lambda typ: f'<slur type="{typ}" number="1"/>'  # noqa: E731
    s, report = read(tmp_path, attrs(48) + note("C", 95, "quarter", notations=slur("start")) + note("D", 49, "quarter", notations=slur("stop"))
                     + note("E", 48, "quarter"))
    span, = s.parts[0].spans
    assert span.end in {e.onset for e in s.parts[0].events} and not report.not_represented


def test_grace_notes_of_another_voice_go_to_their_note(tmp_path):
    grace = ("<note><grace/><pitch><step>B</step><octave>5</octave></pitch><voice>2</voice><type>eighth</type>"
             '<notations><slur type="start" number="1"/></notations></note>')
    s, report = read(tmp_path, attrs(1) + grace + note("C", 4, "whole", notations='<slur type="stop" number="1"/>'))
    part = s.parts[0]
    assert [(e.voice, e.grace) for e in part.events] == [(1, "appoggiatura"), (1, "")] and report.lossless
    assert [(x.kind, x.from_grace) for x in part.spans] == [("slur", True)] and not validate(s)


def test_a_tuplet_ends_with_its_bar(tmp_path):
    duplet = "<time-modification><actual-notes>2</actual-notes><normal-notes>3</normal-notes></time-modification>"
    bar = "".join(note(x, 3, "eighth").replace("<type>eighth</type>", "<type>eighth</type>" + duplet) for x in "CDEF")
    text = attrs(4).replace("<beats>4</beats><beat-type>4</beat-type>", "<beats>6</beats><beat-type>8</beat-type>")
    s, _ = read(tmp_path, text + bar, bar)
    ends = {b.end for b in s.bars}
    assert not [i for i in validate(s) if i.level == "error"] and all(
        not any(t.start < end < t.end for end in ends) for t in s.parts[0].tuplets)


def test_a_dotted_note_in_a_triplet_keeps_the_whole_bracket(tmp_path):
    ratio = "<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>"

    def member(step, length, kind, dot="", mark=""):
        return note(step, length, kind, notations=mark).replace(f"<type>{kind}</type>", f"<type>{kind}</type>{dot}{ratio}")
    s, report = read(tmp_path, attrs(12) + member("C", 4, "eighth", mark='<tuplet type="start"/>') + member("D", 6, "eighth", "<dot/>")
                     + member("E", 2, "16th", mark='<tuplet type="stop"/>') + note("F", 12, "quarter") + note("G", 24, "half"))
    t, = s.parts[0].tuplets
    assert (t.start, t.end, t.actual, t.normal) == (0, s.tpq, 3, 2) and not validate(s) and report.lossless


def test_small_things_that_stopped_or_misled_an_import(tmp_path):
    chord = ('<harmony><root><root-step>C</root-step></root><kind>dominant</kind><degree><degree-value>7/</degree-value>'
             "<degree-alter>0</degree-alter><degree-type>add</degree-type></degree></harmony>")
    twice = "<lyric number=\"1\"><syllabic>single</syllabic><text>la</text></lyric>" * 2
    s, report = read(tmp_path, attrs(1) + chord + note("C", 4, "whole").replace("</note>", twice + "</note>")
                     + '<direction><direction-type><words>D.S.</words></direction-type><sound dalsegno="segno"/></direction>')
    assert list(report.not_represented) == ["degree"] and [x.text for x in s.parts[0].events[0].lyrics] == ["la"]
    assert any("no segno to go back to" in n for n in report.notes)


def test_spaces_inside_a_title_stay(tmp_path):
    s = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 1, ("voice",)),
                    ['meta title "One   two"', 'meta subtitle "Three    four"', 'meta composer "A.  Nonymous"']).score
    assert read_text(tmp_path, to_musicxml(s))[0].meta == s.meta


@pytest.mark.parametrize("name, said", [("a.musicxml", "a MusicXML file"), ("a.mxl", "a compressed MusicXML file"), ("a.mid", "a MIDI file")])
def test_a_music_file_is_not_a_damaged_project(tmp_path, name, said):
    song = Project.new(str(tmp_path / "song.clef"), parts="violin")
    song.export(str(tmp_path / name))
    with pytest.raises(ClefcoreError, match=f"is {said}, not a project; make one with `clefcore import"):
        Project.open(str(tmp_path / name))


def test_grace_notes_follow_their_note_when_a_bar_is_rounded(tmp_path):
    # review of 56ae978: a grace note kept its old position and the score was invalid
    def grace(step):
        return f"<note><grace/><pitch><step>{step}</step><octave>5</octave></pitch><voice>1</voice><type>eighth</type></note>"
    s, report = read(tmp_path, attrs(48) + note("C", 95, "quarter") + grace("B") + note("D", 1, "quarter")
                     + note("E", 96, "half"))
    assert any("too short for the grid are left out" in n for n in report.notes)
    s, _ = read(tmp_path, attrs(48) + note("C", 95, "quarter") + grace("B") + note("D", 49, "quarter")
                + note("E", 48, "quarter"))
    assert any(e.grace for e in s.parts[0].events)


def test_nested_tuplet_brackets_without_numbers_pair_like_parentheses(tmp_path):
    import re
    from clefcore.editing.edit import apply_batch
    from clefcore.score.model import new_score
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.score.pitch import parse_key, parse_meter
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = apply_batch(s, ["write b1 11: 1 C5 1/12; 1+1/12 D5 1/18; 1+5/36 E5 1/18; 1+7/36 F5 1/18; 2 G5 1/4; 3 A5 1/2",
                        "tuplet 3:2 b1.1 b1.1+7/36 3:2 b1.1+1/12 b1.1+7/36"]).score
    path = tmp_path / "n.musicxml"
    path.write_text(re.sub(r' number="\d"', "", to_musicxml(s)), encoding="utf-8")
    again, _ = read_musicxml(path)
    assert not errors(validate(again)) and show_marks(again) == show_marks(s)


def test_hairpin_end_before_start_in_file_order(tmp_path):
    def wedge(kind):
        return f'<direction><direction-type><wedge type="{kind}"/></direction-type></direction>'

    music = (attrs(1) + note("D", 2) + wedge("diminuendo") + wedge("stop") + note("E", 2)
             + wedge("stop") + '<backup><duration>4</duration></backup>'
             + wedge("crescendo") + note("F", 4, voice=2))
    score, report = read(tmp_path, music)
    assert report.lossless
    assert [(s.kind, score.quarters(s.start), score.quarters(s.end)) for s in score.parts[0].spans] == [
        ("cresc", 0, 2), ("dim", 2, 4)]
    score, report = read(tmp_path, attrs(1) + wedge("stop") + note("C", 4) + wedge("crescendo"))
    assert not score.parts[0].spans
    assert len(report.altered) == 2


def test_cross_voice_slur_from_grace_at_same_time(tmp_path):
    stop = '<slur number="2" type="stop"/>'
    start = '<slur number="2" type="start"/>'
    grace = note("D", 1, voice=2, notations=start).replace("<duration>1</duration>", "").replace(
        "<note>", "<note><grace/>")
    music = (attrs(1) + note("C", 4, notations=stop) + "<backup><duration>4</duration></backup>"
             + grace + note("E", 4, voice=2))
    score, report = read(tmp_path, music)
    assert report.lossless
    span, = score.parts[0].spans
    assert (span.voice, span.end_lane, span.start, span.end) == (2, (1, 1), 0, 0)
    _, report = read(tmp_path, music.replace(start, ""))
    assert report.not_represented["slur without a start"] == [1]


def test_reused_slur_number_reports_unclosed_start(tmp_path):
    start = '<slur type="start"/>'
    _, report = read(tmp_path, attrs(1) + note("D", 4, notations=start),
                     note("E", 2, notations=start) + note("F", 2, notations='<slur type="stop"/>'))
    assert report.not_represented["slur without an end"] == [1]


def test_grace_tie_into_chord_roundtrip(tmp_path):
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.performance.perform import written_notes

    grace = ('<note><grace/><pitch><step>C</step><octave>5</octave></pitch>'
             '<tie type="start"/><voice>1</voice><type>eighth</type></note>')
    target = note("C", 4).replace("<voice>", '<tie type="stop"/><voice>')
    chord = note("E", 4).replace("<note>", "<note><chord/>")
    score, report = read(tmp_path, attrs(1) + grace + target + chord)
    assert report.lossless
    assert len(written_notes(score)) == 2
    xml = to_musicxml(score)
    assert xml.count('<tie type="stop"') == xml.count('<tie type="start"') == 1
    path = tmp_path / "again.musicxml"
    path.write_text(xml, encoding="utf-8")
    again, report = read_musicxml(path)
    assert report.lossless and again.parts[0].events[0].heads[0].tie
    score, report = read(tmp_path, attrs(1) + grace + note("E", 4))
    assert not score.parts[0].events[0].heads[0].tie
    assert "reaches no equal pitch" in report.altered[0]


def test_additive_meter_keeps_the_next_downbeat(tmp_path):
    header = attrs(1).replace("<beats>4", "<beats>3+2")
    score, report = read(tmp_path, header, note("C", 1) + rest(4))
    assert score.meter_at(0).text == "3+2/4"
    assert score.meter_at(0).groups == (3, 2)
    assert score.quarters(score.bars[1].start) == 5
    for invalid in ("3+0", "3+x"):
        score, report = read(tmp_path, header.replace("3+2", invalid), note("C", 4))
        assert score.quarters(score.bars[1].start) == 4
        assert "invalid meter" in report.altered[0]


def test_trill_termination_stays_inside_repeat(tmp_path):
    from clefcore.score.unfold import unfold

    def grace(step, attrs=""):
        return (f'<note><grace{attrs}/><pitch><step>{step}</step><octave>5</octave></pitch>'
                '<voice>1</voice><type>16th</type></note>')

    trill = note("D", 4, notations="<ornaments><trill-mark/></ornaments>")
    repeat = '<barline location="right"><repeat direction="backward"/></barline>'
    for supplied, expected in [("", [3, 3, 1]), (' steal-time-following="10"', [1, 1, 3])]:
        music = attrs(1) + trill + grace("C", supplied) + grace("D") + repeat
        score, report = read(tmp_path, music, note("E", 4))
        assert report.not_represented == ({"grace steal-time-following": [1]} if supplied else {}) and not report.altered
        expanded, order = unfold(score)
        assert order == [0, 0, 1]
        assert [len(events) for events in expanded.bar_events(expanded.parts[0].id)] == expected


def test_alternating_staves_keep_triplet_offsets(tmp_path):
    from clefcore.formats.musicxml import to_musicxml

    header = attrs(3).replace("</attributes>", "<staves>2</staves></attributes>")
    music = header
    for i, step in enumerate("CDE" * 4):
        staff = 2 if i % 2 == 0 else 1
        music += note(step, 1, "eighth").replace("</note>", (
            "<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes>"
            f"</time-modification><staff>{staff}</staff></note>"))
    s, report = read(tmp_path, music)
    assert not report.altered

    def times(score):
        return sorted((score.quarters(e.onset), score.quarters(e.duration), drawn_staff(score.parts[0], e))
                      for e in score.parts[0].events if e.heads)

    assert len({(e.staff, e.voice) for e in s.parts[0].events if e.heads}) == 1
    assert times(s) == [(Q(i, 3), Q(1, 3), 2 - i % 2) for i in range(12)]
    path = tmp_path / "roundtrip.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    assert times(read_musicxml(path)[0]) == times(s)


def test_only_the_rests_of_the_file_are_shown(tmp_path):
    a = attrs(1).replace('<clef>', '<staves>2</staves><clef>')
    def low(voice):
        return note('D', 2, voice=voice).replace('</note>', '<staff>2</staff></note>')
    s, _ = read(tmp_path, a + note('C', 2) + low(1), note('C', 2) + low(5),
                rest(2) + low(1) + '<backup><duration>2</duration></backup>' + rest(2))
    p = s.parts[0]
    upper = [e for e in p.lane(1, 1) if e.is_rest]
    assert [e.hidden for e in upper] == [True, True, False, False]
    assert [s.quarters(e.duration) for e in upper] == [2, 2, 2, 2]


def test_empty_primary_voice_does_not_print_over_other_voices(tmp_path):
    a = attrs(1).replace('<clef>', '<staves>2</staves><clef>')
    lower = note('D', 4, voice=5).replace('</note>', '<staff>2</staff></note>')
    reset = '<backup><duration>4</duration></backup>'
    s, _ = read(tmp_path, a + note('C', 4) + reset + lower,
                note('C', 4) + reset + note('D', 4, voice=5),
                note('C', 4) + reset + lower.replace('5</voice>', '6</voice>'),
                note('C', 4))
    rests = [e for e in s.parts[0].lane(2, 1) if e.is_rest]
    assert all(e.whole_bar for e in rests)
    assert [(s.bar_of(e.onset), e.hidden) for e in rests] == [(2, True), (3, False)]       # in bar 2 its voice is drawn above


def test_playback_tempo_does_not_create_printed_marks(tmp_path):
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.score.model import from_dict, to_dict

    s, _ = read(tmp_path, attrs(1) + '<sound tempo="96"/>' + note("C", 2)
                + '<direction><direction-type><words>Slow</words></direction-type><sound tempo="72"/></direction>'
                + note("D", 2), '<direction><direction-type><metronome><beat-unit>half</beat-unit>'
                '<per-minute>60</per-minute></metronome></direction-type><sound tempo="120"/></direction>' + note("E", 4))
    assert [(t.bpm, t.playback_only) for t in s.tempos] == [(96, True), (72, True), (60, False)]
    d = to_dict(s)
    assert "playback_only" not in d["tempos"][2]
    xml = to_musicxml(from_dict(d))
    assert xml.count("<metronome>") == 1 and "<words>Slow</words>" in xml
    path = tmp_path / "out.musicxml"
    path.write_text(xml, encoding="utf-8")
    assert read_musicxml(path)[0].tempos == s.tempos


def test_musicxml_original_labels_survive_storage(tmp_path):
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.score.model import from_dict, to_dict

    s, _ = read(tmp_path, attrs(1) + '<direction><direction-type><words> ritard. </words></direction-type>'
                '<direction-type><dashes type="start"/></direction-type></direction>' + note("C", 2)
                + '<direction><direction-type><dashes type="stop"/></direction-type></direction>'
                '<direction><direction-type><words> dolce &amp; piano </words></direction-type></direction>'
                '<direction><direction-type><words>   </words></direction-type></direction>' + note("D", 2))
    assert s.parts[0].spans[0].kind == "rit"
    xml = to_musicxml(from_dict(to_dict(s)))
    assert "<words> ritard. </words>" in xml
    assert "<words> dolce &amp; piano </words>" in xml
    assert xml.count("<words>") == 2


def test_tempo_label_edit_preserves_playback_only_cue(tmp_path):
    from clefcore.editing.edit import cmd_tempo
    from clefcore.formats.musicxml import to_musicxml

    s, _ = read(tmp_path, attrs(1) + '<direction><direction-type><words>Tempo I.</words></direction-type>'
                '<sound tempo="60"/></direction>' + note("C", 4))
    cleared = cmd_tempo(s, ["b1.1", "60", "1/4"])
    assert cleared.tempos[0].text == "" and cleared.tempos[0].playback_only
    assert "<metronome>" not in to_musicxml(cleared)
    assert "<metronome>" in to_musicxml(cmd_tempo(s, ["b1.1", "72"]))


def test_measure_release_keeps_chords_directions_and_mxl_reports(tmp_path):
    from zipfile import ZIP_DEFLATED, ZipFile
    from clefcore.formats.musicxml import to_musicxml

    chord = note("E", 4).replace("<note>", "<note><chord/>")
    first = attrs(1) + note("C", 4) + chord
    second = ('<print new-system="yes"/><direction><direction-type><words>dolce</words>'
              '</direction-type></direction>' + attrs(2) + note("D", 8))
    score, report = read(tmp_path, first, second)
    path = tmp_path / "test.mxl"
    with ZipFile(path, "w", ZIP_DEFLATED) as z:
        z.writestr("META-INF/container.xml", '<container><rootfile full-path="part.xml"/></container>')
        z.write(tmp_path / "a.musicxml", "part.xml")
    restored, details = read_musicxml(path)
    assert len(restored.parts[0].events[0].heads) == 2
    assert restored.bars[1].system_break
    assert "dolce" in to_musicxml(restored)
    assert restored == score and details.to_dict() == report.to_dict()


def test_generated_hidden_gap_is_one_value_but_explicit_rests_keep_their_boundaries(tmp_path):
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.formats.midi import to_midi

    base = note("C", 4) + '<backup><duration>4</duration></backup>' + note("D", 1, voice=2)
    explicit = rest(1, voice=2).replace("<note>", '<note print-object="no">')
    score, _ = read(tmp_path, attrs(1) + base, base + explicit + rest(2, voice=2))
    lane = score.parts[0].lane(1, 2)
    assert [(score.quarters(e.duration), e.hidden) for e in lane if e.is_rest] == [
        (3, True), (1, True), (2, False)]
    path = tmp_path / "again.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    again, _ = read_musicxml(path)
    assert to_musicxml(again, ids=False) == to_musicxml(score, ids=False)
    assert to_midi(again) == to_midi(score)


def test_a_voice_that_goes_to_the_other_staff_and_returns(tmp_path):
    a = attrs(1).replace('<clef>', '<staves>2</staves><clef>')
    low = note("D", 2).replace("</note>", "<staff>2</staff></note>")
    score, _ = read(tmp_path, a + note("C", 1) + low + note("E", 1))
    upper = score.parts[0].lane(1, 1)
    assert [(score.quarters(e.onset), score.quarters(e.duration), drawn_staff(score.parts[0], e)) for e in upper] == [
        (0, 1, 1), (1, 2, 2), (3, 1, 1)]


def test_generated_binary_hidden_gap_uses_few_notated_rests(tmp_path):
    from clefcore.formats.musicxml import to_musicxml

    # A gap of five eighths after an off-beat attack in voice two can use
    # a half rest and an eighth rest because neither is printed.
    body = (attrs(2) + note("C", 8)
            + '<backup><duration>8</duration></backup>'
            + '<forward><duration>2</duration></forward>' + note("D", 1, voice=2))
    score, _ = read(tmp_path, body)
    lane = score.parts[0].lane(1, 2)
    assert [(score.quarters(e.duration), e.hidden) for e in lane if e.is_rest] == [
        (1, True), (2, True), (Q(1, 2), True)]
    path = tmp_path / "again.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    again, _ = read_musicxml(path)
    assert to_musicxml(again, ids=False) == to_musicxml(score, ids=False)


def test_cross_staff_voice_does_not_displace_staff_primary_lane(tmp_path):
    a = attrs(1).replace('<clef>', '<staves>2</staves><clef>')
    low = lambda v, d: note("D", d, voice=v).replace("</note>", "<staff>2</staff></note>")
    reset = '<backup><duration>4</duration></backup>'
    score, _ = read(tmp_path, a + note("C", 4) + reset + low(1, 4),
                    note("C", 4) + reset + low(5, 4))
    lower = score.parts[0].lane(2, 1)
    assert lower[-1].onset == score.bars[1].start and lower[-1].heads
    assert not errors(validate(score))
    path = tmp_path / "roundtrip.musicxml"
    from clefcore.formats.musicxml import to_musicxml
    path.write_text(to_musicxml(score), encoding="utf-8")
    restored, _ = read_musicxml(path)
    assert to_musicxml(restored, ids=False) == to_musicxml(score, ids=False)
