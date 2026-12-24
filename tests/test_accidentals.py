"""Accidentals hold for a line of a staff, in every voice."""
import xml.etree.ElementTree as ET

import pytest

from clefcore.editing.edit import apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.review.views import views
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter


def score(*commands, parts="piano", key="C", bars=1):
    return apply_batch(new_score(parse_meter("4/4"), parse_key(key), bars, (parts,)), list(commands)).score


def written(s):
    """{(voice, pitch, how many of it before): accidental} in the file."""
    out = []
    for n in ET.fromstring(to_musicxml(s)).iter("note"):
        if n.find("pitch") is not None:
            out.append((int(n.findtext("voice")), n.findtext("pitch/step") + n.findtext("pitch/octave"), n.findtext("accidental") or ""))
    return out


CASES = [
    (["write R1 b1: F#4/4 G4 r/2", "write R2 b1: r/2 F4/4 E4"], [(1, "F4", "sharp"), (1, "G4", ""), (2, "F4", "natural"), (2, "E4", "")]),
    (["write R1 b1: r/2 F#4/2", "write R2 b1: F#4/2 r/2"], [(1, "F4", ""), (2, "F4", "sharp")]),                      # already said
    (["write R1 b1: F#4/2 r/2", "write R2 b1: F4/4 F4 r/2"], [(1, "F4", "sharp"), (2, "F4", "natural"), (2, "F4", "natural")]),
    (["write R1 b1: F#4/1", "write R2 b1: F#4/4 F#4 r/2"], [(1, "F4", "sharp"), (2, "F4", "sharp"), (2, "F4", "")]),
    (["write R1 b1: F#4/2 F#5/2", "write R2 b1: r/2 F#4/2"], [(1, "F4", "sharp"), (1, "F5", "sharp"), (2, "F4", "")]),
    (["write R1 b1: F#5/2 r/2", "write L1 b1: r/2 F5/2"], [(1, "F5", "sharp"), (5, "F5", "")]),                        # another staff
    (["write R1 b1: F#4/2 r/2", "write L1 b1: r/2 F4/2", "cross-staff L1/b1.3 yes"], [(1, "F4", "sharp"), (5, "F4", "natural")]),
    (["write R1 b1: gF#4 G4/2 r/2", "write R2 b1: F4/2 F4/2"], [(1, "F4", "sharp"), (1, "G4", ""), (2, "F4", "natural"), (2, "F4", "")]),
    (["write R1 b1: G4/2 F4/2", "write R2 b1: E4/2 r/2", "grace R2/b1.1 F#4 1/8 after"],
     [(1, "G4", ""), (1, "F4", "natural"), (2, "E4", ""), (2, "F4", "sharp")]),
]


@pytest.mark.parametrize("commands, expected", CASES)
def test_accidentals_between_voices(commands, expected):
    s = score(*commands)
    assert written(s) == expected


def test_the_graphics_view_and_the_file_agree():
    s = score(*CASES[0][0])
    notes = views(s, ("graphics",))["graphics"]["parts"][0]["notes"]
    assert [n.get("accidental", "") for n in notes] == [a for *_, a in written(s)]


def test_an_accidental_that_another_voice_asks_for_is_not_kept_as_a_choice(tmp_path):
    (tmp_path / "a.musicxml").write_text(to_musicxml(score(*CASES[0][0])), encoding="utf-8")
    s, _ = read_musicxml(str(tmp_path / "a.musicxml"))
    assert not any(h.courtesy for e in s.parts[0].events for h in e.heads)
    assert written(s) == CASES[0][1]
