"""A <figured-bass> names no staff: the format has none there, and MuseScore does not come to an end on a file with one."""
from __future__ import annotations

from clefcore.editing.edit import apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter


def test_figures_keep_their_staff(tmp_path):
    score = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano",)), [
        "write b1 | R1: 1 C5 1 | L1: 1 C3 1/2; 3 D3 1/2", "figured-bass L/b1.1 6", "figured-bass L/b1.3 #", "figured-bass R/b1.3 7",
        "figured-bass L/b2.1 5", "figured-bass L/b2.4 6 4"]).score
    xml = to_musicxml(score)
    assert all("<staff>" not in x.split("</figured-bass>")[0] for x in xml.split("<figured-bass")[1:])
    path = tmp_path / "a.musicxml"
    path.write_text(xml, encoding="utf-8")
    rows = [[(d.staff, d.at, d.value) for d in s.parts[0].directions] for s in (score, read_musicxml(path)[0])]
    assert len(rows[0]) == 5 and rows[0] == rows[1]
