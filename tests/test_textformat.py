"""clefcore/2: lossless text, history chunks and .cleft files."""
from __future__ import annotations

import pytest

from clefcore.interface import ops
from clefcore.editing.edit import apply_batch
from clefcore.score.model import canonical, new_score
from clefcore.score.pitch import MusicError, parse_key, parse_meter
from clefcore.formats.textformat import dumps, loads, to_document


def _rich():
    s = new_score(parse_meter("3/4"), parse_key("Eb"), 4, ("piano", "voice"))
    return apply_batch(s, [
        "add pickup 1/4",
        "write b0 | piano.R1: 3 gD5 1/16; 3 Eb5 1/4",
        "write b1 | piano.R1: 1 C5~ 1/2; 3 C5 1/8; 3+1/8 r 1/8 | piano.R2: 1 G4 1/4; 2 Ab4 1/2 | piano.L1: 1 R 3/4",
        "write b2 | piano.R1: 1 C5~L1 1/4; 2 D5 1/4 stacc; 3 E5 1/4 ferm | piano.L1: 1 r 1/4; 2 C5 1/4; 3 r 1/4",
        "write b1 | voice.11: 1 Bb4 1/4; 2 C5 1/4; 3 D5 1/4",
        'lyrics voice.11/b1.1 "Sun‿a- men; two"',
        "write b3 | piano.R1: 1 C5 1/12; 1+1/12 D5 1/12; 1+1/6 E5 1/12; 2 F5 1/2",
        "slur piano.R1/b1.1 b2.3", "dyn piano/b1.1 p", "barline b2 double", "repeat b1-b2",
    ]).score


def test_a_score_reads_back_identical():
    s = _rich()
    text = dumps(to_document(s))
    assert "b2 R1: 1 C5~L1 1/4" in text and "!lyric:1:begin:" in text
    assert canonical(loads(text)) == canonical(s)


def test_lines_are_reused_after_an_edit():
    s = _rich()
    d = to_document(s)
    t = apply_batch(s, ["transpose piano.R1/b2 up M2"]).score
    assert to_document(t, s, d) == to_document(t)
    changed = [a for a, b in zip(d["parts"][0]["music"], to_document(t)["parts"][0]["music"]) if a != b]
    assert len(changed) == 1 and changed[0].startswith("b2 R1:")


def test_a_cleft_file_exports_and_imports_losslessly(tmp_path):
    path = str(tmp_path / "s.clef")
    ops.import_file(str(_xml(tmp_path)), path)
    ops.edit(path, ["transpose b1 up M2"])
    assert ops.export(path, str(tmp_path / "s.cleft"))["format"] == "cleft"
    r = ops.import_file(str(tmp_path / "s.cleft"), str(tmp_path / "t.clef"))
    assert r["lossless"]
    from clefcore.history.project import Project
    assert canonical(Project.open(str(tmp_path / "t.clef")).score) == canonical(Project.open(path).score)


def _xml(tmp_path):
    from clefcore.formats.musicxml import to_musicxml
    out = tmp_path / "s.musicxml"
    out.write_text(to_musicxml(_rich()), encoding="utf-8")
    return out


def test_a_damaged_text_is_refused():
    text = dumps(to_document(_rich()))
    for broken in (text.replace("b2 R1:", "b2 R9:"), text.replace(" 1/4 stacc", " 1/4 stacc !odd"), "[1]", "{"):
        with pytest.raises(MusicError):
            loads(broken)


# ---- history in clefcore/2 -------------------------------------------------------------------

def _chunks(path):
    import json
    import zipfile
    with zipfile.ZipFile(path) as z:
        return [json.loads(z.read(n)) for n in sorted(z.namelist()) if n.startswith("history/chunk-")]


def test_history_chunks_are_clefcore2_and_patches_replace_lines(tmp_path):
    from clefcore.history.project import CHUNK, Project
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=8, parts="piano")
    ops.write(path, "\n".join(f"b{n} | R1: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4" for n in range(1, 9)))
    ops.edit(path, ["transpose b3 up M2"])
    chunk = _chunks(path)[0]
    assert chunk["format"] == "clefcore/2" and isinstance(chunk["state"]["parts"][0]["music"], list)
    assert [op["path"] for op in chunk["patches"][-1]] == ["/parts/0/music/2"]       # one line: bar 3
    for k in range(CHUNK + 3):                                                        # across chunks
        ops.edit(path, [f"transpose b{k % 8 + 1} {'up' if k // 8 % 2 == 0 else 'down'} P8"])
    p = Project.open(path)
    assert len(p.chunks) == 2
    for n in range(p.version + 1):
        p.state(n)                                                                    # checked by hash
    ops.restore(path, 2)
    assert canonical(Project.open(path).score) == canonical(p.state(2))


def test_an_older_project_keeps_working_and_upgrades(tmp_path):
    from clefcore.score.model import to_dict
    from clefcore.history.project import Project
    path = str(tmp_path / "old.clef")
    ops.new(path, bars=4, parts="piano")
    p = Project.open(path)
    p.chunks = [{"first": 0, "state": to_dict(p.score), "patches": []}]          # an older chunk layout7
    p.save()
    for k in range(1, 5):
        ops.write(path, f"b{k} | R1: 1 C5 1")
    assert "format" not in _chunks(path)[0] and len(_chunks(path)[0]["patches"]) == 4
    before = [canonical(Project.open(path).state(n)) for n in range(5)]
    assert ops.upgrade(path)["upgraded_chunks"] == 1 and ops.upgrade(path)["upgraded_chunks"] == 0
    assert _chunks(path)[0]["format"] == "clefcore/2"
    assert [canonical(Project.open(path).state(n)) for n in range(5)] == before
    ops.write(path, "b1 | R1: 1 D5 1")
    assert ops.compact(path, 1)["merged"] and _chunks(path)[0]["format"] == "clefcore/2"
