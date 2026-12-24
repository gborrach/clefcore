"""`compare` finds the bars and notes that differ."""
from clefcore.formats.musicxml import to_musicxml
from clefcore.history.project import Project
from clefcore.interface import ops

from helpers import piece


def test_compare_finds_seeded_errors(tmp_path):
    from clefcore.formats.midi import to_midi
    ref = tmp_path / "ref.mid"
    path = str(tmp_path / "a.clef")
    Project.create(path, piece())
    ref.write_bytes(to_midi(piece()))
    assert not ops.compare(path, str(ref))["same"]                 # it holds the notes of the ornaments
    ref.write_bytes(to_midi(piece(), ornaments=False))
    same = ops.compare(path, str(ref))
    assert same["same"] and same["note_f1"] == 1.0
    ops.edit(path, ["pitch b1.1:D5 E5", "delete b1.3:C5"])
    diff = ops.compare(path, str(ref))
    bar1 = next(b for b in diff["bars"] if b["bar"] == 1 and b["part"] == "piano")
    assert bar1["extra"] == ["b1.1:E5"] and any(m.startswith("b1.1:D5") for m in bar1["missing"])
    assert diff["note_f1"] < 1.0 and not diff["same"]
    xml = tmp_path / "ref.musicxml"
    xml.write_text(to_musicxml(piece()), encoding="utf-8")
    ops.edit(path, ["pitch b1.4:F5 E#5"])
    spelled = ops.compare(path, str(xml))
    assert any("spelled E#5" in s for b in spelled["bars"] for s in b.get("spelling", []))


def test_compare_reports_the_bars_whose_written_notes_differ(tmp_path):
    """A note tied across a bar line is cut at the bar line: a changed bar does not drag in the
    bar a tie joins it to, and a tie that alone changed is reported where it starts."""
    def project(name, bars):
        path = str(tmp_path / name)
        ops.new(path, bars=3, parts="violin")
        ops.write(path, "\n".join(bars))
        return path
    a = project("a.clef", ["b1 | 11: 1 C5 1/2; 3 E5~ 1/2", "b2 | 11: 1 E5 1/4; 2 F5 1/4; 3 G5 1/2",
                           "b3 | 11: 1 C5~ 1/2; 3 C5 1/2"])
    b = project("b.clef", ["b1 | 11: 1 C5 1/2; 3 E5 1/2", "b2 | 11: 1 F#5 1/4; 2 G5 1/4; 3 A5 1/2",
                           "b3 | 11: 1 C5 1/2; 3 C5 1/2"])
    diff = ops.compare(a, b)
    assert sorted({x["bar"] for x in diff["bars"]}) == [2, 3]
