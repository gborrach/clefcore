"""How chord symbols are spelled, and their inversions."""
import re

import pytest

from clefcore import Project
from clefcore.editing.cleftext import show_settings
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.interface import ops
from clefcore.interface.ops import ClefcoreError
from clefcore.score.harmony import inversion, read_symbol


@pytest.fixture
def song(tmp_path):
    return Project.new(str(tmp_path / "s.clef"), bars=2, parts="violin")


def chord(p):
    d, = ops._open(p.path).score.parts[0].directions
    return d.value, dict(d.look).get("spelling", "")


def read(tmp_path, p, change=lambda t: t):
    file = tmp_path / "s.musicxml"
    file.write_text(change(to_musicxml(ops._open(p.path).score)), encoding="utf-8")
    score, report = read_musicxml(file)
    d, = score.parts[0].directions
    return file.read_text(encoding="utf-8"), (d.value, dict(d.look).get("spelling", "")), score, report


@pytest.mark.parametrize("typed, value, spelling", [
    ("Cm7", "Cm7", ""), ("Cmi7", "Cm7", "mi7"), ("Cmin7", "Cm7", "min7"), ("C-7", "Cm7", "-7"), ("CM7", "Cmaj7", "M7"), ("CMaj9", "Cmaj9", "Maj9"),
    ("CΔ", "Cmaj7", "Δ"), ("C+", "Caug", "+"), ("C7+", "Caug7", "7+"), ("C°7", "Cdim7", "°7"), ("Cø", "Cm7b5", "ø"), ("C-7(b5)/Gb", "Cm7b5/Gb", "-7(b5)"),
    ("Csus", "Csus4", "sus"), ("C7sus4", "Csus4add7", "7sus4"), ("C9sus", "Csus4add7add9", "9sus"), ("C6/9", "C6add9", "6/9"), ("C6/9/E", "C6add9/E", "6/9"),
    ("C7(#9,b13)", "C7#9b13", "7(#9,b13)"), ("C(b5)", "C(b5)", ""), ("Cno3", "Cno3", ""), ("Comit3", "Cno3", "omit3"), ("CmM7", "CmMaj7", "mM7"),
    ("B♭7", "Bb7", ""), ("N.C.", "N.C.", ""), ("NC", "N.C.", "NC"),
])
def test_a_spelling_is_read_kept_and_printed(song, tmp_path, typed, value, spelling):
    assert read_symbol(typed) == (value, spelling)
    song.edit([f'chord symbol b1.1 "{typed}"'])
    assert chord(song) == (value, spelling)
    xml, back, score, report = read(tmp_path, song)
    assert back == (value, spelling) and not report.kept and not report.not_represented
    if spelling:
        assert f'text="{spelling}"' in xml
        row = song.view("notation")["notation"]["parts"][0]["directions"][0]
        assert (row["value"], row["spelling"]) == (value, spelling)


@pytest.mark.parametrize("bad", ["H7", "Cxyz", "C7x9", "C-5", "c7", "C(", "C/H"])
def test_what_is_no_chord(bad):
    with pytest.raises(ValueError):
        read_symbol(bad)


def test_the_command_changes_only_the_print(song, tmp_path):
    song.edit(["chord symbol b1.1 Dm7", 'spelling chord b1.1 "mi7"'])
    assert chord(song) == ("Dm7", "mi7") and 'spelling chord b1.1 "mi7"' in show_settings(ops._open(song.path).score)
    song.edit(["transpose b1-b2 up M2"])
    assert chord(song) == ("Em7", "mi7")
    song.edit(["spelling chord b1.1 auto"])
    assert chord(song) == ("Em7", "")
    song.edit(["chord symbol b1.1 N.C.", 'spelling chord b1.1 ""'])
    xml, back, _, _ = read(tmp_path, song)
    assert back == ("N.C.", " ") and '<root-step text="">' in xml and '<kind text="">none</kind>' in xml
    with pytest.raises(ClefcoreError):
        song.edit(["spelling chord b2.1 mi7"])


@pytest.mark.parametrize("kind, value, spelling", [
    ('<kind text="7" use-symbols="yes">minor-seventh</kind>', "Dm7", "-7"), ('<kind text="7">minor-seventh</kind>', "Dm7", "7"),
    ('<kind text="H7">none</kind>', "N.C.", "H7"), ('<kind>minor-seventh</kind>', "Dm7", ""), ('<kind text="a &lt; &quot;b&quot;">minor</kind>', "Dm", 'a < "b"'),
    ('<kind text="-7(b5)" use-symbols="yes">half-diminished</kind>', "Dm7b5", "-7(b5)"),
])
def test_what_files_print(song, tmp_path, kind, value, spelling):
    song.edit(["chord symbol b1.1 Dm7"])
    _, back, score, report = read(tmp_path, song, lambda t: re.sub("<kind.*?</kind>", lambda m: kind, t))
    assert back == (value, spelling) and not report.not_represented
    (tmp_path / "t.musicxml").write_text(to_musicxml(score), encoding="utf-8")
    d, = read_musicxml(tmp_path / "t.musicxml")[0].parts[0].directions
    assert (d.value, dict(d.look).get("spelling", "")) == back


def test_degrees_that_the_spelling_has_are_not_printed_twice(song, tmp_path):
    song.edit(["chord symbol b1.1 C7sus4"])
    assert '<degree print-object="no">' in read(tmp_path, song)[0]
    song.edit(["chord symbol b1.1 Csus4add7"])
    assert '<degree>' in read(tmp_path, song)[0]


@pytest.mark.parametrize("symbol, number", [
    ("C", 0), ("C/E", 1), ("Cm/Eb", 1), ("Cm/E", 0), ("C/G", 2), ("Cdim/Gb", 2), ("C7/Bb", 3), ("Cmaj7/B", 3), ("Cmaj7/Bb", 0), ("C6/A", 3), ("C/A", 0),
    ("C9/D", 4), ("C/D", 0), ("F#7/A#", 1), ("Csus4/F", 1), ("N.C.", 0)])
def test_the_inversion(song, tmp_path, symbol, number):
    assert inversion(symbol) == number
    song.edit([f"chord symbol b1.1 {symbol}"])
    xml, _, _, report = read(tmp_path, song)
    assert (f"<inversion>{number}</inversion>" in xml) == bool(number) and not report.kept
    assert ("inversion" in str(song.describe())) == bool(number)


def test_another_inversion_of_a_file_is_kept(song, tmp_path):
    song.edit(["chord symbol b1.1 C/E"])
    _, _, score, report = read(tmp_path, song, lambda t: t.replace("<inversion>1<", "<inversion>3<"))
    assert "inversion" in report.kept
    assert re.findall("<inversion>.</inversion>", to_musicxml(score)) == ["<inversion>3</inversion>"]
