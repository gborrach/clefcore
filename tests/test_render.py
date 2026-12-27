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



def test_music_signs_inside_text_are_drawn_in_png(tmp_path):
    """The note of a metronome mark, the flat of a chord symbol and the f of words: characters of Verovio's font, which
    resvg cannot read from the SVG. Each must look like the outline that Verovio draws."""
    resvg = pytest.importorskip("resvg_py")
    Image = pytest.importorskip("PIL.Image")
    import io

    from clefcore.review.glyphs import _outlines, stand_ins, with_signs
    path = str(tmp_path / "signs.clef")
    ops.new(path, bars=3, parts="violin", tempo="96 1/4.")
    ops.edit(path, ["tempo b2.1 60 1/2", "chord symbol b2.1 Bbm7", "chord symbol b3.1 F#7", 'dyn b3.1 --text "molto f"'])
    ops.render(path, str(tmp_path / "signs.svg"))
    svg = (tmp_path / "signs.svg").read_text(encoding="utf-8")
    signs = sorted({c for c in svg if "\ue000" <= c <= "\uf8ff"})
    assert len(signs) >= 5
    font = tmp_path / "signs.ttf"
    found = stand_ins(svg)
    font.write_bytes(with_signs(svg)[1])

    def picture(shape, **fonts):
        page = f'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="300">{shape}</svg>'
        return Image.open(io.BytesIO(bytes(resvg.svg_to_bytes(svg_string=page, background="white", **fonts)))).convert("L")

    for sign, outline in _outlines("Leipzig", "".join(signs)).items():
        d = ""
        for line in outline:                        # the points again as a path, to draw it without a font
            d += f"M{line[0][0]} {line[0][1]}"
            for k, (x, y, on) in enumerate(line[1:], 1):
                d += f"L{x} {y}" if on and line[k - 1][2] else f" {x} {y}" if on else f"Q{x} {y}"
            d += "Z" if line[-1][2] else f" {line[0][0]} {line[0][1]}Z"
        drawn = picture(f'<path transform="translate(80,200) scale(0.2,-0.2)" d="{d}"/>')
        written = picture(f'<text x="80" y="200" font-family="Leipzig" font-size="200">{found[sign]}</text>',
                          font_files=[str(font)], skip_system_fonts=True)
        ink = sum(v < 128 for v in drawn.tobytes())
        different = sum(abs(a - b) > 128 for a, b in zip(drawn.tobytes(), written.tobytes()))
        assert ink > 20 and different <= ink / 50, hex(ord(sign))
    ops.render(path, str(tmp_path / "signs.png"))
    assert (tmp_path / "signs.png").read_bytes()[:4] == b"\x89PNG"


@pytest.mark.parametrize("words", ["= 69", "Bm7", "molto", "漢字", "a * b # c", "Q &amp; A", "\U0001d11e x"])
def test_words_beside_a_music_sign_are_drawn_as_without_it(words):
    """resvg looked for the sign in the font of the words, and could take another font for all of them: boxes on macOS."""
    pytest.importorskip("resvg_py")
    pytest.importorskip("verovio")
    Image = pytest.importorskip("PIL.Image")
    import io

    from clefcore.review.render import to_png

    def picture(sign):
        return Image.open(io.BytesIO(to_png('<svg xmlns="http://www.w3.org/2000/svg" width="900" height="200"><text x="20" y="120" font-family="Times" '
                                            f'font-size="60">{words}{sign}</text></svg>'))).convert("L").point(lambda v: 255 * (v < 128))
    alone, both = picture(""), picture('<tspan font-family="Leipzig" font-size="60">\ueca5</tspan>')
    right = alone.getbbox()[2] if alone.getbbox() else 20                    # no box: a system without fonts
    assert both.crop((0, 0, right, 200)).tobytes() == alone.crop((0, 0, right, 200)).tobytes()
    assert both.crop((right, 0, 900, 200)).getbbox()                         # and the sign is there


def test_no_music_sign_is_left_for_the_other_fonts():
    pytest.importorskip("verovio")
    from clefcore.review.glyphs import stand_ins, with_signs
    svg = '<text>a # \ueca5<tspan font-family="Leipzig" font-size="9px">\ueca5#\uea64</tspan>c</text>'
    found = stand_ins(svg)
    assert set(found) == {"\ueca5", "\uea64"} and len(set(found.values()) - {"#"}) == 2
    changed, font = with_signs(svg)
    music = svg[svg.index("<tspan"):]                          # the sign in the words was not written by Verovio
    assert changed == svg.replace(music, music.translate(str.maketrans(found))) and font[:4] == b"\0\1\0\0"
    assert with_signs("<text>no sign</text>") is None


def test_outlines_with_every_kind_of_curve():
    from clefcore.review.glyphs import contours
    assert contours("M 0 0 L 10 0 Q 20 0 20 10 Z") == [[(0, 0, True), (10, 0, True), (20, 0, False), (20, 10, True)]]
    assert contours("M0 0h10v-5l-10-5zM30 0H40V5") == [[(0, 0, True), (10, 0, True), (10, -5, True), (0, -10, True)],
                                                        [(30, 0, True), (40, 0, True), (40, 5, True)]]
    line, = contours("M0 0c0 55 45 100 100 100s100-45 100-100")              # half a circle of radius 100, from two curves
    assert [p[:2] for p in line if p[2]][4] == (100, 100) and [p[:2] for p in line if p[2]][-1] == (200, 0)
    assert all(abs(((x - 100) ** 2 + y ** 2) ** 0.5 - 100) < 1.5 for x, y, on in line if on)
