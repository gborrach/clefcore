"""The `[render]` extra: SVG or PNG of selected bars, a proof of the
whole score page by page (PNG, SVG or one PDF), and MEI export, drawn by Verovio with its default
engraving; PNG through resvg, PDF through Pillow. Each is imported only here, when needed.

The SVG keeps clefcore's ids: each note head's element has the id of the head (`n000123`), so an
agent can map what it sees back to the notes of the score.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ..collector import resume
from ..adapters.extras import MissingComponent
from ..score.concert import at_concert
from ..score.look import unseen
from ..score.model import NOTE_SPANS, Part, Score, excerpt, only_parts
from ..score.notation import lane_groups
from ..formats.musicxml import to_musicxml
from ..score.pitch import Key, MusicError
from .views import _printed_keys

MAX_BARS = 64                       # bars in one render: images are for checking passages
PAGE_WIDTH, PAGE_HEIGHT = 2100, 2970   # A4 in Verovio units (tenths of a millimetre at scale 100)
VEROVIO_STAFF = 7.2                    # the height of its staff in millimetres, when it is not told another
STAFF_SIZES = (4.0, 9.5)               # the height of a staff in millimetres, from its lowest line to its highest: what both programs can draw


def staff_height(size: float | None) -> float | None:
    """The height of a staff in millimetres, checked; None: as the program that draws has it, about 7."""
    if size is not None and not STAFF_SIZES[0] <= size <= STAFF_SIZES[1]:
        raise MusicError(f"the staff size is the height of a staff in millimetres, from {STAFF_SIZES[0]:g} to {STAFF_SIZES[1]:g} (usually about 7), "
                         f"not {size:g}")
    return size


def _toolkit(pages: bool = False, size: float | None = None):
    """Bars: one page as wide as the music. Pages (a proof): A4 pages with page numbers."""
    staff_height(size)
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
    if size:
        # the page grows as the drawing shrinks, so that the notes stand closer too; Verovio takes whole percents, and
        # `unit`, half the space between two lines, has the rest
        percent = round(size / VEROVIO_STAFF * 100)
        tk.setOptions({"scale": percent, "pageWidth": round(PAGE_WIDTH * 100 / percent), "unit": size * 10 / 8 * 100 / percent,
                       **({"pageHeight": round(PAGE_HEIGHT * 100 / percent)} if pages else {})})
    return tk


def verovio_version() -> str:
    return _toolkit().getVersion()


def _load(score: Score, parts: list[str] | None, pages: bool = False, size: float | None = None, hidden: bool = False):
    score = _to_draw(only_parts(score, parts), hidden)
    tk = _toolkit(pages, size)
    if not tk.loadData(to_musicxml(score, ids=True, drawing=True)):
        raise MusicError("Verovio could not read the score: " + tk.getLog().strip()[:300])
    if keys := _keys_by_staff(score):
        mei = _with_keys(tk.getMEI(), keys)
        tk = _toolkit(pages, size)
        if not tk.loadData(mei):
            raise MusicError("Verovio could not read the keys of the score: " + tk.getLog().strip()[:300])
    return tk


def _to_draw(score: Score, hidden: bool = False) -> Score:
    """The score at the pitch it is drawn at, without what a page does not show: hidden notes with their beams, ties and tuplet numbers, unless `hidden`, and the keys of percussion that stands alone."""
    score = at_concert(score)
    if not hidden and any(h.look and unseen(h) for p in score.parts for e in p.events for h in e.heads):
        score = score.derive(parts=tuple(_without_hidden(score, p) for p in score.parts))
    if not score.parts or not all(p.unpitched for p in score.parts):
        return score
    return score.derive(keys=((0, Key(0)),), parts=tuple(replace(p, keys=()) for p in score.parts))


def _without_hidden(score: Score, part: Part) -> Part:
    """The part with a hidden rest in the place of each hidden note, and without the ties and lines that only hidden notes have. A hidden note where
    a line from a printed one ends, such as a glissando into nothing, stays for the line."""
    places = {(e.staff, e.voice, e.onset, bool(e.grace)) for e in part.events if e.heads and unseen(e)}
    ends = {s.id: ((s.staff, s.voice, s.start, s.from_grace), (*s.end_lane, s.end, s.to_grace)) for s in part.spans if s.kind in NOTE_SPANS}
    held = {x for two in ends.values() if not all(x in places for x in two) for x in two}
    gone = {e.id for e in part.events if e.heads and unseen(e) and (e.staff, e.voice, e.onset, bool(e.grace)) not in held}
    keys = {(e.staff, e.voice, e.onset, h.pitch.midi) for e in part.events for h in e.heads if unseen(h) and not e.grace}
    bare: set[int] = set()                               # events that start a tuplet with nothing to see in it
    lanes: dict[tuple[int, int, int], list] = {}
    for e in part.events:
        lanes.setdefault((e.staff, e.voice, score.bar_of(e.onset)), []).append(e)
    for (staff, voice, i), row in lanes.items():
        if not any(e.id in gone for e in row):
            continue
        bar, inside = score.bars[i], []
        drawn, _ = lane_groups(row, [t for t in part.tuplets if (t.staff, t.voice) == (staff, voice) and bar.start <= t.start < bar.end], score.tpq)
        for e in (e for e in row if not e.grace):
            roles = [x[0] for x in drawn[e.id][2]] if e.id in drawn else []
            inside += [[e.id, True] for role in roles if role == "start"]
            for group in inside:
                group[1] = group[1] and unseen(e)
            for _ in range(roles.count("stop")):
                if inside and (group := inside.pop())[1]:
                    bare.add(group[0])
    events = []
    for e in part.events:
        if e.id in gone:
            if not e.grace:
                look = (("bracket", "no"), ("tuplet-number", "none")) if e.id in bare else ()
                events.append(replace(e, heads=(), marks=(), lyrics=(), hidden=True, look=look, kept=()))
        elif any(h.tie or unseen(h) for h in e.heads):
            heads = (replace(h, tie=h.tie and not unseen(h) and (*h.tie_lane(e), e.end, h.pitch.midi) not in keys) for h in e.heads)
            events.append(replace(e, heads=tuple(heads)))
        else:
            events.append(e)
    spans = tuple(s for s in part.spans if s.id not in ends or not all(x in places for x in ends[s.id]))
    return replace(part, events=tuple(events), spans=spans)


def _keys_by_staff(score: Score) -> dict[int, dict[int, Key]]:
    """{bar index: {staff number: key}} of the key changes after the first bar, where the staves have different ones.
    Verovio reads one key for all staves from a change in MusicXML."""
    at: dict[int, dict[int, Key]] = {}
    staff, differ = 0, False
    for p in score.parts:
        numbers = range(staff + 1, staff + p.staves + 1)
        staff += p.staves
        for i, key in _printed_keys(score, p):
            if i:
                at.setdefault(i, {}).update(dict.fromkeys(numbers, key))
    for i, keys in at.items():
        differ |= len(keys) < staff or len({(k.fifths, k.hidden) for k in keys.values()}) > 1
    return at if differ else {}


MEI = "{http://www.music-encoding.org/ns/mei}"


def _with_keys(text: str, keys: dict[int, dict[int, Key]]) -> str:
    """The MEI of Verovio with the key changes of each staff in place of those of the whole system."""
    import xml.etree.ElementTree as ET
    ET.register_namespace("", MEI[1:-1])
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    root = ET.fromstring(text)
    above = {child: parent for parent in root.iter() for child in parent}
    lines = {x.get("n"): x.get("lines", "5") for x in root.iter(MEI + "staffDef")}
    index, waiting = -1, []                         # the definitions since the last bar
    for x in [x for x in root.iter() if x.tag in (MEI + "measure", MEI + "scoreDef")]:
        if x.tag == MEI + "scoreDef":
            waiting.append(x)
            continue
        index += 1
        if index:
            for old in waiting:
                for sign in old.findall(MEI + "keySig"):
                    old.remove(sign)
            if index in keys:
                holder = waiting[-1] if waiting else ET.Element(MEI + "scoreDef")
                group = ET.SubElement(holder, MEI + "staffGrp")
                for n, key in sorted(keys[index].items()):
                    staff = ET.SubElement(group, MEI + "staffDef", {"n": str(n), "lines": lines.get(str(n), "5")})
                    ET.SubElement(staff, MEI + "keySig", {"sig": f"{abs(key.fifths)}{'s' if key.fifths > 0 else 'f'}" if key.fifths else "0",
                                                          "mode": key.mode, "cancelaccid": "before", **({"visible": "false"} if key.hidden else {})})
                if not waiting:
                    parent = above[x]
                    parent.insert(list(parent).index(x), holder)
        waiting = []
    return ET.tostring(root, encoding="unicode", xml_declaration=True)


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
               parts: list[str] | None = None, size: float | None = None) -> list[str]:
    """SVG pages of bars first..last (bar numbers; default all) of the given parts (default all). `size` is the
    height of a staff in millimetres."""
    if not score.bars:
        raise MusicError("the score has no bars")
    i, j = _range(score, first, last, MAX_BARS)
    tk = _load(score, parts, size=size)
    if (i, j) != (0, len(score.bars) - 1):
        tk.select({"measureRange": f"{i + 1}-{j + 1}"})     # Verovio counts bars by position
        tk.redoLayout()
    return [tk.renderToSVG(page) for page in range(1, tk.getPageCount() + 1)]


def bars_of(score: Score, first: int | None = None, last: int | None = None, limit: int = 0) -> Score:
    """Bars first..last (bar numbers; default all) as a score of their own, to draw them alone: without the texts of the first
    page and the tempo in force, when they start later."""
    if not score.bars:
        raise MusicError("the score has no bars")
    i, j = _range(score, first, last, limit)
    if j - i + 1 == len(score.bars):
        return score
    part = excerpt(score, score.bars[i].number, score.bars[j].number, ties=True)
    if i:
        printed = any(t.at == score.bars[i].start for t in score.tempos)
        part = part.derive(meta=(), tempos=part.tempos if printed else tuple(t for t in part.tempos if t.at))
    return part


def breaks_in(score: Score, first: int | None = None, last: int | None = None) -> int:
    """How many system and page breaks the bars ask for, after the first bar drawn."""
    i, j = _range(score, first, last)
    return sum(b.system_break or b.page_break for b in score.bars[i + 1:j + 1])


def proof_svg(score: Score, parts: list[str] | None = None, size: float | None = None) -> list[str]:
    """The whole score as A4 pages of SVG, with title and page numbers. `size` is the height of a staff in millimetres."""
    if not score.bars:
        raise MusicError("the score has no bars")
    tk = _load(score, parts, pages=True, size=size)
    return [tk.renderToSVG(page) for page in range(1, tk.getPageCount() + 1)]


def to_png(svg: str) -> bytes:
    """A PNG of an SVG page, on white, at the SVG's size (about 2,100 pixels for an A4 width)."""
    resume()
    try:
        import resvg_py  # noqa: PLC0415
    except ImportError:
        raise MissingComponent("PNG needs resvg: pip install 'clefcore[render]'") from None
    from .glyphs import with_signs
    found = with_signs(svg)
    if found is None:
        return bytes(resvg_py.svg_to_bytes(svg_string=svg, background="white"))
    import tempfile
    with tempfile.TemporaryDirectory(prefix="clefcore-") as tmp:            # resvg takes fonts from files only
        path = Path(tmp) / "signs.ttf"
        path.write_bytes(found[1])
        return bytes(resvg_py.svg_to_bytes(svg_string=found[0], background="white", font_files=[str(path)]))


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
    return _load(score, None, hidden=True).getMEI()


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
                      timeout: int = 300, protect=lambda *files: None, size: float | None = None) -> list[str]:
    """The score engraved by MuseScore without a window, from clefcore's MusicXML, with its system and page
    breaks: a PDF, or one PNG or SVG a page (MuseScore names them OUT-1.png, OUT-2.png ...). `trim` cuts the
    empty paper around the music. `size` is the height of a staff in millimetres. `protect` is asked about the names before they are written. Returns the files written."""
    import os
    import shutil
    import subprocess
    import sys
    import tempfile
    if not score.bars:
        raise MusicError("the score has no bars")
    staff_height(size)
    program = find_musescore()
    target = Path(out)
    with tempfile.TemporaryDirectory(prefix="clefcore-") as tmp:
        source = Path(tmp) / "score.musicxml"
        source.write_text(to_musicxml(_to_draw(only_parts(score, parts)), ids=False, drawing=True), encoding="utf-8")
        env = dict(os.environ)
        if sys.platform.startswith("linux") and not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
            env.setdefault("QT_QPA_PLATFORM", "offscreen")  # a server without a display
        drawn = Path(tmp) / ("page" + target.suffix)        # a plain name, whatever the file is called
        try:
            options = ["-r", "254"] if target.suffix == ".png" else []   # A4 about 2,100 pixels across
            options += ["-T", "40"] if trim else []
            style = Path(tmp) / "clefcore.mss"               # MuseScore leaves the naturals of a key out unless its style asks for them
            spatium = f"<spatium>{size / 4:g}</spatium>" if size else ""                 # the space between two lines, in millimetres
            style.write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<museScore version="4.20"><Style><keySigNaturals>1</keySigNaturals>{spatium}</Style></museScore>\n',
                             encoding="utf-8")
            options += ["-S", str(style)]
            done = subprocess.run([program, *options, "-o", str(drawn), str(source)], capture_output=True, text=True,
                                  timeout=timeout, env=env, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            raise MusicError(f"MuseScore did not finish in {timeout} s") from None
        pages = sorted((p for p in Path(tmp).glob(f"page-*{target.suffix}") if p.stem[5:].isdigit()), key=lambda p: int(p.stem[5:]))
        if not pages and drawn.is_file():
            pages = [drawn]
        if done.returncode != 0 or not pages:
            tail = (done.stderr or done.stdout or "").strip().splitlines()[-3:]
            raise MusicError("MuseScore could not engrave the score" + (": " + " / ".join(tail) if tail else ""))
        files = [str(target.with_name(target.stem + p.stem[4:] + target.suffix)) for p in pages]
        protect(*files)
        for page, name in zip(pages, files):
            shutil.copyfile(page, name)
    return files
