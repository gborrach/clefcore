"""Details that import drops from the elements it reads are reported, in their bar."""
import pytest

from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml

NOTE = "<note>{grace}<pitch><step>{step}</step><octave>4</octave></pitch>{length}<voice>1</voice><type>half</type>" \
       "<notations>{notations}</notations></note>"


def direction(text):
    return f"<direction><direction-type>{text}</direction-type></direction>"


def right(style):
    return note("G") + note("A") + f'<barline location="right"><bar-style>{style}</bar-style></barline>'


def tempo(inside, mark=""):
    return direction(f"<metronome{mark}><beat-unit>quarter</beat-unit>{inside}</metronome>") + note("G") + note("A")


def chord(kind, text):
    return f'<harmony><root><root-step>C</root-step></root><kind text="{text}">{kind}</kind></harmony>' + note("G") + note("A")


def note(step, notations="", grace=""):
    return NOTE.format(step=step, notations=notations, grace=grace, length="" if grace else "<duration>2</duration>")


def read(tmp_path, *parts):
    """The import report of parts, each given as (key and transposition, [the content of each bar])."""
    x = '<score-partwise version="4.0"><part-list>'
    x += "".join(f'<score-part id="P{k}"><part-name>Part {k}</part-name></score-part>' for k in range(len(parts)))
    x += "</part-list>"
    for k, (head, bars) in enumerate(parts):
        x += f'<part id="P{k}">'
        for i, content in enumerate(bars, 1):
            x += f'<measure number="{i}">'
            if i == 1:
                x += f"<attributes><divisions>1</divisions>{head[0]}<time><beats>4</beats><beat-type>4</beat-type></time>" \
                     f"{head[1]}</attributes>"
            x += content + "</measure>"
        x += "</part>"
    path = tmp_path / "a.musicxml"
    path.write_text(x + "</score-partwise>", encoding="utf-8")
    return read_musicxml(path)


def one(tmp_path, first, second=""):
    return read(tmp_path, (("", ""), [note("G") + note("A"), first + second]))[1]


def ornament(text):
    return note("G", f"<ornaments>{text}</ornaments>") + note("A")


def lyric(verse, look=""):
    return note("G").replace("</note>", f"<lyric {verse}><syllabic>single</syllabic><text{look}>la</text></lyric></note>") + note("A")


BAR = note("G") + note("A")


@pytest.mark.parametrize("content, lost", [
    (ornament('<inverted-mordent long="yes" approach="below"/>'), ["inverted-mordent approach", "inverted-mordent long"]),
    (ornament('<mordent long="yes" departure="above"/>'), ["mordent departure", "mordent long"]),
    (ornament('<turn slash="yes"/>'), ["turn slash"]),
    (ornament('<trill-mark start-note="upper" beats="8"/>'), ["trill-mark beats", "trill-mark start-note"]),
    (note("G", grace='<grace steal-time-following="20"/>') + note("A") + note("B"), ["grace steal-time-following"]),
    (note("G", "<fermata>half-curve</fermata>") + note("A"), ["fermata half-curve"]),
    (note("G") + note("A") + '<barline location="right"><fermata type="upright"/></barline>', ["fermata on a bar line"]),
    ('<barline location="left"><bar-style>light-light</bar-style></barline>' + note("G") + note("A"), ["bar line light-light at the start of a bar"]),
    (note("G") + '<barline location="middle"><bar-style>dashed</bar-style></barline>' + note("A"), ["bar line inside a bar"]),
    (direction('<pedal type="sostenuto"/>') + note("G") + note("A") + direction('<pedal type="stop"/>'), ["pedal sostenuto"]),
    (direction('<pedal type="start"/>') + note("G") + direction('<pedal type="change"/>') + note("A")
     + direction('<pedal type="stop"/>'), ["pedal change"]),
    ("<attributes><key><fifths>0</fifths><mode>dorian</mode></key></attributes>" + note("G") + note("A"), ["mode dorian"]),
    (tempo("<per-minute>slow</per-minute>"), ["metronome slow", "metronome without a number"]),
    (tempo("<beat-unit-tied><beat-unit>eighth</beat-unit></beat-unit-tied><beat-unit>half</beat-unit>"), ["beat-unit-tied (unknown)", "metronome with two note values"]),
    (tempo("<beat-unit>eighth</beat-unit>", ' parentheses="yes"'), ["note values of a metronome mark in parentheses"]),
    (direction('<bracket type="start" number="1" line-end="down"/>') + note("G") + note("A")
     + direction('<bracket type="stop" number="1" line-end="down"/>'), ["bracket"]),
    (direction('<wedge type="crescendo" niente="yes" line-type="dashed"/>') + note("G") + note("A")
     + direction('<wedge type="stop"/>'), ["wedge niente"]),
    (note("G", '<tied type="start" line-type="dashed"/>') + note("A"), ["tied line-type dashed"]),
    (note("G", '<technical><fingering substitution="yes">2</fingering></technical>') + note("A"), ["fingering substitution"]),
    (note("G", "<technical><fingering>1</fingering><fingering>2</fingering></technical>") + note("A"),
     ["fingering other than one finger"]),
    (note("G").replace("<note>", '<note print-object="no">') + note("A"), ["hidden note"]),
    (note("G").replace("<note>", '<note pizzicato="yes">') + note("A"), ["note pizzicato"]),
    (note("G").replace("<type>", '<type size="large">') + note("A"), ["note size large"]),
    (note("G").replace("</type>", '</type><notehead filled="yes">normal</notehead>') + note("A"), ["notehead filled yes"]),
    (note("G", "<dynamics><p/></dynamics>") + note("A"), ["dynamics p inside a note"]),
    (note("G", '<fermata/><fermata type="inverted"/>') + note("A"), ["second fermata"]),
    ("<note><rest/><duration>2</duration><voice>1</voice><type>half</type><lyric><text>la</text></lyric></note>" + note("A"),
     ["lyric on a rest"]),
    (note("G") + note("A") + '<sound forward-repeat="yes"/>', ["sound forward-repeat without a sign"]),
    ('<sound tempo="0"/>' + note("G") + note("A"), ["tempo 0"]),
    ("<attributes><key><fifths>9</fifths></key></attributes>" + note("G") + note("A"), ["key of 9 sharps"]),
    ("<harmony>" + "<root><root-step>C</root-step></root><kind>major</kind>" * 2 + "</harmony>" + note("G") + note("A"),
     ["harmony with two chords"]),
    ("<attributes><measure-style><multiple-rest>8</multiple-rest></measure-style></attributes>" + BAR, ["rest of several bars in one sign"]),
    (lyric('number="1" name="Chorus"'), ["verse named Chorus"]),
    (lyric('name="Refrain 2"'), ["verse named Refrain 2"]),
    (lyric('number="1"', ' font-style="italic"'), ["lyric in italics"]),
    *((direction(f'<rehearsal enclosure="{x}">A</rehearsal>') + BAR, [f"rehearsal mark with the frame {x}"]) for x in ("circle", "oval", "diamond")),
    (direction('<rehearsal enclosure="none">A</rehearsal>') + BAR, ["rehearsal mark without a frame"]),
    (BAR + '<barline location="right"><bar-style>light-heavy</bar-style><repeat direction="backward" winged="curved"/></barline>', ["repeat with wings"]),
    (direction('<segno smufl="segnoSerpent1"/>') + BAR, ["segno drawn as segnoSerpent1"]),
    (direction('<coda smufl="codaSquare"/>') + BAR, ["coda drawn as codaSquare"]),
    (note("G").replace("<type>half</type>", '<type>quarter</type><notehead filled="no">normal</notehead>') + note("A"), ["notehead filled no"]),
    (note("G").replace("</type>", '</type><notehead filled="yes">diamond</notehead>') + note("A"), ["notehead filled yes"]),
    (chord("major", "").replace("</root-step>", "</root-step><root-alter>0.5</root-alter>") , ["harmony with a quarter tone"]),
])
def test_a_dropped_detail_is_reported(tmp_path, content, lost):
    score, report = read(tmp_path, (("", ""), [note("G") + note("A"), content]))
    assert {**report.not_represented, **report.kept} == {name: [2] for name in lost}     # kept: see test_kept.py
    assert score.parts[0].name == "Part 0"
    assert report.lossless == (not report.not_represented)


@pytest.mark.parametrize("content", [
    ornament("<inverted-mordent/>"), ornament('<mordent long="no"/>'), ornament('<turn slash="no"/>'), ornament("<trill-mark/>"),
    note("G", '<glissando type="start" line-type="wavy"/>') + note("A", '<glissando type="stop"/>'),
    note("G", "<fermata/>") + note("A", '<fermata type="inverted">normal</fermata>'),
    *map(right, ("regular", "light-light", "light-heavy", "dashed", "dotted", "heavy", "heavy-heavy", "heavy-light", "tick", "short", "none")),
    '<barline location="left"><bar-style>heavy-light</bar-style><repeat direction="forward"/></barline>' + note("G") + note("A"),
    note("G", "<articulations><breath-mark>comma</breath-mark><caesura>normal</caesura></articulations>") + note("A"),
    "<attributes><key><fifths>0</fifths><mode>minor</mode></key></attributes>" + note("G") + note("A"),
    tempo("<per-minute>90</per-minute>", ' parentheses="no"'), tempo("<per-minute>72.5</per-minute>"), tempo("<beat-unit>eighth</beat-unit>"),
    note("G", grace="<grace/>").replace("<type>", '<type size="cue">') + note("G") + note("A"),
    note("G").replace("<note>", "<note><cue/>").replace("<type>", '<type size="cue">') + note("A"),
    note("G").replace("</type>", '</type><stem>up</stem><notehead filled="no">normal</notehead>') + note("A"),
    chord("major-seventh", "Maj7"), chord("major", ""),
    "<attributes><measure-style><multiple-rest>1</multiple-rest></measure-style></attributes>" + BAR,
    *(lyric(x) for x in ('number="1"', 'name="1"', 'name="Verse"', 'number="1" name="verse 1"', 'name="part1verse2"')),
    lyric('number="1"', ' font-style="normal"'),
    *(direction(f"<rehearsal{x}>A</rehearsal>") + BAR for x in ("", ' enclosure="square"', ' enclosure="rectangle"')),
    BAR + '<barline location="right"><bar-style>light-heavy</bar-style><repeat direction="backward" winged="none"/></barline>',
    direction("<segno/>") + BAR, direction('<segno smufl="segno"/>') + BAR, direction('<coda smufl="coda"/>') + BAR,
])
def test_a_plain_sign_is_not_reported(tmp_path, content):
    assert one(tmp_path, content).lossless


def test_notes_of_a_chord_that_change_are_reported(tmp_path):
    again = note("G").replace("<note>", "<note><chord/>")
    score, report = read(tmp_path, (("", ""), [note("G") + again + note("A")]))
    assert report.not_represented == {"note repeated in a chord": [1]} and len(score.parts[0].events[0].heads) == 1
    upper, lower = (x.replace("</type>", f"</type><staff>{k}</staff>") for k, x in enumerate((note("G"), again.replace("G", "C")), 1))
    score, report = read(tmp_path, (("", "<staves>2</staves>"), [upper + lower + note("A")]))
    assert report.not_represented == {"chord across staves": [1]}
    assert [h.pitch.name for h in score.parts[0].events[0].heads] == ["C4", "G4"]


def key(fifths, number=""):
    return f"<key{number}><fifths>{fifths}</fifths></key>"


def own(score):
    return [[(i, k.fifths if k else None) for i, k in p.keys] for p in score.parts]


def test_a_key_of_one_part_is_kept_where_it_differs(tmp_path):
    change = f"<attributes>{key(-1)}</attributes>"
    score, report = read(tmp_path, ((key(0), ""), [BAR, BAR, change + BAR]), ((key(-1), ""), [BAR, BAR, BAR]))
    assert [k.fifths for _, k in score.keys] == [0, -1]
    assert own(score) == [[], [(0, -1), (2, None)]] and report.lossless      # from bar 3 both have one flat


def test_a_transposing_part_has_the_same_key(tmp_path):
    clarinet = "<transpose><diatonic>-1</diatonic><chromatic>-2</chromatic></transpose>"
    tritone = "<transpose><diatonic>3</diatonic><chromatic>6</chromatic></transpose>"
    parts = [((key(1), ""), [BAR]), ((key(3), clarinet), [BAR]), ((key(7), tritone), [BAR]), (("", ""), [BAR])]
    assert own(read(tmp_path, *parts)[0]) == [[], [], [], []]
    parts[1] = ((key(1), clarinet), [BAR])
    assert own(read(tmp_path, *parts)[0]) == [[], [(0, -1)], [], []]


def test_a_second_key_in_a_bar_of_one_part_is_reported(tmp_path):
    inside = note("G") + f"<attributes>{key(2)}</attributes>" + note("A")
    score, report = read(tmp_path, ((key(0), ""), [BAR, BAR]), ((key(1), ""), [inside, BAR]))
    assert own(score) == [[], [(0, 1), (1, 2)]]
    assert report.altered == ["a key change inside bar 1 is written at the start of the next bar"]


def test_a_key_of_one_staff_is_reported(tmp_path):
    keys = key(0, ' number="1"') + key(2, ' number="2"')
    assert read(tmp_path, ((keys, "<staves>2</staves>"), [BAR]))[1].not_represented == {"key of one staff": [1]}


def test_what_clefcore_writes_is_read_back_without_losses(tmp_path):
    from clefcore.editing.edit import apply_batch
    from clefcore.score.model import new_score
    from clefcore.score.pitch import parse_key, parse_meter
    score = apply_batch(new_score(parse_meter("4/4"), parse_key("D"), 2, ("clarinet-bb", "horn", "piano")), [
        "write b1 | clarinet.11: 1 C5 1/2; 3 D5 1/2", "mark clarinet.11/b1.1 tr", "mark clarinet.11/b1.3 ferm"]).score
    path = tmp_path / "b.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    assert read_musicxml(path)[1].lossless


@pytest.mark.parametrize("step, alter, sign, name", [
    ("G", 3, "triple-sharp", "A#4"), ("A", -3, "triple-flat", "Gb4"), ("E", 3, "triple-sharp", "G4"),
    ("B", 3, "triple-sharp", "D5"), ("C", -3, "triple-flat", "A3"),
])
def test_a_triple_accidental_keeps_its_sound(tmp_path, step, alter, sign, name):
    content = note(step).replace("</step>", f"</step><alter>{alter}</alter>").replace(
        "</type>", f"</type><accidental>{sign}</accidental>") + note("A")
    score, report = read(tmp_path, (("", ""), [note("G") + note("A"), content]))
    assert score.parts[0].events[2].heads[0].pitch.name == name
    assert report.not_represented == {"triple sharp or flat": [2]}
    path = tmp_path / "b.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")            # it stopped with an internal error
    again, report = read_musicxml(path)
    assert [e.heads for e in again.parts[0].events] == [e.heads for e in score.parts[0].events] and report.lossless


def test_the_first_of_two_fingerings_is_kept(tmp_path):
    two = note("G", "<technical><fingering>1</fingering><fingering>2</fingering></technical>") + note("A")
    assert read(tmp_path, (("", ""), [two]))[0].parts[0].events[0].heads[0].fingering == "1"


def test_printed_bar_numbers_that_are_not_kept_are_named(tmp_path):
    path = tmp_path / "a.musicxml"
    read(tmp_path, (("", ""), [BAR, BAR]))
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('number="2"', 'number="1a"'), encoding="utf-8")
    report = read_musicxml(path)[1]
    assert report.lossless and any("printed numbers such as 1a" in x for x in report.notes)
    path.write_text(text.replace('number="2"', 'number="X1" implicit="yes"'), encoding="utf-8")      # it prints no number
    assert not any("printed numbers" in x for x in read_musicxml(path)[1].notes)


METRONOME = direction("<metronome><beat-unit>quarter</beat-unit><per-minute>90</per-minute></metronome>")
REPEAT = '<barline location="right"><bar-style>light-heavy</bar-style><repeat direction="backward"/></barline>'
HALVES = "<attributes><time><beats>2</beats><beat-type>2</beat-type></time></attributes>"


@pytest.mark.parametrize("content, lost", [
    (METRONOME + BAR, "tempo of a later part"), ('<sound tempo="90"/>' + BAR, "tempo of a later part"),
    (direction("<rehearsal>A</rehearsal>") + BAR, "rehearsal of a later part"),
    (direction("<segno/>") + BAR, "segno of a later part"), (BAR + REPEAT, "backward repeat of a later part"),
    (HALVES + BAR, "meter of a later part"),
])
def test_a_sign_that_only_a_later_part_has_is_reported(tmp_path, content, lost):
    plain = ("", "")
    assert read(tmp_path, (plain, [BAR, BAR]), (plain, [BAR, content]))[1].not_represented == {lost: [2]}
    assert lost not in read(tmp_path, (plain, [BAR, content]), (plain, [BAR, content]))[1].not_represented


def test_common_time_is_four_four(tmp_path):
    common = '<attributes><time symbol="common"><beats>4</beats><beat-type>4</beat-type></time></attributes>'
    assert read(tmp_path, (("", ""), [BAR, BAR]), (("", ""), [BAR, common + BAR]))[1].lossless


@pytest.mark.parametrize("head, lost", [
    ('<time number="2"><beats>2</beats><beat-type>2</beat-type></time>', "meter of one staff"),
    ('<transpose number="1"><chromatic>-2</chromatic></transpose><transpose number="2"><chromatic>-3</chromatic></transpose>',
     "transposition of one staff"),
])
def test_what_applies_to_one_staff_is_reported(tmp_path, head, lost):
    read(tmp_path, (("", "<staves>2</staves>"), [BAR]))
    path = tmp_path / "a.musicxml"
    text = path.read_text(encoding="utf-8").replace("<time>", '<time number="1">').replace("</attributes>", head + "</attributes>", 1)
    path.write_text(text, encoding="utf-8")
    assert list(read_musicxml(path)[1].not_represented) == [lost]


def test_a_part_with_three_staves_is_not_lossless(tmp_path):
    report = read(tmp_path, (("", "<staves>3</staves>"), [BAR]))[1]
    assert any("more than two staves" in x for x in report.altered)


def test_a_pedal_without_an_end_is_reported(tmp_path):
    assert "a pedal without an end is dropped" in one(tmp_path, direction('<pedal type="start"/>') + BAR).altered


HIDDEN = '<{} print-object="no">'


@pytest.mark.parametrize("content, lost", [
    (chord("major", "").replace("<harmony>", HIDDEN.format("harmony")), "hidden chord symbol"),
    ("<attributes>" + HIDDEN.format("clef") + "<sign>F</sign><line>4</line></clef></attributes>" + BAR, "hidden clef"),
    ('<sound damper-pedal="yes"/>' + BAR, "sound damper-pedal"), ('<sound elevation="20"/>' + BAR, "sound elevation"),
    (BAR.replace("<note>", '<note attack="2">', 1), "note attack"), (BAR.replace("<note>", '<note release="-2">', 1), "note release"),
    (BAR.replace("<notations>", HIDDEN.format("notations"), 1), "hidden notations"),
    (BAR.replace("</type>", '</type><notehead parentheses="yes">x</notehead>', 1), "notehead x in parentheses"),
])
def test_what_is_hidden_or_only_played_is_reported(tmp_path, content, lost):
    assert lost in one(tmp_path, content).not_represented


def test_a_normal_note_head_in_parentheses_is_kept(tmp_path):
    ghost = BAR.replace("</type>", '</type><notehead parentheses="yes">normal</notehead>', 1)
    score, report = read(tmp_path, (("", ""), [ghost]))
    assert score.parts[0].events[0].heads[0].notehead == "paren" and report.lossless


def test_a_bar_that_is_not_counted_makes_no_jump(tmp_path):
    read(tmp_path, (("", ""), [BAR, BAR, BAR]))
    path = tmp_path / "a.musicxml"
    text = path.read_text(encoding="utf-8").replace('number="2"', 'number="2" implicit="yes"')
    for last in ("2", "3"):                                # both ways of counting go on
        path.write_text(text.replace('number="3"', f'number="{last}"'), encoding="utf-8")
        assert not any("numbered" in x for x in read_musicxml(path)[1].notes)


def test_a_jump_in_the_printed_bar_numbers_is_named(tmp_path):
    read(tmp_path, (("", ""), [BAR, BAR, BAR]))
    path = tmp_path / "a.musicxml"
    text = path.read_text(encoding="utf-8")
    assert not any("numbered" in x for x in read_musicxml(path)[1].notes)
    path.write_text(text.replace('number="3"', 'number="12"'), encoding="utf-8")
    assert "bars are numbered in order: the printed number 12 after 2 is not kept" in read_musicxml(path)[1].notes


def test_information_about_the_work_that_is_not_kept_is_named(tmp_path):
    read(tmp_path, (("", ""), [BAR]))
    path = tmp_path / "a.musicxml"
    about = '<movement-number>3</movement-number><identification><creator type="composer">A</creator>' \
            '<creator type="editor">B</creator><rights>C</rights></identification><part-list>'
    path.write_text(path.read_text(encoding="utf-8").replace("<part-list>", about), encoding="utf-8")
    score, report = read_musicxml(path)
    assert dict(score.meta) == {"composer": "A", "copyright": "C", "movement-number": "3"}
    assert report.lossless and "not kept: creator editor" in report.notes


def test_figured_basses_under_one_note_follow_one_another(tmp_path):
    figures = "".join(f"<figured-bass><figure><figure-number>{n}</figure-number></figure><duration>1</duration></figured-bass>"
                      for n in (4, 3))
    score, report = read(tmp_path, (("", ""), [figures + BAR]))
    assert [(d.value, score.quarters(d.at)) for d in score.parts[0].directions] == [("4", 0), ("3", 1)]
    assert report.lossless


def test_a_dynamic_with_words_of_its_own_is_kept(tmp_path):
    words = "<dynamics><other-dynamics>{}</other-dynamics></dynamics>"
    score, report = read(tmp_path, (("", ""), [direction(words.format("sotto voce")) + BAR]))
    assert [(d.kind, d.value) for d in score.parts[0].directions] == [("other-dynamics", "sotto voce")] and report.lossless
    assert one(tmp_path, direction(words.format("")) + BAR).kept == {"other-dynamics": [2]}
