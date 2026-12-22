"""Details that import drops from the elements it reads are reported, in their bar."""
import pytest

from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml

NOTE = "<note>{grace}<pitch><step>{step}</step><octave>4</octave></pitch>{length}<voice>1</voice><type>half</type>" \
       "<notations>{notations}</notations></note>"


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


@pytest.mark.parametrize("content, lost", [
    (ornament('<inverted-mordent long="yes" approach="below"/>'), ["inverted-mordent approach", "inverted-mordent long"]),
    (ornament('<mordent long="yes" departure="above"/>'), ["mordent departure", "mordent long"]),
    (ornament('<turn slash="yes"/>'), ["turn slash"]),
    (ornament('<trill-mark start-note="upper" beats="8"/>'), ["trill-mark beats", "trill-mark start-note"]),
    (note("G", '<glissando type="start" line-type="dashed"/>') + note("A", '<glissando type="stop" line-type="dashed"/>'),
     ["glissando line-type dashed"]),
    (note("G", grace='<grace steal-time-following="20"/>') + note("A") + note("B"), ["grace steal-time-following"]),
    (note("G", "<fermata>half-curve</fermata>") + note("A"), ["fermata half-curve"]),
    (note("G") + note("A") + '<barline location="right"><fermata type="upright"/></barline>', ["fermata on a bar line"]),
])
def test_a_dropped_detail_is_reported(tmp_path, content, lost):
    report = one(tmp_path, content)
    assert report.to_dict()["not_represented"] == {name: [2] for name in lost}
    assert not report.lossless


@pytest.mark.parametrize("content", [
    ornament("<inverted-mordent/>"), ornament('<mordent long="no"/>'), ornament('<turn slash="no"/>'), ornament("<trill-mark/>"),
    note("G", '<glissando type="start" line-type="wavy"/>') + note("A", '<glissando type="stop"/>'),
    note("G", "<fermata/>") + note("A", '<fermata type="inverted">normal</fermata>'),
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


BAR = note("G") + note("A")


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
    assert own(score) == [[], [(0, 1)]] and any("a key change inside bar 1 is dropped" in x for x in report.altered)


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
