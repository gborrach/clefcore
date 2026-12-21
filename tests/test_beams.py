"""Explicit beam groups must survive import and export, including across rests."""
from dataclasses import replace
from xml.etree import ElementTree as ET

from clefcore.editing.edit import apply_batch, same_music
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.model import new_score, Span
from clefcore.score.pitch import parse_meter, parse_key


def test_explicit_beam_over_rest_survives_without_partial_groups(tmp_path):
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = apply_batch(s, ["write b1 | 11: 1 C5 1/8; 1+1/8 D5 1/8; 2 r 1/8; 2+1/8 E5 1/8; 3 r 1/2"]).score
    span = Span(s.next_id, "beam", 1, 1, s.tpq // 2, 3 * s.tpq // 2)
    s = s.derive(parts=(replace(s.parts[0], spans=(span,)),), next_id=s.next_id + 1)
    xml = to_musicxml(s)
    assert [b.text for b in ET.fromstring(xml).iter("beam")] == ["begin", "end"]
    path = tmp_path / "beam.musicxml"
    path.write_text(xml, encoding="utf-8")
    assert same_music(s, read_musicxml(path)[0])


def test_tuplet_beam_round_trip(tmp_path):
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = apply_batch(s, ["write b1 | 11: 1 C5 1/12; 1+1/12 D5 1/12; 1+1/6 E5 1/12; 2 r 1/2.",
                        "beam b1.1 b1.1+1/12"]).score
    path = tmp_path / "triplet.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    assert same_music(s, read_musicxml(path)[0])


def test_repeated_rhythms_keep_only_the_explicit_override(tmp_path):
    s = new_score(parse_meter("4/4"), parse_key("C"), 4, ("violin",))
    lines = [f"write b{i} | 11: 1 C5 1/8; 1+1/8 D5 1/8; 2 E5 1/8; 2+1/8 F5 1/8; 3 r 1/2"
             for i in range(1, 5)]
    s = apply_batch(s, lines + ["beam b3.1 b3.2+1/8"]).score
    path = tmp_path / "repeated.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    restored, _ = read_musicxml(path)
    assert same_music(s, restored)
    assert len(restored.parts[0].spans) == 1
