"""The Audiveris adapter: a PDF or image of printed music becomes a score or a reference."""
from __future__ import annotations


import pytest

from clefcore.interface import ops


def _scan(tmp_path):
    """A one-page PDF of four bars drawn by clefcore's proof (the [render] extra)."""
    pytest.importorskip("verovio")
    pytest.importorskip("PIL")
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=4, parts="piano")
    ops.write(path, "b1 | R1: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4 | L1: 1 C3 1\n"
                    "b2 | R1: 1 G5 1/2; 3 E5 1/2 | L1: 1 G2 1\n"
                    "b3 | R1: 1 F5 1/4; 2 E5 1/4; 3 D5 1/4; 4 B4 1/4 | L1: 1 G2 1\n"
                    "b4 | R1: 1 C5 1 | L1: 1 C3 1")
    ops.proof(path, str(tmp_path / "scan.pdf"))
    return path, str(tmp_path / "scan.pdf")


def test_without_audiveris(tmp_path, monkeypatch):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=1, parts="piano")
    (tmp_path / "page.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    monkeypatch.setenv("CLEFCORE_AUDIVERIS", str(tmp_path / "none"))
    for call in (lambda: ops.import_file(str(tmp_path / "page.png"), str(tmp_path / "n.clef")),
                 lambda: ops.reference(path, str(tmp_path / "page.png")),
                 lambda: ops.compare(path, str(tmp_path / "page.png"))):
        with pytest.raises(ops.ClefcoreError) as exc:
            call()
        assert exc.value.code == 4 and "CLEFCORE_AUDIVERIS" in exc.value.message


def test_the_missing_component_error_names_the_official_download(monkeypatch):
    from clefcore.adapters import omr
    from clefcore.adapters.extras import MissingComponent
    monkeypatch.delenv("CLEFCORE_AUDIVERIS", raising=False)
    monkeypatch.setattr(omr.shutil, "which", lambda name: None)
    monkeypatch.setattr(omr, "AUDIVERIS_APPS", ())
    with pytest.raises(MissingComponent) as exc:
        omr.find_audiveris()
    assert "https://github.com/Audiveris/audiveris/releases" in str(exc.value)
    assert "audiveris.com" not in str(exc.value)


def test_a_scan_read_back(tmp_path):
    from clefcore.adapters.extras import MissingComponent
    from clefcore.adapters.omr import find_audiveris
    try:
        find_audiveris()
    except MissingComponent:
        pytest.skip("Audiveris is not installed")
    path, scan = _scan(tmp_path)
    r = ops.import_file(scan, str(tmp_path / "read.clef"))
    assert r["report"]["notes"][0].startswith("recognised by Audiveris from scan.pdf")
    c = ops.compare(path, scan)
    assert c["note_f1"] >= 0.9, c
    ops.reference(path, scan)
    assert ops.compare(path)["note_f1"] == c["note_f1"]
