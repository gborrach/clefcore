"""The elements of MusicXML that Clefcore keeps without understanding them: taken from a file, and put
back into what it writes. score/kept.py says what they are and what edits do to them."""
from __future__ import annotations

import xml.etree.ElementTree as ET

from .coverage import SIMPLIFIED, element_class
from ..score.kept import PITCHED, SIGNS, facts

ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")

# read in another way, or not kept: the height of a rest, notes without a pitch, the instrument of a note, and
# the target of a link, which needs an id of its own
_NOT_KEPT = {"display-step", "display-octave", "unpitched", "instrument", "instrument-change", "bookmark"}
# positions are wrong after the first edit, and ids are Clefcore's own
_DROPPED = {"id", "default-x", "default-y", "relative-x", "relative-y", "bezier-x", "bezier-y", "bezier-x2", "bezier-y2",
            "bezier-offset", "bezier-offset2"}
_HOLDERS = ("technical", "articulations", "ornaments")
_NOTE = """grace cue chord pitch unpitched rest duration tie instrument footnote level voice type dot accidental time-modification
 stem notehead notehead-text staff beam notations lyric play listen""".split()
_HARMONY = "root numeral function kind inversion bass degree frame offset footnote level staff".split()
_BAR_LINE = "bar-style footnote level wavy-line segno coda fermata ending repeat".split()
_ON_BAR_LINE = ("wavy-line", "segno", "coda", "fermata")


def foreign(tag: str) -> bool:
    return element_class(tag) in ("other", "unknown") and tag not in _NOT_KEPT


def _xml(e: ET.Element) -> str:
    return ET.tostring(e, encoding="unicode").replace(" />", "/>")       # as the rest of the file; ">" is escaped in text


def _text(e: ET.Element) -> str:
    """An element as text, without its place on the page."""
    def copied(x: ET.Element) -> ET.Element:
        new = ET.Element(x.tag, {k: v for k, v in x.attrib.items() if k not in _DROPPED})
        new.text = x.text if (x.text or "").strip() or not len(x) else None
        for y in x:
            new.append(copied(y))
            new[-1].tail = y.tail if (y.tail or "").strip() else None
        return new
    return _xml(copied(e))


_MARK_SIDES = {"trill-mark": ("above",), "inverted-mordent": ("above",), "mordent": ("below",), "turn": ("above", "below"), "inverted-turn": ("above", "below")}
_MARK_VALUES = {"flat-flat": "double-flat", "double-flat": "double-flat", "flat": "flat", "natural": "natural", "sharp": "sharp",
                "double-sharp": "double-sharp", "sharp-sharp": "double-sharp"}


def ornament_accidentals(ornaments: ET.Element) -> list[tuple[ET.Element, str, str]]:
    """(element, accidental-above | accidental-below, accidental) of the accidental marks that Clefcore holds. A sign with one
    note takes one; those in parentheses are only kept. Of a turn, the first is for the note above unless its placement says below."""
    out, sides = [], ()
    for x in ornaments:
        if x.tag != "accidental-mark":
            if x.tag not in ("wavy-line", "tremolo"):
                sides = _MARK_SIDES.get(x.tag, ())
            continue
        value = _MARK_VALUES.get((x.text or "").strip())
        side = x.get("placement") if x.get("placement") in sides and len(sides) > 1 else sides[0] if sides else ""
        if value and side and "yes" not in (x.get("parentheses"), x.get("bracket")) and not any(name == f"accidental-{side}" for _, name, _ in out):
            out.append((x, f"accidental-{side}", value))
            sides = tuple(s for s in sides if s != side)
    return out


def of_note(note: ET.Element, midi=None) -> tuple[str, ...]:
    """The kept elements of a note or a rest; `midi` is the pitch, for those that depend on it."""
    out, sign = [], ""                               # the last ornament that an accidental mark can go after

    def keep(path: str, e: ET.Element) -> None:
        of = f"@{midi}" if midi is not None and e.tag in PITCHED else ""
        out.append(f"{path}{of}|{_text(e)}")
    for c in note:
        if c.tag != "notations":
            if foreign(c.tag) and not (c.tag == "play" and c.get("id")):       # the id is of an instrument of the file
                keep("", c)
            continue
        for g in c:
            if g.tag == "dynamics" or foreign(g.tag):
                keep("notations", g)
            elif g.tag == "fermata" and SIMPLIFIED["fermata"](g):
                keep("=notations", g)
            elif g.tag in _HOLDERS:
                read = [x for x, _, _ in ornament_accidentals(g)] if g.tag == "ornaments" else []
                for x in g:
                    if x.tag == "accidental-mark":
                        if sign and not any(x is y for y in read):
                            keep(f"notations/{g.tag}:{sign}", x)
                        continue
                    if g.tag == "ornaments" and x.tag not in ("wavy-line", "tremolo"):
                        sign = x.tag if x.tag in SIGNS or foreign(x.tag) and x.tag[:1] != "{" else ""
                    if foreign(x.tag):
                        keep(f"notations/{g.tag}", x)
                    elif x.tag in SIGNS and list(SIMPLIFIED[x.tag](x)):
                        keep(f"=notations/{g.tag}", x)
    return tuple(out)


def of_chord_note(kept: tuple[str, ...], heads) -> tuple[str, ...]:
    """What another note of a chord keeps: a chord has one sign of each kind, so not a second, different one."""
    signs = {facts(v).name: v for h in heads for v in h.kept if facts(v).replaces}
    return tuple(v for v in kept if not facts(v).replaces or signs.get(facts(v).name, v) == v)


def of_harmony(harmony: ET.Element, symbol: str) -> tuple[str, ...]:
    """The kept elements of a chord symbol. A fret diagram is for that chord only."""
    return tuple(f"{'@' + symbol if x.tag == 'frame' else ''}|{_text(x)}" for x in harmony if foreign(x.tag))


def _unread(x: ET.Element) -> list[ET.Element]:
    """The children that Clefcore does not read, which are kept without the others: these it writes itself."""
    return [y for y in x if foreign(y.tag) or y.tag == "other-dynamics" and not (y.text or "").strip()]


def _with(e: ET.Element, children) -> ET.Element:
    new = ET.Element(e.tag, e.attrib)
    new.extend(children)
    return new


def _of_direction_type(x: ET.Element) -> ET.Element:
    return _with(x, [_with(y, _unread(y)) if y.tag == "dynamics" else y for y in x
                     if foreign(y.tag) or y.tag == "dynamics" and _unread(y)])


def of_measure(e: ET.Element) -> list[tuple[int, str]]:
    """What to keep of an element that stands between the notes: (staff, one element), one for each staff it is about."""
    staff = int((e.findtext("staff") or "1").strip() or 1)
    if foreign(e.tag):
        return [(staff, _text(e))]
    if e.tag == "attributes":
        return [(int(x.get("number") or 1), _text(_with(e, [x]))) for x in e
                if x.tag in ("staff-details", "measure-style") and any(foreign(y.tag) for y in x)]
    inside = []
    if e.tag == "direction":
        inside = [x for x in map(_of_direction_type, e.findall("direction-type")) if len(x)]
    elif e.tag == "barline" and e.get("location") != "middle":
        inside = [x for x in e if x.tag in _ON_BAR_LINE]
    return [(staff, _text(_with(e, inside)))] if inside else []


# ---- writing ----------------------------------------------------------------------------------------

def _insert(parent: ET.Element, child: ET.Element, order: list[str]) -> None:
    k = len(parent)
    if child.tag in order:
        after = set(order[order.index(child.tag) + 1:])
        k = next((i for i, x in enumerate(parent) if x.tag in after), k)
    parent.insert(k, child)


def _put(xml: str, kept, order: list[str], numbers: dict[int, dict[int, str]]) -> str:
    root = ET.fromstring(xml)
    for i, value in enumerate(kept):
        f = facts(value)
        parent, child = root, ET.fromstring(renumbered(f.xml, numbers.get(i)))
        for tag in filter(None, f.path.split("/")):
            found = parent.find(tag)
            if found is None:
                found = ET.Element(tag)
                _insert(parent, found, order if parent is root else [])
            parent = found
        own = parent.find(child.tag) if f.replaces else None
        if own is not None:                             # the same sign, with what Clefcore holds of it
            child.attrib.update(own.attrib)
            parent[list(parent).index(own)] = child
        elif f.after and (signs := [i for i, x in enumerate(parent) if x.tag == f.after]):
            i = signs[-1] + 1
            while i < len(parent) and parent[i].tag == child.tag:
                i += 1
            parent.insert(i, child)
        elif not f.replaces:
            _insert(parent, child, order if parent is root else [])
    return _xml(root)


def in_note(xml: str, kept, numbers=None) -> str:
    return _put(xml, kept, _NOTE, numbers or {})


def in_harmony(xml: str, kept) -> str:
    return _put(xml, kept, _HARMONY, {})


def renumbered(xml: str, numbers: dict[int, str] | None) -> str:
    """The element with other numbers for the ends of its lines, given by their order."""
    if not numbers:
        return xml
    root, k = ET.fromstring(xml), 0
    for x in root.iter():
        if x.get("type") in ("start", "stop", "continue"):
            if k in numbers:
                x.set("number", numbers[k])
            k += 1
    return _xml(root)


def in_measure(xml: str, staff: int, numbers=None) -> str:
    """A kept element as it stands between the notes; it names its staff, also after a copy to another one."""
    xml = renumbered(xml, numbers)
    if xml.startswith("<attributes"):
        root = ET.fromstring(xml)
        for x in root:
            if x.get("number"):
                x.set("number", str(staff))
        return _xml(root)
    return xml.replace("</direction>", f"<staff>{staff}</staff></direction>")


def in_bar_line(xml: str, kept: list[str]) -> str:
    """The signs of kept bar lines in Clefcore's own bar line ("" when it writes none)."""
    root = ET.fromstring(xml or kept[0])
    for text in kept if xml else kept[1:]:
        for child in ET.fromstring(text):
            _insert(root, child, _BAR_LINE)
    return _xml(root)
