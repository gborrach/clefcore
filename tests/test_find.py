"""Queries on score-wide and staff-specific notation."""
import pytest

from clefcore import Project
from clefcore.interface import cli, ops
from clefcore.interface.mcp import TOOLS


@pytest.fixture
def piece(tmp_path):
    p = Project.new(tmp_path / "piece.clef", parts="piano,violin", bars=3)
    p.edit(['tempo b1 120 1/4 "Allegro con brio"', 'tempo b2.2 72.5 1/4. "Più mosso"',
            'tempo b3 72', 'text piano.L/b1.2 "Allegro"', 'dyn violin/b2.1 --text "sotto voce"',
            'rehearsal b2 "Trio"', 'text piano.R/b3.4 "fine"'])
    return p


def test_find_tempo_and_text(piece):
    assert [r["kind"] for r in piece.find(text="ALLEGRO")["found"]] == ["text", "tempo"]
    assert piece.find(text="SOTTO")["found"][0]["kind"] == "dyn"
    assert piece.find(text="Trio")["found"][0]["address"] == "b2.1"
    assert piece.find(tempo="Allegro con brio")["count"] == 1
    assert piece.find(tempo="sotto")["count"] == 0
    hit, = piece.find(bpm="145/2", tempo="PIÙ", text="mosso")["found"]
    assert hit["matched_by"] == ["text", "bpm", "tempo"]
    assert hit["address"] == "b2.2" and "1/4." in hit["event"]
    assert piece.find(bpm=72)["found"][0]["address"] == "b3.1"
    assert piece.find(bpm=108)["count"] == 0
    assert piece.find(tempo="allegro", bpm=72)["count"] == 2


def test_find_limits(piece):
    assert piece.find(text="allegro", range="piano.R/b1")["count"] == 1
    assert piece.find(text="allegro", range="piano.L/b1")["count"] == 2
    assert piece.find(tempo="allegro", range="b2-b3")["count"] == 0
    assert piece.find(bpm=120, range="missing/b1")["count"] == 0
    assert piece.find(text="sotto", range="piano/b2")["count"] == 0
    assert piece.find(text="sotto", range="violin/b2")["count"] == 1
    for value in (0, -1, "1/0", "nan", "fast"):
        with pytest.raises(ops.ClefcoreError, match="positive BPM"):
            piece.find(bpm=value)
    with pytest.raises(ops.ClefcoreError):
        piece.find(text="   ")


def test_cli_and_mcp(piece, capsys):
    assert cli.main(["find", piece.path, "--tempo", "con brio", "--bpm", "120", "--text", "sotto"]) == 0
    out = capsys.readouterr().out
    assert "Allegro con brio" in out and "sotto voce" in out and "2 found" in out
    tool = next(t for t in TOOLS if t["name"] == "find")
    assert {"text", "bpm", "tempo"} <= tool["inputSchema"]["properties"].keys()


def test_find_musicxml_roundtrip(piece, tmp_path):
    xml = tmp_path / "piece.musicxml"
    piece.export(str(xml))
    imported = Project.import_file(xml, tmp_path / "again.clef")
    for args in (dict(tempo="con brio"), dict(bpm=72.5), dict(text="sotto voce"), dict(text="trio")):
        same = [[{k: v for k, v in hit.items() if k != "id"} for hit in p.find(**args)["found"]] for p in (imported, piece)]
        assert same[0] == same[1]


def test_find_and_summary_of_a_melody(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=3, parts="violin")
    ops.write(path, "b1 | 11: 1 C5 1/4 stacc; 2 D5 1/4; 3 E5 1/2\nb2 | 11: 1 C6 1/4; 2 D6 1/4; 3 G3 1/2")
    assert [h["address"] for h in ops.find(path, "C5 1/4; D5 1/4")["found"]] == ["11/b1.1"]
    assert [h["address"] for h in ops.find(path, "C; D")["found"]] == ["11/b1.1", "11/b2.1"]
    assert ops.find(path, mark="stacc")["count"] == 1 and ops.find(path, pitch="E5")["count"] == 1
    assert ops.find(path, out_of_range=True)["count"] == 0
    assert ops.find(path, pitch="C", range="b2")["found"][0]["address"] == "11/b2.1"
    s = ops.summary(path)["parts"][0]
    assert (s["note_count"], s["lowest"], s["highest"], s["empty_bars"]) == (6, "G3", "D6", [3])
    with pytest.raises(ops.ClefcoreError):
        ops.find(path)
