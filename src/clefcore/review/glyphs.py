"""Music signs inside text, such as the note of a metronome mark, for the PNG images.

Verovio writes them as characters of its music font, which the SVG embeds as WOFF2. resvg does not read that format, so it
would draw empty boxes. Verovio also draws any sign of the font as an outline when a fermata asks for it by number: here
those outlines become a small TrueType font with the same name, which resvg can use.

resvg looks for every character of a text in each font of the text. One that is missing sends it to the other fonts of the system,
and it may then draw the whole text with one of them, which on macOS can have a box for every character. So a common
character stands for each sign, and the small font has an empty glyph for the words beside the signs: nothing is missing."""
from __future__ import annotations

import re
from html import unescape
from functools import lru_cache
from struct import pack

from ..collector import resume

_TEXT = re.compile(r'<tspan font-family="(\w+)"[^>]*>([^<]*[\ue000-\uf8ff][^<]*)</tspan>')
_WHOLE = re.compile(r"<text\b.*?</text>", re.S)
_STAND_INS = "#$%*+=@[]^_{|}~¢£¤¥§©¬®°±µ¶×÷ABCDEFGHIJKLMNOPQRSTUVWXYZ"        # in the common fonts; the letters may change a space
_STEPS = 4                          # quadratic curves for a cubic one: the difference is under a thousandth of the size
_SIDE = 60                          # the space after a sign, in thousandths of the size
_SPACE = 100


def stand_ins(svg: str) -> dict[str, str]:
    """The character that stands for each music sign in the texts of a page."""
    used = {c for _, text in _TEXT.findall(svg) for c in text}
    return dict(zip(sorted(c for c in used if "\ue000" <= c <= "\uf8ff"), (c for c in _STAND_INS if c not in used)))


def with_signs(svg: str) -> tuple[str, bytes] | None:
    """The page with the stand-ins in its texts, and the TrueType font that draws them; None without a music sign."""
    found = stand_ins(svg)
    if not found:
        return None
    name, own = _TEXT.findall(svg)[0][0], {c for _, text in _TEXT.findall(svg) for c in text}
    words = {c for text in _WHOLE.findall(svg) if _TEXT.search(text) for c in unescape(re.sub("<[^>]*>", "", text))}
    outlines = _outlines(name, "".join(found))
    glyphs = {c: [] for c in words - own if " " < c < "\ue000"} | {found[c]: outlines[c] for c in found if c in outlines}
    return _TEXT.sub(lambda m: m[0].translate(str.maketrans(found)), svg), true_type(name, glyphs)


@lru_cache(8)
def _outlines(name: str, signs: str) -> dict[str, list]:
    resume()
    import verovio  # noqa: PLC0415
    notes = "".join(f'<note xml:id="k{i}" pname="c" oct="5" dur="4"/>' for i in range(len(signs)))
    marks = "".join(f'<fermata startid="#k{i}" glyph.num="U+{ord(c):04X}"/>' for i, c in enumerate(signs))
    tk = verovio.toolkit()
    tk.setOptions({"font": name, "breaks": "none"})
    tk.loadData('<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.0"><meiHead/><music><body><mdiv><score><scoreDef><staffGrp>'
                '<staffDef n="1" lines="5" clef.shape="G" clef.line="2"/></staffGrp></scoreDef><section><measure n="1"><staff n="1">'
                f'<layer n="1">{notes}</layer></staff>{marks}</measure></section></score></mdiv></body></music></mei>')
    drawn = {chr(int(code, 16)): path for page in range(1, tk.getPageCount() + 1) for code, path in
             re.findall(r'id="([0-9A-F]{4,5})-[^"]*"(?:>\s*<path)?[^>]*?\bd="([^"]*)"', tk.renderToSVG(page))}
    return {c: contours(drawn[c]) for c in signs if c in drawn}


def contours(path: str) -> list[list[tuple[int, int, bool]]]:
    """The closed lines of an SVG path as points (x, y, on the curve) of quadratic curves."""
    out: list[list] = []
    points: list = []
    x = y = 0.0
    control = None                                      # the second control point of the curve before, for s and S
    for command, text in re.findall(r"([MmLlHhVvCcSsQqZz])([^A-Za-z]*)", path):
        values = [float(v) for v in re.findall(r"-?(?:\d+\.?\d*|\.\d+)", text)]
        low = command.lower()
        if low == "z":
            continue
        size = {"m": 2, "l": 2, "h": 1, "v": 1, "c": 6, "s": 4, "q": 4}[low]
        for k in range(0, len(values), size):
            row = values[k:k + size]
            if low in "hv":
                row = [row[0], 0 if command == "h" else y] if low == "h" else [0 if command == "v" else x, row[0]]
            pairs = [(a + x, b + y) if command.islower() else (a, b) for a, b in zip(row[::2], row[1::2])]
            if low == "m" and k == 0:
                points = [(*pairs[0], True)]
                out.append(points)
            elif low in "cs":
                if low == "s":
                    pairs.insert(0, (2 * x - control[0], 2 * y - control[1]) if control else (x, y))
                points += _quadratics((x, y), *pairs)
            elif low == "q":
                points += [(*pairs[0], False), (*pairs[1], True)]
            else:
                points.append((*pairs[-1], True))
            control = pairs[-2] if low in "cs" else None
            x, y = pairs[-1]
    rounded = [[(round(a), round(b), on) for a, b, on in c] for c in out]
    return [c[:-1] if len(c) > 1 and c[0] == c[-1] else c for c in rounded]


def _quadratics(a, b, c, d) -> list[tuple[float, float, bool]]:
    """A cubic curve as a few quadratic ones: each has the tangents of its piece."""
    def at(t):
        u = 1 - t
        return [u ** 3 * p + 3 * u * u * t * q + 3 * u * t * t * r + t ** 3 * s for p, q, r, s in zip(a, b, c, d)]

    def slope(t):
        u = 1 - t
        return [3 * (u * u * (q - p) + 2 * u * t * (r - q) + t * t * (s - r)) for p, q, r, s in zip(a, b, c, d)]
    out = []
    for k in range(_STEPS):
        t, s = k / _STEPS, (k + 1) / _STEPS
        (p, q), (dp, dq), (ep, eq) = (at(t), at(s)), slope(t), slope(s)
        h = (s - t) / 4                                 # the middle of the two controls that the tangents give
        out += [((p[0] + q[0]) / 2 + h * (dp - ep), (p[1] + q[1]) / 2 + h * (dq - eq), False), (*q, True)]
    return out


def true_type(name: str, glyphs: dict[str, list]) -> bytes:
    """A TrueType font: an empty glyph for what is missing, a space, and the outlines, 1000 units to the size."""
    codes = [" ", *sorted(glyphs)]
    shapes = [[], [], *(glyphs[c] for c in codes[1:])]
    glyf, loca, metrics = b"", [0], []
    for shape in shapes:
        xs, ys = [p[0] for c in shape for p in c], [p[1] for c in shape for p in c]
        if shape:
            box = min(xs), min(ys), max(xs), max(ys)
            ends, n = [], 0
            for c in shape:
                n += len(c)
                ends.append(n - 1)
            data = pack(f">5h{len(ends)}HH", len(shape), *box, *ends, 0) + bytes(int(p[2]) for c in shape for p in c)
            for axis in (xs, ys):
                data += b"".join(pack(">h", v - w) for v, w in zip(axis, [0, *axis]))
            glyf += data + bytes(-len(data) % 4)
        loca.append(len(glyf))
        metrics.append((max(xs) + _SIDE, min(xs)) if shape else (_SPACE, 0))
    segments = [*((ord(c), i + 1) for i, c in enumerate(codes)), (0xFFFF, 0)]
    n = len(segments)
    log = n.bit_length() - 1
    cmap = pack(">4H", 4, 16 + 8 * n, 0, 2 * n) + pack(">3H", 2 << log, log, 2 * n - (2 << log)) \
        + pack(f">{n}H", *(c for c, _ in segments)) + pack(">H", 0) + pack(f">{n}H", *(c for c, _ in segments)) \
        + pack(f">{n}H", *((g - c) % 65536 if g else 1 for c, g in segments)) + bytes(2 * n)
    names = [(1, name), (2, "Regular"), (4, name), (6, name)]
    texts = [t.encode("utf-16-be") for _, t in names]
    places = [sum(map(len, texts[:i])) for i in range(len(texts))]
    tables = {
        b"OS/2": pack(">HhHHH11h", 4, 600, 400, 5, 0, *[0] * 11) + bytes(10) + pack(">4I", 0, 0, 0, 0) + b"NONE"
        + pack(">3H", 64, 32, 0xF8FF) + pack(">3h2H", 1000, -500, 0, 1000, 500) + bytes(8) + pack(">2h3H", 500, 700, 0, 32, 1),
        b"cmap": pack(">HHHHI", 0, 1, 3, 1, 12) + cmap,
        b"glyf": glyf,
        b"head": pack(">IIIIHHqqhhhhHHhhh", 0x10000, 0x10000, 0, 0x5F0F3CF5, 3, 1000, 0, 0, 0, -500, 2000, 1500, 0, 8, 2, 1, 0),
        b"hhea": pack(">I3hH11hH", 0x10000, 1000, -500, 0, max(m[0] for m in metrics), 0, 0, 2000, 1, *[0] * 7, len(metrics)),
        b"hmtx": b"".join(pack(">Hh", *m) for m in metrics),
        b"loca": pack(f">{len(loca)}I", *loca),
        b"maxp": pack(">I14H", 0x10000, len(shapes), max(sum(map(len, s)) for s in shapes), max(map(len, shapes)), 0, 0, 2, *[0] * 8),
        b"name": pack(">3H", 0, len(names), 6 + 12 * len(names))
        + b"".join(pack(">6H", 3, 1, 0x409, i, len(t), at) for (i, _), t, at in zip(names, texts, places)) + b"".join(texts),
        b"post": pack(">IIhhIIIII", 0x30000, 0, 0, 0, 0, 0, 0, 0, 0),
    }
    log = len(tables).bit_length() - 1
    head = pack(">I4H", 0x10000, len(tables), 16 << log, log, 16 * len(tables) - (16 << log))
    at, rows, body = 12 + 16 * len(tables), b"", b""
    for tag, data in tables.items():
        padded = data + bytes(-len(data) % 4)
        total = sum(int.from_bytes(padded[i:i + 4], "big") for i in range(0, len(padded), 4)) % 2 ** 32
        rows += pack(">4sIII", tag, total, at + len(body), len(data))
        body += padded
    return head + rows + body
