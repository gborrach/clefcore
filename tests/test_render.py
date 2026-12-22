"""The [render] extra: SVG of bars and MEI export through Verovio (skipped without it)."""
from __future__ import annotations

import re

import pytest

from clefcore.interface import ops

verovio = pytest.importorskip("verovio")


def _project(tmp_path, pickup=True):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=4, parts="piano,violin", pickup="1/4" if pickup else "")
    ops.write(path, ("b0 | piano.R1: 4 G4 1/4\n" if pickup else "") + "b1 | piano.R1: 1 C5 1\nb2 | piano.R1: 1 D5 1\n"
                    "b3 | piano.R1: 1 E5 1\nb2 | violin.11: 1 A4 1/2; 3 B4 1/2")
    return path


def _heads(path, bars):
    from clefcore.history.project import Project
    from clefcore.score.model import Score, id_text
    s: Score = Project.open(path).score
    return {id_text("n", h.id) for p in s.parts for e in p.events for h in e.heads
            if bars[0] <= s.bars[s.bar_of(e.onset)].number <= bars[1]}


def test_render_draws_the_bars_asked_with_their_ids(tmp_path):
    path = _project(tmp_path)
    r = ops.render(path, str(tmp_path / "x.svg"), bars="b2-b2")
    assert r["files"] == [str(tmp_path / "x.svg")]
    svg = (tmp_path / "x.svg").read_text(encoding="utf-8")
    assert svg.startswith("<svg") or "<svg" in svg[:200]
    assert set(re.findall(r'id="(n\d{6})"', svg)) == _heads(path, (2, 2))       # the pickup shifts nothing
    whole = ops.render(path, str(tmp_path / "all.svg"))
    drawn = set().union(*(re.findall(r'id="(n\d{6})"', open(f, encoding="utf-8").read()) for f in whole["files"]))
    assert drawn == _heads(path, (0, 3))


def test_render_selects_parts_and_refuses_too_much(tmp_path):
    path = _project(tmp_path)
    ops.render(path, str(tmp_path / "v.svg"), bars="b2-b2", parts="violin")
    svg = (tmp_path / "v.svg").read_text(encoding="utf-8")
    assert set(re.findall(r'id="(n\d{6})"', svg)) == _heads(path, (2, 2)) - _piano_heads(path)
    for kwargs, words in [({"bars": "b3-b1"}, "comes before"), ({"parts": "flute"}, "no part")]:
        with pytest.raises(ops.ClefcoreError) as exc:
            ops.render(path, str(tmp_path / "e.svg"), **kwargs)
        assert words in exc.value.message
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.render(path, str(tmp_path / "e.pdf"))
    assert ".svg or .png" in exc.value.message
    long = str(tmp_path / "long.clef")
    ops.new(long, bars=70)
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.render(long, str(tmp_path / "l.svg"))
    assert "at most 64 bars" in exc.value.message


def _piano_heads(path):
    from clefcore.history.project import Project
    from clefcore.score.model import id_text
    return {id_text("n", h.id) for e in Project.open(path).score.part("piano").events for h in e.heads}


def test_mei_export(tmp_path):
    path = _project(tmp_path, pickup=False)
    r = ops.export(path, str(tmp_path / "s.mei"))
    text = (tmp_path / "s.mei").read_text(encoding="utf-8")
    assert r["format"] == "mei" and "<mei" in text and 'pname="c"' in text and "<staffDef" in text


def test_png_of_bars_and_a_proof_of_the_whole_score(tmp_path):
    pytest.importorskip("resvg_py")
    import struct
    path = _project(tmp_path)
    r = ops.render(path, str(tmp_path / "b.png"), bars="b1-b2")
    data = (tmp_path / "b.png").read_bytes()
    width, height = struct.unpack(">II", data[16:24])
    assert r["files"] == [str(tmp_path / "b.png")] and data[:8] == b"\x89PNG\r\n\x1a\n" and width > height > 50
    long = str(tmp_path / "long.clef")
    ops.new(long, bars=120, parts="piano")
    ops.write(long, "\n".join(f"b{n} | R1: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4" for n in range(1, 121)))
    pages = ops.proof(long, str(tmp_path / "proof.png"))["files"]
    assert len(pages) > 1 and pages[0] == str(tmp_path / "proof-1.png")
    for f in pages:
        w, h = struct.unpack(">II", open(f, "rb").read()[16:24])
        assert h > w                                    # A4, upright
    svgs = ops.proof(long, str(tmp_path / "proof.svg"))["files"]
    assert len(svgs) == len(pages)


def test_a_pdf_proof(tmp_path):
    pytest.importorskip("resvg_py")
    pytest.importorskip("PIL")
    path = str(tmp_path / "long.clef")
    ops.new(path, bars=120, parts="piano", title="Proof")
    ops.write(path, "\n".join(f"b{n} | R1: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4" for n in range(1, 121)))
    pages = len(ops.proof(path, str(tmp_path / "p.svg"))["files"])
    assert ops.proof(path, str(tmp_path / "p.pdf"))["files"] == [str(tmp_path / "p.pdf")]
    data = (tmp_path / "p.pdf").read_bytes()
    assert data.startswith(b"%PDF") and data.count(b"/Type /Page\n") + data.count(b"/Type /Page ") + \
        data.count(b"/Type/Page") >= pages > 1
    with pytest.raises(ops.ClefcoreError):
        ops.render(path, str(tmp_path / "b.pdf"), bars="b1-b2")              # PDF is for proofs

