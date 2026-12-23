"""Marks: ornaments, breath and caesura, arpeggio, single-note tremolo, let ring, fingering and
noteheads: in bar text, commands, clefcore/2, MusicXML (both ways), kern and describe."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from clefcore.interface import ops

BAR = ("b1 | R1: 1 C5 1/4 tr; 2 E5/diamond^2 1/4 mord; 3 C5+E5+G5 1/4 arp-up; 4 G5 1/4 breath trem3 | "
       "L1: 1 C3^5 1/2 lv; 3 G2/x 1/4 caes; 4 r 1/4 breath")


def _song(tmp_path):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=1, parts="piano")
    ops.write(path, BAR)
    return path


def test_bar_text_round_trip(tmp_path):
    path = _song(tmp_path)
    assert ops.show_text(path, long=True)["text"] == BAR


def test_musicxml_both_ways(tmp_path):
    path = _song(tmp_path)
    out = tmp_path / "s.musicxml"
    ops.export(path, str(out))
    root = ET.parse(out).getroot()
    tags = {e.tag for e in root.iter()}
    for tag in ("trill-mark", "mordent", "arpeggiate", "tremolo", "breath-mark", "caesura", "fingering", "notehead"):
        assert tag in tags, tag
    assert {t.get("type") for t in root.iter("tied")} == {"let-ring"}
    assert len(list(root.iter("arpeggiate"))) == 3                       # on every note of the chord
    back = str(tmp_path / "back.clef")
    r = ops.import_file(str(out), back)
    assert r["report"]["not_represented"] == {}
    assert ops.show_text(back, long=True)["text"] == BAR


def test_cleft_and_kern(tmp_path):
    path = _song(tmp_path)
    cleft = tmp_path / "s.cleft"
    ops.export(path, str(cleft))
    again = str(tmp_path / "again.clef")
    ops.import_file(str(cleft), again)
    assert ops.show_text(again, long=True)["text"] == BAR
    kern = tmp_path / "s.krn"
    ops.export(path, str(kern))
    text = kern.read_text(encoding="utf-8")
    assert "ccT" in text and "M" in text and ":" in text and "," in text


def test_commands(tmp_path):
    path = _song(tmp_path)
    ops.edit(path, ["ornament R1/b1.1 turn", "arpeggio R1/b1.3 down", "tremolo R1/b1.4 1", "fingering R1/b1.2 off",
                    "notehead R1/b1.2 slash", "unmark R1/b1.1 tr", "breath R1/b1.3", "lv R1/b1.1"])
    text = ops.show_text(path, long=True)["text"]
    assert "1 C5 1/4 turn lv; 2 E5/slash 1/4 mord; 3 C5+E5+G5 1/4 breath arp-down; 4 G5 1/4 breath trem1" in text
    for bad in ("arpeggio R1/b1.1", "tremolo R1/b1.1 5", "fingering R1/b1.1 7", "notehead R1/b1.1 star",
                "ornament R1/b1.1 shake", "ornament L1/b1.4 trill"):
        with pytest.raises(ops.ClefcoreError):
            ops.edit(path, [bad])


def test_described(tmp_path):
    text = ops.describe(_song(tmp_path))["text"]
    for words in ("C 5, quarter note, trill", "E 5 (diamond head) (finger 2), quarter note, mordent",
                  "arpeggiated upwards", "tremolo, three strokes, then a breath", "C 3 (finger 5), half note, let ring",
                  "quarter rest, then a breath"):
        assert words in text, words


@pytest.mark.parametrize("strokes", [1, 2, 3, 4])
def test_single_tremolo_replacement_and_removal(tmp_path, strokes):
    path = _song(tmp_path)
    ops.edit(path, [f"tremolo R1/b1.4 {strokes}"])
    xml = tmp_path / "tremolo.musicxml"
    ops.export(path, str(xml))
    assert [(x.get("type"), x.text) for x in ET.parse(xml).iter("tremolo")] == [("single", str(strokes))]
    restored = str(tmp_path / "restored.clef")
    ops.import_file(str(xml), restored)
    assert f"trem{strokes}" in ops.show_text(restored, long=True)["text"]
    ops.edit(restored, [f"unmark R1/b1.4 trem{strokes}"])
    assert "trem" not in ops.show_text(restored, long=True)["text"]
    if strokes == 4:
        xml.write_text(xml.read_text(encoding="utf-8").replace('tremolo type="single"', 'tremolo type="start"'), encoding="utf-8")
        result = ops.import_file(str(xml), str(tmp_path / "pair.clef"))
        assert "two-note tremolo without an end" in result["report"]["not_represented"]
