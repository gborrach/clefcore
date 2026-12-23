"""Every clef, from the command to the exported files."""
from __future__ import annotations

import pytest

from clefcore.editing.edit import apply_batch
from clefcore.formats.kern import to_kern
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.review.describe import CLEFS as WORDS, describe
from clefcore.review.views import views
from clefcore.score.model import new_score
from clefcore.score.pitch import CLEFS, parse_key, parse_meter

# clef -> (pitch on the bottom line, Humdrum name)
BOTTOM = {
    "treble": ("E4", "G2"), "treble8vb": ("E3", "Gv2"), "treble8va": ("E5", "G^2"), "treble15ma": ("E6", "G^^2"),
    "treble15mb": ("E2", "Gvv2"), "bass": ("G2", "F4"), "bass8vb": ("G1", "Fv4"), "bass8va": ("G3", "F^4"),
    "bass15ma": ("G4", "F^^4"), "bass15mb": ("G0", "Fvv4"), "french": ("G4", "G1"), "soprano": ("C4", "C1"),
    "mezzo": ("A3", "C2"), "alto": ("F3", "C3"), "tenor": ("D3", "C4"), "baritone": ("B2", "F3"),
    "baritone-c": ("B2", "C5"), "subbass": ("E2", "F5"),
}


def test_every_clef_is_listed():
    assert BOTTOM.keys() == CLEFS.keys() - {"percussion"} and CLEFS.keys() <= WORDS.keys()


@pytest.mark.parametrize("clef", BOTTOM)
def test_a_clef_places_notes_and_reaches_the_files(clef, tmp_path):
    pitch, kern = BOTTOM[clef]
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("staff",))
    s = apply_batch(s, [f"clef b1 {clef}", f"write b1 | 11: 1 {pitch} 1"]).score
    part = views(s, ("graphics",))["graphics"]["parts"][0]
    assert part["clefs"][0]["clef"] == clef and part["notes"][0]["staff_position"] == 0
    assert WORDS[clef].lower() in describe(s).lower()
    assert f"*clef{kern}" in to_kern(s).splitlines()
    path = tmp_path / "a.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    back, report = read_musicxml(path)
    assert report.lossless and back.parts[0].clefs == s.parts[0].clefs


@pytest.mark.parametrize("xml, clef, reported", [
    ("<sign>G</sign><line>2</line><clef-octave-change>3</clef-octave-change>", "treble", ["clef G2 3 octaves up"]),
    ("<sign>C</sign><line>3</line><clef-octave-change>-1</clef-octave-change>", "alto", ["clef C3 1 octave down"]),
    ("<sign>C</sign>", "alto", []), ("<sign>F</sign>", "bass", []),
])
def test_other_clefs_keep_their_sign_and_line(xml, clef, reported, tmp_path):
    text = to_musicxml(new_score(parse_meter("4/4"), parse_key("C"), 1, ("guitar",)))
    path = tmp_path / "a.musicxml"
    path.write_text(text.replace("<sign>G</sign><line>2</line><clef-octave-change>-1</clef-octave-change>", xml)
                    .replace("<virtual-library>clefcore</virtual-library>", ""), encoding="utf-8")
    score, report = read_musicxml(path)
    assert score.parts[0].clefs[0][2] == clef and list(report.not_represented) == reported
    assert (score.parts[0].name, score.parts[0].instrument) == ("Guitar", "guitar")
