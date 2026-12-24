"""Courtesy accidentals: cautionary (parentheses) and editorial (brackets)."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from clefcore.interface import ops


def _song(tmp_path):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=2, parts="piano", key="G")
    ops.write(path, "b1 | R1: 1 F#5 1/4; 2 Fn5 1/4; 3 F5 1/2 | L1: 1 G3 1/1\n"
                    "b2 | R1: 1 F#5? 1/4; 2 F#5?? 1/4; 3 C5 1/2 | L1: 1 G3 1/1")
    return path


def test_courtesy_is_written_read_and_kept_everywhere(tmp_path):
    path = _song(tmp_path)
    bar2 = ops.show_text(path, "b2", long=True)["text"]
    assert "F#5? 1/4" in bar2 and "F#5?? 1/4" in bar2
    out = tmp_path / "s.musicxml"
    ops.export(path, str(out))
    accs = [a for a in ET.parse(out).iter("accidental")]
    shown = [(a.text, a.get("cautionary"), a.get("editorial")) for a in accs]
    assert ("sharp", "yes", None) in shown and ("sharp", None, "yes") in shown
    back = str(tmp_path / "back.clef")
    ops.import_file(str(out), back)
    assert ops.show_text(back, "b2", long=True)["text"].count("?") == 3
    cleft = tmp_path / "s.cleft"
    ops.export(path, str(cleft))
    again = str(tmp_path / "again.clef")
    ops.import_file(str(cleft), again)
    assert ops.show_text(again, "b2", long=True)["text"] == bar2
    kern = tmp_path / "s.krn"
    ops.export(path, str(kern))
    assert "f#X" in kern.read_text(encoding="utf-8")


def test_the_courtesy_command(tmp_path):
    path = _song(tmp_path)
    ops.edit(path, ["courtesy b1.1:F#5", "courtesy R1/b1.3 editorial", "courtesy R1/b2.1 off"])
    text = ops.show_text(path, "b1-b2", long=True)["text"]
    assert "F#5? 1/4" in text.split("\n")[0] and "Fn5?? 1/2" not in text and "F5?? 1/2" in text
    assert "1 F#5 1/4" in text.split("\n")[1]
    for bad in (["courtesy R1/b1.1 loud"], ["courtesy L/b1.1:C3"]):
        with pytest.raises(ops.ClefcoreError):
            ops.edit(path, bad)


def test_moving_a_tie_into_another_voice_is_a_change(tmp_path):
    path = str(tmp_path / "t.clef")
    ops.new(path, bars=2, parts="piano")
    ops.write(path, "b1 | R1: 1 C5~ 1/1 | R2: 1 r 1/1\nb2 | R1: 1 C5 1/1 | R2: 1 C5 1/1")
    assert ops.edit(path, ["tie R1/b1.1:C5 to R2"])["changed"]


def test_transposing_part_courtesy_uses_written_key_after_change(tmp_path):
    from clefcore.editing.edit import apply_batch
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.formats.musicxml_reader import read_musicxml
    from clefcore.score.model import new_score
    from clefcore.score.pitch import parse_key, parse_meter

    score = new_score(parse_meter("4/4"), parse_key("G"), 2, ("clarinet-bb",))
    score = apply_batch(score, ["key b2 C", "write b1 | 11: 1 F#5? 1", "write b2 | 11: 1 F5?? 1"]).score
    path = tmp_path / "clarinet.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    assert [k.text for k in ET.parse(path).iter("fifths")] == ["3", "2"]
    restored, _ = read_musicxml(path)
    assert [(h.pitch, h.courtesy) for e in restored.parts[0].events for h in e.heads] == [
        (h.pitch, h.courtesy) for e in score.parts[0].events for h in e.heads]


def test_a_plain_accidental_that_is_not_needed(tmp_path):
    path = str(tmp_path / "p.clef")
    ops.new(path, bars=1, parts="flute", key="G")
    ops.write(path, "b1 | 11: 1 F#5! 1/4; 2 F#5 1/4; 3 C5 1/4; 4 Fn5 1/4")
    ops.edit(path, ["courtesy b1.3 plain"])
    line = ops.show_text(path, "b1", long=True)["text"]
    assert "F#5! 1/4" in line and "C5! 1/4" in line
    out = tmp_path / "p.musicxml"
    ops.export(path, str(out))
    shown = [(a.text, a.get("parentheses")) for a in ET.parse(out).iter("accidental")]
    assert shown == [("sharp", "no"), ("natural", "no"), ("natural", None)]
    for name in ("p.musicxml", "p.cleft"):
        ops.export(path, str(tmp_path / name))
        ops.import_file(str(tmp_path / name), str(tmp_path / f"{name}.clef"))
        assert ops.show_text(str(tmp_path / f"{name}.clef"), "b1", long=True)["text"] == line


def test_import_keeps_a_plain_accidental_only_where_it_is_not_needed(tmp_path):
    path = _song(tmp_path)
    out = tmp_path / "s.musicxml"
    ops.export(path, str(out))
    text = out.read_text(encoding="utf-8").replace(' cautionary="yes" parentheses="yes"', "").replace(' editorial="yes" bracket="yes"', "")
    out.write_text(text, encoding="utf-8")
    back = str(tmp_path / "back.clef")
    ops.import_file(str(out), back)
    assert ops.show_text(back, "b1-b2", long=True)["text"].count("!") == 2        # not the natural that bar 1 needs
