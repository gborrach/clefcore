"""Ranges, transpositions inside a bar, and names of signs in exported files."""
import xml.etree.ElementTree as ET

import pytest

from clefcore.editing.edit import apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.model import excerpt, new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate


def score(*commands, bars=4, parts=("violin",)):
    return apply_batch(new_score(parse_meter("4/4"), parse_key("C"), bars, parts), list(commands)).score


def again(tmp_path, s):
    path = tmp_path / "a.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    out, _ = read_musicxml(str(path))
    assert not errors(validate(out))
    return out


@pytest.mark.parametrize("line", ["slur b1.3 b2.1", "gliss b1.3 b2.1", "slide b1.3 b2.1", "trill b1.3 b2.1", "tremolo b1.3 b2.1 3", "cresc b1.3 b2.3"])
def test_a_line_over_the_edge_of_a_range(tmp_path, line):
    s = score(*[f"write b{n} | 11: 1 C5 1/2; 3 D5 1/2" for n in (1, 2, 3)], line)
    for first, last, whole in ((1, 1, False), (2, 3, False), (1, 2, True)):
        part = excerpt(s, first, last)
        assert not errors(validate(part))
        assert len(part.parts[0].spans) == (whole or line.startswith("cresc"))
        assert len(again(tmp_path, part).parts[0].spans) == len(part.parts[0].spans)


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


@pytest.mark.parametrize("name", ['A"', "A&B", "<x>"])
def test_names_of_signs_with_any_character(tmp_path, name):
    s = score(f"jump b1 segno '{name}'", f"jump b2 tocoda '{name}'", f"jump b3 ds-al-coda '{name}'", f"jump b4 coda '{name}'")
    ET.fromstring(to_musicxml(s))
    assert [j.name for j in again(tmp_path, s).jumps if j.kind in ("segno", "coda")] in ([name, name], ["", ""])
