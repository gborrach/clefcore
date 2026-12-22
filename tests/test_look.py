"""Choices about how a score looks: stems, sides, lines, brackets and colours, from files and commands."""
import pytest

from clefcore.formats.musicxml import to_musicxml, write_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.formats.textformat import dumps, loads, to_document
from clefcore.history.project import Project
from clefcore.interface import ops
from clefcore.score.look import chosen
from clefcore.score.model import from_dict, to_dict

ALL = ["stem b1.1 up", "stem b1.2 none", "place b1.1 stacc above", "place b2.1 fermata below", "color b1.1 #c00000",
       "place dyn b1.1 above", "color dyn b1.1 #0000C0", "place text b2.1 below", "place slur b1.1 below", "line slur b1.1 dashed",
       "line cresc b1.1 dotted", "place cresc b1.1 above", "line glissando b2.1 solid", "bracket b3.1 yes"]


def _project(tmp_path, *commands, name="s"):
    path = str(tmp_path / f"{name}.clef")
    ops.new(path, bars=4, parts="flute")
    ops.write(path, "b1 | 11: 1 E5 1/4 stacc; 2 C5 1/4; 3 D5 1/2\nb2 | 11: 1 G4 1/2 ferm; 3 A4 1/2\n"
                    "b3 | 11: 1 C5 1/12; 1+1/12 D5 1/12; 1+1/6 E5 1/12; 2 C5 1/4; 3 C5 1/2")
    ops.edit(path, ["dyn b1.1 p", 'text b2.1 "dolce"', "slur b1.1 b1.3", "cresc b1.1 b1.3", "glissando b2.1 b2.3"])
    if commands:
        ops.edit(path, list(commands))
    return path


def _score(path):
    return Project.open(path).score


def _looks(score):
    """Every choice of a one-part score, without ids."""
    p = score.parts[0]
    at = lambda x: str(score.quarters(x))  # noqa: E731
    return sorted([("event", at(e.onset), *row) for e in p.events for row in e.look]
                  + [("head", at(e.onset), h.pitch.name, *row) for e in p.events for h in e.heads for row in h.look]
                  + [(s.kind, at(s.start), *row) for s in p.spans for row in s.look]
                  + [(d.kind, at(d.at), *row) for d in p.directions for row in d.look])


def test_every_choice_survives_every_format(tmp_path):
    score = _score(_project(tmp_path, *ALL))
    assert len(_looks(score)) == len(ALL)
    assert from_dict(to_dict(score)) == score
    assert loads(dumps(to_document(score))) == score
    write_musicxml(score, tmp_path / "s.musicxml")
    back, report = read_musicxml(tmp_path / "s.musicxml")
    assert _looks(back) == _looks(score) and report.lossless


def test_auto_takes_every_choice_back(tmp_path):
    path = _project(tmp_path)
    before = _score(path)
    ops.edit(path, ALL)
    ops.edit(path, [" ".join([*c.split(" ")[:-1], "auto"]) for c in ALL])
    assert _score(path).parts == before.parts


def test_the_usual_side_and_line_are_not_stored(tmp_path):
    path = _project(tmp_path, "place dyn b1.1 below", "place text b2.1 above", "line slur b1.1 solid", "line glissando b2.1 wavy",
                    "color b1.1 #000000")
    assert _looks(_score(path)) == []


@pytest.mark.parametrize("bad", ["stem b1.1 left", "stem b4.1 up", "stem b1.1", "place b1.2 stacc above", "place b1.1 arp above",
                                 "place dyn b1.1 left", "place dyn b1.2 above", "line dyn b1.1 dashed", "line slur b1.1 zigzag",
                                 "color b1.1 red", "color b1.1 #12345", "bracket b1.1 no", "bracket b3.1 maybe", "place d999999 above",
                                 "place gliss b2.1 above"])
def test_what_cannot_be_chosen_is_refused(tmp_path, bad):
    path = _project(tmp_path)
    with pytest.raises(ops.ClefcoreError):
        ops.edit(path, [bad])


def test_a_choice_stays_with_its_note(tmp_path):
    path = _project(tmp_path, "stem b1.1 up", "color b1.1 #C00000", "place b1.1 stacc above")
    ops.edit(path, ["pitch b1.1:E5 A5", "transpose b1 up P4", "insert bars 1 before b1"])
    e = next(e for e in _score(path).parts[0].events if e.heads)
    assert dict(e.look) == {"stem": "up", "staccato": "above"} and dict(e.heads[0].look) == {"color": "#C00000"}
    ops.edit(path, ["unmark b2.1 stacc"])
    assert dict(next(e for e in _score(path).parts[0].events if e.heads).look) == {"stem": "up"}


def test_a_copy_takes_the_choices_along(tmp_path):
    path = _project(tmp_path, *ALL[:10])
    ops.edit(path, ["copy b1 to b4"])
    score = _score(path)
    first, last = ([(dict(e.look), [dict(h.look) for h in e.heads]) for e in score.parts[0].events
                    if score.bars[k].start <= e.onset < score.bars[k].end] for k in (0, 3))
    assert first == last and any(look for look, _ in first)


def test_the_bracket_belongs_to_the_whole_tuplet(tmp_path):
    path = _project(tmp_path, "bracket b3.1+1/6 yes")
    assert _looks(_score(path)) == [("event", "8", "bracket", "yes")]


def test_the_graphics_view_shows_choices_and_answers_to_its_old_name(tmp_path):
    path = _project(tmp_path, *ALL)
    part = ops.view(path, "graphics")["graphics"]["parts"][0]
    first = part["notes"][0]
    assert (first["stem"], first["color"], first["sides"]) == ("up", "#C00000", {"staccato": "above"})
    assert part["words_and_signs"][0]["placement"] == "above"
    assert ops.view(path, "image")["image"]["parts"][0] == part


# ---- what a file says -------------------------------------------------------------------------------

def _file(tmp_path, *notes, extra=""):
    path = tmp_path / "in.musicxml"
    path.write_text('<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Flute</part-name></score-part></part-list>'
                    '<part id="P1"><measure number="1"><attributes><divisions>2</divisions><time><beats>4</beats><beat-type>4</beat-type>'
                    "</time><clef><sign>G</sign><line>2</line></clef></attributes>" + "".join(notes) + extra
                    + "</measure></part></score-partwise>", encoding="utf-8")
    return read_musicxml(path)[0]


def _note(pitch, stem, notations="", voice=1, attributes="", beam=""):
    kind = ("1", "eighth") if beam else ("2", "quarter")
    return (f"<note{attributes}><pitch><step>{pitch[0]}</step><octave>{pitch[1]}</octave></pitch><duration>{kind[0]}</duration>"
            f"<voice>{voice}</voice><type>{kind[1]}</type><stem>{stem}</stem>"
            + (f'<beam number="1">{beam}</beam>' if beam else "") + f"<notations>{notations}</notations></note>")


@pytest.mark.parametrize("pitch, stem, kept", [("F4", "up", ""), ("F4", "down", "down"), ("E5", "down", ""), ("E5", "up", "up"),
                                               ("E5", "none", "none"), ("E5", "double", "double")])
def test_only_an_unusual_stem_is_kept(tmp_path, pitch, stem, kept):
    assert chosen(_file(tmp_path, _note(pitch, stem)).parts[0].events[0].look, "stem") == kept


def test_a_beam_and_a_second_voice_decide_the_usual_stem(tmp_path):
    beamed = _file(tmp_path, _note("C4", "up", beam="begin"), _note("C5", "up", beam="end"))
    assert _looks(beamed) == []                                    # the low note is further from the middle line
    voices = _file(tmp_path, _note("E5", "up"), "<backup><duration>2</duration></backup>", _note("F4", "down", voice=2))
    assert _looks(voices) == []


def test_sides_lines_and_colours_of_a_file(tmp_path):
    words = '<direction placement="below"><direction-type><words color="#0000C0">dolce</words></direction-type></direction>'
    score = _file(tmp_path, words,
                  _note("E5", "down", '<slur type="start" placement="below" line-type="dotted"/>'
                                      '<articulations><staccato placement="below"/></articulations>', attributes=' color="#FFC00000"'),
                  _note("E5", "down", '<slur type="stop"/><articulations><staccato placement="above"/></articulations>'
                                      '<fermata type="inverted"/>'))
    assert _looks(score) == [("event", "0", "staccato", "below"), ("event", "1", "fermata", "below"),
                             ("head", "0", "E5", "color", "#C00000"), ("slur", "0", "line", "dotted"),
                             ("slur", "0", "placement", "below"), ("text", "0", "color", "#0000C0"), ("text", "0", "placement", "below")]


def test_a_score_without_choices_says_nothing_about_them(tmp_path):
    xml = to_musicxml(_score(_project(tmp_path)))
    assert "<stem>" not in xml and "color=" not in xml and "bracket=" not in xml


def test_a_damaged_choice_is_refused():
    from dataclasses import replace
    from clefcore.score.model import new_score
    from clefcore.score.pitch import parse_key, parse_meter
    from clefcore.score.validate import errors, validate
    score = new_score(parse_meter("4/4"), parse_key("C"), 1, ("flute",))
    part = score.parts[0]
    bad = replace(part, events=(replace(part.events[0], look=(("stem", '"/><x a="'),)),))
    assert errors(validate(score.with_part(bad)))
