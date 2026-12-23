"""The MuseScore proof: an installed MuseScore 4 engraves clefcore's MusicXML (skipped without it)."""
from __future__ import annotations

import pytest

from clefcore.interface import ops


def test_proof_through_musescore(tmp_path, monkeypatch):
    from clefcore.adapters.extras import MissingComponent
    from clefcore.review.render import find_musescore
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=2, parts="piano")
    ops.write(path, "b1 | R1: 1 C5 1/4; 2 E5? 1/4; 3 G5 1/2 | L1: 1 C3 1")
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.proof(path, str(tmp_path / "p.pdf"), engine="other")
    assert "musescore" in exc.value.message
    try:
        find_musescore()
    except MissingComponent:
        monkeypatch.setenv("CLEFCORE_MUSESCORE", str(tmp_path / "none"))
        with pytest.raises(ops.ClefcoreError) as exc:
            ops.proof(path, str(tmp_path / "p.pdf"), engine="musescore")
        assert exc.value.code == 4
        pytest.skip("MuseScore is not installed")
    pdf = ops.proof(path, str(tmp_path / "p.pdf"), engine="musescore")["files"]
    assert pdf == [str(tmp_path / "p.pdf")] and (tmp_path / "p.pdf").read_bytes()[:5] == b"%PDF-"
    png = ops.proof(path, str(tmp_path / "page.png"), engine="musescore")["files"]
    assert png == [str(tmp_path / "page-1.png")]
    assert (tmp_path / "page-1.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_verovio_says_which_breaks_it_does_not_draw(tmp_path):
    pytest.importorskip("verovio")
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=6, parts="violin")
    assert "warnings" not in ops.render(path, str(tmp_path / "a.svg"))
    ops.edit(path, ["bar b1 system-break on", "bar b3 system-break on", "bar b5 page-break on"])
    assert ops.render(path, str(tmp_path / "a.svg"))["warnings"][0].startswith("2 system or page breaks are not drawn")
    assert ops.render(path, str(tmp_path / "a.svg"), bars="b2-b3")["warnings"][0].startswith("1 system or page break is")
    assert "warnings" not in ops.render(path, str(tmp_path / "a.svg"), bars="b3-b4")       # the break is where it starts
    assert "musescore" in ops.proof(path, str(tmp_path / "p.svg"))["warnings"][0]


def test_musescore_draws_the_breaks(tmp_path):
    import re
    from clefcore.adapters.extras import MissingComponent
    from clefcore.review.render import find_musescore
    try:
        find_musescore()
    except MissingComponent:
        pytest.skip("MuseScore is not installed")
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=8, parts="violin")

    def staves(files):
        """The lines of music on each page: five staff lines each."""
        return [len(re.findall('class="StaffLines"', open(f, encoding="utf-8").read())) // 5 for f in files]
    assert staves(ops.render(path, str(tmp_path / "a.svg"), engine="musescore")["files"]) == [1]
    ops.edit(path, ["bar b3 system-break on", "bar b7 page-break on"])
    result = ops.render(path, str(tmp_path / "a.svg"), engine="musescore")
    assert staves(result["files"]) == [2, 1] and "warnings" not in result
    assert staves(ops.render(path, str(tmp_path / "b.svg"), bars="b2-b4", engine="musescore")["files"]) == [2]
    assert staves(ops.proof(path, str(tmp_path / "p.svg"), engine="musescore")["files"]) == [2, 1]
    with pytest.raises(ops.ClefcoreError):
        ops.render(path, str(tmp_path / "a.pdf"), engine="musescore")
