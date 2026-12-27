"""A small MusicXML file for each element, attribute and value of the MusicXML 4.0 schema, and what import
does with it. Used by test_musicxml_coverage.py; needs the schema of tools/fetch_musicxml_xsd.sh."""
import copy
import json
import re
import xml.etree.ElementTree as ET
from functools import cache
from pathlib import Path

from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.review.views import views
from clefcore.score.pitch import MusicError

SCHEMA = Path(__file__).parent / "schema" / "musicxml.xsd"
_X = "{http://www.w3.org/2001/XMLSchema}"
ROOT = "score-partwise"


# ---- the schema -------------------------------------------------------------------------------------

@cache
def _top() -> dict:
    return {(e.tag.removeprefix(_X), e.get("name")): e for e in ET.parse(SCHEMA).getroot()
            if isinstance(e.tag, str) and e.get("name")}


def values(name: str | None) -> list[str]:
    """The enumerated values of a simple type, through unions and restrictions."""
    node = _top().get(("simpleType", name))
    if node is None:
        return []
    out, base, union = [], node.find(_X + "restriction"), node.find(_X + "union")
    if base is not None:
        out = [v.get("value") for v in base.findall(_X + "enumeration")] or ([] if len(base) else values(base.get("base")))
    for member in (union.get("memberTypes") or "").split() if union is not None else ():
        out += values(member)
    return list(dict.fromkeys(out))


class Type:
    """The type of an element: its text type, its attributes {name: (type, required)}, its content and its children."""

    def __init__(self, given):
        node = _top().get(("complexType", given)) if isinstance(given, str) else given.find(_X + "complexType")
        self.text, self.attributes, self.content = given if node is None else None, {}, None
        if node is None:
            self.children = {}
            return
        self._read_attributes(node)
        self.content = self._content(node)
        simple = node.find(f"{_X}simpleContent/{_X}extension")
        while simple is not None:
            self.text = simple.get("base")
            base = _top().get(("complexType", self.text))
            simple = base.find(f"{_X}simpleContent/{_X}extension") if base is not None else None
        self.children = {}
        for name, kind in self._elements(self.content):
            self.children.setdefault(name, kind)
        self.order = re.compile(self._pattern(self.content) + r"\Z")

    def _read_attributes(self, node) -> None:
        for c in node:
            tag = c.tag.removeprefix(_X) if isinstance(c.tag, str) else ""
            if tag == "attribute":
                self.attributes[c.get("name") or c.get("ref")] = c.get("type") or c.get("ref"), c.get("use") == "required"
            elif tag == "attributeGroup":
                self._read_attributes(_top()["attributeGroup", c.get("ref")])
            elif tag == "extension":
                base = _top().get(("complexType", c.get("base")))
                if base is not None:
                    self._read_attributes(base)
                self._read_attributes(c)
            elif tag in ("simpleContent", "complexContent", "restriction"):
                self._read_attributes(c)

    def _content(self, node):
        """("one", name, type, min, max), or ("all" | "any", parts, min, max)."""
        def part(c):
            tag = c.tag.removeprefix(_X) if isinstance(c.tag, str) else ""
            most = c.get("maxOccurs", "1")
            times = int(c.get("minOccurs", "1")), None if most == "unbounded" else int(most)
            if tag == "element":
                return "one", c.get("name"), c.get("type") or c, *times
            if tag in ("sequence", "choice"):
                return "all" if tag == "sequence" else "any", [x for x in map(part, c) if x], *times
            if tag == "group":
                return "all", [x for x in map(part, _top()["group", c.get("ref")]) if x], *times
            if tag == "complexContent":
                extension = c.find(_X + "extension")
                base = _top().get(("complexType", extension.get("base")))
                parts = [x for x in [self._content(base) if base is not None else None, *map(part, extension)] if x]
                return ("all", parts, 1, 1) if parts else None
            return None
        parts = [x for x in map(part, node) if x]
        return ("all", parts, 1, 1) if parts else None

    def _elements(self, content):
        if content and content[0] == "one":
            yield content[1], content[2]
        for x in content[1] if content and content[0] != "one" else ():
            yield from self._elements(x)

    def _pattern(self, content) -> str:
        if not content:
            return ""
        body = re.escape(content[1]) + " " if content[0] == "one" else \
            ("|" if content[0] == "any" else "").join(f"(?:{self._pattern(x)})" for x in content[1])
        least, most = content[-2:]
        return f"(?:{body})" + ("" if (least, most) == (1, 1) else f"{{{least},{'' if most is None else most}}}")

    def accepts(self, names) -> bool:
        return bool(self.order.match("".join(f"{n} " for n in names)))


_types: dict = {}


def type_of(given) -> Type:
    key = given if isinstance(given, str) else id(given)
    if key not in _types:
        _types[key] = Type(given)
    return _types[key]


@cache
def contexts() -> dict[tuple[str, str], tuple[tuple[str, ...], object]]:
    """{(parent, element): (the shortest path to it, its type)}. Dynamics are those of a direction: inside notations
    they are reported as a whole."""
    out, queue = {}, [((ROOT,), _top()["element", ROOT])]
    while queue:
        path, given = queue.pop(0)
        for name, kind in type_of(given).children.items():
            if (path[-1], name) not in out and path[-2:] != ("notations", "dynamics"):
                out[path[-1], name] = (*path, name), kind
                queue.append(((*path, name), kind))
    return out


# ---- a file for one item ----------------------------------------------------------------------------

_TEXT = {"step": "C", "xs:date": "2020-01-01", "yyyy-mm-dd": "2020-01-01", "beats": "4", "percent": "50", "color": "#FF0000",
         "staff-line": "2", "staff-line-position": "2", "octave": "4", "trill-beats": "8", "xs:ID": "x1", "xs:IDREF": "P1",
         "xs:anyURI": "x.png", "xlink:href": "http://x.example/", "xml:lang": "it", "xml:space": "preserve",
         "accordion-middle": "2", "tremolo-marks": "3", "smufl-glyph-name": "segno", "smufl-coda-glyph-name": "codaSquare",
         "smufl-accidental-glyph-name": "accidentalSharp", "smufl-lyrics-glyph-name": "lyricsElision",
         "smufl-pictogram-glyph-name": "pictGlsp", "smufl-segno-glyph-name": "segnoSerpent1", "smufl-wavy-line-glyph-name": "wiggleTrill",
         "xs:token": "x", "xs:string": "text", "xs:NMTOKEN": "x", "comma-separated-text": "x", "non-negative-decimal": "20",
         "positive-decimal": "20", "midi-128": "9", "rotation-degrees": "30", "distance-type": "beam", "line-width-type": "beam",
         "glyph-type": "quarter-rest", "font-size": "12", "tenths": "10"}
_SPECIAL = {("note", "dynamics"): "55", ("sound", "tempo"): "96", ("sound", "dynamics"): "50", ("sound", "fine"): "yes",
            ("repeat", "times"): "3", ("lyric", "number"): "2", ("figure-number", ""): "6", ("fingering", ""): "3",
            ("per-minute", ""): "96", ("beat-unit", ""): "quarter", ("beat-type", ""): "4", ("type", ""): "half",
            ("normal-type", ""): "half", ("actual-notes", ""): "3", ("normal-notes", ""): "2", ("kind", ""): "dominant",
            ("degree-value", ""): "9", ("degree-alter", ""): "1", ("syllabic", ""): "begin", ("barline", "location"): "right",
            ("mode", ""): "minor", ("prefix", ""): "sharp", ("part-name", ""): "Violin", ("creator", "type"): "composer",
            ("beat-unit-dot", ""): "", ("duration", ""): "3", ("divisions", ""): "3", ("ending", "number"): "1", ("glissando", ""): " ", ("slide", ""): " "}
# elements whose shortest content says nothing
_FULL = {"figure": [("figure-number", "6")], "metronome": [("beat-unit", "quarter"), ("per-minute", "96")],
         "credit": [("credit-words", "Printed words")]}
_VALUES = {("creator", "type"): "editor", ("measure", "number"): "12", ("ending", "number"): "1, 2"}
_LINES = {"slur", "slide", "glissando", "wavy-line", "tuplet", "wedge", "dashes", "bracket", "pedal", "octave-shift", "ending",
          "hammer-on", "pull-off", "part-group", "measure-repeat", "beat-repeat", "slash", "tremolo", "principal-voice", "grouping"}
_DIRECTIONS = {"wedge", "dashes", "bracket", "pedal", "octave-shift", "principal-voice"}
_HERE = {"voice", "duration", "type", "tie", "beats", "beat-type", "pitch", "step", "octave", "fifths", "sign", "line", "divisions", "figure-number", "beat-unit", "per-minute", "credit-words"}
_NAMES = {"xml:lang": "{http://www.w3.org/XML/1998/namespace}lang", "xml:space": "{http://www.w3.org/XML/1998/namespace}space"}


def _note(step: str, inside: str = "", kind: str = "half", length: str = "<duration>6</duration>") -> str:
    return f"<note>{inside}<pitch><step>{step}</step><octave>4</octave></pitch>{length}<voice>1</voice><type>{kind}</type></note>"


_HOSTS = {"note": _note("G"), "cue": _note("G", "<cue/>"), "grace": _note("F", "<grace/>", "eighth", "") + _note("G"),
          "rest": "<note><rest/><duration>6</duration><voice>1</voice><type>half</type></note>",
          "triplet": _note("G", "", "quarter", "<duration>2</duration>") * 3,
          "unpitched": "<note><unpitched/><duration>6</duration><voice>1</voice><type>half</type></note>"}


def _file(first: str) -> ET.Element:
    start = "<attributes><divisions>3</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time>" \
            "<clef><sign>G</sign><line>2</line></clef></attributes>"
    return ET.fromstring(
        f'<{ROOT} version="4.0"><part-list><score-part id="P1"><part-name>Flute</part-name></score-part></part-list><part id="P1">'
        f'<measure number="1">{start}{_note("C")}{_note("D")}</measure><measure number="2">{first}{_note("A")}</measure>'
        f'<measure number="3">{_note("B")}{_note("C")}</measure></part></{ROOT}>')


def _name(attribute: str) -> str:
    return _NAMES.get(attribute, attribute.replace("xlink:", "{http://www.w3.org/1999/xlink}"))


def _sample(kind: str) -> str:
    if kind in _TEXT:
        return _TEXT[kind]
    if values(kind):
        return values(kind)[0]
    node = _top().get(("simpleType", kind))
    if node is not None:
        base, union = node.find(_X + "restriction"), node.find(_X + "union")
        return _sample(base.get("base") if base is not None else (union.get("memberTypes") or "xs:decimal").split()[0])
    return "1"


def _shortest(content) -> list:
    if not content or content[-2] == 0:
        return []
    if content[0] == "one":
        return [content[1:3]] * content[-2]
    if content[0] == "all":
        return [y for x in content[1] for y in _shortest(x)] * content[-2]
    return min((_shortest(x) for x in content[1]), key=len) * content[-2]


def _with(content, name: str) -> list[str] | None:
    """The shortest content that holds a child."""
    if not content:
        return None
    if content[0] == "one":
        return [name] if content[1] == name else None
    if content[0] == "any":
        return min(filter(None, (_with(x, name) for x in content[1])), key=len, default=None)
    found = [[n for j, y in enumerate(content[1]) for n in (inner if j == i else [a for a, _ in _shortest(y)])]
             for i, x in enumerate(content[1]) if (inner := _with(x, name))]
    return min(found, key=len, default=None)


def _make(name: str, given) -> ET.Element:
    kind, e = type_of(given), ET.Element(name)
    if kind.text:
        e.text = _SPECIAL.get((name, "")) or _sample(kind.text)
    for attribute, (typ, required) in kind.attributes.items():
        if required or (name, attribute) == ("creator", "type"):
            e.set(_name(attribute), _SPECIAL.get((name, attribute)) or _sample(typ))
    if name == "time":
        for n in ("beats", "beat-type"):
            ET.SubElement(e, n).text = "2"
    elif name == "dynamics":
        ET.SubElement(e, "f")
    elif name in _FULL:
        for n, text in _FULL[name]:
            ET.SubElement(e, n).text = text
    else:
        e.extend(_make(n, k) for n, k in _shortest(kind.content))
    return e


def _add(parent: ET.Element, given, name: str) -> ET.Element | None:
    """A new minimal child, at the last place the schema allows (the first one in a measure)."""
    kind, names = type_of(given), [c.tag for c in parent]
    places = range(len(names) + 1) if parent.tag == "measure" and name not in ("barline", "backup", "forward") else range(len(names), -1, -1)
    for i in places:
        if kind.accepts([*names[:i], name, *names[i:]]):
            parent.insert(i, _make(name, kind.children[name]))
            return parent[i]
    if name in _HERE and parent.find(name) is not None:
        return parent.find(name)
    if parent.tag == "note" and name in ("rest", "unpitched") and parent.find("pitch") is not None:
        k = names.index("pitch")
        parent[k] = _make(name, kind.children[name])
        return parent[k]
    needed = _with(kind.content, name)
    if needed is None:
        return None
    parent[:] = [_make(n, kind.children[n]) for n in needed]
    return parent.find(name)


def _place(root: ET.Element, path) -> list[ET.Element] | None:
    """Add the elements of a path, in bar 2 and its first note; the elements from the root to the last one."""
    chain, given = [root], _top()["element", ROOT]
    for depth, name in enumerate(path[1:], 1):
        parent, last = chain[-1], depth == len(path) - 1
        if name == "measure":
            child = parent.findall("measure")[1]
        elif name in ("part", "part-list", "note", "score-part") or not last and parent.tag != "measure" and parent.find(name) is not None:
            child = parent.find(name)
        else:
            child = _add(parent, given, name)
            if name == "dynamics" and not last and child is not None:
                child[:] = []
        if child is None:
            return None
        chain.append(child)
        given = type_of(given).children[name]
    return chain


def _insert_ratio(note: ET.Element, ratio: ET.Element) -> None:
    note.insert([c.tag for c in note].index("type") + 1, ratio)


def _end(root: ET.Element, chain, k: int) -> ET.Element | None:
    """Give the start of a line, the element k of the chain, its end, and return it."""
    e, parent = chain[k], chain[k - 1]
    if e.tag == "tremolo" and e.get("type") not in ("start", "stop") or parent.tag == "barline" and e.tag != "ending":
        return None
    if e.get("type") in (None, "stop", *values("start-stop-continue")[:1], "diminuendo", "crescendo", "up", "down"):
        e.set("type", {"wedge": "crescendo", "octave-shift": "down"}.get(e.tag, "start"))
    stop = copy.deepcopy(e)
    stop[:] = []
    stop.set("type", "stop")
    stop.attrib.pop("id", None)
    second, third = root.find("part").findall("measure")[1:3]
    if e.tag == "ending":
        parent.set("location", "left")
        second.remove(parent)
        second.insert(0, parent)
        ET.SubElement(third, "barline", {"location": "right"}).append(stop)
        stop.text = None
    elif e.tag == "part-group":
        parent.remove(e)
        parent.insert(0, e)
        parent.append(stop)
    elif e.tag in ("measure-repeat", "beat-repeat", "slash"):
        attributes = ET.Element("attributes")
        ET.SubElement(attributes, "measure-style").append(stop)
        third.insert(0, attributes)
    elif e.tag == "grouping":
        third.append(stop)
    elif e.tag in _DIRECTIONS:
        ET.SubElement(ET.SubElement(second, "direction"), "direction-type").append(stop)
    else:
        note = second.findall("note")[2 if e.tag == "tuplet" else -1]
        notations = note.find("notations")
        if notations is None:
            notations = ET.SubElement(note, "notations")
        (ET.SubElement(notations, parent.tag) if parent.tag in ("ornaments", "technical") else notations).append(stop)
    return stop


def _without(root: ET.Element, gone) -> ET.Element:
    """A copy of a file without some of its elements."""
    marks = [e.get("probe") for e in gone if e is not None and e.set("probe", "1") is None]
    out = copy.deepcopy(root)
    for parent in list(out.iter()):
        for child in list(parent):
            if child.get("probe"):
                parent.remove(child)
    for e in gone:
        if e is not None:
            del e.attrib["probe"]
    return out if marks else root


def probe(context: tuple[str, str], attribute: str = "", value: str = "") -> tuple[ET.Element, ET.Element] | None:
    """(the file without the item, the file with it), or None when no note or bar can hold it. The value of an
    attribute is compared with its element alone, everything else with the same file without the element."""
    path, _ = contexts()[context]
    triplet = "time-modification" in path or "tuplet" in path
    for host in ("triplet",) if triplet else [h for h in _HOSTS if h != "triplet"] if "note" in path else ("note",):
        root = _file(_HOSTS[host])
        if "unpitched" in path or host == "unpitched":     # its sound
            part = root.find("part-list/score-part")
            ET.SubElement(ET.SubElement(part, "score-instrument", id="P1-X39"), "instrument-name").text = "Snare"
            ET.SubElement(ET.SubElement(part, "midi-instrument", id="P1-X39"), "midi-unpitched").text = "39"
        chain = _place(root, path)
        if chain is None:
            continue
        e, end = chain[-1], None
        if value and not attribute:
            e.text = value
        for k, x in enumerate(chain):
            if k and x.tag in _LINES:
                end = _end(root, chain, k)
        measure = root.find("part").findall("measure")[1]
        if "forward" in path:                           # over time that a <backup> gave
            measure.insert(len(measure) - 1, _make("backup", contexts()["measure", "backup"][1]))
        gone = [e]
        if triplet:                                        # the three notes have the same ratio
            notes, ratio = measure.findall("note")[:3], measure.find("note/time-modification")
            if ratio is None:
                ratio = _make("time-modification", contexts()["note", "time-modification"][1])
                _insert_ratio(notes[0], ratio)
            for note in notes[1:]:
                other = copy.deepcopy(ratio)
                _insert_ratio(note, other)
                gone += [b for a, b in zip(ratio.iter(), other.iter()) if a is e]
        if context[1] == "dashes":                         # a line after its words
            ET.SubElement(chain[-3], "direction-type")
            chain[-3].insert(0, chain[-3][-1])
            ET.SubElement(chain[-3][0], "words").text = "rit."
        if context[1] in ("tie", "tied"):                  # to a note of the same pitch
            e.set("type", "start")
            for step in root.find("part").findall("measure")[1].iter("step"):
                step.text = "G"
        if not attribute:
            return _without(root, [*gone, end if e.tag in _LINES else None]), root
        jump = {"dalsegno": "segno", "tocoda": "coda"}.get(attribute)
        if jump:                                           # a jump needs its sign
            sign = ET.Element("direction")
            ET.SubElement(ET.SubElement(sign, "direction-type"), jump)
            ET.SubElement(sign, "sound", {jump: "x"})
            root.find("part/measure").insert(1, sign)
        base = copy.deepcopy(root)
        for x in [*gone, *([end] if attribute == "number" and end is not None else [])]:
            x.set(_name(attribute), value)
        return base, root
    return None


def outcome(files: tuple[ET.Element, ET.Element], folder: Path) -> dict:
    """What import does with the item: {"reported": what its report says is lost because of the item, "kept": what it says
    is only kept, "all": what it says of the file, "views": those that change, "exported": whether the export changes}."""
    found = []
    for k, root in enumerate(files):
        path = folder / f"{k}.musicxml"
        path.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))
        try:
            score, report = read_musicxml(path)
        except MusicError:
            if k:
                raise
            return {"reported": [], "kept": [], "all": [], "views": ["import"], "exported": True}       # nothing is read without it
        seen = views(score, ("notation", "graphics", "playback"))
        found.append((report, {kind: json.dumps(v, sort_keys=True) for kind, v in seen.items()}, to_musicxml(score, ids=False)))
    (before, old, xml), (after, new, changed) = found
    lost = [name for name, bars in after.not_represented.items() if bars != before.not_represented.get(name)]
    lost += [n for n in after.notes if n not in before.notes]
    kept = [name for name, bars in after.kept.items() if bars != before.kept.get(name)]
    return {"reported": lost, "kept": kept, "all": [*after.not_represented, *after.notes], "views": [k for k in new if new[k] != old[k]], "exported": xml != changed}


# attributes about where and how a sign is drawn, which import skips unless the table says something else
APPEARANCE = set("""bezier-offset bezier-offset2 bezier-x bezier-x2 bezier-y bezier-y2 color dash-length default-x default-y dir
 enclosure font-family font-size font-style font-weight halign justify letter-spacing line-height line-through overline placement
 relative-x relative-y rotation smufl space-length underline valign width xml:lang xml:space""".split())
_ENDS = {"start", "stop", "continue"}


def items() -> list[tuple[tuple[str, str], str, str]]:
    """(context, attribute, value) for the elements, the values of their text and their attributes, without those that
    only join the ends of a line, and identifiers."""
    out = []
    for context, (_, given) in contexts().items():
        name, kind = context[1], type_of(given)
        out.append((context, "", ""))
        out += [(context, "", v) for v in values(kind.text)]
        for attribute, (typ, _) in kind.attributes.items():
            if attribute == "id" or attribute.startswith("xlink:") or attribute == "number" and name in {*_LINES, "tied"} - {"ending"}:
                continue
            for v in values(typ) or [_VALUES.get((name, attribute)) or _SPECIAL.get((name, attribute)) or _sample(typ)]:
                if not (attribute == "type" and v in _ENDS and (name in _LINES or name in ("tie", "tied", "extend"))):
                    out.append((context, attribute, v))
    return out
