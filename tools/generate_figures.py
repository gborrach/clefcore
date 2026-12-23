"""Draw the figures of the README and the documentation from real scores and real output.

    python tools/generate_figures.py [--check]

Every note is engraved by `Project.render`, and every line of text comes from an operation of Clefcore: when the
output changes, the figure changes. Needs the render extra (Verovio, resvg and Pillow). PNG on a white card, so that
the figures read the same on GitHub in light and dark mode, on the wiki and on PyPI.
"""
from __future__ import annotations

import argparse
import base64
import os
import re
import sys
import tempfile
from html import escape
from pathlib import Path

import resvg_py

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clefcore import Project  # noqa: E402

FIGURES = ROOT / "docs/assets/figures"
LOGO = ROOT / "docs/assets/clefcore-logo.png"

INK, SOFT, RULE, TEAL = "#141E24", "#5B6770", "#D5DBDF", "#02696D"          # ink and teal of the logo
OLD, NEW = "#B42318", "#1A7F37"
MONO = "Menlo, 'DejaVu Sans Mono', Consolas, monospace"
SANS = "'Helvetica Neue', Helvetica, Arial, 'DejaVu Sans', sans-serif"
WIDTH, STAFF = 1400, 1.22                                   # figures are shown at half their size: 700 points, staves of 44
CHAR = 0.602                                                # width of a character of the monospaced font, in em


class Engraving:
    """An SVG of `render`, placed with the middle of its music at `middle` and its top at y, and scaled, that knows where its notes are."""

    def __init__(self, project: Project, bars: str, middle: float, y: float, scale: float = STAFF, crop=(0, 0)):
        from PIL import Image, ImageOps
        project.render("engraving.png", bars=bars)
        with Image.open("engraving.png") as picture:
            left, _, right, _ = ImageOps.invert(picture.convert("L")).getbbox()
        x = middle - (left + right) / 2 * scale             # the page leaves more space before the music than after it
        project.render("engraving.svg", bars=bars)
        svg = Path("engraving.svg").read_text(encoding="utf-8")
        width, height = (float(v) for v in re.search(r'<svg width="([\d.]+)px" height="([\d.]+)px"', svg).groups())
        top, bottom = crop                                  # blank space of the page to leave out
        self.x, self.y, self.scale, self.top = x, y, scale, top
        self.width, self.height = width * scale, (height - top - bottom) * scale
        head = (f'<svg x="{x}" y="{y}" width="{self.width}" height="{self.height}" '
                f'viewBox="0 {top} {width} {height - top - bottom}"')
        svg = re.sub(r'<svg width="[\d.]+px" height="[\d.]+px"', head, svg, count=1).replace(' overflow="visible"', "")
        self.svg = svg.replace('<svg class="definition-scale"', f'<svg width="{width}" height="{height}" class="definition-scale"')
        self.margin = [float(v) for v in re.search(r'class="page-margin" transform="translate\(([\d.]+), ([\d.]+)\)', svg).groups()]

    def note(self, id: str) -> tuple[float, float]:
        """The middle of a note head on the figure."""
        found = re.search(rf'id="{id}" class="note".*?translate\(([\d.]+), ([\d.]+)\)', self.svg, re.S)
        x, y = float(found[1]) + self.margin[0] + 113, float(found[2]) + self.margin[1]      # 113: half a head
        return self.x + x / 10 * self.scale, self.y + (y / 10 - self.top) * self.scale


def text(x, y, value, size=24, color=INK, anchor="start", family=MONO, weight="normal") -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{escape(family)}" font-size="{size}" fill="{color}" font-weight="{weight}" '
            f'text-anchor="{anchor}" xml:space="preserve">{escape(value)}</text>')


def line(x1, y1, x2, y2, color=RULE, width=2, dash="") -> str:
    return (f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{width}"'
            + (f' stroke-dasharray="{dash}"' if dash else "") + "/>")


def save(path: Path, width: int, height: int, *shapes: str, radius: int = 16) -> None:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{width}" height="{height}">'
           f'<rect width="{width}" height="{height}" rx="{radius}" fill="#FFFFFF"/>{"".join(shapes)}</svg>')
    path.write_bytes(bytes(resvg_py.svg_to_bytes(svg_string=svg)))
    print(path.name, f"{width}x{height}", path.stat().st_size // 1024, "KB")


# ---- the figures -------------------------------------------------------------------------------

def violin(out: Path) -> None:
    """The first example of the README."""
    song = Project.new("song.clef", parts="violin", bars=2)
    song.write("b1 | 11: 1 G4 1/4; 2 A4 1/4; 3 B4 1/2")
    song.edit(["copy b1 to b2", "transpose b2 up P4"])
    e = Engraving(song, "b1-b2", WIDTH / 2, 16, crop=(56, 50))
    save(out / "violin.png", WIDTH, int(e.height + 32), e.svg)


def words(x: float, y: float, parts, size: float) -> str:
    """Words in one line, each with its colour and family, around the middle x."""
    widths = [len(w) * size * CHAR if family == MONO else len(w) * size * 0.5 for w, _, family in parts]
    x -= (sum(widths) + size * CHAR * (len(parts) - 1)) / 2
    out = []
    for (word, color, family), width in zip(parts, widths):
        out.append(text(x, y, word, size, color, family=family, weight="bold" if color != SOFT else "normal"))
        x += width + size * CHAR
    return "".join(out)


def bar_text(out: Path) -> None:
    """The first bar of the README's waltz: each item of the text tied to the note that it writes."""
    source = "b1 | R1: 1 F#5 1/4; 2 A5 1/4; 3 D6 1/4 | L1: 1 D3 1/4; 2 A3+D4+F#4 1/2"
    waltz = Project.new("waltz.clef", parts="piano", meter="3/4", key="D", bars=4)
    waltz.write(source)
    assert waltz.show("b1")["text"].strip() == source
    size, gap, amber = 30, 44, "#9A5B00"
    e = Engraving(waltz, "b1", WIDTH / 2, 124, crop=(42, 60))
    H = int(e.y + e.height + 164)
    notes = waltz.view("text", "b1")["text"]["parts"][0]["notes"]
    _, right, left = source.split(" | ")
    shapes = [e.svg]
    for lane, staff, y in ((right, 1, 62), (left, 2, H - 98)):
        name, items = lane.split(": ", 1)
        items = items.split("; ")
        heads: dict[str, list] = {}
        for n in notes:
            if n["staff"] == staff:
                heads.setdefault(n["beat"], []).append(e.note(n["id"]))
        label = f"b1 | {name}:"
        x = (WIDTH - (len(label) + sum(map(len, items))) * size * CHAR - gap * len(items)) / 2
        shapes.append(text(x, y, label, size, SOFT))
        x += len(label) * size * CHAR + gap
        for item in items:
            width = len(item) * size * CHAR
            points = heads[item.split(" ")[0]]
            down = staff == 1
            tip = min(p[1] for p in points) - 16 if down else max(p[1] for p in points) + 16
            shapes.append(line(x + width / 2, y + 16 if down else y - 34, points[0][0], tip, "#8FB3B5", 2.5, "2 6"))
            for word, color in zip(item.split(" "), (TEAL, INK, amber)):
                shapes.append(text(x, y, word, size, color, weight="bold"))
                x += (len(word) + 1) * size * CHAR
            x += gap - size * CHAR
    shapes.append(words(WIDTH / 2, H - 32, (("1", TEAL, MONO), ("beat", SOFT, SANS), (" F#5", INK, MONO), ("pitch", SOFT, SANS),
                                            (" 1/4", amber, MONO), ("length, in whole notes", SOFT, SANS)), 23))
    save(out / "bar-text.png", WIDTH, H, *shapes)


def waltz_of_the_readme() -> Project:
    """The project of the README's quick start, up to its version 5."""
    waltz = Project.new("waltz.clef", parts="piano", meter="3/4", key="D", bars=4, title="Waltz", tempo="120")
    waltz.write("b1 | R1: 1 F#5 1/4; 2 A5 1/4; 3 D6 1/4 | L1: 1 D3 1/4; 2 A3+D4+F#4 1/2")
    waltz.append("R1", "E5 1/2.; D5 1/4; C#5 1/8; B4 1/8; A4 1/2")
    waltz.append("L1", "A2 1/4; A3+C#4+G4 1/2; B2 1/4; B3+D4+F#4 1/2; D3 1/4; A3+D4+F#4 1/2")
    waltz.edit(["dyn b1.1 p", "slur R1/b1.1 b1.3", "barline b4 final"])
    waltz.edit(["pitch R1/b2.1:E5 G5", "dyn b2.1 mf"])
    return waltz


def score_diff(out: Path) -> None:
    """The change of the README's quick start: both versions engraved, with what `diff` finds in colour."""
    waltz = waltz_of_the_readme()
    found = waltz.diff(4, 5)
    assert [b["bar"] for b in found["bars"]] == [2] and found["marks_added"] == ["dyn R/b2.1 mf"]
    # the colours of the figure are edits too, on copies that are thrown away
    waltz.flatten("after.clef")
    waltz.restore(4)
    waltz.edit([f"color R1/b2.1:E5 {OLD}"])
    after = Project.open("after.clef")
    after.edit([f"color R1/b2.1:G5 {NEW}"])
    shapes = []
    for middle, project, name, color in ((WIDTH / 4, waltz, "version 4", OLD), (3 * WIDTH / 4, after, "version 5", NEW)):
        e = Engraving(project, "b2", middle, 60, crop=(36, 62))
        e.svg = re.sub(r'(<g id="[^"]*" class="dynam")', rf'\1 fill="{color}" color="{color}"', e.svg)
        shapes += [e.svg, text(middle, 44, name, 23, SOFT, "middle", family=SANS)]
    save(out / "score-diff.png", WIDTH, int(e.y + e.height + 10), *shapes)


def note_views(out: Path) -> None:
    """One trill in the three answers of `view`, tied together by the id of the note."""
    tune = Project.new("trill.clef", parts="violin", bars=1)
    tune.write("b1 | 11: 1 C5 1/4; 2 B4 1/4 tr; 3 C5 1/2")
    found = tune.view("text,graphics,audio")
    written = next(n for n in found["text"]["parts"][0]["notes"] if n.get("marks"))
    id = written["id"]
    seen = next(n for n in found["graphics"]["parts"][0]["notes"] if n["id"] == id)
    heard = found["audio"]["parts"][0]["notes"]
    trill = [n for n in heard if n["id"] == id]
    tune.edit([f"color {id} {TEAL}"])
    edges = [400, WIDTH - 400]                              # the staff needs the widest column
    middles = [edges[0] / 2, WIDTH / 2, WIDTH - edges[0] / 2]
    e = Engraving(tune, "b1", middles[1], 96, 1.0, crop=(30, 50))
    H = 470
    shapes = [line(x, 40, x, H - 100) for x in edges]
    for middle, name, label in zip(middles, ("text", "graphics", "audio"), ("written", "seen", "heard")):
        shapes.append(words(middle, 62, ((name, INK, MONO), (label, SOFT, SANS)), 26))
    y = 140
    for key in ("bar", "beat", "pitch", "value", "marks"):
        value = written[key]
        shapes += [text(middles[0] - 14, y, key, 24, SOFT, "end"),
                   text(middles[0] + 14, y, " ".join(value) if isinstance(value, list) else str(value), 24)]
        y += 42
    shapes += [e.svg, text(middles[1], 350, f"staff_position {seen['staff_position']}", 24, SOFT, "middle")]
    # a piano roll of beat 2 and its neighbours
    left, right, top, row = edges[1] + 40, WIDTH - 40, 140, 44
    end = max(float(n["seconds"] + n["duration"]) for n in heard)
    pitches = sorted({n["pitch"] for n in heard})
    for n in heard:
        x = left + n["seconds"] / end * (right - left)
        width = n["duration"] / end * (right - left) - 3
        yy = top + (pitches[-1] - n["pitch"]) * row
        shapes.append(f'<rect x="{x:.1f}" y="{yy:.1f}" width="{width:.1f}" height="{row - 8}" rx="4" fill="{TEAL if n["id"] == id else "#B8C2C7"}"/>')
    names = " ".join(dict.fromkeys(str(n["pitch"]) for n in trill))
    shapes += [text(middles[2], 308, f"{len(trill)} sounds, pitches {names}", 24, INK, "middle"),
               text(middles[2], 350, f"ornament {trill[0]['ornament']}", 24, SOFT, "middle"),
               f'<rect x="40" y="{H - 78}" width="{WIDTH - 80}" height="52" rx="8" fill="#E9F2F2"/>',
               text(WIDTH / 2, H - 43, f'"id": "{id}"', 26, TEAL, "middle", weight="bold")]
    save(out / "note-views.png", WIDTH, H, *shapes)


def png(path: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


def logo_card(out: Path) -> None:
    """The logo of the project on a white card: the dark letters stay readable on a dark page."""
    save(out / "logo-card.png", 1200, 400, f'<image x="60" y="20" width="1080" height="360" xlink:href="{png(LOGO)}"/>', radius=28)


def social_preview(out: Path) -> None:
    """1280 x 640, the size that GitHub asks for: the logo, the README's line and its first example."""
    song = Project.new("song.clef", parts="violin", bars=2)
    song.write("b1 | 11: 1 G4 1/4; 2 A4 1/4; 3 B4 1/2")
    commands = ["copy b1 to b2", "transpose b2 up P4"]
    song.edit(commands)
    e = Engraving(song, "b1-b2", 930, 312, 0.7, crop=(30, 30))
    shapes = [f'<image x="64" y="52" width="480" height="160" xlink:href="{png(LOGO)}"/>',
              text(80, 262, "Write, edit and verify music scores from code.", 34, INK, family=SANS, weight="bold"),
              '<rect x="80" y="318" width="520" height="190" rx="12" fill="#F3F6F7"/>',
              text(108, 366, "write b1 | 11: 1 G4 1/4;", 25), text(108, 402, "      2 A4 1/4; 3 B4 1/2", 25)]
    shapes += [text(108, 438 + 36 * k, c, 25, TEAL) for k, c in enumerate(commands)]
    shapes += [e.svg, f'<rect y="612" width="1280" height="28" fill="{TEAL}"/>',
               text(80, 566, "Python   ·   command line   ·   MCP   ·   MusicXML   ·   MIDI", 24, SOFT, family=SANS)]
    save(out / "social-preview.png", 1280, 640, *shapes, radius=0)


def draw_all(out: Path) -> None:
    """Every figure, each from projects of its own in a temporary directory."""
    here = Path.cwd()
    for draw in (violin, bar_text, score_diff, note_views, logo_card, social_preview):
        with tempfile.TemporaryDirectory() as empty:
            try:
                os.chdir(empty)
                draw(out)
            finally:
                os.chdir(here)


def same_pixels(a: Path, b: Path) -> bool:
    from PIL import Image
    with Image.open(a) as x, Image.open(b) as y:
        return x.size == y.size and x.convert("RGBA").tobytes() == y.convert("RGBA").tobytes()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare rendered pixels without writing")
    args = parser.parse_args()
    if not args.check:
        FIGURES.mkdir(parents=True, exist_ok=True)
        draw_all(FIGURES)
        return 0
    with tempfile.TemporaryDirectory() as folder:
        draw_all(Path(folder))
        stale = [f.name for f in sorted(Path(folder).iterdir()) if not (FIGURES / f.name).is_file() or not same_pixels(f, FIGURES / f.name)]
    for name in stale:
        print(f"Different rendering: {name}", file=sys.stderr)
    return int(bool(stale))


if __name__ == "__main__":
    sys.exit(main())
