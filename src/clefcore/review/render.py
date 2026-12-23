"""The `[render]` extra: SVG or PNG of selected bars, a proof of the
whole score page by page (PNG, SVG or one PDF), and MEI export, drawn by Verovio with its default
engraving; PNG through resvg, PDF through Pillow. Each is imported only here, when needed.

The SVG keeps clefcore's ids: each note head's element has the id of the head (`n000123`), so an
agent can map what it sees back to the notes of the score.
"""
from __future__ import annotations

from pathlib import Path

from ..collector import resume
from ..adapters.extras import MissingComponent
from ..score.model import Score, excerpt, only_parts
from ..formats.musicxml import to_musicxml
from ..score.pitch import MusicError

MAX_BARS = 64                       # bars in one render: images are for checking passages
PAGE_WIDTH, PAGE_HEIGHT = 2100, 2970   # A4 in Verovio units (tenths of a millimetre at scale 100)


def _toolkit(pages: bool = False):
    """Bars: one page as wide as the music. Pages (a proof): A4 pages with page numbers."""
    resume()
    try:
        import verovio  # noqa: PLC0415
    except ImportError:
        raise MissingComponent("this needs Verovio: pip install 'clefcore[render]'") from None
    if hasattr(verovio, "enableLog"):           # warnings go to the toolkit's log, not to stderr
        verovio.enableLog(verovio.LOG_OFF)
    tk = verovio.toolkit()
    if pages:
        tk.setOptions({"pageWidth": PAGE_WIDTH, "pageHeight": PAGE_HEIGHT, "breaks": "auto"})
    else:
        tk.setOptions({"pageWidth": PAGE_WIDTH, "adjustPageHeight": True, "adjustPageWidth": True,
                       "header": "none", "footer": "none", "breaks": "auto"})
    return tk


def verovio_version() -> str:
    return _toolkit().getVersion()


def _load(score: Score, parts: list[str] | None, pages: bool = False):
    tk = _toolkit(pages)
    if not tk.loadData(to_musicxml(only_parts(score, parts), ids=True)):
        raise MusicError("Verovio could not read the score: " + tk.getLog().strip()[:300])
    return tk


def _range(score: Score, first: int | None, last: int | None, limit: int = 0) -> tuple[int, int]:
    i = score.bar_index(first) if first is not None else 0
    j = score.bar_index(last) if last is not None else len(score.bars) - 1
    if j < i:
        raise MusicError("the range ends before it starts")
    if limit and j - i + 1 > limit:
        raise MusicError(f"render draws at most {limit} bars at a time; give a range, e.g. "
                         f"b{score.bars[i].number}-b{score.bars[min(j, i + limit - 1)].number}")
    return i, j


def render_svg(score: Score, first: int | None = None, last: int | None = None,
               parts: list[str] | None = None) -> list[str]:
    """SVG pages of bars first..last (bar numbers; default all) of the given parts (default all)."""
    if not score.bars:
        raise MusicError("the score has no bars")
    i, j = _range(score, first, last, MAX_BARS)
    tk = _load(score, parts)
    if (i, j) != (0, len(score.bars) - 1):
        tk.select({"measureRange": f"{i + 1}-{j + 1}"})     # Verovio counts bars by position
        tk.redoLayout()
    return [tk.renderToSVG(page) for page in range(1, tk.getPageCount() + 1)]


def bars_of(score: Score, first: int | None = None, last: int | None = None, limit: int = 0) -> Score:
    """Bars first..last (bar numbers; default all) as a score of their own, to draw them alone."""
    if not score.bars:
        raise MusicError("the score has no bars")
    i, j = _range(score, first, last, limit)
    return score if j - i + 1 == len(score.bars) else excerpt(score, score.bars[i].number, score.bars[j].number, ties=True)


def breaks_in(score: Score, first: int | None = None, last: int | None = None) -> int:
    """How many system and page breaks the bars ask for, after the first bar drawn."""
    i, j = _range(score, first, last)
    return sum(b.system_break or b.page_break for b in score.bars[i + 1:j + 1])


def proof_svg(score: Score, parts: list[str] | None = None) -> list[str]:
    """The whole score as A4 pages of SVG, with title and page numbers."""
    if not score.bars:
        raise MusicError("the score has no bars")
    tk = _load(score, parts, pages=True)
    return [tk.renderToSVG(page) for page in range(1, tk.getPageCount() + 1)]


def to_png(svg: str) -> bytes:
    """A PNG of an SVG page, on white, at the SVG's size (about 2,100 pixels for an A4 width)."""
    resume()
    try:
        import resvg_py  # noqa: PLC0415
    except ImportError:
        raise MissingComponent("PNG needs resvg: pip install 'clefcore[render]'") from None
    from .glyphs import font_of
    font = font_of(svg)
    if font is None:
        return bytes(resvg_py.svg_to_bytes(svg_string=svg, background="white"))
    import tempfile
    with tempfile.TemporaryDirectory(prefix="clefcore-") as tmp:            # resvg takes fonts from files only
        path = Path(tmp) / "signs.ttf"
        path.write_bytes(font)
        return bytes(resvg_py.svg_to_bytes(svg_string=svg, background="white", font_files=[str(path)]))


def to_pdf(svgs: list[str]) -> bytes:
    """One PDF of A4 pages, from the pages' PNG images (Pillow); 2,100 pixels across 210 mm."""
    import io
    try:
        from PIL import Image  # noqa: PLC0415
    except ImportError:
        raise MissingComponent("PDF needs Pillow: pip install 'clefcore[render]'") from None
    images = [Image.open(io.BytesIO(to_png(svg))).convert("RGB") for svg in svgs]
    out = io.BytesIO()
    images[0].save(out, "PDF", save_all=True, append_images=images[1:], resolution=254.0)
    return out.getvalue()


def to_mei(score: Score) -> str:
    """The score as MEI, converted by Verovio from clefcore's MusicXML."""
    return _load(score, None).getMEI()


# ---- MuseScore (an optional external program) ------------------------------------------------

MUSESCORE_NAMES = ("mscore", "mscore4", "musescore", "musescore4", "MuseScore4")
MUSESCORE_APPS = ("/Applications/MuseScore 4.app/Contents/MacOS/mscore",
                  "/Applications/MuseScore 3.app/Contents/MacOS/mscore",
                  r"C:\Program Files\MuseScore 4\bin\MuseScore4.exe")


def find_musescore() -> str:
    """The MuseScore program: $CLEFCORE_MUSESCORE, then the usual names on PATH, then the usual
    install places. Raises MissingComponent when there is none."""
    import os
    import shutil
    given = os.environ.get("CLEFCORE_MUSESCORE")
    if given:
        if not Path(given).is_file():
            raise MissingComponent(f"CLEFCORE_MUSESCORE names {given}, which is not a file")
        return given
    for name in MUSESCORE_NAMES:
        found = shutil.which(name)
        if found:
            return found
    for place in MUSESCORE_APPS:
        if Path(place).is_file():
            return place
    raise MissingComponent("the MuseScore proof needs MuseScore 4 (musescore.org), on PATH as mscore or "
                           "named by CLEFCORE_MUSESCORE")


def musescore_drawing(score: Score, out: str, parts: list[str] | None = None, trim: bool = False,
                      timeout: int = 300) -> list[str]:
    """The score engraved by MuseScore without a window, from clefcore's MusicXML, with its system and page
    breaks: a PDF, or one PNG or SVG a page (MuseScore names them OUT-1.png, OUT-2.png ...). `trim` cuts the
    empty paper around the music. Returns the files written."""
    import os
    import subprocess
    import sys
    import tempfile
    if not score.bars:
        raise MusicError("the score has no bars")
    program = find_musescore()
    import time
    target = Path(out)
    started = time.time() - 1                      # pages left from an earlier proof are not reported
    with tempfile.TemporaryDirectory(prefix="clefcore-") as tmp:
        source = Path(tmp) / "score.musicxml"
        source.write_text(to_musicxml(only_parts(score, parts), ids=False), encoding="utf-8")
        env = dict(os.environ)
        if sys.platform.startswith("linux") and not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
            env.setdefault("QT_QPA_PLATFORM", "offscreen")  # a server without a display
        try:
            options = ["-r", "254"] if target.suffix == ".png" else []   # A4 about 2,100 pixels across
            options += ["-T", "40"] if trim else []
            done = subprocess.run([program, *options, "-o", str(target), str(source)], capture_output=True, text=True,
                                  timeout=timeout, env=env, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            raise MusicError(f"MuseScore did not finish in {timeout} s") from None
    if target.suffix == ".pdf":
        files = [str(target)] if target.is_file() and target.stat().st_mtime >= started else []
    else:
        files = sorted((str(p) for p in target.parent.glob(f"{target.stem}-*{target.suffix}")
                        if p.stem[len(target.stem) + 1:].isdigit() and p.stat().st_mtime >= started),
                       key=lambda p: int(Path(p).stem.rsplit("-", 1)[1]))
        if not files and target.is_file():
            files = [str(target)]
    if done.returncode != 0 or not files:
        tail = (done.stderr or done.stdout or "").strip().splitlines()[-3:]
        raise MusicError("MuseScore could not engrave the score" + (": " + " / ".join(tail) if tail else ""))
    return files
