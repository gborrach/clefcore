"""The Audiveris adapter: a PDF or image of printed music becomes a score or a reference."""
from __future__ import annotations


import sys
import time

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
    assert r["report"]["notes"][0].startswith("recognised by Audiveris from scan.pdf: 1 page(s), 1 part(s), 4 bar(s)")
    c = ops.compare(path, scan)
    assert c["note_f1"] >= 0.9, c
    ops.reference(path, scan)
    assert ops.compare(path)["note_f1"] == c["note_f1"]


@pytest.fixture
def stand_in(tmp_path, monkeypatch):
    """A script in place of Audiveris, that gives back two movements and many warnings."""
    if sys.platform == "win32":
        pytest.skip("the stand-in program is a script")
    ops.new(str(tmp_path / "m.clef"), parts="violin", bars=1)
    ops.write(str(tmp_path / "m.clef"), "11 b1: C5/1")
    ops.export(str(tmp_path / "m.clef"), str(tmp_path / "m.mxl"))
    program = tmp_path / "audiveris"
    program.write_text(f"""#!/bin/sh
while [ "$1" != -output ]; do shift; done
cp "{tmp_path}/m.mxl" "$2/scan.mvt1.mxl"; cp "{tmp_path}/m.mxl" "$2/scan.mvt2.mxl"
echo 'INFO  [scan] Book 100 | 1 sheet(s) in scan.pdf'
echo 'WARN  [scan] Sheet 10 | zz comes first'
for k in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 22; do echo "WARN  [scan] Sheet 10 | warning $k"; done
""", encoding="utf-8")
    program.chmod(0o755)
    monkeypatch.setenv("CLEFCORE_AUDIVERIS", str(program))
    (tmp_path / "scan.pdf").write_bytes(b"%PDF-1.4")
    return program


def test_every_operation_gives_what_audiveris_said(tmp_path, stand_in, capsys):
    path, scan = str(tmp_path / "m.clef"), str(tmp_path / "scan.pdf")
    said = ops.import_file(scan, str(tmp_path / "read.clef"))["report"]["notes"]
    assert said[0].startswith("recognised by Audiveris from scan.pdf: 1 page(s), 1 part(s)") and "2 movements" in said[1]
    warnings = [x for x in said if x.startswith("Audiveris: ")]
    assert len(warnings) == 21 and "zz" in warnings[0] and "warning 1" in warnings[1] and warnings[-1] == "Audiveris: 3 more warnings"
    for answer in (ops.compare(path, scan), ops.reference(path, scan), ops.apply_structure(path, scan)):
        assert answer["notes"] == said
    from clefcore.interface import cli
    for command in ("compare", "reference", "apply-structure"):
        assert cli.main([command, path, scan]) == 0
        assert "Audiveris found 2 movements" in capsys.readouterr().out
    assert "notes" not in ops.compare(path) and "notes" not in ops.compare(path, str(tmp_path / "m.mxl"))


def test_after_the_time_limit_nothing_goes_on(tmp_path, stand_in):
    from clefcore.adapters.omr import recognise
    from clefcore.score.pitch import MusicError
    stand_in.write_text(f"#!/bin/sh\n(sleep 2; touch '{tmp_path}/went-on') &\nsleep 30\n", encoding="utf-8")
    start = time.monotonic()
    with pytest.raises(MusicError, match="did not finish in 1 s"):
        recognise(tmp_path / "scan.pdf", timeout=1)
    assert time.monotonic() - start < 10
    time.sleep(2)
    assert not (tmp_path / "went-on").exists()
