"""Native MusicXML and MXL reader. Standard library only.

It reads a file twice, one measure at a time: first the lengths of the bars, which depend on every
part, then the notes, in whole ticks.

It reads what the model represents, skips layout and meta, and keeps other elements beside the notes
where it can (musicxml_kept.py). The report names these as "kept", and the rest as "not represented", by
element and bar. Normalisations (renumbered bars, voices mapped per
staff, gaps filled with rests, guessed instruments) are reported too.
"""
from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from copy import copy
from dataclasses import dataclass, field, replace
from fractions import Fraction
from contextlib import contextmanager
from functools import lru_cache
from itertools import accumulate, count
from math import gcd, lcm
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from .coverage import SIMPLIFIED, element_class, note_values, represented
from .musicxml import MOVEMENT_ID, needed_accidentals
from .musicxml_kept import of_chord_note, of_harmony, of_measure, of_note, ornament_accidentals
from ..files import opened, size
from ..score.concert import from_concert, octaves_only
from ..score.kept import KEPT, facts, items, one_piece
from ..score.harmony import KINDS, SYMBOLS, figures_text, inversion, parse_symbol, read_symbol, symbol_text
from ..score.instruments import TABLE as INSTRUMENTS
from ..score.model import (LONGEST_MARK, follow_tempos, mark_number, AUTOMATIC, BARLINES, JUMP_TEXT, Sound, TEMPO_LINES, from_grid, span_order, tidy_keys, tidy_part, tie_target, Resolution, DYNAMICS, NOTE_SPAN_NAMES, NOTE_SPANS, PRINTED_META, main_at, REST_MARKS, ordered_marks, Bar, Direction, Event, Group, Head,
                           Jump, Key, Lyric, Meter, Movement, BarIndex, Part, Score, Span, Tuplet, Tempo, Volta,
                           sorted_events)
from ..score.notation import lane_groups, plain, ratio, split
from ..score.look import (BRACKETS, FRAMES, LINED_SPANS, LINES, SIDED_MARKS, SIDES, STEMS, TUPLET_LOOKS, TUPLET_NOTES, TUPLET_NUMBERS, WORDED,
                          Look, choose, chosen, colour, settle, usual_side)
from ..score.sound import own_sound, usual_velocity
from ..score.drums import DRUMS, drum_name, usual
from ..score.pitch import BASE, CLEFS, STEPS, MusicError, Pitch, Stroke, whole, written_key

Q = Fraction
TYPES = {"breve": Q(8), "whole": Q(4), "half": Q(2), "quarter": Q(1), "eighth": Q(1, 2), "16th": Q(1, 4),
         "32nd": Q(1, 8), "64th": Q(1, 16), "128th": Q(1, 32)}
ARTICULATIONS = {"staccato": ("staccato",), "staccatissimo": ("staccatissimo",), "tenuto": ("tenuto",),
                 "accent": ("accent",), "strong-accent": ("marcato",), "detached-legato": ("tenuto", "staccato"),
                 **{m: (m,) for m in ("soft-accent", "spiccato", "stress", "unstress")},
                 "breath-mark": ("breath",), "caesura": ("caesura",)}
STYLES = {**{x: x for x in BARLINES if x not in ("double", "final")}, "light-light": "double", "light-heavy": "final"}
TECHNICAL = ("harmonic", "up-bow", "down-bow", "open-string", "stopped", "snap-pizzicato")
ORNAMENTS = {"trill-mark": "trill", "mordent": "mordent", "inverted-mordent": "upper-mordent", "turn": "turn",
             "inverted-turn": "inverted-turn"}
TEMPO_WORDS = {"rit.": "rit", "rit": "rit", "ritard.": "rit", "ritardando": "rit", "ritenuto": "rit", "riten.": "rit",
               "accel.": "accel", "accel": "accel", "accelerando": "accel", "rall.": "rall", "rall": "rall",
               "rallentando": "rall"}
_WORD_LINES = ((re.compile(r"\bcresc"), "cresc"), (re.compile(r"\bdim(\.|in|$)|\bdecresc"), "dim"), (re.compile(r"\brall(\.|ent|$)|\ballarg"), "rall"),
               (re.compile(r"\brit(\.|ard|en|$)"), "rit"), (re.compile(r"\baccel"), "accel"))
CREATORS = ("composer", "arranger", "lyricist", "poet", "translator")
NOTEHEAD_NAMES = {"diamond", "cross", "x", "slash", "triangle", "circle-x", "none"}
MAX_BYTES = 32 * 1024 * 1024


@dataclass
class ImportReport:
    not_represented: dict[str, list[int]] = field(default_factory=dict)   # element -> bar numbers
    notes: list[str] = field(default_factory=list)
    altered: list[str] = field(default_factory=list)    # repairs that drop or change notes
    kept: dict[str, list[int]] = field(default_factory=dict)              # not understood, and written back: element -> bar numbers

    def alter(self, message: str) -> None:
        self.notes.append(message)
        self.altered.append(message)

    def missing(self, tag: str, bar: int) -> None:
        bars = self.not_represented.setdefault(tag, [])
        if bar not in bars:
            bars.append(bar)

    def keep(self, tag: str, bar: int) -> None:
        bars = self.kept.setdefault(tag, [])
        if bar not in bars:
            bars.append(bar)

    def to_dict(self) -> dict:
        return {"not_represented": {k: v for k, v in sorted(self.not_represented.items())}, "notes": self.notes,
                "altered": self.altered, "kept": {k: v for k, v in sorted(self.kept.items())}}

    @property
    def lossless(self) -> bool:
        return not self.not_represented and not self.altered


def _package_root(archive: zipfile.ZipFile) -> str:
    container = archive.getinfo("META-INF/container.xml")
    if container.file_size > MAX_BYTES:
        raise MusicError("MusicXML container exceeds the size limit")
    root = ET.fromstring(archive.read(container))
    name = next(e.get("full-path") for e in root.iter() if e.tag.endswith("rootfile"))
    if not name:
        raise MusicError("missing MusicXML rootfile path")
    if archive.getinfo(name).file_size > MAX_BYTES:
        raise MusicError("MusicXML rootfile exceeds the size limit")
    return name


@contextmanager
def _opened(path: str | Path):
    """The MusicXML document of a file, compressed or not, as a stream."""
    name = Path(path).name
    if size(path) > MAX_BYTES:
        raise MusicError(f"{name} is larger than {MAX_BYTES // 2**20} MB")
    try:
        with opened(path) as file:
            if not zipfile.is_zipfile(file):
                file.seek(0)
                yield file
                return
            with zipfile.ZipFile(file) as archive:
                try:
                    stream = archive.open(_package_root(archive))
                except (KeyError, StopIteration):
                    raise MusicError(f"cannot read {name} as MusicXML: the archive holds no score") from None
                with stream:
                    yield stream
    except (ET.ParseError, zipfile.BadZipFile) as exc:
        raise MusicError(f"cannot read {name} as MusicXML: {exc}") from None


def _root_tag(stream) -> str:
    parser = ET.XMLPullParser(("start",))
    while data := stream.read(4096):
        parser.feed(data)
        for _, e in parser.read_events():
            return e.tag
    return ""                                    # nothing in it: the parser says what is wrong


class _Tree:
    """A score held as a whole tree (score-timewise, the members of an opus). See _File."""

    def __init__(self, root: ET.Element):
        self.root = root
        self.parts_xml = root.findall("part")

    def scan(self, part, measure) -> ET.Element:
        for k, p in enumerate(self.parts_xml):
            for m in p.findall("measure"):
                measure(m)
            part(p.get("id", f"P{k + 1}"))
        header = ET.Element(self.root.tag, self.root.attrib)
        header.extend(x for x in self.root if x.tag != "part")
        return header

    def parts(self):
        for p in self.parts_xml:
            yield iter(p.findall("measure"))


BLOCK = 16 * 1024


class _File:
    """A score-partwise read twice from its file, one measure at a time: the lengths of the bars
    depend on every part, so the first pass measures them and the second reads the notes. Only the
    header and one measure are in memory."""

    def __init__(self, stream):
        self.stream = stream

    def _pieces(self):
        """Each measure as soon as it is complete, and each part after its measures; an element is complete when another follows
        it. The tree is looked at after each block of the file, which is faster than an event for every element."""
        self.stream.seek(0)
        builder = ET.TreeBuilder()
        top = builder.start("file", {})                 # the root of the score comes inside it, and can be seen as it grows
        parser = ET.XMLParser(target=builder)
        k = m = 0                                       # the next child of the root, and of the part it is
        data = b"-"
        while data:
            if data := self.stream.read(BLOCK):
                parser.feed(data)
            else:
                parser.close()
            self.root = top[0] if len(top) else top
            while k < len(self.root):
                child, growing = self.root[k], data and k == len(self.root) - 1
                is_part = child.tag == "part"
                while is_part and m < len(child) - bool(growing):
                    if child[m].tag == "measure":
                        yield child[m]
                        child[m].clear()
                    m += 1
                if growing:
                    break
                if is_part:
                    yield child
                    child.clear()
                k, m = k + 1, 0

    def scan(self, part, measure) -> ET.Element:
        """Call part(id) after the measures of each part and measure(element) for each measure. Returns the header."""
        k = 0
        for e in self._pieces():
            if e.tag == "measure":
                measure(e)
            else:
                k += 1
                part(e.get("id", f"P{k}"))
        header = ET.Element(self.root.tag, self.root.attrib)
        header.extend(x for x in self.root if x.tag != "part")
        return header

    def parts(self):
        """The measures of each part in turn. Finish one part before the next."""
        pieces = self._pieces()

        def measures():
            for e in pieces:
                if e.tag == "part":
                    return
                yield e
        while True:
            yield measures()


def timewise_to_partwise(root: ET.Element) -> ET.Element:
    out = ET.Element("score-partwise", root.attrib)
    for child in root:
        if child.tag != "measure":
            out.append(child)
    parts: dict[str, ET.Element] = {}
    for measure in root.findall("measure"):
        for part in measure.findall("part"):
            xml_id = part.get("id")
            if xml_id not in parts:
                parts[xml_id] = ET.SubElement(out, "part", {"id": xml_id})
            m = ET.SubElement(parts[xml_id], "measure", measure.attrib)
            m.extend(list(part))
    return out


def _meter(time: ET.Element) -> Meter:
    """Normalise mixed denominators to a common unit without losing beat boundaries."""
    free = time.find("senza-misura")
    if free is not None:
        return Meter(4, 4, "x" if (free.text or "").strip() in ("X", "x") and time.get("print-object") != "no" else "free")
    beats, units = time.findall("beats"), time.findall("beat-type")
    if len(beats) != len(units) or not beats:
        raise ValueError("unpaired beats and beat-type")
    denominators = [int(x.text or "0") for x in units]
    if any(d < 1 or d & (d - 1) for d in denominators):
        raise ValueError("expected binary beat units")
    unit = max(denominators)
    groups = tuple(int(g) * (unit // d) for x, d in zip(beats, denominators)
                   for g in (x.text or "").split("+"))
    if min(groups) < 1:
        raise ValueError("meter groups must be positive")
    symbol = time.get("symbol", "")
    return Meter(sum(groups), unit, symbol if symbol in ("common", "cut") else "",
                 groups if len(groups) > 1 else (), time.get("print-object") == "no")


def _text(e: ET.Element | None, path: str, default: str = "") -> str:
    return _said(e.find(path) if e is not None else None, default)


def _said(x: ET.Element | None, default: str = "") -> str:
    """The text of an element, without spaces around it."""
    if x is None or not (text := x.text):
        return default
    return text if text.isalnum() else " ".join(text.split()) or default


def _line(text: str | None) -> str:
    """A title or the name of an author as one line. Spaces inside a line are its own; a line break of the file is one space."""
    return " ".join(x.strip() for x in (text or "").replace("\t", " ").splitlines() if x.strip())


class _Fractional(MusicError):
    """A length with a part of a division. The file is read again with finer divisions (_finer)."""


def _finer(root: ET.Element) -> ET.Element:
    """The score with as many more divisions as its lengths need to be whole numbers."""
    times = [x for x in root.iter() if x.tag in ("divisions", "duration", "offset") and (x.text or "").strip()]
    values = [Q(x.text.strip()).limit_denominator(1000) for x in times]
    finer = lcm(*(v.denominator for v in values)) if values else 1
    for x, v in zip(times, values):
        x.text = str(v * finer)
    return root


def _back(e: ET.Element, t: int, divisions: int) -> int:
    """How far a <backup> goes back from `t`. Rounded lengths can lead a little past the start of the bar: by a division, or
    a 32nd. Farther, it is a place in the bar before, where some programs write late the first of two tied notes."""
    back = _whole(e, "duration", "0")
    past = back - t
    return t if 0 < past and (past * 8 <= divisions or past == 1 and divisions >= 4) else back


def _offset(e: ET.Element, scale: int) -> int:
    """How far from its place in the file a sign stands, in ticks: `scale` of them are one division. To half a division."""
    return round(2 * float(_text(e, "offset", "0") or 0)) * scale // 2


def _after_notes(measure: ET.Element) -> list[ET.Element]:
    """The <attributes> after the last note of a measure: a key or a meter there belongs to the next bar. So does a meter after
    the last note of a voice, before the <backup> to the next one."""
    voices, held = [], []
    for e in measure:
        if e.tag == "attributes":
            held.append(e)
        elif e.tag == "backup":
            voices += [x for x in held if x.find("time") is not None and x.find("divisions") is None]
        if e.tag in ("note", "backup", "forward"):
            held = []
    found = []
    for e in reversed(measure):
        if e.tag == "attributes":
            found.insert(0, e)
        elif e.tag in ("note", "backup", "forward"):
            return voices + (found if e.tag == "note" else [])
    return []


def _inside_chords(measure: ET.Element) -> set[int]:
    """The signs that stand between the notes of a chord, by the id of their element: they belong to the chord."""
    out, held = set(), []
    for e in measure:
        if e.tag in ("direction", "harmony", "figured-bass"):
            held.append(id(e))
        elif held and e.tag in ("note", "backup", "forward"):
            if e.tag == "note" and e.find("chord") is not None:
                out.update(held)
            held.clear()
    return out


def _verse_name(lyric: ET.Element) -> str:
    return lyric.get("number") or lyric.get("name") or "1"


def _verse_numbers(names) -> dict[str, int]:
    """The verse for each number or name of a part: a name ending in a number, as part1verse2, has that one if it is free, and
    another name, as chorus, the first one free."""
    out = {x: int(x) for x in names if x.isdigit()}
    for x in names:
        if x not in out:
            said, used = re.search(r"\d+$", x), set(out.values())
            number = int(said[0]) if said else 0
            out[x] = number if number and number not in used else next(n for n in count(1) if n not in used)
    return out


def _page_texts(root: ET.Element) -> tuple[str, str]:
    """The title and the composer among the texts of the first page that the file does not name: the largest one in the middle
    and the first one at the right."""
    title, composer = (0.0, 0.0, ""), ""
    for credit in root.findall("credit"):
        words = credit.findall("credit-words")
        if not words or credit.find("credit-type") is not None or credit.get("page", "1") != "1":
            continue
        text, first = " ".join(filter(None, (_line(w.text) for w in words))), words[0]
        side = first.get("justify") or first.get("halign")
        try:
            place = float(first.get("font-size") or 0), float(first.get("default-y") or 0), text
        except ValueError:
            continue
        if side == "center" and text and place[:2] > title[:2]:
            title = place
        elif side == "right" and text and not composer and not re.search(r"\u00a9|\(c\)|copyright|www\.|http|^\W*\d*\W*$", text, re.I):
            composer = text
    return title[2], composer if title[2] else ""


def _steps(chromatic: int) -> int:
    """The steps of a transposition by so many semitones, for a file that does not say them."""
    return (abs(chromatic) * 7 + 6) // 12 * (1 if chromatic > 0 else -1)


def _own_text(text: str, numbers: tuple[int, ...]) -> str:
    """What an ending says, when it is not its numbers written in some way."""
    text = _line(text)
    return "" if not re.search(r"[^\d\s.,;:)]", text) and [int(x) for x in re.findall(r"\d+", text)] in ([], list(numbers)) else text


def _one_sign_each(jumps: tuple[Jump, ...]) -> tuple[Jump, ...]:
    """The jumps, one of a kind at a bar, with the names of the segni and codas only where the names tell two apart."""
    one: dict[tuple[int, str], Jump] = {}
    for j in jumps:
        one[j.bar, j.kind] = replace(j, name=j.name or one.get((j.bar, j.kind), j).name)
    used = {kind for kind in ("segno", "coda") if len({j.name for j in one.values() if j.kind == kind}) > 1}
    return tuple(j if ("segno" if j.kind[:2] in ("se", "ds") else "coda") in used and j.kind != "fine" and j.kind[:2] != "dc"
                 else replace(j, name="") for j in one.values())


def _staff_of_figures(measure: ET.Element, figures: ET.Element) -> int:
    """The staff of a <figured-bass>: that of the note that follows, or of the one before when the file goes back first. Earlier
    versions of Clefcore wrote the staff."""
    if (said := _text(figures, "staff")):
        return int(said)
    row = list(measure)
    k = row.index(figures)
    rest = next((x for x in row[k + 1:] if x.tag == "backup" or x.tag == "note" and x.find("grace") is None and x.find("chord") is None), None)
    if rest is None or rest.tag == "backup":
        rest = next((x for x in reversed(row[:k]) if x.tag == "note"), rest)
    return int(_text(rest, "staff", "1") or 1)


def _whole(e, path: str, default: str) -> int:
    """A count of divisions. The format allows decimals: 8.0 is 8."""
    text = _text(e, path, default)
    try:
        return int(text)
    except ValueError:
        value = float(text)
        if value != int(value):
            raise _Fractional(f"a <{path}> of {text} is not a whole number") from None
        return int(value)


def _clef_name(sign: str, line: int, octave: int) -> str | None:
    if sign == "percussion":
        return sign
    for name, spec in CLEFS.items():
        if spec == (sign, line, octave):
            return name
    return None


def _changes(rows) -> tuple:
    """The rows that change something."""
    return tuple(row for k, row in enumerate(rows) if not k or rows[k - 1][1] != row[1])


def _own_keys(sounding, concert, keys) -> tuple:
    """The keys a part has of its own, where they differ from the score's. Keys are compared as they
    sound, in fifths from 0 to 11, and by whether they are printed, so a transposing part differs only when the music does; a part
    with no key written has none of its own."""
    if not sounding:
        return ()
    # the first key of a bar counts
    mine, written = dict(reversed(sounding)), dict(reversed(concert))
    theirs = {i: (k.fifths % 12, k.hidden) for i, k in reversed(keys)}
    a, b, key, own = (0, False), (0, False), Key(0), []
    for i in sorted(mine.keys() | theirs.keys()):
        a, b, key = mine.get(i, a), theirs.get(i, b), written.get(i, replace(key, forced=False))
        before = own[-1][1] if own else None                # where a key of its own begins, it says something
        own.append((i, replace(key, forced=key.forced and before == key) if a != b else None))
    return tidy_keys(own)


def _written_keys(score: Score, file_keys: dict[str, list], report) -> Score:
    """The score whose parts have the keys of the file where two sound alike: D flat, not C sharp."""
    for p in score.parts:
        alike: dict[int, list] = defaultdict(list)            # the keys that sound alike -> (in the file, usual) of each
        for i, key in dict(reversed(file_keys[p.id])).items():
            usual = score.written_key(p, i).fifths
            if abs(key.fifths) >= 5 and (key.fifths - usual) % 12 == 0:
                alike[key.fifths % 12].append((key.fifths, usual))
        chosen, two_ways = [], False
        for rows in alike.values():
            wrong = {None: sum(a != b for a, b in rows), **{x: sum(a != x for a, _ in rows) for x, _ in rows}}
            best = min(wrong, key=wrong.get)                    # no choice when it is as good
            chosen += [best] if best is not None else []
            two_ways |= wrong[best] > 0
        if two_ways:
            report.alter(f"part {p.name}: a key written in two ways that sound alike is written in one")
        if chosen:
            score = score.with_part(replace(p, written_keys=tuple(sorted(chosen))))
    return score


LONE = {"snare-drum": "snare", "bass-drum": "kick", "cymbals": "crash", "triangle": "triangle", "tambourine": "tambourine"}


def _percussion(name: str, lines: int, declared: str) -> str:
    """The instrument of a part whose notes have no pitch."""
    if declared in INSTRUMENTS and INSTRUMENTS[declared].percussion:
        return declared
    low = name.lower()
    for word, key in (("snare", "snare-drum"), ("bass drum", "bass-drum"), ("cymbal", "cymbals"), ("triangle", "triangle"),
                      ("tambourine", "tambourine")):
        if word in low and lines == 1:
            return key
    return "percussion" if lines == 1 else "drums"


def _lead_lines(attributes: ET.Element) -> list[ET.Element]:
    """The <staff-details> that give the number of lines of a part's only staff."""
    if int(_text(attributes, "staves", "1") or 1) > 1:
        return []
    return [d for d in attributes.findall("staff-details") if d.get("number", "1") == "1" and d.find("staff-lines") is not None
            and _text(d, "staff-lines").isdigit() and 1 <= int(_text(d, "staff-lines")) <= 9]


def _kit(part: Part) -> Part:
    """The part with its kit: where most notes of each sound stand, and the head they have. Notes were read with their
    own place and head, and keep only what differs."""
    seen: dict[int, Counter] = defaultdict(Counter)
    for e in part.events:
        for h in e.heads:
            if h.pitch.drum:
                seen[h.pitch.midi][chosen(h.look, "position"), h.notehead] += 1
    if not seen:
        return part
    kit = {key: next(((place, head) for (place, head), _ in rows.most_common() if place), None) for key, rows in seen.items()}
    part = replace(part, kit=tuple(sorted((key, *row) for key, row in kit.items()
                                          if row and row != usual(drum_name(key), part.staff_lines))))

    def own(h: Head) -> Head:
        if not h.pitch.drum:
            return h
        place, head = part.written_as(h.pitch)
        there = chosen(h.look, "position")
        return replace(h, look=choose(h.look, "position", there if there != place else ""),
                       notehead="" if h.notehead == head else h.notehead or "normal")
    return replace(part, events=tuple(replace(e, heads=tuple(map(own, e.heads))) if e.heads else e for e in part.events))


def _instrument(name: str, staves: int, transposition: tuple[int, int], clef: str,
                declared: str = "") -> tuple[str, bool]:
    """(instrument key, guessed). An instrument clefcore declared in the file comes first, then a
    name match with the same transposition and staves, then a name match alone: the part keeps the
    transposition of the file as its own."""
    inst = INSTRUMENTS.get(declared)
    if inst is not None and inst.staves == staves:
        return inst.key, False
    low = name.lower().replace("♭", "b")
    candidates, named = [], []
    for inst in INSTRUMENTS.values():
        if inst.key in ("staff", "grand-staff") or inst.key.endswith("-concert") or inst.percussion:
            continue
        words = {inst.key.replace("-", " "), inst.name.lower().replace("♭", "b"), inst.key.split("-")[0]}
        if any(w in low for w in words):
            candidates.append(inst)
        # without the "in B♭": the longest name, then the one that comes last (a piccolo trumpet is a trumpet)
        kinds = {inst.name.lower().split(" in ")[0], inst.key.split("-")[0]}
        found = max(((len(w), low.rindex(w)) for w in kinds if w in low), default=None)
        if found:
            if inst.staves == staves:
                named.append((-found[0], -found[1], inst.transposition != (0, 0), len(named), inst.key))
    for inst in sorted(candidates, key=lambda i: -len(i.name)):
        if inst.transposition == transposition and inst.staves == staves:
            return inst.key, False
    if transposition != (0, 0) and named:
        return min(named)[-1], False
    for inst in INSTRUMENTS.values():
        if transposition != (0, 0) and inst.transposition == transposition and inst.staves == staves:
            return inst.key, True
    return ("grand-staff" if staves == 2 else "staff"), True


def _usually_transposes(name: str, staves: int) -> bool:
    """Whether a name is that of a transposing instrument: Clarinet in B♭, B♭ Clarinet, Alto Saxophone."""
    low = name.lower().replace("♭", "b")
    for inst in INSTRUMENTS.values():
        if inst.staves == staves and not octaves_only(inst.transposition):
            full = inst.name.lower().replace("♭", "b")
            kind, _, pitch = full.partition(" in ")
            for said in (full, f"{pitch} {kind}" if pitch else full):
                if re.fullmatch(rf"{re.escape(said)}[\s\d.,&/()ivx-]*", low):           # Clarinet in B♭ 1, and not a contrabass one
                    return True
    return False


def _later_changes(rows: dict[int, tuple[int, int]]) -> list[tuple[int, tuple[int, int]]]:
    """The (position, transposition) rows after the first that change it."""
    ordered = sorted(rows.items())
    return [row for before, row in zip(ordered, ordered[1:]) if row[1] != before[1]]


@dataclass(slots=True)
class _Note:
    staff: int
    xml_voice: str
    onset: int                                       # in ticks of the reading grid, as every time here
    duration: int
    pitch: Pitch | None
    tie: bool
    grace: str
    display: int | None
    marks: tuple[str, ...]
    whole_bar: bool
    chord: bool
    lyrics: tuple[Lyric, ...]
    slurs: list[tuple[str, str]] | tuple[()]
    tmod: tuple[int, int] | None = None              # time-modification actual:normal
    tuplet_marks: tuple[str, ...] = ()               # start / stop of <tuplet>
    brackets: tuple[tuple[str, str, tuple[int, int] | None], ...] = ()   # (type, number, own ratio)
    untyped: bool = False                            # a note or rest without <type> (not a whole-bar rest)
    courtesy: str = ""                               # cautionary | editorial accidental
    notehead: str = ""
    fingering: str = ""
    velocity: int = 0                                # from the note's dynamics attribute
    hidden: bool = False                             # a rest with print-object="no"
    lines: tuple = ()                                # (kind, type, number): glissando, trill line
    tie_stop: bool = False                           # explicitly receives a tie in the source
    beam: str = ""                                   # begin | continue | end of the note's <beam>
    stem: str = ""
    small: bool = False                              # drawn small, and played
    cross: bool = False                              # drawn on the other staff than that of its voice
    arpeggio: str = ""                               # the number of its arpeggio, or of the bracket against one
    sides: tuple[tuple[str, str], ...] = ()          # (mark, above | below) as the file places it
    tuplet: Look = ()                                # choices about the tuplet that starts here (TUPLET_LOOKS)
    look: Look = ()                                  # of the note head: its colour, the side of its tie; of a rest: its height
    kept: tuple[str, ...] = ()                       # what the score cannot represent (musicxml_kept.py)


class _LineEnd(NamedTuple):
    """An end of a pedal, or of an octave or a dashed line."""
    family: str                                      # octave | dashes | pedal
    at: int
    type: str                                        # start | stop
    staff: int
    number: str
    kind: str = ""                                   # of the line that starts; "bare": a pedal that ends without a star
    text: str = ""


def _at_once(notes: list[_Note]) -> bool:
    """Whether notes on the two staves sound at the same time."""
    spans = sorted((n.onset, n.onset + n.duration, n.staff) for n in notes if n.duration and not n.grace and not n.chord)
    end = {1: 0, 2: 0}
    for start, stop, staff in spans:
        if start < end[3 - staff]:
            return True
        end[staff] = max(end[staff], stop)
    return False


def _reduced(r: tuple[int, int]) -> tuple[int, int]:
    g = gcd(*r)
    return r[0] // g, r[1] // g


def _tmod(e, length: Q | None = None) -> tuple[int, int] | None:
    """actual:normal of a note's tuplet. A <normal-type> that differs from the note's <type> is
    read two ways by exporters: some write 13 32nds in the time of 6 16ths (13:12 in 32nds),
    others write a quarter inside an eighth triplet as 3:2 with normal-type eighth. When the
    note's length is known, the reading that matches it wins; otherwise the ratio is taken as is."""
    tm = e.find("time-modification")
    if tm is None:
        return None
    try:
        a, n = int(_text(tm, "actual-notes", "1")), int(_text(tm, "normal-notes", "1"))
    except ValueError:
        return None
    own, normal_type = TYPES.get(_text(e, "type")), TYPES.get(_text(tm, "normal-type"))
    if own and normal_type and own != normal_type and length:
        scaled = n * normal_type / own
        value = own * (2 - Q(1, 2 ** len(e.findall("dot"))))
        if scaled.denominator == 1 and abs(value * scaled / a - length) < abs(value * n / a - length):
            n = int(scaled)
    if a <= 0 or n <= 0 or a == n:
        return None
    g = gcd(a, n)
    return a // g, n // g


def _brackets(found) -> tuple[tuple[str, ...], tuple]:
    """The types of a note's <tuplet> brackets, and each bracket's (type, number, ratio)."""
    if not found:
        return (), ()
    return tuple(x.get("type", "") for x in found), tuple(_bracket(x) for x in found)


def _bracket(x) -> tuple[str, str, tuple[int, int] | None]:
    """(type, number, ratio) of a <tuplet>; the ratio comes from <tuplet-actual> and
    <tuplet-normal> (5 16ths in the time of 2 eighths is 5:4), None when they are absent."""
    ratio = None
    actual, normal = x.find("tuplet-actual/tuplet-number"), x.find("tuplet-normal/tuplet-number")
    if actual is not None and normal is not None:
        try:
            a, n = Q(int(actual.text)), Q(int(normal.text))
        except (TypeError, ValueError):
            a = n = Q(0)
        ta, tn = TYPES.get(_text(x, "tuplet-actual/tuplet-type")), TYPES.get(_text(x, "tuplet-normal/tuplet-type"))
        if ta and tn:
            n = n * tn / ta
        if a > 0 and n > 0 and n.denominator == 1 and a != n:
            ratio = (int(a), int(n))
    return x.get("type", ""), x.get("number", "1"), ratio


def _nested_tuplets(notes, lane_of, grid: int) -> tuple[list[tuple[int, int, Q, Q, int, int]], set[int]]:
    """Tuplets nested to any depth, from the numbered <tuplet> brackets of each voice; the
    number does not say which bracket is inside the other (Finale numbers either way), so nesting
    is read from the times. Each ratio comes from its bracket when given, else from the notes'
    <time-modification>, which holds the product of the ratios around a note, or from the length of an inner
    tuplet when every note is in one. Returns the tuplets
    (staff, voice, start, end, actual, normal) and the notes they cover, which the reader no longer
    groups itself. A cluster (a bracket and those inside it) whose ratios do not multiply to every note's time
    modification is left to the ordinary reading."""
    if sum(1 for n in notes if n.brackets) < 2:
        return [], set()
    closed: dict[tuple[int, int], list[dict]] = defaultdict(list)
    # open brackets per lane and number, as stacks: brackets that share a number (or have none)
    # pair like parentheses
    open_: dict[tuple[int, int], dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for n in notes:
        if n.chord or n.grace or not n.brackets:
            if not n.chord and not n.grace:
                for stack in open_[lane_of(n)].values():
                    for rec in stack:
                        rec["notes"].append(n)
            continue
        lane = lane_of(n)
        for typ, number, ratio in n.brackets:
            if typ == "start":
                open_[lane][number].append({"start": n.onset, "ratio": ratio, "notes": []})
        for stack in open_[lane].values():
            for rec in stack:
                rec["notes"].append(n)
        for typ, number, ratio in n.brackets:
            if typ == "stop" and open_[lane][number]:
                rec = open_[lane][number].pop()
                rec["end"] = n.onset + n.duration
                closed[lane].append(rec)
    spans, covered = [], set()
    for (staff, voice), recs in closed.items():
        recs.sort(key=lambda r: (r["start"], -r["end"]))
        # the parent of each bracket is the innermost one that contains it, read from the times
        for j, b in enumerate(recs):
            b["parent"] = None
            for a in recs[:j]:
                if a["start"] <= b["start"] and b["end"] <= a["end"] and (a["start"], a["end"]) != (b["start"], b["end"]):
                    b["parent"] = a                     # recs is sorted, so the last is the innermost
        if not any(b["parent"] is not None for b in recs):
            continue                                   # no nesting; the ordinary reading takes it
        clusters: list[list[dict]] = []
        for b in recs:                                  # outermost first, so a bracket follows its parent
            if b["parent"] is None:
                clusters.append([])
            b["cluster"] = clusters[-1] if b["parent"] is None else b["parent"]["cluster"]
            b["cluster"].append(b)
        for cluster in clusters:
            ratios = _cluster_ratios(cluster, grid)
            if ratios is not None:
                spans += [(staff, voice, b["start"], b["end"], *(b["ratio"] or (r.numerator, r.denominator))) for b, r in zip(cluster, ratios)]
                covered |= {id(n) for b in cluster for n in b["notes"]}
    return spans, covered


def _nestable(spans: list[tuple]) -> list[tuple]:
    """Without the tuplets that cover the notes of another or cut across one: a single one would take the others of its voice with it."""
    kept: list[tuple] = []
    open_: list[tuple] = []
    for t in sorted(spans, key=lambda t: (t[0], t[1], t[2], -t[3])):
        while open_ and (open_[-1][:2] != t[:2] or open_[-1][3] <= t[2]):
            open_.pop()
        if open_ and (t[3] > open_[-1][3] or t[2:4] == open_[-1][2:4]):
            continue
        open_.append(t)
        kept.append(t)
    return kept


def _cluster_ratios(cluster: list[dict], grid: int) -> list[Q] | None:
    """The ratio of each bracket of a cluster, outermost first; None when they do not explain its notes."""
    tmod = {id(n): Q(*_reduced(n.tmod)) if n.tmod else Q(1) for b in cluster for n in b["notes"]}
    ratios: dict[int, Q] = {}
    around: dict[int, Q] = {}                           # the product of the ratios up to a bracket, itself included
    product = dict.fromkeys(tmod, Q(1))
    for b in cluster:
        above = around[id(b["parent"])] if b["parent"] else Q(1)
        r = Q(*b["ratio"]) if b["ratio"] else None
        if r is None:
            inside = [c for c in cluster if c["parent"] is b]
            covered = {id(n) for c in inside for n in c["notes"]}
            r = next((tmod[id(n)] / above for n in b["notes"] if id(n) not in covered), None)
            if r is None and inside:                     # every note is in an inner tuplet
                r = _outer_ratio(inside[0], tmod, above, grid)
            if r is None or r == 1:
                return None
        ratios[id(b)], around[id(b)] = r, above * r
        for n in b["notes"]:
            product[id(n)] *= r
    return [ratios[id(b)] for b in cluster] if product == tmod else None


def _outer_ratio(inner: dict, tmod: dict[int, Q], above: Q, grid: int) -> Q | None:
    """The ratio of a tuplet from one that lies in it: what is left by the inner ratio when the file has it, else the
    one that gives the inner tuplet a plain length (a third of a quarter is an eighth of 3:2)."""
    if inner["ratio"]:
        return tmod[id(inner["notes"][0])] / above / Q(*inner["ratio"])
    actual = (Q(inner["end"] - inner["start"], grid) * above).denominator
    while actual % 2 == 0:
        actual //= 2
    return Q(actual, 1 << actual.bit_length() - 1)


def _notated(e, length: Q | None = None) -> Q | None:
    """The length a note's <type>, dots and time modification spell, or None without a type."""
    value = TYPES.get(_text(e, "type"))
    if value is None:
        return None
    dots = len(e.findall("dot"))
    if dots:
        value *= 2 - Q(1, 2 ** dots)
    tm = _tmod(e, length)
    return value * tm[1] / tm[0] if tm else value


@lru_cache(maxsize=256)
def _dotted(name: str, dots: int) -> Q | None:
    """The length of a <type> with dots, one shared Fraction for each."""
    value = TYPES.get(name)
    return value if value is None or not dots else value * (2 - Q(1, 2 ** dots))


@lru_cache(maxsize=1024)
def _raw(name: str, dots: int, divisions: int) -> int:
    """The divisions a <type> with dots lasts, or -1 when they cannot hold it."""
    value = _dotted(name, dots)
    if value is None or (value * divisions).denominator != 1:
        return -1
    return int(value * divisions)


def _length(e, divisions: int) -> int | tuple[int, Q]:
    """The length of a note in raw divisions, or (raw divisions, quarters) when the two differ. Some
    exporters round a length that their divisions cannot hold (85/256 for a third of a quarter), and
    files converted from those keep the error at finer divisions. When the length is within one
    division or 1/64 of the value that <type>, dots and tuplet spell, that value is the length meant:
    a dot or a tuplet changes a length by a fifth or more, so the two cannot be confused."""
    raw = _whole(e, "duration", "0")
    if e.find("time-modification") is None and _raw(_text(e, "type"), len(e.findall("dot")), divisions) == raw:
        return raw                                 # most notes: the length is the one spelled
    length = Q(raw, divisions)
    spelled = _notated(e, length)
    if spelled is not None and spelled != length and abs(spelled - length) < max(Q(1, divisions), spelled / 64):
        return raw, spelled
    return raw


def _word_line(words: str) -> str:
    """The kind of line that these words before dashes are: a crescendo, a slower tempo, or only words."""
    return TEMPO_WORDS.get(words.lower()) or next((kind for pattern, kind in _WORD_LINES if pattern.search(words.lower())), "dashes")


def _joined_arpeggios(score: Score, numbers: dict[int, str]) -> Score:
    """Chords of one part that start together and have an arpeggio, or its bracket, with one number share the sign.
    `numbers` has them by event id."""
    if not numbers:
        return score
    parts = []
    for part in score.parts:
        places = defaultdict(list)
        for e in part.events:
            if e.id in numbers and not e.grace:
                mark = next((m for m in e.marks if m.startswith("arpeggio")), "")
                if mark:
                    places[e.onset, numbers[e.id], mark == "arpeggio-bracket"].append((e, mark))
        changed = {}
        for (_, _, bracket), rows in places.items():
            if len(rows) > 1:
                way = next((m.removeprefix("arpeggio") for _, m in rows if m != "arpeggio"), "")
                new = "arpeggio-bracket-across" if bracket else "arpeggio-across" + way
                changed |= {e.id: replace(e, marks=ordered_marks(new if m == old else m for m in e.marks)) for e, old in rows}
                if bracket:                # only its highest and lowest notes are named: a voice between them is inside it too
                    pitches = [h.pitch.midi for e, _ in rows for h in e.heads]
                    changed |= {e.id: replace(e, marks=ordered_marks((*e.marks, new))) for e in part.events
                                if e.onset == rows[0][0].onset and e.heads and not e.grace and e.id not in numbers
                                and "cue" not in e.marks and all(min(pitches) < h.pitch.midi < max(pitches) for h in e.heads)}
        parts.append(replace(part, events=tuple(changed.get(e.id, e) for e in part.events)) if changed else part)
    return replace(score, parts=tuple(parts))


def _slides(score: Score) -> tuple[Score, list[tuple[int, int]]]:
    """The slides from a note to a later one of its voice as lines, and where their ends stood: [(bar index, how many)].
    The others stay among the elements kept from the file: those that begin or end at no note, and those
    with directions for playback."""
    parts, read, next_id = [], Counter(), score.next_id
    for part in score.parts:
        begun, gone, spans, there = {}, defaultdict(set), [], {(s.staff, s.voice, s.start) for s in part.spans if s.kind == "slide"}
        for e in part.events:
            if e.grace or not any(h.kept for h in e.heads):
                continue
            ends = [(h.id, v, ET.fromstring(facts(v).xml)) for h in e.heads for v in h.kept if facts(v).name == "slide"]
            for hid, value, x in sorted(ends, key=lambda row: row[2].get("type") != "stop"):
                key = e.staff, e.voice, x.get("number", "1")
                if x.get("type") == "start":
                    begun[key] = e, hid, value, x
                elif (first := begun.pop(key, None)) and first[0].onset < e.onset and (e.staff, e.voice, first[0].onset) not in there:
                    start, start_head, start_value, line = first
                    if line.get("accelerate") == "yes" or any(line.get(a) for a in ("beats", "first-beat", "last-beat")):
                        continue
                    look = choose((), "color", colour(line.get("color")))
                    if line.get("line-type", "solid") != "solid" and line.get("line-type") in LINES:
                        look = choose(look, "line", line.get("line-type"))
                    there.add((e.staff, e.voice, start.onset))
                    spans.append(Span(next_id, "slide", e.staff, e.voice, start.onset, e.onset, text=_line(line.text), look=look))
                    next_id += 1
                    gone[start_head].add(start_value)
                    gone[hid].add(value)
                    read[score.bar_of(start.onset)] += 1
                    read[score.bar_of(e.onset)] += 1
        if spans:
            events = tuple(replace(e, heads=tuple(replace(h, kept=tuple(v for v in h.kept if v not in gone[h.id])) if h.id in gone else h
                                                  for h in e.heads)) if any(h.id in gone for h in e.heads) else e for e in part.events)
            part = replace(part, events=events, spans=tuple(sorted((*part.spans, *spans), key=span_order)))
        parts.append(part)
    return (replace(score, parts=tuple(parts), next_id=next_id) if read else score), list(read.items())


def _owned_looks(score: Score) -> Score:
    """The score without choices about tuplets and ties that it does not have: some of a file are read as plain values, and
    a tie into no note is dropped."""
    parts = []
    for part in score.parts:
        changed = {}
        for e in part.events:
            look, heads = e.look, e.heads
            if look and any(name in TUPLET_LOOKS for name, _ in look) and not _starts_tuplet(part, e, score.bars[score.bar_of(e.onset)], score.tpq):
                look = tuple(row for row in look if row[0] not in TUPLET_LOOKS)
            if any(h.look and not h.tie and chosen(h.look, "tie") for h in heads):
                heads = tuple(h if h.tie else replace(h, look=choose(h.look, "tie", "")) for h in heads)
            if look is not e.look or heads is not e.heads:
                changed[e.id] = replace(e, look=look, heads=heads)
        parts.append(replace(part, events=tuple(changed.get(e.id, e) for e in part.events)) if changed else part)
    return replace(score, parts=tuple(parts)) if any(p is not q for p, q in zip(parts, score.parts)) else score


def _tuplet_look(x: ET.Element) -> Look:
    """What a <tuplet> says about its bracket, its side, its number and its note value."""
    return tuple((name, x.get(attribute)) for name, attribute, values in (
        ("bracket", "bracket", BRACKETS), ("tuplet", "placement", SIDES), ("tuplet-note", "show-type", TUPLET_NOTES),
        ("tuplet-number", "show-number", TUPLET_NUMBERS)) if x.get(attribute) in values)


def _rest_height(rest: ET.Element) -> Look:
    """Where a rest stands, as the name of a place in its clef until the clefs of the part are known (look.settle)."""
    step, octave = _text(rest, "display-step"), _text(rest, "display-octave")
    return (("position", step + octave),) if step and step in STEPS and octave in tuple("0123456789") else ()


def _words_look(words: list[ET.Element]) -> dict[str, str]:
    """The font and the frame that all the <words> of a direction have."""
    if not words:
        return {}
    bold, italic = (all(w.get(name) == value for w in words) for name, value in (("font-weight", "bold"), ("font-style", "italic")))
    frame = words[0].get("enclosure", "")
    return {"font": "-".join(name for name, there in (("bold", bold), ("italic", italic)) if there),
            "frame": frame if frame in FRAMES and all(w.get("enclosure") == frame for w in words) else ""}


def _starts_tuplet(part: Part, e: Event, bar: Bar, tpq: int) -> bool:
    lane = (e.staff, e.voice)
    events = [x for x in part.lane(*lane) if bar.start <= x.onset < bar.end]
    drawn, _ = lane_groups(events, [t for t in part.tuplets if (t.staff, t.voice) == lane and bar.start <= t.start < bar.end], tpq)
    return any(row[0] == "start" for row in drawn.get(e.id, ((), (), ()))[2])


def _sound(m, instrument: str) -> Sound:
    """The sound that a <midi-instrument> gives, as far as it is not the usual one of the instrument.
    A value that is not a number, or outside its range, says nothing."""
    if m is None:
        return AUTOMATIC

    def value(tag: str, low: int, high: int) -> float | None:
        try:
            x = float(_text(m, tag))
        except ValueError:
            return None
        return x if low <= x <= high else None
    return own_sound(instrument, int(value("midi-program", 1, 128) or 0), value("volume", 0, 100), value("pan", -180, 180))


def _put_back(lane: list, old, new) -> None:
    """Replace `old` (by identity, usually the last event of its lane) with `new`."""
    for k in range(len(lane) - 1, -1, -1):
        if lane[k] is old:
            lane[k] = new
            return
    raise ValueError("event not in its lane")


def _velocity(text: str | None, report, bar: int) -> int:
    """A note's dynamics attribute (a percentage of forte, MIDI velocity 90) as a MIDI velocity."""
    if text is None:
        return 0
    try:
        return max(1, min(127, round(float(text) * 90 / 100)))
    except ValueError:
        report.missing(f"note dynamics {text!r}", bar)
        return 0


def _courtesy(acc) -> str:
    """How a file shows an accidental: in brackets or as editorial, in parentheses or as cautionary, or plain. A plain one
    stays only where the key and the bar do not ask for it (_plain_accidentals)."""
    if acc is None:
        return ""
    if acc.get("editorial") == "yes" or acc.get("bracket") == "yes":
        return "editorial"
    if acc.get("parentheses") == "yes" or acc.get("cautionary") == "yes" and acc.get("parentheses") != "no":
        return "cautionary"
    return "plain"


def _plain_accidentals(score: Score) -> Score:
    """The score without the mark on plain accidentals that are written anyway, which are nearly all of them."""
    parts = []
    for part in score.parts:
        changed = {}
        if any(h.courtesy == "plain" for e in part.events for h in e.heads):
            for index, events in enumerate(score.bar_events(part.id)):
                if not any(h.courtesy == "plain" for e in events for h in e.heads):
                    continue
                needed = needed_accidentals(part, score.written_key(part, index), events)
                for e in events:
                    if any(h.courtesy == "plain" and h.id in needed for h in e.heads):
                        changed[e.id] = replace(e, heads=tuple(replace(h, courtesy="") if h.courtesy == "plain" and h.id in needed else h for h in e.heads))
        parts.append(replace(part, events=tuple(changed.get(e.id, e) for e in part.events)) if changed else part)
    return replace(score, parts=tuple(parts))


def read_musicxml(path: str | Path) -> tuple[Score, ImportReport]:
    with _opened(path) as stream:
        if _root_tag(stream) == "score-partwise":
            try:
                return _read(_File(stream))
            except _Fractional:
                stream.seek(0)
                return _read(_Tree(_finer(ET.parse(stream).getroot())))
        stream.seek(0)
        root = ET.parse(stream).getroot()
    if root.tag == "opus":
        return _read_opus(path, root)
    return _read_score(root, Path(path).name)


def _read_opus(path, root):
    """Read score members only from the same package, in manifest order."""
    from ..score.join import join

    with opened(path) as f:
        packaged = zipfile.is_zipfile(f)
    if not packaged or not root.findall("score"):
        raise MusicError("an opus needs packaged score members")
    if any(x.tag not in ("title", "score") for x in root):
        raise MusicError("nested or linked opus documents are not supported")
    report = ImportReport()
    result = None
    used = set()
    total = 0
    try:
        with opened(path) as f, zipfile.ZipFile(f) as archive:
            manifest = _package_root(archive)
            for link in root.findall("score"):
                href = link.get("{http://www.w3.org/1999/xlink}href", "")
                name = PurePosixPath(manifest).parent / href
                if not href or name.is_absolute() or ".." in name.parts or ":" in href or "\\" in href or name in used:
                    raise MusicError(f"invalid opus reference {href!r}")
                used.add(name)
                member = archive.getinfo(str(name))
                total += member.file_size
                if total > MAX_BYTES:
                    raise MusicError("opus score members exceed the MusicXML size limit")
                with archive.open(member) as stream:
                    doc = ET.parse(stream).getroot()
                title = _text(doc, "movement-title")
                prelude = result is None and href == "prelude.musicxml" and doc.find("movement-number") is None
                score, details = _read_score(doc, href)
                offset = len(result.bars) if result else 0
                report.notes.extend(f"{href}: {v}" for v in details.notes)
                report.altered.extend(f"{href}: {v}" for v in details.altered)
                if not prelude:
                    score = score.derive(movements=(Movement(title or f"Movement {len(used)}", 0),))
                if result is None:
                    result = score
                else:
                    combined = join(result, score)
                    if not combined.valid:
                        raise MusicError(f"cannot join {href}: {combined.conflicts[0].detail}")
                    result = combined.score
                first = score.bars[0].number
                for found, add in ((details.not_represented, report.missing), (details.kept, report.keep)):
                    for tag, bars in found.items():
                        for bar in bars:                # 0 is outside the bars, unless a pickup has it
                            add(tag, result.bars[offset + bar - first].number if bar >= first else 0)
    except (KeyError, ET.ParseError, zipfile.BadZipFile, StopIteration) as exc:
        raise MusicError(f"cannot read opus member: {exc}") from None
    meta = dict(result.meta)
    if _text(root, "title"):
        meta["title"] = _text(root, "title")
    if result.movements and result.movements[0].first == 0:
        for field in ("movement-title", "movement-number"):
            meta.pop(field, None)
        if not _text(root, "title") and meta.get("title") == result.movements[0].title:
            meta.pop("title")
    return result.derive(meta=tuple(sorted(meta.items()))), report


def _read_score(root, name):
    if root.tag == "score-timewise":
        root = timewise_to_partwise(root)
    if root.tag != "score-partwise":
        raise MusicError(f"{name} is not a MusicXML score (root element {root.tag!r})")
    try:
        return _read(_Tree(root))
    except _Fractional:
        return _read(_Tree(_finer(root)))


def _read(source) -> tuple[Score, ImportReport]:
    report = ImportReport()
    try:
        return _Reader(source, report).read(), report
    except MusicError:
        raise
    except ValueError as exc:                    # a value that is not of its type, as a beat of "x"
        raise MusicError(f"cannot read a value as MusicXML: {exc}") from None
    except Resolution as exc:                    # the first pass collects every length, so none should be left
        raise MusicError(f"a time in parts of 1/{exc.factor} of a quarter cannot be read") from None
    finally:
        _INDEXES.clear()


GRID = 384              # ticks per quarter to start from: 128ths with two dots, and the triplets of 32nds


class _Scan:
    """What the first pass collects, one measure at a time: how long each bar is, the meters and what
    the score cannot represent."""

    def __init__(self):
        self.ids: list[str] = []                      # of the parts
        self.verses: list[dict[str, None]] = [{}]     # the numbers and names of the verses of each part, as they come
        self.counts: list[int] = []                   # measures of each part
        self.lengths: list[list | None] = [[]]        # _length of the notes of each part, in order
        self.reach: list[Q] = []
        self.divisions_used = {1}
        self.grid = GRID                              # holds every length and position of the file
        self.meters: list[Meter] = []                 # of each measure of the first part
        self.first: list[ET.Element] = []             # the first part's measures, with only their <attributes>
        self.ahead: list[ET.Element] = []             # the <attributes> after the notes of the measure before
        self.lost: Counter[tuple[str, int]] = Counter()        # (element, bar index) -> how many
        self.instruments: dict[tuple[str, int], None] = {}
        self.ours = False                             # written by clefcore
        self.kinds: dict[str, str] = {}
        self.plain: set[str] = set()                  # the elements that lose nothing and say nothing here
        self._start()

    def _start(self) -> None:
        self.index, self.divisions, self.nominal, self.meter, self.ahead = 0, 1, Q(4), Meter(4, 4), []

    def part(self, xml_id: str) -> None:
        self.ids.append(xml_id)
        self.counts.append(self.index)
        self.lengths.append([])
        self.verses.append({})
        self._start()

    def measure(self, measure: ET.Element) -> None:
        """How far the notes of each measure reach, in the part that reaches furthest: a measure
        that every part leaves short is a short bar; one that only some parts leave short is
        missing notes there."""
        divisions = self.initial = self.divisions
        late = _after_notes(measure)
        attributes = self.ahead + [a for a in measure.findall("attributes") if a not in late]
        self.ahead = [copy(a) for a in late]
        for a in self.ahead:                          # the element itself is cleared after its measure
            for x in a.findall("divisions"):
                a.remove(x)
        for a in attributes:
            if a.find("divisions") is not None:
                self.divisions = _whole(a, "divisions", "1") or 1
                self.divisions_used.add(self.divisions)
            t = a.find("time")
            if t is not None and (t.find("beats") is not None or t.find("senza-misura") is not None):
                try:
                    self.meter = _meter(t)
                    self.nominal = self.meter.length
                    main = self.meters[self.index] if self.ids and self.index < len(self.meters) else self.meter
                    if self.meter.free != main.free or (self.meter.numerator, self.meter.denominator, self.meter.groups) != (main.numerator, main.denominator, main.groups):   # C is 4/4
                        self.lost["meter of a later part", self.index] += 1
                except (ValueError, ZeroDivisionError):
                    pass
        length = self._measure_length(measure, divisions, self.nominal)
        for a in late:                                # in force from the next measure on, after those above
            if a.find("divisions") is not None:
                self.divisions = _whole(a, "divisions", "1") or 1
                self.divisions_used.add(self.divisions)
        if self.index == len(self.reach):
            self.reach.append(length)
        elif length > self.reach[self.index]:
            self.reach[self.index] = length
        if not self.ids:
            self.meters.append(self.meter)
            kept = ET.Element("measure", measure.attrib)
            kept.extend(attributes)
            self.first.append(kept)
        if measure.get("non-controlling") == "yes":
            self.lost["bar line of one part", self.index] += 1
        self._unrepresented(measure)
        self.index += 1

    def _unrepresented(self, measure: ET.Element) -> None:
        index, kinds = self.index, self.kinds
        lead = {id(y) for a in measure.findall("attributes")[:1] for d in _lead_lines(a) for y in d.findall("staff-lines")} \
            if not index else ()
        if new := {x.tag for x in measure.iter()} - self.plain:
            self.plain |= {tag for tag in new if not _loss_kind(tag) and tag not in ("lyric", "virtual-library")}
            if new <= self.plain:
                return
        else:
            return
        stroke = False                              # inside a percussion note, whose <instrument> is its sound
        for x in measure.iter():
            tag = x.tag
            if tag == "note":
                stroke = False
            elif tag == "unpitched":
                stroke = True
            elif tag == "lyric":
                self.verses[-1][_verse_name(x)] = None
            elif lead and id(x) in lead or stroke and tag == "instrument":
                continue
            kind = kinds.get(tag)
            if kind is None:
                kind = kinds[tag] = _loss_kind(tag)
            if not kind:
                if tag == "virtual-library" and x.text == "clefcore":
                    self.ours = True
            elif tag in ("instrument", "instrument-change"):
                self.instruments[_lost_name(tag), index] = None
            else:
                for name in _losses(x, kind):
                    self.lost[name, index] += 1

    def report(self, header: ET.Element, first_number: int, report: ImportReport) -> None:
        for x in header.iter():
            if x is not header and not represented(x.tag):
                report.missing(x.tag, 0)
            elif x.tag in SIMPLIFIED:
                for detail in SIMPLIFIED[x.tag](x):
                    report.missing(detail, 0)
            if x.tag == "virtual-library" and x.text == "clefcore":
                self.ours = True
        for tag, index in self.lost:
            report.missing(tag, index + first_number)
        if not self.ours:           # clefcore's own files name the instrument of each note: read with its changes
            for tag, index in self.instruments:
                report.missing(tag, index + first_number)

    def _measure_length(self, measure, divisions, nominal: Q) -> Q:
        """How far the measure's voices reach. A rest without <type> that runs past the meter's
        length, in a measure whose other elements reach it, does not lengthen the measure (some
        exporters pad a full bar with one; the part reader shortens it)."""
        lengths = self.lengths[-1]
        before = len(lengths)
        t = longest = typed = 0                       # in divisions, while they hold every length
        changed = False                               # new divisions after the first note
        for e in measure:
            tag = e.tag
            padding = False
            if tag == "note":
                if e.find("grace") is not None:
                    continue
                found = _length(e, divisions)
                if type(found) is not int:
                    changed = True
                    break
                if e.find("chord") is not None:
                    continue
                untyped = e.find("type") is None
                rest = untyped and e.find("rest") is not None
                if untyped and not rest and e.get("print-object") == "no":
                    t += found                        # a playback note, left out
                    continue
                padding = rest
                lengths.append(found)
                t += found
            elif tag == "backup":
                t -= _back(e, t, divisions)
            elif tag == "forward":
                t += _whole(e, "duration", "0")
            elif tag == "attributes" and e.find("divisions") is not None:
                new = _whole(e, "divisions", "1") or 1
                if new != divisions and (t or longest):
                    changed = True
                    break
                divisions = new
            if t > longest:
                if not padding and typed == longest:
                    typed = t
                longest = t
            if not padding and t > typed:
                typed = t
        if not changed:
            full = nominal * divisions
            return Q(typed if longest > full and typed >= full else longest, divisions)
        del lengths[before:]
        return self._exact_length(measure, self.initial, nominal)

    def _exact_length(self, measure, divisions, nominal: Q) -> Q:
        """The same in exact quarters, for lengths that the divisions round."""
        t = longest = typed = Q(0)
        clock = _Clock(Q(1, divisions))
        for e in measure:
            if e.tag == "attributes" and e.find("divisions") is not None:
                divisions = _whole(e, "divisions", "1") or 1
                clock = _Clock(Q(1, divisions), t)
            padding = False
            if e.tag == "note":
                if e.find("grace") is not None:
                    continue
                found = _length(e, divisions)
                raw, length = found if type(found) is tuple else (found, Q(found, divisions))
                self.grid = lcm(self.grid, length.denominator)
                if e.find("chord") is not None:
                    continue
                if e.get("print-object") == "no" and e.find("type") is None and e.find("rest") is None:
                    t = clock.move(_whole(e, "duration", "0"))      # a playback note, left out
                    continue
                padding = e.find("rest") is not None and e.find("type") is None
                self.lengths[-1].append(found)
                t = clock.advance(raw, length)
            elif e.tag == "backup":
                t = clock.move(-_back(e, clock.raw, divisions))
            elif e.tag == "forward":
                t = clock.move(_whole(e, "duration", "0"))
            if t > longest:
                if not padding and typed is longest:
                    typed = t
                longest = t
            if not padding and typed is not longest:
                typed = max(typed, t)
        return typed if longest > nominal and typed >= nominal else longest


def _loss_kind(tag: str) -> str:
    """"simplified" for an element whose details may be lost, "lost" for one that is not read, "" for the others.
    The position of a rest is layout."""
    return "simplified" if tag in SIMPLIFIED else "" if represented(tag) or tag in ("display-step", "display-octave") else "lost"


def _losses(x: ET.Element, kind: str) -> list[str]:
    """The names, in the report, of what reading an element of that kind loses."""
    return list(SIMPLIFIED[x.tag](x)) if kind == "simplified" else [_lost_name(x.tag)]


def _lost_name(tag: str) -> str:
    return tag if element_class(tag) != "unknown" else f"{tag} (unknown)"


class _Reader:
    def __init__(self, source: "_File | _Tree", report: ImportReport):
        self.source, self.report = source, report
        self.grid = GRID                     # ticks per quarter while reading, completed by the first pass
        self.movements: dict[int, str] = {}         # titles by the index of the first bar
        self.signs: set[tuple[str, int]] = set()     # repeats, tempos and other signs of the first part (see _shared)
        self.rounded = 0                     # lengths read as their notated value (see _duration)
        self.playback = 0                    # invisible notes without a written value, left out
        self.unusual = False                 # the part needs the check for lengths that cannot be written
        self.sources = defaultdict(Counter)  # a kept text -> how many each bar of the file has, by bar index
        self.arpeggios: dict[int, str] = {}  # event id -> the number of its arpeggio, or of the bracket against one
        self.entries: set[int] = set()       # where a note can receive a tie over a repeat or a jump: later endings and codas
        self.concert = False                 # the file is at concert pitch
        self.real_offsets = False            # the file is from a program that gives with <offset> the place of a tempo
        self.keeping = False                 # the file holds elements that the score cannot represent
        self.modulated: dict[int, str] = {}                  # what the file plays at each metric modulation, by time
        self.lost: Counter[tuple[str, int]] = Counter()      # how many the report names, by (element, bar index)
        self._lengths = iter(())             # _length of the notes of the part being read, from the first pass

    def ticks(self, quarters) -> int:
        return _on_grid(quarters, self.grid)

    # ---- the score ----
    def read(self) -> Score:
        report = self.report
        scan = _Scan()
        root = self.root = self.source.scan(scan.part, scan.measure)
        if not scan.ids or not scan.counts[0]:
            raise MusicError("the file has no parts or no measures")
        meta = self._meta()
        self.real_offsets = any("MuseScore" in (x.text or "") for x in root.findall("identification/encoding/software"))
        self.concert = root.find("defaults/concert-score") is not None
        score_parts = {sp.get("id"): sp for sp in root.iter("score-part")}
        groups_open: dict[str, tuple[str, ET.Element]] = {}
        groups: list[tuple[str, str, ET.Element]] = []
        order = []
        for e in root.find("part-list") if root.find("part-list") is not None else []:
            if e.tag == "score-part":
                order.append(e.get("id"))
                for number, (first, g) in list(groups_open.items()):
                    if first is None:
                        groups_open[number] = (e.get("id"), g)
            elif e.tag == "part-group":
                number = e.get("number", "1")
                if e.get("type") == "start":
                    groups_open[number] = (None, e)
                elif e.get("type") == "stop" and number in groups_open:
                    first, g = groups_open.pop(number)
                    if first is not None and order:
                        groups.append((first, order[-1], g))
        # bars from the first part
        bars, meters = self._bars(scan.first, scan.reach)
        scan.report(root, bars[0].number, report)
        self.lost, self.keeping = scan.lost, bool(scan.lost)
        self.grid = lcm(scan.grid, *scan.divisions_used, *(m.beat.denominator for _, m in meters),
                        *(x.denominator for b in bars for x in (b.start, b.length)))
        bars = [replace(b, start=self.ticks(b.start), length=self.ticks(b.length)) for b in bars]
        self.view = _ScoreView(bars, meters, self.grid)
        self.sounds = {m.get("id"): m for sp in score_parts.values() for m in sp.findall("midi-instrument")}
        self.drums = {}                             # the MIDI key of each percussion sound, by the id of its instrument
        for sp in score_parts.values():
            for m in sp.findall("midi-instrument"):
                if _text(m, "midi-unpitched").isdigit() and 1 <= int(_text(m, "midi-unpitched")) <= 128:
                    self.drums[m.get("id")] = int(_text(m, "midi-unpitched")) - 1
            for i in sp.findall("score-instrument"):
                name = "-".join(_text(i, "instrument-name").lower().split())
                if i.get("id") not in self.drums and name in DRUMS:
                    self.drums[i.get("id")] = DRUMS[name][0]
        parts: list[Part] = []
        tempos: list[Tempo] = []
        rehearsal: list[tuple[int, str]] = []
        jumps: list[Jump] = []
        voltas: list[Volta] = []
        barflags: dict[int, dict] = defaultdict(dict)
        next_id = [1]
        ids_by_xml: dict[str, str] = {}
        players: dict[str, tuple[dict, dict]] = {}    # in a score at concert pitch, for each part: how its player reads it
        file_keys: dict[str, list] = {}               # for each part: its keys as written
        part_keys: list[tuple[list, list]] = []       # for each part: its keys as they sound, and at concert pitch
        for k, (pid_xml, measures) in enumerate(zip(scan.ids, self.source.parts())):
            sp = score_parts.get(pid_xml)
            name = _text(sp, "part-name") or _text(sp, "score-instrument/instrument-name") or f"Part {k + 1}"
            declared = _text(sp, "score-instrument/virtual-instrument/virtual-name") \
                if _text(sp, "score-instrument/virtual-instrument/virtual-library") == "clefcore" else ""
            if scan.counts[k] != len(bars):
                raise MusicError(f"part {name!r} has {scan.counts[k]} measures, the first part {len(bars)}")
            self._lengths, scan.lengths[k] = iter(scan.lengths[k]), None
            self.verses = _verse_numbers(scan.verses[k])
            part, extra = self._part(measures, name, bars, k == 0, next_id, [p.id for p in parts], pid_xml, declared,
                                     sp.find("midi-instrument").get("id") if sp is not None and sp.find("midi-instrument") is not None else "")
            if sp is not None and _text(sp, "part-abbreviation"):
                part = replace(part, abbreviation=_text(sp, "part-abbreviation"))
            ids_by_xml[pid_xml] = part.id
            parts.append(part)
            file_keys[part.id] = extra["written-keys"]
            part_keys.append((extra["sounding-keys"], extra["keys"]))
            players[part.id] = extra["player"]
            if k == 0:
                tempos, rehearsal, jumps, voltas, barflags = (extra["tempos"], extra["rehearsal"], extra["jumps"],
                                                              extra["voltas"], extra["barflags"])
                late = [t for t in tempos if t.at >= bars[-1].end]
                if late:
                    report.notes.append("a tempo at the very end of the score is dropped")
                    tempos = [t for t in tempos if t not in late]
                if any(j.kind.startswith("ds") for j in jumps) and not any(j.kind == "segno" for j in jumps):
                    report.notes.append("a D.S. has no segno to go back to: playback and unfold need one, e.g. `jump b1 segno`")
            for i, flags in extra["breaks"].items():
                barflags[i].update(flags)
        first_keys = part_keys[0][1]
        if not all(p.unpitched for p in parts):       # the key that a program gives a percussion staff says nothing
            part_keys = [([], []) if p.unpitched else keys for p, keys in zip(parts, part_keys)]
            first_keys = next(keys for p, (_, keys) in zip(parts, part_keys) if not p.unpitched)
        concert_keys = next((keys for p, (_, keys) in zip(parts, part_keys) if keys and p.transposition_at(0) == (0, 0)), None)
        if concert_keys is None:                # every part transposes: the first part's keys, at concert pitch
            concert_keys = first_keys
            report.notes.append("every part transposes; keys are read from the first part")
        # where the parts differ, the score has the keys that most of them share
        shared = Counter(_changes(sounding) for sounding, _ in part_keys if sounding)
        chosen = next((_changes(sounding) for sounding, keys in part_keys if keys is concert_keys), ())
        if shared and shared[chosen] < max(shared.values()):
            concert_keys = next(keys for sounding, keys in part_keys if shared[_changes(sounding)] == max(shared.values()))
        one_a_bar = []
        for i in sorted({i for _, own in part_keys for (i, _), (j, _) in zip(own, own[1:]) if i == j}):
            report.alter(f"a key change inside bar {bars[i].number} is dropped")
        for i, k in concert_keys:               # one key a bar: the one at its start
            if one_a_bar and one_a_bar[-1][0] == i:
                continue
            again = bool(one_a_bar) and one_a_bar[-1][1] == k
            if not again or k.forced:
                one_a_bar.append((i, replace(k, forced=again)))
        concert_keys = one_a_bar
        parts = [replace(p, keys=own) if (own := _own_keys(*keys, concert_keys)) else p
                 for p, keys in zip(parts, part_keys)]
        new_bars = tuple(replace(b, **barflags.get(i, {})) for i, b in enumerate(bars))
        score_groups = []
        for first, last, g in groups:
            if first in ids_by_xml and last in ids_by_xml:
                symbol = _text(g, "group-symbol", "bracket")
                symbol = symbol if symbol in ("bracket", "brace", "line", "square") else "bracket"
                score_groups.append(Group(ids_by_xml[first], ids_by_xml[last], symbol, _text(g, "group-name"),
                                          _text(g, "group-barline", "yes") != "no", _text(g, "group-abbreviation")))
        order = [p.id for p in parts]           # outer groups first
        score_groups.sort(key=lambda g: (order.index(g.first), -order.index(g.last)))
        if self.playback:
            report.notes.append(f"{self.playback} invisible notes without a written value (playback notes, as "
                                "Finale writes for trills) are left out")
        if self.rounded:
            report.notes.append(f"{self.rounded} note lengths differ slightly from their written value "
                                "(rounded by the exporter) and are read as written")
        # the score keeps the coarsest resolution that holds its times
        score = from_grid(Score(tuple(sorted((k, v) for k, v in meta.items() if v)), tuple(parts), new_bars,
                                   tuple(meters), tuple(concert_keys), self._worked_out(tempos, new_bars),
                               tuple(rehearsal), next_id[0], tuple(score_groups), tuple(voltas), tuple(jumps), self.grid,
                               tuple(Movement(title, i) for i, title in sorted(self.movements.items()))))
        score = _written_keys(score, file_keys, report)
        score, slides = _slides(score) if self.keeping else (score, [])
        for index, count in slides:
            self.lost["slide", index] -= count                  # the first pass knows only the element
        score = _plain_accidentals(_owned_looks(_joined_arpeggios(score, self.arpeggios)))
        if self.keeping:
            self._name_kept(score)
        if self.concert:
            score = from_concert(score, players)
        return score.derive(jumps=_one_sign_each(score.jumps)) if score.jumps else score

    def _worked_out(self, tempos: list[Tempo], bars) -> tuple[Tempo, ...]:
        """The tempo marks in order. A metric modulation gets the tempo that the mark before it gives, or keeps the one that the file plays
        when it is another: some print the new value first, or do not follow the sign."""
        marks = tuple(sorted(tempos, key=lambda t: t.at))
        for k, t in enumerate(marks):
            if not t.old_unit:
                continue
            marks = follow_tempos(marks)
            t = marks[k]
            try:
                played = _tempo(self.modulated[t.at]) if t.at in self.modulated else 0
            except ValueError:
                played = 0
            if played > 0 and abs(played - t.bpm * t.unit) > max(1, played / 100):             # files round the tempo before and this one
                self.report.notes.append(f"bar {_bar_number(bars, t.at)}: the file plays {float(played):g} quarters a minute at a metric modulation, and the "
                                         f"tempo before it gives {float(round(t.bpm * t.unit, 2)):g}; the tempo of the file is kept")
                marks = (*marks[:k], replace(t, bpm=played / t.unit, own=True), *marks[k + 1:])
        return marks

    def _name_kept(self, score: Score) -> None:
        """Move what the score keeps from "not represented" to "kept" in the report."""
        have: Counter[tuple[str, int]] = Counter()
        names: dict[str, list[str]] = {}             # a kept text -> what the report calls it
        for x in items(score):
            here, value = score.bar_of(x.at), x.value
            of_file = self.sources[value]
            index = here if of_file[here] else min((i for i, n in of_file.items() if n), key=lambda i: (abs(i - here), i), default=None)
            if index is None:
                continue
            of_file[index] -= 1
            if value not in names:
                e = ET.fromstring(facts(value).xml)
                names[value] = [name for y in e.iter() if (kind := _loss_kind(y.tag)) for name in _losses(y, kind)]
                if e.tag == "dynamics":
                    names[value] += [f"dynamics {y.tag} inside a note" for y in e]
            for name in names[value]:
                have[name, index] += 1
        for (name, index), count in sorted(self.lost.items(), key=lambda row: row[0][1]):
            number = score.bars[index].number
            bars = self.report.not_represented.get(name, [])
            if count <= have[name, index] and number in bars:
                bars.remove(number)
                if have[name, index]:                        # none: all of them were read
                    self.report.keep(name, number)
                if not bars:
                    del self.report.not_represented[name]

    def _meta(self) -> dict[str, str]:
        root = self.root
        def text(path: str) -> str:
            return _line(root.findtext(path))
        work, movement = text("work/work-title"), text("movement-title")
        meta = {"title": work or movement, "movement-title": movement if work else "", "work-number": text("work/work-number"),
                "movement-number": text("movement-number"), "source": text("identification/source"),
                "copyright": "; ".join(dict.fromkeys(filter(None, (_line(x.text) for x in root.findall("identification/rights")))))}
        left = []                                    # what the score has no field for
        for c in root.findall("identification/creator"):
            name, role = _line(c.text), c.get("type")
            if role in CREATORS and name:
                meta[role] = ", ".join(dict.fromkeys(filter(None, (meta.get(role), name))))
            elif name:
                left.append(f"creator {role or 'without a type'}")
        if left:
            self.report.notes.append("not kept: " + ", ".join(dict.fromkeys(left)))
        for credit in root.findall("credit"):
            kinds = [_line(x.text) for x in credit.findall("credit-type")]
            kind = {"rights": "copyright"}.get(kinds[0], kinds[0]) if len(kinds) == 1 else ""
            if kind in PRINTED_META and not meta.get(kind):
                words = [_line(w.text) for w in credit.findall("credit-words")]
                lines = {_line(x) for w in credit.findall("credit-words") for x in (w.text or "").splitlines()} - {""}
                if kind not in CREATORS or not lines <= set(meta.values()):     # not what the file says already of another author
                    meta[kind] = " ".join(words).strip()
        if not left and not any(meta.get(x) for x in ("title", *CREATORS)):
            meta["title"], meta["composer"] = _page_texts(root)
            found = [f"the {x} {meta[x]!r}" for x in ("title", "composer") if meta[x]]
            if found:
                self.report.notes.append(f"{' and '.join(found)} {'are' if len(found) > 1 else 'is'} taken from the texts of the first page, "
                                         "where the file does not say what they are")
        if not meta.get("subtitle"):
            meta["subtitle"] = next((_line(x.text) for x in root.iterfind("identification/miscellaneous/miscellaneous-field")
                                     if x.get("name") == "subtitle"), "")
        if meta["subtitle"] == meta["movement-title"]:       # as versions of Clefcore before 0.4 wrote a subtitle
            meta["movement-title"] = ""
        return meta

    # ---- bars: lengths, numbers, meters and keys from the first part ----
    def _bars(self, measures: list[ET.Element], reach: list[Q]) -> tuple[list[Bar], list]:
        """`measures` holds the <attributes> of the first part."""
        bars, meters, printed = [], [], set()
        meter = Meter(4, 4)
        start = Q(0)
        single = len(measures) == 1
        for index, measure in enumerate(measures):
            for a in measure:
                t = a.find("time")
                if t is not None and (t.find("beats") is not None or t.find("senza-misura") is not None):
                    try:
                        meter = _meter(t)
                        if len(t.findall("beats")) > 1:
                            self.report.notes.append(
                                f"bar {index + 1}: a composite meter with several denominators is read as {meter.text}")
                    except ValueError:
                        self.report.alter(f"bar {index + 1}: invalid meter, keeping the previous meter")
                    if not meter.hidden:
                        printed.add(index)
                    if not meters or meters[-1][1] != meter:
                        meters.append((index, meter))
                    elif not meter.hidden and meters[-1][0] != index:           # in force already, and printed again
                        meters.append((index, replace(meter, forced=True)))
            length = reach[index] or meter.length                                # the part that reaches furthest
            if not meters:
                meters.append((0, meter))
            if meter.free:
                bars.append([index, start, length, meter])
                start += length
                continue
            musical = (length * 16).denominator == 1 or (length * 12).denominator == 1
            if 0 < length - meter.length < Q(1, 16) and not musical:      # rounded lengths that add up past the bar
                length = meter.length
            if length < meter.length and (single or not musical) and measure.get("implicit") != "yes":
                self.report.notes.append(f"bar {index + 1}: the notes do not fill the bar; rests are added")
                length = meter.length
            bars.append([index, start, length, meter])
            start += length
        # pickup, renumbering and irregular bars
        out = []
        pickup = len(bars) > 1 and bars[0][2] < bars[0][3].length and not bars[0][3].free
        # a short first bar is a pickup; it is numbered 0 unless the file prints it as bar 1
        first_number = 0 if pickup and not (measures[0].get("number") == "1"
                                            and measures[0].get("implicit") != "yes") else 1
        meters_out = list(meters)
        for i, (index, start, length, meter) in enumerate(bars):
            number = i + first_number
            if length > meter.length and not meter.free:          # a long bar becomes a meter change; a short one stays short
                fixed = _meter_for(length, meter)
                fixed = replace(fixed, hidden=i not in printed and not fixed.free)      # the file does not print it
                meters_out = [m for m in meters_out if m[0] != i] + [(i, fixed)]
                if i + 1 < len(bars) and not any(m[0] == i + 1 for m in meters_out):
                    meters_out.append((i + 1, replace(meter, hidden=meter.hidden or i + 1 not in printed)))
                self.report.notes.append(f"bar {number}: an irregular length of {length} quarters is written "
                                         + ("without a meter" if fixed.free else f"as a meter of {fixed.text}"))
            counted = not (i > 0 and measures[i].get("implicit") == "yes") if i < len(measures) else True
            out.append(Bar(number, start, length, counted=counted))
        if len(bars) == 1 and bars[0][2] > bars[0][3].length and not bars[0][3].free:
            fixed = _meter_for(bars[0][2], bars[0][3])
            meters_out = [(0, fixed)]
        numbers = [m.get("number") for m in measures]
        named = [m.get("number") for m in measures if m.get("implicit") != "yes" and not _whole_number(m.get("number", "0"))]
        if named:
            self.report.notes.append(f"bars are numbered in order: printed numbers such as {named[0]} are not kept")
        else:
            printed = [(i, int(m.get("number", "0"))) for i, m in enumerate(measures) if m.get("implicit") != "yes" and m.get("number")]
            jump = next(((a, b) for (i, a), (j, b) in zip(printed, printed[1:]) if b - a not in (1, j - i)), None)
            if jump:
                self.report.notes.append(f"bars are numbered in order: the printed number {jump[1]} after {jump[0]} is not kept")
        if numbers and numbers[0] not in ("0", "1"):
            self.report.notes.append(f"bars are renumbered from {first_number}")
        meters_out.sort(key=lambda m: m[0])
        merged = []
        for i, m in meters_out:
            again = bool(merged) and merged[-1][1] == m
            if not again or m.forced:
                merged.append((i, replace(m, forced=again)))
        meters_out = merged
        return out, meters_out

    # ---- one part ----
    def _part(self, measures, name: str, bars: list[Bar], first: bool, next_id: list[int], taken: list[str],
              xml_id: str = "", declared: str = "", midi_id: str = ""):
        report = self.report
        self.unusual = False
        self.lone = ""                                 # the sound of a part that has one only, as a triangle
        grid = self.grid                              # times are in ticks of this grid
        divisions = 1
        staves = 1
        transposition = (0, 0)
        first_transposition = (0, 0)
        named_changes = {}
        player_rows: dict[int, tuple[int, int]] = {}           # in a score at concert pitch, how the player's part sounds, by position
        player_clefs: dict[tuple[int, int], str] = {}          # and its clefs, by position and staff
        changes_read: list[tuple[int, tuple[int, int]]] = []   # (position, transposition) of an instrument change within the part
        clefs: list[tuple[int, int, str]] = []
        keys: list[tuple[int, Key]] = []
        notes: list[_Note] = []
        directions: list[tuple[str, int, int, str]] = []
        spans: list[tuple[str, int, int, int, int] | tuple[str, int, int, int, int, int, int, bool, bool, str]] = []
        hairpins = []
        self.of_chords = defaultdict(list)            # a chord symbol -> what is kept with it
        self.words = {}                               # (kind, number, start) of a glissando -> the words along it
        self.looks = {}                               # (kind, ...) of a line or direction -> its look
        self.stems, self.sides, self.brackets = {}, {}, {}      # by event id
        self.details = False                          # whether a tie has a side or a rest a height
        lines_read: list[_LineEnd] = []               # the ends of pedals and of octave and dashed lines
        cuts: list[int] = []                          # how many notes stand before each measure
        tablature = False                             # the second staff is one
        moved_key = -1                                # the bar whose key was written inside the bar before
        sounds: list[tuple[int, ET.Element | None]] = []      # (position, midi-instrument) of a change within the part
        instrument_id = ""                            # of the first note
        lines = 5
        tempos, rehearsal, jumps = [], [], []
        voltas: list[Volta] = []
        open_volta: dict[str, tuple[int, tuple[int, ...]]] = {}
        volta_text: dict[int, str] = {}
        barflags: dict[int, dict] = defaultdict(dict)
        breaks: dict[int, dict] = defaultdict(dict)
        measure_repeats: list[tuple[int, int]] = []   # (bar index, number of bars) of a measure-repeat sign
        open_repeat: tuple[int, int] | None = None    # the start awaiting its stop
        for index, measure in enumerate(measures):
            for layout in measure.findall("print"):
                if layout.get("new-system") == "yes":
                    breaks[index]["system_break"] = True
                if layout.get("new-page") == "yes":
                    breaks[index]["page_break"] = True
            bar = bars[index]
            t = last_onset = 0
            cuts.append(len(notes))
            late, inside_chord = _after_notes(measure), _inside_chords(measure)
            reached: dict[tuple[int, str], int] = {}      # how far the notes without a voice go
            figured = [-1, 0]                         # the place of the last figured bass, and how long it lasts
            trill_tail = []
            trill_groups = []
            clock = _Clock(grid // divisions)
            for e in measure:
                tag = e.tag
                if tag == "attributes" and not index and not notes:
                    for details in _lead_lines(e):
                        lines = int(_text(details, "staff-lines"))
                        details.remove(details.find("staff-lines"))
                    self.lone = LONE.get(_percussion(name, lines, declared), "") if lines == 1 else ""
                if tag == "barline" and first:
                    self._signs_on_bar_line(e, index, len(bars), jumps)
                for staff, own in of_measure(e) if self.keeping and tag != "note" else ():
                    at = (last_onset if id(e) in inside_chord else bar.start + t) + _offset(e, grid // divisions)
                    if tag == "barline":
                        at = bar.start if e.get("location") == "left" else bar.end
                    directions.append((KEPT, staff, min(max(at, bar.start), bar.end), own))
                    self.sources[own][index] += 1
                if tag == "attributes":
                    if e.find("divisions") is not None:
                        divisions = _whole(e, "divisions", "1") or 1
                        clock = _Clock(grid // divisions, t)
                    if e.find("staves") is not None:
                        staves = max(1, min(2, int(_text(e, "staves", "1"))))
                        if int(_text(e, "staves", "1")) > 2:
                            report.alter(f"part {name}: more than two staves are read as two")
                    tr, for_part = e.find("transpose"), e.findall("for-part")
                    if tr is not None or for_part:
                        new = self._interval(tr, bar.number) if tr is not None else (0, 0)
                        self.concert = self.concert or bool(for_part)
                        player_rows[bar.start + t] = self._interval(for_part[0].find("part-transpose"), bar.number) if for_part else new
                        for x in for_part:
                            if (c := x.find("part-clef")) is not None:
                                player_clefs[bar.start + t, int(x.get("number", "1"))] = self._clef(c, bar.number)
                        if (index, t) == (0, 0):
                            first_transposition = new
                        elif new != transposition:
                            changes_read.append((bar.start + t, new))   # an instrument change within the part
                        transposition = new
                    key = e.find("key")
                    if key is not None and key.find("fifths") is not None:
                        k = Key(max(-7, min(7, int(_text(key, "fifths")))),
                                "minor" if _text(key, "mode") == "minor" else "major",
                                hidden=key.get("print-object") == "no" and (bool(keys) or _text(key, "fifths") != "0"))
                        if k.hidden and keys and replace(keys[-1][1], hidden=True) == k:
                            k = keys[-1][1]                    # in force already, and not printed again
                        place = index
                        if e in late:
                            place += 1
                        elif t and not (changes_read and changes_read[-1][0] >= bar.start):
                            place += bool(keys) and keys[-1][0] == index
                            report.alter(f"a key change inside bar {bar.number} is written at the start of "
                                         + ("the next bar" if place > index else "the bar"))
                        elif moved_key == index and keys[-1][0] == index:       # the bar has its own
                            keys.pop()
                        if place == len(bars):
                            report.notes.append(f"part {name}: a key change at the very end of the score is dropped")
                        elif not keys or keys[-1][1] != k or changes_read and changes_read[-1][0] > bars[keys[-1][0]].start:   # another key for the ear
                            moved_key = place if place > index else -1
                            keys.append((place, k))
                        elif keys[-1][0] != index and key.get("print-object") != "no" and not (
                                changes_read and changes_read[-1][0] >= bar.start):           # in force already, and printed again
                            keys.append((index, replace(k, forced=True)))
                    for c in e.findall("clef"):
                        number = int(c.get("number", "1"))
                        tablature = tablature or number == 2 and _text(c, "sign") == "TAB"
                        clefs.append((bar.start + t, number, self._clef(c, bar.number)))
                    for ms in e.findall("measure-style"):     # a measure-repeat sign: a visual repeat, the music stays written out
                        mr = ms.find("measure-repeat")
                        if mr is None:
                            continue
                        if mr.get("type") == "start":
                            raw = (mr.text or "").strip()
                            n = int(raw) if raw.isdigit() and int(raw) >= 1 else None   # empty text: the stop sets the span
                            open_repeat = (index, n)
                        elif mr.get("type") == "stop" and open_repeat is not None:
                            m, n = open_repeat
                            span = index - m
                            measure_repeats.append((m, span if n is None else min(n, span)))
                            open_repeat = None
                elif tag == "backup":
                    back = _back(e, clock.raw, divisions)
                    if back < _whole(e, "duration", "0"):
                        report.notes.append(f"part {name}: a voice of bar {bar.number} that starts before the bar is moved to its start")
                    t = clock.move(-back)
                elif tag == "forward":
                    t = clock.move(_whole(e, "duration", "0"))
                elif tag == "note":
                    if not instrument_id and e.find("instrument") is not None:
                        instrument_id = e.find("instrument").get("id", "")
                    n = self._note(e, divisions, bar, t, last_onset)
                    if n is None:
                        if e.find("chord") is None and e.find("grace") is None:   # its time still passes
                            raw = _whole(e, "duration", "0")
                            t = clock.advance(raw, raw * (grid // divisions))
                        continue
                    if n.grace and n.lyrics:
                        report.missing("lyric on a grace note", bar.number)
                        n.lyrics = ()
                    if e.find("voice") is None:                # it goes where the notes before it leave room
                        if n.chord and notes:
                            n.xml_voice = notes[-1].xml_voice
                        else:
                            n.xml_voice = next(v for v in map(str, count(1)) if reached.get((n.staff, v), 0) <= max(t, 0))
                            reached[n.staff, n.xml_voice] = t + (0 if n.grace else n.duration)
                    if not n.chord and not n.grace:
                        last_onset = n.onset
                        clock.at(n.onset - bar.start)
                        t = clock.advance(_whole(e, "duration", "0"), n.duration)
                        trill_tail = [n] if "trill" in n.marks else []
                        if trill_tail:
                            trill_groups.append(trill_tail)
                    elif n.grace and trill_tail and not n.chord:
                        # Two unmarked closing notes returning to the trill pitch
                        # at the bar line belong to this pass of the repeat.
                        main = trill_tail[0]
                        if (n.onset == main.onset + main.duration == bar.end
                                and (main.staff, main.xml_voice) == (n.staff, n.xml_voice)
                                and not e.find("grace").attrib and not n.slurs and not n.tie):
                            trill_tail.append(n)
                        else:
                            trill_tail.clear()
                    elif n.chord and trill_tail:
                        trill_tail.clear()
                    notes.append(n)
                elif tag == "harmony":
                    at = (last_onset if id(e) in inside_chord else bar.start + t) + _offset(e, grid // divisions)
                    at = min(max(at, bar.start), bar.end)
                    symbol, spelling = self._harmony(e, bar.number)
                    if symbol:
                        directions.append(("chord", int(_text(e, "staff", "1") or 1), at, symbol))
                        if self.keeping:
                            own = of_harmony(e, symbol)
                            if (turn := _text(e, "inversion").strip()) and turn == str(inversion(symbol)):       # its bass says it
                                own = tuple(v for v in own if facts(v).name != "inversion")
                                self.lost["inversion", index] -= 1
                            self.of_chords[directions[-1]].append(own)
                            for value in own:
                                self.sources[value][index] += 1
                        self._keep_look(directions[-1], e, e.get("placement"))
                        if spelling:
                            self.looks[directions[-1]] = choose(self.looks.get(directions[-1], ()), "spelling", spelling[:60])
                elif tag == "figured-bass":
                    if figured[0] != t:                       # figures one after another under the same note
                        figured = [t, 0]
                    at = min(max(bar.start + t + figured[1], bar.start), bar.end)
                    figured[1] += _whole(e, "duration", "0") * (grid // divisions)
                    figures = self._figured_bass(e, bar.number)
                    if figures:
                        directions.append(("figured-bass", _staff_of_figures(measure, e), at, figures))
                        self._keep_look(directions[-1], e, e.get("placement"))
                elif tag == "direction":
                    here = last_onset if id(e) in inside_chord else bar.start + t
                    at = min(max(here + _offset(e, grid // divisions), bar.start), bar.end)
                    # an offset moves the sign, and what it does only when the file says so; MuseScore writes the real place with it
                    moves = self.real_offsets or e.find("offset") is not None and e.find("offset").get("sound") == "yes"
                    acts = at if moves else min(max(here, bar.start), bar.end)
                    staff = int(_text(e, "staff", "1") or 1)
                    self._direction(e, at, acts, staff, index, first, directions, hairpins, lines_read,
                                    tempos, rehearsal, jumps)
                elif tag == "barline" and not first:
                    for x in e:
                        if x.tag == "repeat":
                            self._shared(f"{x.get('direction')} repeat", index, first)
                        elif x.tag == "ending" and x.get("type") == "start":
                            self._shared("ending", index, first)
                elif tag == "barline":
                    loc = e.get("location", "right")
                    style = _text(e, "bar-style")
                    rep = e.find("repeat")
                    if rep is not None:
                        self._shared(f"{rep.get('direction')} repeat", index, first)
                        if rep.get("direction") == "forward":
                            barflags[index]["repeat_start"] = True
                        else:
                            barflags[index]["repeat_end"] = max(2, min(10, int(rep.get("times", "2") or 2)))
                    elif loc == "right" and STYLES.get(style, "regular") != "regular":
                        barflags[index]["barline"] = STYLES[style]
                    end = e.find("ending")
                    if end is not None:
                        nums = tuple(int(x) for x in re.findall(r"\d+", end.get("number", "1")) if int(x)) or (1,)
                        if end.get("type") == "start":
                            self._shared("ending", index, first)
                            open_volta[end.get("number", "1")] = (index, nums)
                            volta_text[index] = _own_text(end.text, nums)
                        elif end.get("type") in ("stop", "discontinue"):
                            number = end.get("number", "1")
                            # Some exporters omit the ending number on a stop.
                            # Only a single open ending makes that repair unambiguous.
                            if not number and len(open_volta) == 1:
                                number = next(iter(open_volta))
                                report.notes.append(f"bar {bar.number}: an unnumbered ending stop closes ending {number}")
                            if number in open_volta:
                                first_bar, nums = open_volta.pop(number)
                                voltas.append(Volta(first_bar, index, nums, end.get("type") == "discontinue"))
                elif tag == "sound" and (e.find("instrument-change") is not None or e.find("midi-instrument") is not None):
                    changed = e.find("instrument-change")
                    if changed is not None:
                        sounds.append((bar.start + t, self.sounds.get(changed.get("id"))))
                    sounds += [(bar.start + t, m) for m in e.findall("midi-instrument")]
                    info = e.find("instrument-change/virtual-instrument")
                    if info is not None and _text(info, "virtual-library") == "clefcore":
                        label = _text(info, "virtual-name")
                        if label in INSTRUMENTS and INSTRUMENTS[label].staves == staves:
                            named_changes[bar.start + t] = label
                elif tag == "sound":
                    self._sound_jumps(e, index, first, jumps)
                    self._hidden_repeat(e, index, first, barflags)
                    if e.get("dynamics"):
                        report.missing("sound dynamics without a sign", bar.number)
                    if e.get("tempo"):
                        self._shared("tempo", index, first)
                    if first and e.get("tempo") and not any(x.at == bar.start + t for x in tempos):
                        try:
                            tempos.append(Tempo(bar.start + t, _tempo(e.get("tempo")), playback_only=True))
                        except ValueError:
                            report.missing(f"tempo {e.get('tempo')}", bar.number)
            for group in trill_groups:
                if len(group) == 3 and group[2].pitch == group[0].pitch:
                    group[1].grace = group[2].grace = "after"
        for number, (first_bar, nums) in open_volta.items():
            voltas.append(Volta(first_bar, first_bar, nums, True))
            report.notes.append(f"a volta that starts in bar {bars[first_bar].number} has no end; it is closed there")
        if first:
            voltas = [replace(v, text=volta_text.get(v.first, "")) for v in voltas]
            closed = {v.last + 1 for v in voltas}
            self.entries = {bars[i].start for i in (*(v.first for v in voltas if v.first in closed),
                                                    *(j.bar for j in jumps if j.kind == "coda")) if i < len(bars)}
        if open_repeat is not None:
            m, n = open_repeat                     # a measure-repeat with no stop runs to the end of the part
            measure_repeats.append((m, n if n is not None else len(bars) - m))
        self._hairpins(hairpins, spans)
        self._lines(lines_read, spans, directions)
        if staves == 1 and any(n.staff == 2 for n in notes):
            staves = 2
            report.notes.append(f"part {name}: notes on a second staff that the file does not declare; read as two staves")
        if staves == 2 and tablature and self._same_as_first_staff(notes):
            before = [0, *accumulate(n.staff != 2 for n in notes)]
            cuts, notes, staves = [before[c] for c in cuts], [n for n in notes if n.staff != 2], 1
            above = {(d[0], *d[2:]) for d in directions if d[1] != 2}
            directions = [d for d in directions if d[1] != 2 or d[0] != KEPT and (d[0], *d[2:]) not in above]
            spans[:] = [x for x in spans if x[1] != 2]
            report.notes.append(f"part {name}: the tablature has the notes of the staff above it, and is left out")
        # instrument
        first_clef = next((c for _, s, c in clefs if s == 1), "treble")
        base_transposition = first_transposition if changes_read else transposition
        strokes = any(n.pitch is not None and n.pitch.drum for n in notes)
        if staves == 1 and (first_clef == "percussion" or strokes) and (
                first_clef == "percussion" and not any(n.pitch is not None and not n.pitch.drum for n in notes) or strokes and not changes_read):
            inst, guessed = _percussion(name, lines, declared), False
        else:
            if self.concert and not player_rows and not declared and _usually_transposes(name, staves):
                report.notes.append(f"part {name}: this score at concert pitch does not say how the part is transposed, so it stays as it sounds; "
                                    "the command `transposition` sets it")
            inst, guessed = _instrument(name, staves, player_rows.get(0, base_transposition) if self.concert else base_transposition, first_clef, declared)
        if guessed:
            report.notes.append(f"part {name!r}: no matching instrument; read as {INSTRUMENTS[inst].name}")
        pid = xml_id if re.fullmatch(r"[a-z][a-z0-9-]*", xml_id or "") and xml_id not in taken \
            else _part_id(inst, name, taken)
        if not clefs or not any(c[0] == 0 and c[1] == 1 for c in clefs):
            clefs.insert(0, (0, 1, INSTRUMENTS[inst].clefs[0]))
        if staves == 2 and not any(c[0] == 0 and c[1] == 2 for c in clefs):
            clefs.insert(0, (0, 2, "bass"))
        end = bars[-1].end if bars else 0
        if any(a >= end > 0 for a, _, _ in clefs):
            report.notes.append(f"part {name}: a clef change at the very end of the score is dropped")
        clefs = sorted((a, s, c) for (a, s), c in {(a, s): c for a, s, c in clefs if s <= staves and (a < end or end == 0)}.items())
        dedup, last = [], {}
        for a, s, c in clefs:
            if last.get(s) != c:
                dedup.append((a, s, c))
                last[s] = c
        self.unusual = self.unusual or any(n.untyped or len(n.brackets) > 1 for n in notes)
        # an instrument change within the part: map each new transposition to an instrument key
        change_objs: list[tuple[int, str]] = []
        for at, tr in (_later_changes(player_rows) if self.concert else changes_read):
            c_inst, _ = _instrument(name, staves, tr, first_clef, declared)
            named_changes.setdefault(at, c_inst)
        for at, c_inst in sorted(named_changes.items()):
            if c_inst != (change_objs[-1][1] if change_objs else inst):
                change_objs.append((at, c_inst))
        if self.concert:                               # a change of instrument does not change the pitch of the file
            for at, _ in change_objs:
                in_force = lambda rows, first: next((tr for x, tr in sorted(rows, reverse=True) if x <= at), first)  # noqa: E731, B023
                if player_rows:
                    player_rows.setdefault(at, in_force(player_rows.items(), base_transposition))
                if at not in dict(changes_read):
                    changes_read.append((at, in_force(changes_read, base_transposition)))
            changes_read.sort()
        notes_before = len(self.report.notes)
        if staves == 2:
            for n in notes:
                n.staff = min(max(n.staff, 1), 2)
            self._own_staves(notes, cuts, name)
        self._reuse_voices(notes, cuts, staves, name)
        events, slur_spans, beam_groups = self._events(notes, bars, staves, next_id, name)
        direction_objs = []
        for kind, staff, at, value, *velocity in directions:
            made = Direction(_id(next_id, "d"), kind, min(staff, staves), at, value, *velocity)
            look = self.looks.get((kind, staff, at, value))
            made = replace(made, look=look) if look else made
            own = self.of_chords[kind, staff, at, value].pop(0) if kind == "chord" and self.of_chords else None
            direction_objs.append(replace(made, kept=own) if own else made)
        fixed_spans = spans
        span_objs = [Span(_id(next_id, "s"), kind, min(staff, staves), voice, s, e, *rest)
                     for kind, staff, voice, s, e, *rest in fixed_spans + slur_spans
                     + [("beam", st, v, s, e) for st, v, s, e in beam_groups]
                     if e > s or rest[2:3] == [True]]
        if self.looks:
            span_objs = [replace(s, look=self.looks[s.kind, s.staff, s.start]) if (s.kind, s.staff, s.start) in self.looks else s
                         for s in span_objs]
        part = Part(pid, name, INSTRUMENTS[inst].abbreviation, inst, staves, tuple(dedup), sorted_events(events),
                    tuple(sorted(span_objs, key=span_order)),
                    tuple(sorted(direction_objs, key=lambda d: (d.at, d.staff, d.id))),
                    changes=tuple(change_objs), repeats=tuple(sorted(measure_repeats)),
                    transpositions=((0, base_transposition), *changes_read), lines=lines if lines != INSTRUMENTS[inst].lines else 0)
        part = _kit(part) if strokes else part
        if instrument_id not in self.sounds:
            instrument_id = midi_id
        rows = [(0, self.sounds.get(instrument_id)), *sounds]
        part = tidy_part(replace(part, sounds=tuple((at, _sound(m, part.instrument_at(at))) for at, m in rows if at < end)))
        part = settle(part, [b.start for b in bars], self.stems, self.sides, self.brackets, self.beam_marks,
                      self.details or any(not e.heads and chosen(e.look, "position") for e in events))
        if self.tuplet_spans:
            from ..score.change import prune_tuplets
            spans = list(dict.fromkeys(self.tuplet_spans))
            wanted = tuple(Tuplet(_id(next_id, "t"), st, v, a, b, x, y)
                           for st, v, a, b, x, y in sorted(_nestable(spans), key=lambda t: (t[2], t[0], t[1])))
            part = prune_tuplets(replace(part, tuplets=wanted), grid)
            if len(part.tuplets) < len(spans):
                self.report.notes.append(f"part {name}: {len(spans) - len(part.tuplets)} tuplet ratios that do not "
                                         "fit the notes after repairs are shown as plain values")
                self.unusual = True
        unusual = self.unusual or any("cannot be" in n for n in self.report.notes[notes_before:])
        bad = _unwritable(part, bars, grid)
        if bad:
            part = _snap(part, bars, bad, next_id, self.report, name, grid)
        if self.keeping:
            part = one_piece(part, self.first_piece)
        part = _lines_on_notes(part, bars, self.report, self.moved_graces)
        file_keys, sounding_keys = keys, [(index, (key.fifths % 12, key.hidden)) for index, key in keys]
        if base_transposition != (0, 0) or changes_read:
            # Convert written keys with the transposition active at each change.
            concert, sounding_keys = [], []
            tr = base_transposition
            j = 0
            for index, key in keys or [(0, Key(0))]:
                while j < len(changes_read) and changes_read[j][0] <= bars[index].start:
                    tr = changes_read[j][1]
                    j += 1
                concert.append((index, replace(written_key(key, (-tr[0], -tr[1])), forced=key.forced)))
                if keys:
                    sounding_keys.append((index, ((key.fifths + 7 * tr[1]) % 12, key.hidden)))
            keys = concert
        extra = {"breaks": breaks, "tempos": tempos, "rehearsal": rehearsal, "jumps": jumps, "voltas": sorted(voltas, key=lambda v: v.first),
                 "barflags": barflags, "keys": keys or [(0, Key(0))],
                 "written-keys": file_keys, "sounding-keys": sounding_keys, "transposition": transposition, 
                 "player": ({Q(at, grid): tr for at, tr in player_rows.items()}, {(Q(at, grid), staff): clef for (at, staff), clef in player_clefs.items()})}
        return part, extra

    def _clef(self, c: ET.Element, bar: int) -> str:
        """The name of a <clef> or a <part-clef>, or the nearest one."""
        sign, octaves = _text(c, "sign", "G"), int(_text(c, "clef-octave-change", "0") or 0)
        line = int(_text(c, "line") or {"F": 4, "C": 3}.get(sign, 2))
        clef = _clef_name(sign, line, octaves)
        if clef is None:
            unknown = f"clef {sign}{_text(c, 'line')}"
            if octaves:
                unknown += f" {abs(octaves)} octave{'s' if abs(octaves) > 1 else ''} {'up' if octaves > 0 else 'down'}"
            self.report.missing(unknown, bar)
            clef = _clef_name(sign, line, 0) or ("bass" if sign == "F" else "treble")
        return clef

    def _interval(self, e: ET.Element | None, bar: int) -> tuple[int, int]:
        """The (steps, semitones) of a <transpose> or a <part-transpose>."""
        octave = int(_text(e, "octave-change", "0") or 0)
        semitones = float(_text(e, "chromatic", "0"))
        if semitones != round(semitones):
            self.report.missing("transposition by a part of a semitone", bar)
        steps = _text(e, "diatonic")
        return (int(steps) if steps else _steps(round(semitones))) + 7 * octave, round(semitones) + 12 * octave

    def _note(self, e, divisions, bar: Bar, t: int, last_onset: int) -> _Note | None:
        report = self.report
        kid = {x.tag: x for x in e[::-1]}                # the first child of each name
        chord = kid.get("chord") is not None
        grace = kid.get("grace")
        duration = 0
        playback = grace is None and e.get("print-object") == "no" and kid.get("type") is None and kid.get("rest") is None
        if grace is None:
            # the first pass read the lengths, but not of the other notes of a chord
            found = _length(e, divisions) if chord or playback else next(self._lengths)
            if type(found) is int:
                duration = found * (self.grid // divisions)
            else:
                duration = self.ticks(found[1])
                self.rounded += 1
        onset = last_onset if chord else bar.start + t
        if not duration and grace is None and not chord and not playback:
            report.alter(f"a {'rest' if e.find('rest') is not None else 'note'} without a length in bar {bar.number} is dropped")
            return None
        if playback:
            self.playback += 1               # Finale writes the notes of a trill this way, for playback
            self.unusual = True
            return None
        if kid.get("rest") is not None and not chord and grace is None and onset + duration > bar.end:
            self.unusual = True
            if onset >= bar.end:             # padding after a full bar (some exporters write one)
                report.alter(f"a rest after the end of bar {bar.number} is dropped")
                return None
            duration = bar.end - onset
            report.alter(f"a rest that runs past the end of bar {bar.number} is shortened")
        staff = int(_said(kid.get("staff"), "1") or 1)
        voice = _said(kid.get("voice"), "1")
        rest = kid.get("rest")
        if rest is not None and grace is not None:
            report.missing("rest as a grace note", bar.number)
            return None
        pitch = None
        if rest is None:
            p = kid.get("pitch")
            if p is None and kid.get("unpitched") is None:
                report.missing("note without a pitch", bar.number)
                return None
            if p is None:
                pitch = self._stroke(e, bar.number)
        if rest is None and pitch is None:
            alter_text = _text(p, "alter", "0") or "0"
            alter = float(alter_text)
            nearest = round(2 * alter) / 2                # the score holds quarter tones, up to a double sharp or flat
            if abs(nearest) > 2:
                nearest = round(alter)
            if nearest != alter:
                report.missing("microtone", bar.number)
            step, octave = _text(p, "step", "C"), int(_text(p, "octave", "4"))
            if abs(nearest) > 2:
                report.missing("triple sharp or flat", bar.number)
                step, nearest, octave = _respell(step, nearest, octave)
            pitch = Pitch(step, whole(nearest), octave)
        # Keep paths relative to the note: MusicXML allows multiple notations blocks.
        has_notations = kid.get("notations") is not None
        ties = e.findall("tie") if "tie" in kid else []
        tied = e.findall("notations/tied") if has_notations else []
        tie = any(x.get("type") == "start" for x in ties) or \
            any(x.get("type") in ("start", "continue") for x in tied)
        marks: list[str] = []
        sides: list[tuple[str, str]] = []
        for art in (e.findall("notations/articulations/*") if has_notations else []):
            shaped = f"{art.tag.split('-')[0]}-{(art.text or '').strip()}"        # breath-tick, caesura-thick
            if shaped in REST_MARKS:
                marks.append(shaped)
                continue
            marks += [m for m in ARTICULATIONS.get(art.tag, ()) if m not in marks]
            if art.get("placement") in SIDES:
                sides += [(m, art.get("placement")) for m in ARTICULATIONS.get(art.tag, ()) if m in SIDED_MARKS]
            if art.tag == "strong-accent" and art.get("type") == "down":
                sides.append(("point", "down"))
        for sign in e.findall("notations/technical/*") if has_notations and rest is None else ():
            if sign.tag in TECHNICAL and sign.tag not in marks:
                marks.append(sign.tag)
                if sign.get("placement") in SIDES:
                    sides.append((sign.tag, sign.get("placement")))
        fermata = e.find("notations/fermata") if has_notations else None
        if fermata is not None:
            marks.append({"angled": "fermata-short", "square": "fermata-long"}.get((fermata.text or "").strip(), "fermata"))
            side = "below" if fermata.get("type") == "inverted" else fermata.get("placement")
            if side in SIDES:
                sides.append((marks[-1], side))
            if len(e.findall("notations/fermata")) > 1:
                report.missing("second fermata", bar.number)
        for d in (e.findall("notations/dynamics/*") if has_notations else ()):
            report.missing(f"dynamics {d.tag} inside a note", bar.number)
            self.lost[f"dynamics {d.tag} inside a note", _bar_of(self.view.bars, bar.start)] += 1
            self.keeping = True
        if kid.get("cue") is not None and rest is None:
            marks.append("cue")
        tremolo_lines: list[tuple[str, str]] = []
        for held in e.findall("notations/ornaments") if has_notations else ():
            for _, name, value in ornament_accidentals(held):
                sides.append((name, value))
                self.lost["accidental-mark", _bar_of(self.view.bars, bar.start)] -= 1        # the first pass knows only the element
        for orn in (e.findall("notations/ornaments/*") if has_notations else []):
            if orn.tag in ORNAMENTS:
                marks.append(ORNAMENTS[orn.tag])
                if orn.get("placement") in SIDES:
                    sides.append((marks[-1], orn.get("placement")))
            elif orn.tag == "tremolo":
                strokes = (orn.text or "3").strip()
                typ = orn.get("type", "single")
                if typ == "single":
                    if strokes in ("1", "2", "3", "4"):
                        marks.append(f"tremolo{strokes}")
                    else:
                        report.missing("tremolo", bar.number)
                elif typ in ("start", "stop") and strokes in ("1", "2", "3", "4"):
                    tremolo_lines.append((typ, strokes))     # paired into a span below
                else:
                    report.missing("two-note tremolo" if typ in ("start", "stop") else "tremolo", bar.number)
        arp = (e.find("notations/arpeggiate") if has_notations else None)
        if arp is not None:
            marks.append({"up": "arpeggio-up", "down": "arpeggio-down"}.get(arp.get("direction", ""), "arpeggio"))
        elif has_notations and (arp := e.find("notations/non-arpeggiate")) is not None:
            marks.append("arpeggio-bracket")
        if any(x.get("type") == "let-ring" for x in tied):
            marks.append("lv")
        notehead = ""
        nh = kid.get("notehead")
        if nh is not None and rest is None:
            value = (nh.text or "normal").strip()
            if value in NOTEHEAD_NAMES:
                notehead = value
            elif value == "normal" and nh.get("parentheses") == "yes":
                notehead = "paren"
            elif value != "normal":
                report.missing(f"notehead {value}", bar.number)
        if rest is None:
            self._report_look(e, kid, grace is not None, nh, bar.number)
        fingering = ""
        fingers = [(f.text or "").strip() for f in (e.findall("notations/technical/fingering") if has_notations else [])]
        if fingers and rest is None:
            if fingers[0] in ("0", "1", "2", "3", "4", "5"):
                fingering = fingers[0]
            if fingers != [fingering]:
                report.missing("fingering other than one finger", bar.number)
        marks = ordered_marks(marks) if marks else ()
        lyrics = []
        for ly in e.findall("lyric") if "lyric" in kid else ():
            verse = self.verses.get(_verse_name(ly), 1)
            texts = [x.text or "" for x in ly.findall("text")]
            if not any(texts):
                continue
            if rest is not None:
                report.missing("lyric on a rest", bar.number)
            ext = ly.find("extend")
            same = next((x for x in lyrics if x.verse == max(1, min(10, verse))), None)
            if same is not None and same.text == "‿".join(texts):       # written twice
                continue
            if same is not None:
                report.missing("lyric with a repeated verse number", bar.number)
                continue
            syl = [x.text or "single" for x in ly.findall("syllabic")] or ["single"]
            starts = syl[0] in ("single", "begin")
            continues = syl[-1] in ("begin", "middle")
            syllabic = ("begin" if continues else "single") if starts else ("middle" if continues else "end")
            lyrics.append(Lyric(max(1, min(10, verse)), "‿".join(texts), syllabic,
                                ext is not None and ext.get("type", "start") in ("start", "continue")))
        slurs = [(s.get("type", ""), s.get("number", "1")) for s in e.findall("notations/slur")] if has_notations else ()
        if has_notations:
            for tag, kind in (("slur", "slur"), ("glissando", "gliss")):
                for s in e.findall(f"notations/{tag}"):
                    if s.get("type") == "start":
                        side = s.get("placement") or {"over": "above", "under": "below"}.get(s.get("orientation", ""))
                        self._keep_look((kind, s.get("number", "1"), onset), s, side if kind == "slur" else None)
                        if kind == "gliss" and (s.text or "").strip():
                            self.words[kind, s.get("number", "1"), onset] = _line(s.text)
        beam = ""
        for b in e.findall("beam") if "beam" in kid else ():
            typ = (b.text or "").strip() or b.get("type", "")
            if b.get("number", "1") == "1" and typ in ("begin", "continue", "end"):
                beam = typ
                break
        stem = _said(kid.get("stem"))
        tint = colour(e.get("color") or nh is not None and nh.get("color")) if rest is None and (e.get("color") or nh is not None) else ""
        tuplet = next((_tuplet_look(x) for x in e.findall("notations/tuplet") if x.get("type") == "start"), ()) if has_notations else ()
        display = None
        if grace is not None:
            display = TYPES.get(_said(kid.get("type"), "eighth"), Q(1, 2))
            dots = len(e.findall("dot"))
            display = display * (2 - Q(1, 2 ** dots))
            display = self.ticks(display if plain(display) else Q(1, 2))
        kind = "" if grace is None else "after" if grace.get("steal-time-previous") else \
            "acciaccatura" if grace.get("slash") == "yes" else "appoggiatura"
        kept = of_note(e, None if pitch is None else pitch.midi) if self.keeping else ()
        for value in kept:
            self.sources[value][_bar_of(self.view.bars, bar.start)] += 1
        return _Note(staff, voice, onset, duration, pitch, tie, kind, display, marks,
                     rest is not None and (rest.get("measure") == "yes"), chord, tuple(lyrics), slurs,
                     _tmod(e, Q(_whole(e, "duration", "0"), divisions) if grace is None else None)
                     if kid.get("time-modification") is not None else None,
                     *_brackets((e.findall("notations/tuplet") if has_notations else [])),
                     untyped=grace is None and kid.get("type") is None and not (rest is not None and rest.get("measure") == "yes"),
                     courtesy=_courtesy(kid.get("accidental")), notehead=notehead, fingering=fingering,
                     velocity=_velocity(e.get("dynamics"), report, bar.number) if rest is None else 0,
                     hidden=rest is not None and e.get("print-object") == "no",
                     lines=tuple([("gliss", g.get("type", ""), g.get("number", "1")) for g in (e.findall("notations/glissando") if has_notations else [])]
                                 + [("trill", w.get("type", ""), w.get("number", "1"))
                                    for w in (e.findall("notations/ornaments/wavy-line") if has_notations else [])]
                                 + [("tremolo", typ, strokes) for typ, strokes in tremolo_lines]),
                     tie_stop=any(x.get("type") in ("stop", "continue")
                                  for x in ties + tied),
                     beam=beam, stem=stem if stem in STEMS else "",
                     arpeggio=arp.get("number", "1") if arp is not None else "", small=grace is None and kid.get("cue") is None and (typ := kid.get("type")) is not None and typ.get("size") == "cue", sides=tuple(sides), tuplet=tuplet,
                     look=self._head_look(e, tint, pitch, tied, bool(fingering)) if rest is None else _rest_height(rest),
                     kept=kept)

    def _head_look(self, e: ET.Element, tint: str, pitch: Pitch | None, tied: list, fingered: bool) -> Look:
        look = (*((("color", tint),) if tint else ()), *((("hidden", "yes"),) if e.get("print-object") == "no" else ()), *self._position(e, pitch))
        for x in tied:
            side = {"over": "above", "under": "below"}.get(x.get("orientation", ""), x.get("placement"))
            if x.get("type") in ("start", "continue") and side in SIDES:
                look = choose(look, "tie", side)
                self.details = True
        if fingered and (side := e.find("notations/technical/fingering").get("placement")) in SIDES:
            look = choose(look, "fingering", side)
        return look

    def _stroke(self, e: ET.Element, bar: int) -> Pitch:
        """The percussion sound of an <unpitched> note: that of its instrument, or of the only one that the file has."""
        named = e.find("instrument")
        key = self.drums.get(named.get("id")) if named is not None else None
        if key is None:
            known = set(self.drums.values())
            key = known.pop() if len(known) == 1 else None
        if key is None and self.lone:               # an instrument of one sound
            key = DRUMS[self.lone][0]
            self.report.alter(f"bar {bar}: percussion notes without a sound are read as {self.lone}, after the name of the part")
        if key is None:                             # by its place on the staff
            place = _text(e, "unpitched/display-step") + _text(e, "unpitched/display-octave")
            head = _text(e, "notehead")
            rows = sorted((-(where == place) - (head == (shape or "normal") or not head and not shape), key)
                          for key, where, shape in DRUMS.values() if where == place)
            key = rows[0][1] if rows else DRUMS["snare"][0]
            self.report.alter(f"bar {bar}: percussion notes without a sound are read by their place on the staff")
        return Stroke(key)

    @staticmethod
    def _position(e: ET.Element, pitch: Pitch | None) -> tuple[tuple[str, str], ...]:
        """Where a percussion note stands, until the kit of the part is known (_kit)."""
        if pitch is None or not pitch.drum:
            return ()
        step, octave = _text(e, "unpitched/display-step"), _text(e, "unpitched/display-octave")
        return (("position", step + octave),) if step in STEPS and step and octave in tuple("0123456789") else ()

    def _keep_look(self, key: tuple, x, side: str | None = None) -> None:
        """Remember the side, the line and the colour of a direction, or of a line that starts here."""
        kind, look = key[0], ()
        if side in SIDES and side != usual_side(kind):
            look = choose(look, "placement", side)
        line = x.get("line-type") if kind in LINED_SPANS else None
        if line in LINES and line != LINED_SPANS[kind]:
            look = choose(look, "line", line)
        if kind in WORDED and x.tag != "wedge":
            for name, value in self.words_look.items():
                look = choose(look, name, value)
        if x.get("color") and kind not in ("chord", "figured-bass"):
            look = choose(look, "color", colour(x.get("color")))
        if look:
            self.looks[key] = look

    def _report_look(self, e, kid: dict[str, ET.Element], grace: bool, notehead, bar: int) -> None:
        """Details of a note that the score cannot hold and that change how it is read or played."""
        report, kind = self.report, kid.get("type")
        if e.keys():
            if e.get("pizzicato") == "yes":
                report.missing("note pizzicato", bar)
            if e.get("time-only"):
                report.missing("note time-only", bar)
            for name in ("attack", "release", "end-dynamics"):
                if e.get(name):
                    report.missing(f"note {name}", bar)
        notations = kid.get("notations")
        if notations is not None and notations.get("print-object") == "no" and e.get("print-object") != "no":
            report.missing("hidden notations", bar)
        size = kind.get("size", "full") if kind is not None else "full"
        if size not in ("full", "cue") and not grace and kid.get("cue") is None:       # grace notes and cues are small anyway
            report.missing(f"note size {size}", bar)
        filled = notehead.get("filled") if notehead is not None else None
        if filled and kind is not None and (filled == "yes") == (kind.text in ("half", "whole", "breve", "long", "maxima")):
            report.missing(f"notehead filled {filled}", bar)

    def _harmony(self, e, bar_number: int) -> tuple[str | None, str]:
        """The chord symbol of a <harmony> and its spelling, or None (reported) when clefcore cannot hold it."""
        kind = {"minor-major": "major-minor"}.get(_text(e, "kind"), _text(e, "kind"))
        step, named, other, from_text = e.find("root/root-step"), e.find("kind"), "", ()
        said = (named.get("text") or "").strip() if named is not None else ""
        # a text that starts with a capital, as H7 or N.C., stands for the root too
        if named is not None and step is not None and step.get("text") != "" and (not kind or kind in ("none", "other") and said and not said[0].isupper()):
            try:                                             # a chord that the format has no kind for: its text may say it
                kind, *_, from_text = parse_symbol(read_symbol("C" + said)[0])[2:]
            except MusicError:
                self.report.missing(f"harmony kind {said}", bar_number)
                kind, other = "major", said
        if e.find("root") is None or kind not in KINDS and kind != "none":
            self.report.missing(f"harmony {kind or 'without a root'}", bar_number)
            return None, ""
        def alter(x: str) -> int:
            try:
                value = whole(float(x or "0"))
            except ValueError:
                value = 0
            if value not in (-1, 0, 1):
                self.report.missing("harmony with a double sharp or flat" if value == int(value) else "harmony with a quarter tone", bar_number)
                return 0
            return value

        if len(e.findall("root")) > 1:
            self.report.missing("harmony with two chords", bar_number)
        degrees = []
        for d in e.findall("degree"):
            dtype = _text(d, "degree-type")
            try:
                degree_alter, value = (whole(float(_text(d, f"degree-{x}", "0"))) for x in ("alter", "value"))
            except ValueError:
                self.report.missing("degree", bar_number)
                continue
            if dtype == "alter" and degree_alter == 0:
                continue                                     # it changes nothing
            if dtype == "subtract":
                degrees.append((int(value), 0, dtype))
            elif dtype in ("add", "alter") and degree_alter in (-1, 0, 1):
                degrees.append((int(value), degree_alter, dtype))
            else:
                self.report.missing("degree", bar_number)
        degrees = degrees or list(from_text)
        bass = _text(e, "bass/bass-step") or None
        if kind == "major":                          # in a symbol, C#5 would be a chord on C sharp
            degrees.sort(key=lambda d: d[2] != "add")
            if degrees and degrees[0] == (5, 1, "alter"):
                kind = "augmented"
                del degrees[0]
        root, root_alter = _text(e, "root/root-step", "C"), alter(_text(e, "root/root-alter"))
        symbol = symbol_text(root, root_alter, kind, bass, alter(_text(e, "bass/bass-alter")), tuple(degrees))
        if other:
            return symbol, other
        written = e.find("kind").get("text")
        if e.find("kind").get("use-symbols") == "yes" and not set(written or "") & set("-+°oø△Δ("):
            written = SYMBOLS.get(kind, written)               # the text is for programs without the symbols
        if written is None:
            return symbol, ""
        written = written.strip()
        usual = ("N.C.",) if kind == "none" else [symbol_text(root, 0, kind, degrees=x)[1:] for x in ((), tuple(degrees))]
        return symbol, "" if written in usual else written or " "

    def _figured_bass(self, e, bar_number: int) -> str | None:
        """The figured bass of a <figured-bass>, or None (reported) when clefcore cannot hold it."""
        from ..score.harmony import _PREFIX_OF
        figures = []
        for fig in e.findall("figure"):
            number = _text(fig, "figure-number").strip()
            if not number.isdigit() and (number or _text(fig, "prefix") not in _PREFIX_OF):
                self.report.missing("figured bass line" if not number and fig.find("extend") is not None
                                    else "figured bass without a figure number", bar_number)
                continue
            num = int(number or 0)                           # an accidental alone is about the third
            if _text(fig, "suffix"):
                self.report.missing("figured bass overstrike", bar_number)
            if fig.find("extend") is not None:
                self.report.missing("figured bass line", bar_number)
            prefix = _PREFIX_OF.get(_text(fig, "prefix"), None)
            if _text(fig, "prefix") and prefix is None:
                self.report.missing("figured bass with a double accidental", bar_number)
                prefix = ""
            figures.append((prefix or "", num))
        if not figures:
            self.report.missing("empty figured bass", bar_number)
            return None
        return figures_text(tuple(figures))

    def _shared(self, kind: str, index: int, first: bool) -> None:
        """A sign of the whole score, which is read from the first part: report one that only a later part has."""
        if first:
            self.signs.add((kind, index))
        elif (kind, index) not in self.signs:
            self.report.missing(f"{kind} of a later part", self.view.bars[index].number)

    def _line_without_end(self, line, directions) -> None:
        """The words of a dashed line that never ends, or ends where it starts, stay as words."""
        kind, staff, at, text = line
        text = text or TEMPO_LINES.get(kind, "")
        self.report.alter("a dashed line without an end is dropped" + (", and its words stay" if text else ""))
        if text:
            directions.append(("text", staff, at, text))

    def _signs_on_bar_line(self, e, index: int, count: int, jumps: list[Jump]) -> None:
        """A segno or a coda on a bar line stands at the start of the bar after it."""
        at = index + (e.get("location", "right") == "right")
        for kind in ("segno", "coda"):
            signs = e.findall(kind)
            if (signs or e.get(kind)) and at < count:
                jumps.append(Jump(at, kind, "-".join(e.get(kind, "").split())))
                for x in signs:
                    e.remove(x)
                    self.lost[f"{kind} on a bar line", index] -= 1

    def _sound_jumps(self, sound, index: int, first: bool, jumps: list[Jump]) -> None:
        """The jumps of a <sound> on its own, which the file plays and does not print. Clefcore prints every jump."""
        found = [Jump(index, kind, "-".join(sound.get(kind).split())) for kind in ("segno", "coda", "tocoda") if sound.get(kind)]
        found += [Jump(index, "dc")] if sound.get("dacapo") == "yes" else []
        found += [Jump(index, "ds", "-".join(sound.get("dalsegno").split()))] if sound.get("dalsegno") else []
        found += [Jump(index, "fine")] if sound.get("fine") else []
        for j in found:
            self._shared("jump", index, first)
            if first and not any((x.bar, x.kind) == (index, j.kind) for x in jumps):
                jumps.append(j)
                self.report.notes.append(f"bar {self.view.bars[index].number}: the file plays a jump and does not print it; "
                                         f"it is read as {JUMP_TEXT[j.kind] or 'a ' + j.kind}")

    def _hidden_repeat(self, sound, index: int, first: bool, barflags) -> None:
        if first and sound.get("forward-repeat") == "yes" and not barflags.get(index, {}).get("repeat_start"):
            self.report.missing("sound forward-repeat without a sign", self.view.bars[index].number)

    def _verses_of_chord(self, own, more, bars, at) -> tuple[Lyric, ...]:
        """The verses of a chord: its notes can each have some."""
        if not more or not own:
            return own or more
        for x in more:
            same = next((y for y in own if y.verse == x.verse), None)
            if same is None:
                own = (*own, x)
            elif same.text != x.text:
                self.report.missing("lyric with a repeated verse number", _bar_number(bars, at))
        return tuple(sorted(own, key=lambda x: x.verse))

    def _hairpins(self, ends, spans) -> None:
        """Pair the ends of the hairpins in time: a file can write a later end first. At one place a hairpin ends before the
        next starts."""
        waiting: dict[tuple[int, str], tuple[str, int, int]] = {}
        for at, staff, number, typ in sorted(ends, key=lambda x: (x[0], x[3] != "stop")):
            key = staff, number
            if typ == "stop":
                key = key if key in waiting else next((k for k in waiting if k[1] == number), None)
                if key is None:
                    self.report.alter("a hairpin stop without a start is dropped")
                    continue
                kind, st, start = waiting.pop(key)
                spans.append((kind, st, 0, start, at))
            else:
                if key in waiting:
                    self.report.alter("a hairpin without an end is dropped")
                waiting[key] = ("cresc" if typ == "crescendo" else "dim", staff, at)
        for kind, *_ in waiting.values():
            self.report.alter(f"a {kind} without an end is dropped")

    def _lines(self, ends: list[_LineEnd], spans, directions) -> None:
        """Pair the ends of pedals and of octave and dashed lines in time, as the hairpins. An end belongs to the line of its
        number on its staff, or else on the other. Of two dashed lines with one number the later one ends first."""
        waiting: list[_LineEnd] = []

        def without_end(x: _LineEnd) -> None:
            if x.family == "dashes":
                self._line_without_end((x.kind, x.staff, x.at, x.text), directions)
            else:
                self.report.alter(f"a {x.kind} without an end is dropped")

        def end(x: _LineEnd, at: int, bare: bool) -> None:
            key = "pedal", x.staff, x.at
            if bare and x.family == "pedal" and chosen(self.looks.get(key, ()), "line") == "signs":
                self.looks[key] = choose(self.looks[key], "line", "sign")
            spans.append((x.kind, x.staff, 0, x.at, at, *((0, 0, False, False, x.text) if x.family == "dashes" else ())))
        for x in sorted(ends, key=lambda x: (x.at, x.type != "stop")):
            same = [w for w in waiting if (w.family, w.number) == (x.family, x.number)]
            here = [w for w in same if w.staff == x.staff]
            if x.type == "start":
                for w in here if x.family != "dashes" else ():
                    waiting.remove(w)
                    if x.family == "pedal" and x.at > w.at:         # pressed again: the one before ends there, without a star
                        end(w, x.at, True)
                    else:
                        without_end(w)
                waiting.append(x)
            elif same:
                w = (here or same)[-1]
                waiting.remove(w)
                if x.at <= w.at:
                    without_end(w)
                    continue
                end(w, x.at, x.kind == "bare")
        for w in waiting:
            without_end(w)

    def _direction(self, e, at, acts, staff, index, first, directions, hairpins, lines_read, tempos, rehearsal, jumps) -> None:
        """Read a <direction>: its signs stand `at`, and a tempo in it holds from `acts`."""
        fragments = [w.text or "" for w in e.findall("direction-type/words")]
        self.words_look = _words_look(e.findall("direction-type/words"))
        words = " ".join(w.strip() for w in fragments).strip()
        label = fragments[0] if words and len(fragments) == 1 else words
        if first and words and e.find("direction-type/words").get("id", "").startswith(MOVEMENT_ID):     # as Clefcore writes a title
            self.movements[index] = label
            return
        sound = e.find("sound")
        used_words = False
        side = e.get("placement")
        loud, before = sound.get("dynamics") if sound is not None else None, len(directions)
        for dt in e.findall("direction-type"):
            for x in dt:
                if x.tag == "dynamics":
                    for d in x:
                        if d.tag in DYNAMICS:
                            directions.append(("dynamic", staff, at, d.tag))
                        elif d.tag == "other-dynamics" and (d.text or "").strip():
                            directions.append(("other-dynamics", staff, at, d.text))
                        else:
                            continue
                        self._keep_look(directions[-1], x, side or x.get("placement"))
                elif x.tag == "wedge":
                    if x.get("type") in ("crescendo", "diminuendo", "stop"):
                        hairpins.append((at, staff, x.get("number", "1"), x.get("type")))
                        if x.get("type") != "stop":
                            self._keep_look(("cresc" if x.get("type") == "crescendo" else "dim", staff, at), x, side)
                elif x.tag == "octave-shift":
                    typ, size = x.get("type"), x.get("size", "8")
                    if typ in ("up", "down") and size not in ("8", "15"):
                        self.report.missing(f"octave-shift of {size}", self.view.bars[index].number)
                    elif typ in ("up", "down"):
                        kind = ("8v" if size == "8" else "15m") + ("a" if typ == "down" else "b")
                        self._keep_look((kind, staff, at), x)
                        lines_read.append(_LineEnd("octave", at, "start", staff, x.get("number", "1"), kind))
                    elif typ == "stop":
                        lines_read.append(_LineEnd("octave", at, "stop", staff, x.get("number", "1")))
                elif x.tag == "dashes":
                    if x.get("type") == "start":
                        text = label
                        if not words and directions and directions[-1][:3] == ("text", staff, at):      # the words stand just before
                            text = directions.pop()[3]
                        line = _word_line(text.strip())
                        lines_read.append(_LineEnd("dashes", at, "start", staff, x.get("number", "1"), line,
                                                   "" if text == TEMPO_LINES.get(line) else text))
                        self._keep_look((line, staff, at), e.find("direction-type/words") if words else x, side)
                        used_words = True
                    elif x.get("type") == "stop":
                        lines_read.append(_LineEnd("dashes", at, "stop", staff, x.get("number", "1")))
                elif x.tag == "pedal":
                    typ = x.get("type")
                    if typ in ("stop", "change", "discontinue"):
                        bare = typ != "change" and x.get("sign") == "no"                               # Ped. without a star
                        lines_read.append(_LineEnd("pedal", at, "stop", staff, "", "bare" if bare else ""))
                    if typ in ("start", "change", "resume"):
                        lines_read.append(_LineEnd("pedal", at, "start", staff, "", "pedal"))
                        self._keep_look(("pedal", staff, at), x, side)
                        drawn = {"no": "signs", "yes": "sign-line" if x.get("sign") == "yes" else ""}.get(x.get("line", ""), "")
                        if drawn:
                            self.looks["pedal", staff, at] = choose(self.looks.get(("pedal", staff, at), ()), "line", drawn)
                elif x.tag in ("metronome", "rehearsal", "segno", "coda") and not first:
                    self._shared("tempo" if x.tag == "metronome" else x.tag, index, first)
                elif x.tag == "metronome" and note_values(x):
                    self._shared("tempo", index, first)
                    old, new = note_values(x)
                    around = tuple(" ".join(filter(None, ((y.text or "").strip() for y in side))) for side in _words_around(e, x))
                    if around[0][-1:] in ("(", "[") and around[1][:1] in (")", "]"):         # written as words
                        self.report.missing("note values of a metronome mark in parentheses", self.view.bars[index].number)
                        around = around[0][:-1].strip(), around[1][1:].strip()
                    tempos[:] = [t for t in tempos if t.at != acts]
                    tempos.append(Tempo(acts, Q(120), new, " ".join(filter(None, around)), old_unit=old))
                    used_words = True
                    if sound is not None and sound.get("tempo"):
                        self.modulated[acts] = sound.get("tempo")
                elif x.tag == "metronome":
                    self._shared("tempo", index, first)
                    unit = TYPES.get(_text(x, "beat-unit", "quarter"), Q(1))
                    unit = unit * (2 - Q(1, 2 ** len(x.findall("beat-unit-dot"))))
                    bpm, shown, own_label = _mark(e, x, unit)
                    if bpm is None and len(x.findall("beat-unit")) < 2 and x.find("metronome-note") is None:
                        self.report.missing("metronome without a number", self.view.bars[index].number)
                    if bpm is not None:
                        label, silent = label if own_label is None else own_label, x.get("print-object") == "no"
                        if silent:
                            bpm, unit, shown = bpm * unit, Q(1), ""
                        before_it = [t.text for t in tempos if t.at == acts and t.text]
                        if label and before_it and before_it[-1] != label:
                            directions.append(("text", staff, acts, before_it[-1]))
                        tempos[:] = [t for t in tempos if t.at != acts]
                        tempos.append(Tempo(acts, bpm, unit, label or "".join(before_it[-1:]), silent, shown))
                        used_words = True
                elif x.tag == "rehearsal":
                    self._shared("rehearsal", index, first)
                    rehearsal.append((index, (x.text or "").strip()))
                elif x.tag in ("segno", "coda"):
                    if sound is not None and sound.get({"segno": "dalsegno", "coda": "tocoda"}[x.tag]) and not sound.get(x.tag):
                        continue                              # the sign in the text of the jump: "D.S. %"
                    self._shared(x.tag, index, first)
                    jumps.append(Jump(index, x.tag, "-".join(sound.get(x.tag, "").split()) if sound is not None else ""))
        if loud:
            signs = [k for k in range(before, len(directions)) if directions[k][0] in ("dynamic", "other-dynamics")]
            velocity = _velocity(loud, self.report, self.view.bars[index].number)
            if not signs:
                self.report.missing("sound dynamics without a sign", self.view.bars[index].number)
            elif directions[signs[-1]][0] != "dynamic" or velocity != usual_velocity(directions[signs[-1]][3]):
                directions[signs[-1]] = (*directions[signs[-1]], velocity)
        if sound is not None:
            self._hidden_repeat(sound, index, first, {})
            kind = None
            low = words.lower()
            for sign in ("segno", "coda"):
                if first and sound.get(sign) and e.find(f"direction-type/{sign}") is None:      # drawn in another way
                    jumps.append(Jump(index, sign, "-".join(sound.get(sign).split())))
                    used_words = used_words or low in (sign, "$", "%", "\u00d8", "\U0001d10b", "\U0001d10c", "\ue047", "\ue048", "")
            if sound.get("dacapo") == "yes":
                kind = "dc-al-fine" if "fine" in low else "dc-al-coda" if "coda" in low else "dc"
            elif sound.get("dalsegno"):
                kind = "ds-al-fine" if "fine" in low else "ds-al-coda" if "coda" in low else "ds"
            elif sound.get("fine"):
                kind = "fine"
            elif sound.get("tocoda"):
                kind = "tocoda"
            if kind:
                self._shared("jump", index, first)
            if sound.get("tempo"):
                self._shared("tempo", index, first)
            if kind and first:
                target = sound.get("dalsegno" if kind.startswith("ds") else "tocoda" if kind == "tocoda" else "", "")
                jumps.append(Jump(index, kind, "-".join(target.split())))
                used_words = True
            if first and sound.get("tempo") and not any(t.at == acts for t in tempos):
                try:
                    tempos.append(Tempo(acts, _tempo(sound.get("tempo")), text=label, playback_only=True))
                    used_words = True
                except ValueError:
                    self.report.missing(f"tempo {sound.get('tempo')}", self.view.bars[index].number)
        if words and not used_words:
            directions.append(("text", staff, at, label))
            self._keep_look(directions[-1], e.find("direction-type/words"), side)

    def _shorter_chord_members(self, notes, voice_map, staves, name):
        """Place shorter chord members in spare voices without changing their duration.

        Only use a spare lane for a complete group of equal-length members.
        Longer members are left to the existing malformed-chord diagnostic.
        """
        result = None
        ends = {}
        names = {}
        lead = None
        pending = []
        for i, n in enumerate(notes):
            if not n.chord:
                if result is not None:
                    result.extend(pending)
                pending = []
                lead = n
            if (n.chord and lead is not None and not n.grace and not lead.grace
                    and n.pitch is not None and lead.pitch is not None
                    and 0 < n.duration < lead.duration and plain(Q(n.duration, self.grid))
                    and n.tmod is None and not n.brackets and not (n.tie or n.tie_stop)
                    and n.staff == lead.staff):
                staff = min(max(lead.staff, 1), staves)
                mapping = voice_map[staff]
                existing = names.setdefault(staff, [])
                label = next((v for v in existing if ends[staff, v] <= n.onset), None)
                in_group = next((x.xml_voice for x in pending if x.onset == n.onset
                                 and x.duration == n.duration), None)
                if in_group is not None:
                    pending.append(replace(n, xml_voice=in_group))
                    continue
                if label is None:
                    free = next((v for v in range(1, 5) if v not in mapping.values()), None)
                    if free is not None:
                        label = f"clefcore-short-{free}"
                        while label in mapping:
                            label += "-"
                        mapping[label] = free
                        existing.append(label)
                if label is not None:
                    if result is None:
                        result = notes[:i]
                    ends[staff, label] = n.onset + n.duration
                    pending.append(replace(n, xml_voice=label, chord=False))
                    self.report.notes.append(f"part {name}: a shorter chord member is retained in a separate voice")
                    continue
            if result is not None:
                result.append(n)
        if result is None:
            return notes
        result.extend(pending)
        return result

    @staticmethod
    def _same_as_first_staff(notes: list[_Note]) -> bool:
        """Whether the second staff has the notes of the first, at the same times."""
        rows = [Counter((n.onset, n.duration, n.pitch.midi) for n in notes if n.pitch is not None and not n.grace and (n.staff == 2) == second)
                for second in (False, True)]
        return bool(rows[1]) and rows[0] == rows[1]

    def _own_staves(self, notes: list[_Note], cuts: list[int], name: str) -> None:
        """Give the notes of a voice that goes from one staff to the other the staff of the voice, and remember where they are drawn.
        Programs number the voices of the first staff 1 to 4 and of the second 5 to 8; in other files the staff of a voice is the one
        where it has more notes. A number that sounds on both staves at once is a voice of each."""
        count_on: dict[str, Counter] = defaultdict(Counter)
        bars: list[dict[str, list[_Note]]] = []
        for a, b in zip(cuts, [*cuts[1:], len(notes)]):
            here = defaultdict(list)
            for n in notes[a:b]:
                here[n.xml_voice].append(n)
                count_on[n.xml_voice][n.staff] += 1
            bars.append(here)
        if not any(len(c) > 1 for c in count_on.values()):
            return

        def block(voice: str) -> int:
            return min(2, (int(voice) - 1) // 4 + 1) if voice.isdigit() and int(voice) else 0
        blocks = all(len(c) > 1 and block(v) or list(c) == [block(v)] for v, c in count_on.items()) and any(block(v) == 2 for v in count_on)
        usual = {v: block(v) if blocks else max((1, 2), key=lambda s: c[s]) for v, c in count_on.items()}
        mixed: dict[str, list[list[_Note]]] = defaultdict(list)
        both = Counter()
        for here in bars:
            for v, row in here.items():
                staves = {n.staff for n in row}
                if len(count_on[v]) < 2 or staves == {usual[v]}:
                    continue
                if len(staves) > 1 and _at_once(row):
                    both[v] += 1
                elif len(staves) > 1 or blocks:
                    mixed[v].append(row)
        for v, rows in mixed.items():
            if both[v] >= sum(len({n.staff for n in row}) > 1 for row in rows) and both[v]:
                continue
            for row in rows:
                lead = None
                for n in row:
                    if n.chord and lead is not None:
                        if n.staff != lead[0]:
                            self.report.missing("chord across staves", _bar_number(self.view.bars, n.onset))
                        n.staff, n.cross = lead[1], lead[2]
                        continue
                    drawn, n.cross = n.staff, n.staff != usual[v] and not n.whole_bar
                    n.staff = usual[v] if n.cross else n.staff
                    lead = drawn, n.staff, n.cross

    def _reuse_voices(self, notes: list[_Note], cuts: list[int], staves: int, name: str) -> None:
        """A staff holds four voices. When a file has more on it, though not in one bar, a voice beyond the four takes, bar by
        bar, the place of one that is silent. `cuts` are the notes before each measure."""
        bars_of: dict[int, dict[str, int]] = defaultdict(dict)       # staff -> its voices, by first note -> in how many bars
        for a, b in zip(cuts, [*cuts[1:], len(notes)]):
            for staff, voice in dict.fromkeys((min(max(n.staff, 1), staves), n.xml_voice) for n in notes[a:b]):
                bars_of[staff][voice] = bars_of[staff].get(voice, 0) + 1
        for staff, used in bars_of.items():
            if len(used) <= 4:
                continue
            first = str(4 * (staff - 1) + 1)
            main = sorted(used, key=lambda v: (v != first, -used[v]))[:4]
            places, merged = {}, False
            for a, b in zip(cuts, [*cuts[1:], len(notes)]):
                here = [n for n in notes[a:b] if min(max(n.staff, 1), staves) == staff]
                voices = dict.fromkeys(n.xml_voice for n in here)
                free = [v for v in main if v not in voices]
                before, places = places, {v: v for v in voices if v in main}
                for v in voices:
                    if v not in main:
                        to = before.get(v)                       # where it was in the bar before, for its ties
                        places[v] = to = to if to in free else free[0] if free else main[-1]
                        merged = merged or not free
                        free = [x for x in free if x != to]
                for n in here:
                    n.xml_voice = places[n.xml_voice]
            if merged:
                self.report.alter(f"part {name}: more than four voices on staff {staff}; extra voices merged into voice 4")

    # ---- events: voices per staff, slurs, gaps ----
    def _events(self, notes: list[_Note], bars: list[Bar], staves: int, next_id: list[int], name: str):
        report = self.report
        voice_map: dict[int, dict[str, int]] = defaultdict(dict)
        for n in notes:
            staff = min(max(n.staff, 1), staves)
            m = voice_map[staff]
            if n.xml_voice not in m:
                m[n.xml_voice] = len(m) + 1          # four at most (_reuse_voices)
        for staff, m in voice_map.items():      # voices numbered four a staff (1-4, 5-8): keep their numbers
            try:
                numbers = {x: int(x) for x in m}
            except ValueError:
                continue
            first = 4 * (staff - 1) + 1         # the staff's own block, with its first voice
            if first in numbers.values() and all(first <= v < first + 4 for v in numbers.values()):
                voice_map[staff] = {x: v - first + 1 for x, v in numbers.items()}
            elif len(m) <= 4 and str(first) in m and m[str(first)] != 1 and len(set(m.values())) == len(m):
                # Cross-staff voices may occur before the staff's own primary
                # voice. Keep that primary lane at 1 instead of creating a
                # fictitious full-bar rest on almost every affected measure.
                primary = str(first)
                other = next(x for x, v in m.items() if v == 1)
                m[other], m[primary] = m[primary], 1
        bar_lines = {b.start for b in bars}
        given = notes
        notes = self._shorter_chord_members(notes, voice_map, staves, name)
        events: list[Event] = []
        by_lane: dict[tuple[int, int], list[Event]] = defaultdict(list)
        open_slurs: dict[str, tuple[int, int, int, bool]] = {}
        incoming_ties: set[int] = set()
        line_marks: list[tuple[int, str, str, str, int, int]] = []
        slur_marks: list[tuple[int, str, str, int, int, bool]] = []
        slur_spans: list[tuple[str, int, int, int, int]] = []
        beam_marks: list[tuple[int, str, int, int]] = []     # (onset, begin|continue|end, staff, voice)
        current: Event | None = None
        bracketed: dict[tuple[int, int], int] = {}           # the event where the open tuplet of a voice starts
        open_tuplets: dict[tuple[int, int], list] = {}
        whole: dict[tuple[int, int], list] = {}              # the open bracket of a voice: [start, ratio, needed]
        inferred: dict[tuple[int, int], list] = {}           # the notes since the last complete group: [start, end, ratio]
        tuplet_spans, nested = _nested_tuplets(
            notes, lambda n: (min(max(n.staff, 1), staves), voice_map[min(max(n.staff, 1), staves)][n.xml_voice]), self.grid)
        for n in notes:
            staff = min(max(n.staff, 1), staves)
            voice = voice_map[staff][n.xml_voice]
            if n.beam and not n.grace:
                beam_marks.append((n.onset, n.beam, staff, voice))
            if not n.chord and not n.grace:
                key = (staff, voice)
                needed = n.tmod is not None and n.tmod != _reduced(ratio(Q(n.duration, self.grid))) and id(n) not in nested
                group = open_tuplets.get(key)
                if group and (not needed or n.tmod != group[2] or n.onset != group[1] or n.onset in bar_lines):
                    tuplet_spans.append((staff, voice, group[0], group[1], *group[2]))
                    del open_tuplets[key]
                    group = None
                if needed:
                    if group is None:
                        open_tuplets[key] = group = [n.onset, n.onset, n.tmod]
                    group[1] = n.onset + n.duration
                    if "stop" in n.tuplet_marks:
                        tuplet_spans.append((staff, voice, group[0], group[1], *group[2]))
                        del open_tuplets[key]
                if n.tmod is None or needed or id(n) in nested:
                    inferred.pop(key, None)
                else:
                    run = inferred.get(key)
                    if run is None or run[1:] != [n.onset, n.tmod] or n.onset in bar_lines or "start" in n.tuplet_marks:
                        inferred[key] = run = [n.onset, n.onset, n.tmod]
                    run[1] = n.onset + n.duration
                    total = Q(run[1] - run[0], self.grid)
                    if total.denominator % n.tmod[0]:
                        # complete. Lengths alone tell a tuplet only when it lasts a power of two: five dotted 16ths do not
                        del inferred[key]
                        if total.numerator & (total.numerator - 1) and plain(total / n.tmod[1]):
                            tuplet_spans.append((staff, voice, *run[:2], *n.tmod))
                            needed = True
                # one note that needs the ratio written, such as a dotted one, needs it for the whole bracket
                if "start" in n.tuplet_marks and id(n) not in nested:
                    whole[key] = [n.onset, n.tmod, False]
                if (bracket := whole.get(key)) is not None:
                    bracket[2] = bracket[2] or needed
                    if n.tmod != bracket[1] or n.onset in bar_lines and n.onset != bracket[0]:
                        del whole[key]
                    elif "stop" in n.tuplet_marks:
                        del whole[key]
                        if bracket[2]:
                            tuplet_spans[:] = [x for x in tuplet_spans if x[:2] != key or not bracket[0] <= x[2] < n.onset + n.duration]
                            open_tuplets.pop(key, None)
                            tuplet_spans.append((*key, bracket[0], n.onset + n.duration, *n.tmod))
            absorbed = n.chord and current is not None and n.pitch is not None and (
                (current.heads and not n.grace) or (n.grace and current.grace))
            if absorbed and staff != current.staff:
                report.missing("chord across staves", _bar_number(bars, n.onset))      # it stays on its first note's staff
            if absorbed and n.slurs:                              # a slur on any note of a chord belongs to it
                slur_marks += [(current.onset, typ, number, current.staff, current.voice, bool(current.grace))
                               for typ, number in sorted(n.slurs, key=lambda x: x[0] != "stop")]
            if absorbed and n.arpeggio:
                self.arpeggios.setdefault(current.id, n.arpeggio)
            if absorbed and n.lines:
                line_marks += [(current.onset, kind, typ, number, current.staff, current.voice)
                               for kind, typ, number in n.lines]
            if n.chord and current is not None and n.pitch is not None and current.heads and not n.grace:
                if n.duration != current.duration:
                    report.alter(f"part {name}: a chord with notes of different lengths keeps the first length")
                if n.pitch.midi not in [h.pitch.midi for h in current.heads]:
                    head = Head(_id(next_id, "n"), n.pitch, n.tie, courtesy=n.courtesy, notehead=n.notehead,
                                fingering=n.fingering, velocity=n.velocity, look=n.look,
                                kept=of_chord_note(n.kept, current.heads) if n.kept else ())
                    if n.tie_stop:
                        incoming_ties.add(head.id)
                    updated = replace(current, heads=tuple(sorted(current.heads + (head,), key=lambda h: h.pitch.midi)),
                                      lyrics=self._verses_of_chord(current.lyrics, n.lyrics, bars, n.onset),
                                      marks=ordered_marks(current.marks + n.marks))
                    if "cue" in updated.marks and chosen(updated.look, "size"):           # a cue is small, and not played
                        updated = replace(updated, look=choose(updated.look, "size", ""))
                    _put_back(by_lane[(current.staff, current.voice)], current, updated)
                    current = updated
                    if n.sides:
                        self.sides[current.id] = tuple(dict((*n.sides, *self.sides.get(current.id, ()))).items())
                else:
                    report.missing("note repeated in a chord", _bar_number(bars, n.onset))
                continue
            if n.grace and n.chord and current is not None and current.grace and n.pitch is not None:
                head = Head(_id(next_id, "n"), n.pitch, n.tie, courtesy=n.courtesy, notehead=n.notehead,
                            fingering=n.fingering, velocity=n.velocity, look=n.look, kept=n.kept)
                updated = replace(current, heads=tuple(sorted(current.heads + (head,), key=lambda h: h.pitch.midi)))
                _put_back(by_lane[(current.staff, current.voice)], current, updated)
                current = updated
                continue
            heads = (Head(_id(next_id, "n"), n.pitch, n.tie, courtesy=n.courtesy, notehead=n.notehead,
                          fingering=n.fingering, velocity=n.velocity, look=n.look, kept=n.kept),) if n.pitch is not None else ()
            if heads and n.tie_stop:
                incoming_ties.add(heads[0].id)
            prefix = "e" if heads else "r"
            ev = Event(_id(next_id, prefix), staff, voice, n.onset, n.duration, heads,
                       n.marks if heads else tuple(m for m in n.marks if m in REST_MARKS), n.grace, n.display,
                       False, n.hidden and not heads, n.lyrics if heads else (), look=() if heads else n.look)
            if n.arpeggio and heads:
                self.arpeggios[ev.id] = n.arpeggio
            if n.small and "cue" not in ev.marks:
                ev = replace(ev, look=choose(ev.look, "size", "small"))
            if n.cross:
                ev = replace(ev, look=choose(ev.look, "cross-staff", "yes"))
            if not heads and n.kept:
                ev = replace(ev, kept=n.kept)
            if n.whole_bar or (not heads and not n.grace):
                bi = _bar_of(bars, n.onset)
                if bi is not None and n.onset == bars[bi].start and n.duration >= bars[bi].length:
                    ev = replace(ev, duration=bars[bi].length, whole_bar=True, look=choose(ev.look, "size", ""))
            by_lane[(staff, voice)].append(ev)
            current = ev
            if heads:
                if n.stem and (n.grace or n.duration < 4 * self.grid or n.display):
                    self.stems[ev.id] = n.stem
                if n.sides:
                    self.sides[ev.id] = n.sides
            shown = choose(n.tuplet, "bracket", "") if chosen(n.tuplet, "bracket") == "yes" and id(n) in nested else n.tuplet
            if shown:                                                  # nested tuplets always have a bracket
                self.brackets[ev.id] = shown, n.onset
                bracketed[staff, voice] = ev.id
            elif not n.tuplet and (staff, voice) in bracketed:
                self.brackets[bracketed[staff, voice]] = self.brackets[bracketed[staff, voice]][0], n.onset
                if "stop" in n.tuplet_marks:
                    del bracketed[staff, voice]
            if n.slurs:
                slur_marks += [(n.onset, typ, number, staff, voice, bool(n.grace))
                               for typ, number in sorted(n.slurs, key=lambda x: x[0] != "stop")]
            if n.lines and not n.grace:
                line_marks += [(n.onset, kind, typ, number, staff, voice) for kind, typ, number in n.lines]
        given.clear()                           # the events hold what is needed: release the notes
        del notes
        # glissandos, trill lines and two-note tremolos: from a note to a later note of the same voice
        open_lines: dict[tuple[str, str], tuple[int, int, int]] = {}
        for at, kind, typ, number, staff, voice in line_marks:
            if typ == "start":
                open_lines[(kind, number)] = (staff, voice, at)
            elif typ == "stop" and (kind, number) in open_lines:
                s_staff, s_voice, s_at = open_lines.pop((kind, number))
                if (s_staff, s_voice) == (staff, voice) and at > s_at:
                    # a tremolo keeps its stroke count (the pairing number) in the span's text
                    slur_spans.append((kind, staff, voice, s_at, at, 0, 0, False, False, number)
                                      if kind == "tremolo" else
                                      (kind, staff, voice, s_at, at, 0, 0, False, False, self.words.get((kind, number, s_at), ""), self.looks.get((kind, number, s_at), ())))
                elif at > s_at:
                    report.missing(f"{NOTE_SPAN_NAMES[kind]} into another voice", _bar_number(bars, at))
        for (kind, _), (staff, voice, at) in open_lines.items():
            report.missing(f"{NOTE_SPAN_NAMES[kind]} without an end", _bar_number(bars, at))
        for (staff, voice), group in open_tuplets.items():
            tuplet_spans.append((staff, voice, group[0], group[1], *group[2]))
        # slurs are paired in file order, as written; a stop that comes before its start (a slur
        # from the lower staff up: each measure lists staff 1 first) waits for the next start of
        # its number that lies earlier in time. On one note a slur ends before the next starts.
        waiting: dict[str, list[tuple[int, int, int, bool]]] = defaultdict(list)

        def close(number, s_staff, s_voice, s_at, s_grace, staff, voice, at, e_grace):
            look = self.looks.get(("slur", number, s_at), ())
            if at > s_at or (at == s_at and s_grace):     # from grace notes, also to their own note or over them
                end_lane = (staff if staff != s_staff else 0, voice if voice != s_voice else 0)
                slur_spans.append(("slur", s_staff, s_voice, s_at, at, *end_lane, s_grace, e_grace, "", look))
            else:
                report.missing("slur on one note", _bar_number(bars, at))

        for at, typ, number, staff, voice, grace in slur_marks:
            if typ == "stop":
                # A later voice may contain both the missing start of this
                # stop and the destination of an already open, later slur.
                if number in open_slurs and open_slurs[number][2] <= at:
                    s_staff, s_voice, s_at, s_grace = open_slurs.pop(number)
                    close(number, s_staff, s_voice, s_at, s_grace, staff, voice, at, grace)
                else:
                    waiting[number].append((at, staff, voice, grace))
            elif typ == "start":
                later = [w for w in waiting[number] if w[0] > at or (grace and w[0] == at)]
                if later:
                    stop = min(later)
                    waiting[number].remove(stop)
                    close(number, staff, voice, at, grace, stop[1], stop[2], stop[0], stop[3])
                else:
                    if number in open_slurs:
                        report.missing("slur without an end", _bar_number(bars, open_slurs[number][2]))
                    open_slurs[number] = (staff, voice, at, grace)
        for number, stops in waiting.items():
            for at, *_ in stops:
                report.missing("slur without a start", _bar_number(bars, at))
        for number, (staff, voice, at, grace) in open_slurs.items():
            report.missing("slur without an end", _bar_number(bars, at))
        self.tuplet_spans = tuplet_spans
        # gaps: fill with rests (hidden in voices 2-4); overlaps are trimmed
        for (staff, voice), lane in by_lane.items():
            lane.sort(key=lambda x: (x.onset, 0 if x.grace else 1))
            fixed = []
            end = 0
            for ev in lane:
                if not ev.grace and ev.onset < end:
                    report.alter(f"part {name}: overlapping notes in one voice at bar "
                                        f"{_bar_number(bars, ev.onset)}; the later one is dropped")
                    continue
                fixed.append(ev)
                if not ev.grace:
                    end = ev.end
            events += fixed
        self.moved_graces = {}
        self.first_piece = next_id[0]                 # the notes made from here on are pieces of a note
        events = _normalise(events, bars, next_id, report, name, incoming_ties, self.grid, self.moved_graces, self.entries)
        beams = _BeamFilter(self.view, beam_marks) if beam_marks else None
        events = _fill(events, self.view, staves, next_id, report, name, voice_map, tuplet_spans, beams)
        beam_groups = list(beams.pending) if beams else []
        self.beam_marks = beam_marks
        return events, slur_spans, beam_groups


def _fill(events: list[Event], view: "_ScoreView", staves: int, next_id, report: ImportReport,
          name: str, voice_map: dict[int, dict[str, int]] | None = None, tuplets=(), beams=None) -> list[Event]:
    from ..score.change import rest_pieces  # the same rest grouping as edits
    bars = view.bars
    lanes: dict[tuple[int, int], list[Event]] = defaultdict(list)
    for e in events:
        lanes[(e.staff, e.voice)].append(e)
    for staff in range(1, staves + 1):
        lanes.setdefault((staff, 1), [])
    out = list(events)
    filled = 0
    index_ = BarIndex(bars)
    tuplet_bars = {(st, v, index_.of(start)) for st, v, start, *_ in tuplets}
    # Local voice numbers can change across staves. Keep XML identities only
    # during gap repair, and never change the visibility of imported rests.
    occupied = set()
    bridges = {}
    for (staff, voice), lane in (lanes.items() if voice_map else ()):
        labels = [label for label, local in voice_map.get(staff, {}).items() if local == voice]
        label = labels[0] if len(labels) == 1 else None
        peers = [other for other, lookup in voice_map.items() if other != staff and label in lookup]
        if voice == 1 and not peers:
            continue
        for e in lane:
            if e.grace:
                continue
            if voice != 1:
                occupied.add((staff, index_.of(e.onset)))
            if e.heads and e.end > e.onset:
                for other in peers:
                    if voice_map[other][label] == 1:
                        bridges[other, e.onset] = e.end
                    # MusicXML commonly reserves voices 1–4, 5–8, ... per staff.
                    if voice != 1 and label == str(4 * (other - 1) + 1):
                        occupied.add((other, index_.of(e.onset)))
    for (staff, voice), lane in lanes.items():
        by_bar = index_.bucket(sorted((e for e in lane if not e.grace), key=lambda e: e.onset))
        for index, bar in enumerate(bars):
            inside = by_bar[index]
            if not inside:
                if voice == 1:
                    hidden = (staff, index) in occupied
                    out.append(Event(_id(next_id, "r"), staff, 1, bar.start, bar.length, whole_bar=True, hidden=hidden))
                continue
            before = len(out)
            t = bar.start
            for e in inside + [None]:
                stop = e.onset if e else bar.end
                if stop > t:
                    covered = t
                    while covered < stop and (staff, covered) in bridges:
                        covered = bridges[staff, covered]
                    beside = voice > 1 or covered == stop
                    hidden = beside or voice_map is not None      # a file draws nothing in a gap
                    # A generated invisible rest need not expose beat boundaries.
                    # Keep conventional grouping inside tuplets and for MIDI imports.
                    try:
                        if (beside and voice_map and (staff, voice, index) not in tuplet_bars
                                and ratio(view.quarters(t - bar.start)) == (1, 1) and ratio(view.quarters(stop - t)) == (1, 1)):
                            pieces = [view.ticks(d) for d in split(view.quarters(stop - t))]
                        else:
                            pieces = rest_pieces(view, index, t, stop, inside)
                    except (ValueError, MusicError):
                        report.alter(f"part {name}: a gap in bar {bar.number} cannot be filled with rests")
                        pieces = []
                    for d in pieces:
                        out.append(Event(_id(next_id, "r"), staff, voice, t, d, hidden=hidden))
                        t += d
                        filled += 1
                if e:
                    t = max(t, e.end)
            if beams and (staff, voice) in beams.lanes:
                if len(out) != before:
                    inside = sorted(inside + out[before:], key=lambda e: e.onset)
                beams.process(index, staff, voice, inside)
    if filled:
        report.notes.append(f"part {name}: {filled} rests added where voices did not fill their bars")
    return out


GRIDS = (Q(1, 16), Q(1, 12), Q(1, 24), Q(1, 48))    # 64ths, then triplet 16ths, 32nds and 64ths


def _lane_bars(part: Part, bars: list[Bar]):
    """Events and explicit tuplets of each voice in each bar: (staff, voice, bar index) ->
    (events, tuplets). One walk over the events in time order."""
    out: dict[tuple[int, int, int], tuple[list, list]] = defaultdict(lambda: ([], []))
    for items, pick in ((sorted(part.events, key=lambda e: e.onset), 0), (sorted(part.tuplets, key=lambda t: t.start), 1)):
        i, last = 0, len(bars) - 1
        for x in items:
            at = x.onset if pick == 0 else x.start
            while i < last and bars[i].end <= at:
                i += 1
            if bars[i].start <= at < bars[i].end:
                out[(x.staff, x.voice, i)][pick].append(x)
    return out


def _writable(events, tuplets, bar: Bar, tpq: int = 1) -> bool:
    """Whether one voice's events in one bar can be written: they fill the bar without gaps or
    overlaps, each length fits one note, alone or in its tuplet, and inferred tuplets are complete
    (the checks of validate, for one voice and bar)."""
    from ..score.notation import chain, explicit, lane_groups, nesting, notate_ticks
    parent, problem = nesting(tuplets) if tuplets else ({}, None)
    if problem:
        return False
    t = bar.start
    for e in sorted((e for e in events if not e.grace), key=lambda e: e.onset):
        if e.onset != t:
            return False
        t = e.end
    if t != bar.end:
        return False
    for e in events:
        if e.grace or e.whole_bar:
            continue
        around = [t for t in tuplets if t.start <= e.onset < t.end] if tuplets else ()
        if around:
            deepest = max(around, key=lambda t: parent.get(t.id) is not None)
            if explicit(Q(e.duration, tpq), *chain(deepest, parent)) is None:
                return False
        elif notate_ticks(e.duration, tpq) is None:
            return False
    if not tuplets and all((d := tpq // gcd(e.duration, tpq) if type(e.duration) is int else Q(e.duration, tpq).denominator) & (d - 1) == 0
                           for e in events):
        return True                    # no tuplets, explicit or inferred
    events = sorted(events, key=lambda e: (e.onset, 0 if e.grace else 1))
    return lane_groups(events, tuplets, tpq)[1] is None


def _unwritable(part: Part, bars: list[Bar], tpq: int = 1) -> set[tuple[int, int, int]]:
    return {key for key, (events, tuplets) in _lane_bars(part, bars).items()
            if not _writable(events, tuplets, bars[key[2]], tpq)}


def _snap(part: Part, bars: list[Bar], bad, next_id, report: ImportReport, name: str, tpq: int = 1) -> Part:
    """Last repair for a voice in a bar that cannot be written (a note of 5/24 quarters, a
    gap left by left-out playback notes): every start and end moves to the nearest point of a
    grid, the grid that moves them least of 64ths and triplet 16ths, 32nds and 64ths; lengths
    are split into tied notes. Its explicit tuplets are dropped. Reported as an alteration."""
    from ..score.notation import split
    lane_bars = _lane_bars(part, bars)
    moved_beats = {}
    drop_events, drop_tuplets, added = set(), set(), []
    for key in sorted(bad):
        staff, voice, i = key
        bar = bars[i]
        events, tuplets = lane_bars[key]
        main = sorted((e for e in events if not e.grace and not e.whole_bar), key=lambda e: e.onset)
        best = None
        for grid in GRIDS:
            unit = _on_grid(grid, tpq)
            snap = lambda x: bar.start + round(Q(x - bar.start) / unit) * unit  # noqa: E731
            pieces, moved, ok = [], 0, True
            for e in main:
                a, b = snap(e.onset), min(snap(e.end), bar.end)
                moved += abs(a - e.onset) + abs(b - e.end)
                if b <= a:
                    pieces.append((e, []))
                    continue
                try:
                    lengths = [_on_grid(d, tpq) for d in split(Q(b - a, tpq))]
                except ValueError:
                    ok = False
                    break
                pieces.append((e, [(a + sum(lengths[:k]), d) for k, d in enumerate(lengths)]))
            if not ok:
                continue
            # what the notes leave free becomes rests
            taken = sorted((at, at + d) for _, ps in pieces for at, d in ps)
            gaps, t = [], bar.start
            for a, b in taken + [(bar.end, bar.end)]:
                if a > t:
                    try:
                        lengths = [_on_grid(d, tpq) for d in split(Q(a - t, tpq))]
                    except ValueError:
                        ok = False
                        break
                    gaps += [(t + sum(lengths[:k]), d) for k, d in enumerate(lengths)]
                t = max(t, b)
            if not ok:
                continue
            trial = [Event(f"x{k}", staff, voice, at, d) for k, (at, d) in enumerate(
                [p for _, ps in pieces for p in ps] + gaps)]
            if not _writable(trial, [], bar, tpq):
                continue
            pieces = pieces + [(None, [g]) for g in gaps]
            if best is None or moved < best[0]:
                best = (moved, grid, pieces)
        if best is None:
            continue
        _, grid, pieces = best
        moved_to: dict[int, int | None] = {}     # old onset of a main note -> new onset (None: dropped)
        for e, ps in pieces:
            if e is None:                    # a rest where the notes leave the voice free
                (at, d), = ps
                added.append(Event(_id(next_id, "r"), staff, voice, at, d, hidden=voice > 1))
                continue
            drop_events.add(e.id)
            moved_to[e.onset] = ps[0][0] if ps else None
            for k, (at, d) in enumerate(ps):
                last = k == len(ps) - 1
                heads = tuple(replace(h, id=h.id if k == 0 else _id(next_id, "n"), tie=h.tie if last else True,
                                      tie_staff=h.tie_staff if last else 0, tie_voice=h.tie_voice if last else 0,
                                      courtesy=h.courtesy if k == 0 else "",
                                      fingering=h.fingering if k == 0 else "",
                                      velocity=h.velocity if k == 0 else 0)
                              for h in e.heads)
                added.append(replace(e, id=e.id if k == 0 else _id(next_id, "e" if e.heads else "r"), onset=at,
                                     duration=d, heads=heads, marks=e.marks if k == 0 else (),
                                     lyrics=e.lyrics if k == 0 else (), kept=e.kept if k == 0 else ()))
        # a dropped piece tied into the next note is not lost: that note carries on
        order = [e for e, _ in pieces if e is not None]
        for k in reversed(range(len(order))):
            e = order[k]
            if moved_to[e.onset] is None and e.heads and all(h.tie for h in e.heads) and k + 1 < len(order) \
                    and order[k + 1].onset == e.end:
                moved_to[e.onset] = moved_to[order[k + 1].onset]
        moved_beats.update({(staff, voice, t): at for t, at in moved_to.items()})
        dropped = sum(1 for e in order if moved_to[e.onset] is None and e.heads)
        for g in (e for e in events if e.grace):  # grace notes follow their main note
            drop_events.add(g.id)
            target = moved_to.get(g.onset, g.onset)
            if target is None:
                dropped += 1
            else:
                added.append(replace(g, onset=target))
        if dropped:
            report.alter(f"part {name}: in bar {bar.number}, {dropped} notes too short for the grid are left out")
        drop_tuplets |= {t.id for t in tuplets}
        names = {Q(1, 16): "64ths", Q(1, 12): "triplet 16ths", Q(1, 24): "triplet 32nds", Q(1, 48): "triplet 64ths"}
        report.alter(f"part {name}: in bar {bar.number}, lengths that cannot be written are rounded to "
                     f"{names[grid]}")
    if not drop_events:
        return part
    events = [e for e in part.events if e.id not in drop_events] + added
    lanes = {(staff, voice) for staff, voice, _ in bad}
    events = _ties_that_reach(events, lanes, bars, report, name)
    spans = []
    for span in part.spans:
        if span.kind in NOTE_SPANS:
            start = moved_beats.get((span.staff, span.voice, span.start), span.start)
            end = moved_beats.get((*span.end_lane, span.end), span.end)
            if start is None or end is None or start > end or start == end and not span.from_grace:
                report.alter(f"part {name}: {NOTE_SPAN_NAMES[span.kind]} lost an endpoint during rounding")
                continue
            span = replace(span, start=start, end=end)
        spans.append(span)
    return replace(part, events=sorted_events(events), spans=tuple(sorted(spans, key=span_order)),
                   tuplets=tuple(t for t in part.tuplets if t.id not in drop_tuplets))


def _ties_that_reach(events: list[Event], lanes, bars: list[Bar], report: ImportReport, name: str) -> list[Event]:
    """In these lanes, drop ties whose next note no longer starts where they end with the same
    pitch (a note rounded away, or moved)."""
    by_lane = defaultdict(list)
    for e in events:
        if (e.staff, e.voice) in lanes and not e.grace:
            by_lane[(e.staff, e.voice)].append(e)
    fixed = {}
    index = {(e.staff, e.voice, e.onset): e for e in events if not e.grace}
    for lane in by_lane.values():
        lane.sort(key=lambda x: x.onset)
        for x in lane:
            if any(h.tie for h in x.heads):
                keep = {h.pitch for h in x.heads if h.tie and (tie_target(index, x, h) is not None or (h.tie_open and x.end == bars[-1].end))}
                if any(h.tie and h.pitch not in keep for h in x.heads):
                    report.alter(f"part {name}: a tie in bar {_bar_number(bars, x.onset)} reaches no equal "
                                 "pitch after rounding and is dropped")
                    fixed[x.id] = replace(x, heads=tuple(replace(h, tie=h.tie and h.pitch in keep) for h in x.heads))
    return [fixed.get(e.id, e) for e in events]


def _lines_on_notes(part: Part, bars: list[Bar], report: ImportReport, moved: dict) -> Part:
    """The part whose slurs, glissandos, trill lines and beams start and end on notes of their voices. Notes can be
    dropped from an overfull bar. A slur that starts or ends on a rest, or on grace notes after a note, is kept beside
    them as something that Clefcore does not understand. `moved` are the grace notes that went to another voice."""
    if not part.spans:
        return part
    main = main_at(part)
    graces: dict[tuple, list[Event]] = defaultdict(list)
    after: dict[tuple, list[Event]] = defaultdict(list)
    for e in part.events:
        if e.grace == "after":
            note = main.get((e.staff, e.voice, e.onset))
            if note is not None:
                after[e.staff, e.voice, note.end].append(e)
        elif e.grace:
            graces[e.staff, e.voice, e.onset].append(e)
    spans, kept, busy = [], defaultdict(tuple), []
    for x in part.spans:
        if x.kind not in NOTE_SPANS:
            spans.append(x)
            continue
        first, last = (x.staff, x.voice, x.start), (*x.end_lane, x.end)
        if x.from_grace and first in moved:
            first = (*moved[first], x.start)
        if x.to_grace and last in moved:
            last = (*moved[last], x.end)
        a = (graces if x.from_grace else main).get(first)
        b = (graces if x.to_grace else main).get(last)
        if x.kind == "beam":
            if a and b:
                spans.append(x)
            continue
        if a and b and (x.from_grace or a.heads) and (x.to_grace or b.heads):
            if first[:2] != (x.staff, x.voice) or last[:2] != x.end_lane:
                x = replace(x, staff=first[0], voice=first[1], end_staff=last[0] if last[0] != first[0] else 0,
                            end_voice=last[1] if last[1] != first[1] else 0)
            spans.append(x)
            continue
        number = _bar_number(bars, x.start)
        a = a[0] if isinstance(a, list) else a or next(iter(after.get(first, ())), None) or main.get(first)
        b = b[-1] if isinstance(b, list) else b or next(iter(after.get(last, ())[-1:]), None) or main.get(last)
        if x.kind != "slur" or a is None or b is None or a is b:
            report.missing(f"{NOTE_SPAN_NAMES[x.kind]} that does not start and end on notes", number)
            continue
        busy = [row for row in busy if row[0] >= x.start]
        free = next((n for n in range(1, 17) if n not in {row[1] for row in busy}), 16)
        busy.append((x.end, free))
        look = "".join(f' {name}="{value}"' for name, key in (("placement", "placement"), ("line-type", "line"), ("color", "color"))
                       if (value := chosen(x.look, key)))
        kept[a.id] += (f'notations|<slur type="start" number="{free}"{look}/>',)
        kept[b.id] += (f'notations|<slur type="stop" number="{free}"/>',)
        report.keep("slur on a rest or a grace note after", number)

    def with_kept(e: Event) -> Event:
        if not e.heads:
            return replace(e, kept=e.kept + kept[e.id])
        return replace(e, heads=(replace(e.heads[0], kept=e.heads[0].kept + kept[e.id]), *e.heads[1:]))
    if kept:
        part = replace(part, events=tuple(with_kept(e) if e.id in kept else e for e in part.events))
    return replace(part, spans=tuple(sorted(spans, key=span_order))) if spans != list(part.spans) else part


def _beat_cut(t: Q, length: Q, bar_start: Q) -> list[Q] | None:
    """For a length that needs a tie and is part plain, part tuplet: pieces cut at the first
    beat (quarter) where both sides can be written, so the tuplet part stays in its beat."""
    from math import ceil
    from ..score.notation import ratio, split
    if ratio(length)[0] == 1:
        return None                      # plain: the usual split
    first = bar_start + ceil(t - bar_start)
    for at in range(int(length) + 1):
        cut = first + at - t
        if 0 < cut < length:
            try:
                return split(cut) + split(length - cut)
            except ValueError:
                continue
    return None


def _graces_to_their_notes(lanes: dict, starts_at: dict, moved: dict) -> None:
    """Files can give the grace notes before a note another voice or staff than the note, where nothing of their own voice
    stands around them. They go to the voice of the note, the same staff first."""
    for (staff, voice), lane in list(lanes.items()):
        if not any(e.grace for e in lane):
            continue
        near = {t for e in lane if not e.grace and e.heads for t in (e.onset, e.end)}
        for e in [x for x in lane if x.grace and x.grace != "after" and x.onset not in near and starts_at.get(x.onset)]:
            to = min(starts_at[e.onset], key=lambda x: (x.staff != staff, x.staff, x.voice))
            lane.remove(e)
            lanes[to.staff, to.voice].append(replace(e, staff=to.staff, voice=to.voice))
            moved[staff, voice, e.onset] = to.staff, to.voice


def _normalise(events: list[Event], bars: list[Bar], next_id, report: ImportReport, name: str,
               incoming_ties: set[int] | None = None, tpq: int = 1, moved: dict | None = None, entries=()) -> list[Event]:
    """Split events at bar lines and into notatable lengths (tied), drop grace notes with no main
    note and ties that reach no equal pitch. `moved` gets the grace notes that go to the voice of their main
    note: {(staff, voice, onset): (staff, voice)}."""
    from ..score.notation import notate, notate_ticks, split
    writable = notate if tpq == 1 else lambda d: notate_ticks(d, tpq)     # tpq 1: times in quarters, not whole
    incoming_ties = incoming_ties or set()
    out: list[Event] = []
    bar_at = _index(bars).of
    for e in events:
        if e.grace or e.whole_bar:
            out.append(e)
            continue
        i = bar_at(e.onset)
        if i is not None and e.end <= bars[i].end and writable(e.duration) is not None:
            out.append(e)                # most notes: written as they are
            continue
        pieces: list[tuple[Q, Q]] = []
        t, end = e.onset, e.end
        while t < end:
            i = _bar_of(bars, t)
            stop = min(end, bars[i].end) if i is not None else end
            length = stop - t
            cut = (_beat_cut(Q(t, tpq), Q(length, tpq), Q(bars[i].start, tpq))
                   if i is not None and writable(length) is None else None)
            if cut is not None:
                parts = [_on_grid(d, tpq) for d in cut]
            elif writable(length) is None:
                try:
                    parts = [_on_grid(d, tpq) for d in split(Q(length, tpq))]
                except ValueError:
                    report.alter(f"part {name}: a length of {Q(length, tpq)} quarters in bar {_bar_number(bars, t)} "
                                        "cannot be notated")
                    parts = [length]
            else:
                parts = [length]
            for d in parts:
                pieces.append((t, d))
                t += d
        if len(pieces) == 1:
            out.append(e)
            continue
        report.notes.append(f"part {name}: a note in bar {_bar_number(bars, e.onset)} is split into tied notes")
        for k, (at, d) in enumerate(pieces):
            last = k == len(pieces) - 1
            heads = tuple(replace(h, id=h.id if k == 0 else _id(next_id, "n"), tie=h.tie if last else True,
                                      tie_staff=h.tie_staff if last else 0, tie_voice=h.tie_voice if last else 0,
                                      courtesy=h.courtesy if k == 0 else "",
                                      fingering=h.fingering if k == 0 else "",
                                      velocity=h.velocity if k == 0 else 0)
                          for h in e.heads)
            out.append(replace(e, id=e.id if k == 0 else _id(next_id, "e" if e.heads else "r"), onset=at,
                               duration=d, heads=heads, marks=e.marks if k == 0 else (),
                               lyrics=e.lyrics if k == 0 else (), kept=e.kept if k == 0 else ()))
    lanes: dict[tuple[int, int], list[Event]] = defaultdict(list)
    for e in out:
        lanes[(e.staff, e.voice)].append(e)
    starts_at: dict[Q, list[Event]] = defaultdict(list)          # main events by onset, for ties across voices
    for e in out:
        if not e.grace and e.heads:
            starts_at[e.onset].append(e)
    if moved is not None and any(e.grace for e in out):
        _graces_to_their_notes(lanes, starts_at, moved)
    result = []
    for lane in lanes.values():
        lane.sort(key=lambda x: (x.onset, 0 if x.grace else 1))
        main = [x for x in lane if not x.grace]
        nxt = {a.id: b for a, b in zip(main, main[1:])}
        starts = {x.onset for x in main if x.heads}
        for x in lane:
            if x.grace and (x.grace == "after" or x.onset not in starts):
                # after a note: marked so (steal-time-previous), or with no note after it
                before = [m for m in main if m.heads and m.onset < x.onset and m.end <= x.onset]
                if not before or before[-1].end != x.onset:
                    report.alter(f"part {name}: a grace note with no note around it in bar "
                                 f"{_bar_number(bars, x.onset)} is dropped")
                    continue
                x = replace(x, grace="after", onset=before[-1].onset)
            if any(h.tie for h in x.heads) and x.grace != "after":
                # A before-grace ends at its own onset. Resolve its tie to
                # the main chord, respecting explicit stops in other lanes.
                b = (next((e for e in starts_at[x.end] if (e.staff, e.voice) == (x.staff, x.voice)), None)
                     if x.grace else nxt.get(x.id))
                keep = {h.pitch for h in b.heads} if b is not None and b.onset == x.end else set()
                heads = []
                for h in x.heads:
                    targets = [(e.staff, e.voice) for e in starts_at.get(x.end, ())
                               if any(n.pitch.midi == h.pitch.midi and n.id in incoming_ties for n in e.heads)] if h.tie else []
                    # Only a unique explicit stop can justify respelling the
                    # destination. The unmarked fallback still requires exact spelling.
                    explicit = targets[0] if len(targets) == 1 else None
                    if h.tie and (h.pitch not in keep or explicit is not None):
                        other = explicit or _tie_elsewhere(starts_at, x, h.pitch)    # a tie into another voice or staff
                        if other is None and not x.grace and x.end == bars[-1].end:
                            h = replace(h, tie_open=True)
                        elif other is None:
                            report.alter(f"part {name}: a tie in bar {_bar_number(bars, x.onset)} reaches no "
                                         "equal pitch and is dropped")
                            h = replace(h, tie=False)
                        else:
                            h = replace(h, tie_staff=other[0] if other[0] != x.staff else 0,
                                        tie_voice=other[1] if other[1] != x.voice else 0)
                    heads.append(h)
                x = replace(x, heads=tuple(heads))
            elif x.grace:
                x = replace(x, heads=tuple(replace(h, tie=False) for h in x.heads))
            result.append(x)
    # A stop at the very beginning can represent an incoming excerpt tie.
    # Other orphan stops are ignored. No earlier event can supply
    # a tie at the opening, except a tied before-grace at the same onset.
    opening_targets = {
        (h.tie_lane(e), h.pitch.midi)
        for e in result if e.grace and e.grace != "after" and e.end == bars[0].start
        for h in e.heads if h.tie
    }
    if entries:                                      # at a second ending a tie can come from before the repeat
        opening_targets |= {(h.tie_lane(e), h.pitch.midi, e.end) for e in result if e.end in entries for h in e.heads if h.tie}
    for i, e in enumerate(result):
        if not e.grace and e.onset in entries and any(h.id in incoming_ties for h in e.heads):
            result[i] = replace(e, heads=tuple(
                replace(h, tie_stop=True) if h.id in incoming_ties and ((e.staff, e.voice), h.pitch.midi, e.onset) not in opening_targets
                else h for h in e.heads))
        elif not e.grace and e.onset == bars[0].start:
            heads = tuple(
                replace(h, tie_stop=True)
                if h.id in incoming_ties and ((e.staff, e.voice), h.pitch.midi) not in opening_targets
                else h for h in e.heads
            )
            if heads != e.heads:
                result[i] = replace(e, heads=heads)
    return result


def _tie_elsewhere(starts_at, x: Event, pitch) -> tuple[int, int] | None:
    """The (staff, voice) of a note with this pitch that starts where `x` ends in another voice:
    the same staff first, then the others."""
    found = [(e.staff != x.staff, e.staff, e.voice) for e in starts_at.get(x.end, ())
             if (e.staff, e.voice) != (x.staff, x.voice) and any(h.pitch == pitch for h in e.heads)]
    return min(found)[1:] if found else None


class _Clock:
    """The position in a measure, in the file's divisions and exactly: in ticks or quarters, by the
    `scale` of one division. After a <backup> or <forward> it returns to the exact position that note
    ends reached at the same division count, so rounded lengths do not leave later voices a fraction off."""

    def __init__(self, scale: int | Q, start: int | Q = 0):
        self.scale = scale
        self.raw = round(Q(start) / scale)
        self.exact = {self.raw: start}
        self.t = start

    def at(self, t: int | Q) -> None:
        if t != self.t:
            self.raw = round(Q(t) / self.scale)
            self.exact.setdefault(self.raw, t)
            self.t = t

    def advance(self, raw: int, length: int | Q) -> int | Q:
        self.raw += raw
        self.t += length
        self.exact.setdefault(self.raw, self.t)
        return self.t

    def move(self, raw: int) -> int | Q:
        self.raw += raw
        self.t = self.exact[self.raw] if self.raw in self.exact else self.raw * self.scale
        return self.t


def _on_grid(quarters, tpq: int):
    """A time in quarters as ticks. With tpq 1 (MIDI import) times stay in quarters."""
    if tpq == 1:
        return quarters
    ticks, rest = divmod(quarters.numerator * tpq, quarters.denominator)
    if rest:
        raise Resolution(quarters.denominator)
    return ticks


def _source_beam_groups(beam_marks: list[tuple[int, str, int, int]]) -> list[tuple[int, int, int, int]]:
    """The (staff, voice, first_onset, last_onset) groups the source's <beam> marks describe. A group
    runs from a begin to its end; the notes of a chord share an onset and count once."""
    by_lane: dict[tuple[int, int], list[tuple[Q, str]]] = defaultdict(list)
    for onset, typ, staff, voice in beam_marks:
        by_lane[(staff, voice)].append((onset, typ))
    groups: list[tuple[int, int, int, int]] = []
    for (staff, voice), marks in by_lane.items():
        marks.sort(key=lambda x: x[0])
        dedup: list[tuple[Q, str]] = []
        for onset, typ in marks:
            if not dedup or dedup[-1][0] != onset:
                dedup.append((onset, typ))
        start = last = None
        for onset, typ in dedup:
            if typ == "begin":
                if start is not None and last is not None and last > start:
                    groups.append((staff, voice, start, last))
                start = last = onset
            elif typ == "continue":
                if start is None:
                    start = last = onset
                else:
                    last = onset
            elif typ == "end":
                if start is not None:
                    last = onset
                    if last > start:
                        groups.append((staff, voice, start, last))
                    start = last = None
        if start is not None and last is not None and last > start:
            groups.append((staff, voice, start, last))
    return groups


class _BeamFilter:
    """Compare only lanes carrying source beams, reusing the ordered bars from gap repair."""

    def __init__(self, view, marks):
        self.view = view
        self.pending = dict.fromkeys(_source_beam_groups(marks))
        self.lanes = {(staff, voice) for staff, voice, _, _ in self.pending}
        self.patterns = {}

    def process(self, index, staff, voice, lane):
        from .musicxml import _beam_groups
        meter = self.view.meter_at(index)
        bar = self.view.bars[index]
        # A filled voice is continuous. Equal duration/rest sequences therefore
        # have identical beam boundaries by event position, independent of ids.
        key = (meter, bar.length, index == 0, tuple((e.duration, e.is_rest) for e in lane))
        pairs = self.patterns.get(key)
        if pairs is None:
            marks = _beam_groups(self.view, index, lane, meter)
            pairs = []
            for i, e in enumerate(lane):
                mark = marks.get(e.id)
                if mark == "begin":
                    first = i
                elif mark == "end":
                    pairs.append((first, i))
            if len(self.patterns) < 256:
                self.patterns[key] = pairs
        for first, last in pairs:
            self.pending.pop((staff, voice, lane[first].onset, lane[last].onset), None)


class _ScoreView:
    """The little of a Score that rest grouping needs, before the score exists."""

    def __init__(self, bars: list[Bar], meters: list[tuple[int, Meter]], tpq: int = 1):
        self.bars, self.meters = bars, meters
        self.tpq = tpq                            # 1: times are quarters (Fractions), as MIDI import has them

    def ticks(self, quarters):
        return _on_grid(Q(quarters), self.tpq)

    def quarters(self, t) -> Q:
        return Q(t, self.tpq)

    def meter_at(self, index: int) -> Meter:
        current = self.meters[0][1]
        for i, m in self.meters:
            if i <= index:
                current = m
        return current


def _meter_for(length: Q, meter: Meter) -> Meter:
    unit = Q(4, meter.denominator)
    n = length / unit
    if n.denominator == 1:
        return Meter(int(n), meter.denominator)
    for den in (8, 16, 32):
        n = length / Q(4, den)
        if n.denominator == 1:
            return Meter(int(n), den)
    return Meter(4, 4, "free")                       # no meter has that length


def _whole_number(text: str) -> bool:
    return text.lstrip("-").isdigit()


def _respell(step: str, alter: int, octave: int) -> tuple[str, int, int]:
    """The same sound on the nearest step that needs at most one sharp or flat: C### is D#."""
    position, sound = STEPS.index(step) + 7 * octave, BASE[step] + 12 * octave + alter
    while abs(alter) > 1:
        position += 1 if alter > 0 else -1
        octave, k = divmod(position, 7)
        alter = sound - 12 * octave - BASE[STEPS[k]]
    return STEPS[position % 7], alter, octave


def _mark(direction, x, unit: Q) -> tuple[Fraction | None, str, str | None]:
    """A <metronome>: the tempo in its unit that is played, what the mark prints instead of that number, and the words of the direction
    without those that belong to the mark (None when they all stay). Programs write "(q = c. 96)" as words, a mark without a number, and words."""
    before, after, passed = [], [], False
    for y in direction.iterfind("direction-type/*"):
        if y is x:
            passed = True
        elif y.tag == "words" and (y.text or "").strip():
            (after if passed else before).append(y.text.strip())
    ahead, behind, value = " ".join(before), " ".join(after), " ".join(_text(x, "per-minute").split())
    inside, label = x.get("parentheses") == "yes", None
    if len(x.findall("beat-unit")) > 1 or mark_number(value or behind) is None:
        return None, "", None
    if ahead.endswith("(") and ")" in behind:
        inner, _, rest = behind.partition(")")
        inner = inner.strip(" =")
        close = re.match(r"[.,]|[-\u2013]\S", inner)              # "72" and "-76" are one range
        value, inside, label = (value + ("" if close else " ") + inner).strip(), True, " ".join(f"{ahead[:-1].strip()} {rest.strip()}".split())
    elif not value:
        value, label = behind.strip(" ="), ahead
    number = mark_number(value)
    if number is None:
        return None, "", None
    sound, bpm = direction.find("sound"), number
    if sound is not None and sound.get("tempo"):
        try:
            played = Q(round(_tempo(sound.get("tempo")), 2))
            if abs(played - number * unit) > max(Q(1, 100), played / 2000):          # files round the one or the other
                bpm = played / unit
        except ValueError:
            pass
    if bpm <= 0:
        return None, "", None
    plain_number = re.fullmatch(r"\d+(\.\d+)?", value) and number == bpm
    return bpm, f"({value[:LONGEST_MARK - 2]})" if inside else "" if plain_number else value[:LONGEST_MARK].strip(), label


def _words_around(direction, mark) -> tuple[list[ET.Element], list[ET.Element]]:
    """The <words> of a direction before and after one of its signs."""
    before, after = [], []
    side = before
    for y in direction.iterfind("direction-type/*"):
        if y is mark:
            side = after
        elif y.tag == "words":
            side.append(y)
    return before, after


def _tempo(text: str) -> Fraction:
    value = Q(text).limit_denominator(1000)
    if value <= 0:
        raise ValueError("tempo")
    return value


_INDEXES: dict[int, BarIndex] = {}


def _index(bars: list[Bar]) -> BarIndex:
    """A BarIndex for a bar list that does not change while a file is read (cleared after reading)."""
    hit = _INDEXES.get(id(bars))
    if hit is None or hit.bars is not bars or len(hit.starts) != len(bars):
        if len(_INDEXES) > 16:
            _INDEXES.clear()
        hit = _INDEXES[id(bars)] = BarIndex(bars)
    return hit


def _bar_of(bars: list[Bar], at: Q) -> int | None:
    return _index(bars).of(at)


def _bar_number(bars: list[Bar], at: Q) -> int:
    i = _bar_of(bars, at)
    return bars[i].number if i is not None else bars[-1].number


def _id(counter: list[int], prefix: str = "") -> int:
    """The next id from the reader's counter (the prefix only names the kind for the reader)."""
    value = counter[0]
    counter[0] += 1
    return value


def _part_id(inst: str, name: str, taken: list[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") if inst in ("staff", "grand-staff") else inst
    base = base.split("-")[0] if base else "part"
    if not base or not base[0].isalpha():
        base = "part"
    pid, n = base, 2
    while pid in taken:
        pid = f"{base}{n}"
        n += 1
    return pid
