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


def _heights(file):
    """The heights of the first staves of an SVG page, in millimetres on A4."""
    import re
    text = open(file, encoding="utf-8").read()
    width = float(re.findall(r'viewBox="([^"]+)"', text)[-1].split()[2])
    if 'class="StaffLines"' in text:
        ys = [float(y) for y in re.findall(r'class="StaffLines"[^>]*points="[\d.]+,([\d.]+)', text)]
    else:
        ys = [float(y) for staff in text.split('class="staff"')[1:] for y in re.findall(r'd="M[\d.]+ ([\d.]+) L', staff)[:5]]
    return {round((max(ys[k:k + 5]) - min(ys[k:k + 5])) / width * 210, 1) for k in range(0, len(ys), 5)}


@pytest.mark.parametrize("engine, usual", [("verovio", 7.2), ("musescore", 7.0)])
def test_the_staff_size_is_in_millimetres(tmp_path, engine, usual):
    from clefcore.adapters.extras import MissingComponent
    from clefcore.review.render import find_musescore
    if engine == "verovio":
        pytest.importorskip("verovio")
    else:
        try:
            find_musescore()
        except MissingComponent:
            pytest.skip("MuseScore is not installed")
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=3, parts="piano")
    ops.write(path, "R1 b1: " + " | ".join(["C5/16 D5 E5 F5 G5 A5 B5 C6"] * 1 + ["C5/1"] * 2), fill=True)
    for size, height in ((None, usual), (4, 4.0), (5.5, 5.5), ("9.5", 9.5)):
        assert _heights(ops.proof(path, str(tmp_path / "p.svg"), engine=engine, staff_size=size)["files"][0]) == {height}


def test_a_smaller_staff_puts_more_bars_on_a_line(tmp_path):
    pytest.importorskip("verovio")
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=12, parts="violin")
    ops.write(path, "11 b1: " + " | ".join(["C5/16 D5 E5 F5 G5 A5 B5 C6 C5 D5 E5 F5 G5 A5 B5 C6"] * 12))

    def lines(**given):
        return sum(open(f, encoding="utf-8").read().count('class="system"') for f in ops.render(path, str(tmp_path / "a.svg"), **given)["files"])
    assert lines(staff_size=4) < lines() == lines(staff_size=7.2) < lines(staff_size=9.5)


@pytest.mark.parametrize("engine", ["verovio", "musescore"])
@pytest.mark.parametrize("size, says", [(3, "from 4 to 9.5"), (float("inf"), "from 4 to 9.5"), (float("nan"), "must be a number"), ("big", "must be a number"),
                                        (True, "must be a number"), (0, "from 4 to 9.5")])
def test_a_staff_size_that_cannot_be(tmp_path, engine, size, says):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=1, parts="violin")
    for draw in (ops.render, ops.proof):
        with pytest.raises(ops.ClefcoreError, match=says) as said:
            draw(path, str(tmp_path / "a.svg"), engine=engine, staff_size=size)
        assert said.value.code == 2
