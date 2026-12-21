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
        ops.proof(path, str(tmp_path / "p.pdf"), engine="lilypond")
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
