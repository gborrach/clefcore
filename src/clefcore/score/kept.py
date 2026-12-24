"""Elements of a MusicXML file that Clefcore does not understand, kept beside the music and written back.

What belongs to a note or to a chord symbol is in the `kept` of its head, rest or direction, as text
"PATH@OF|XML": where it goes inside the element, what it was written for when it depends on it (the MIDI
pitch of the note, or the chord symbol), and the element. A path that starts with "=" takes the place
of Clefcore's own sign, because it says more than Clefcore can hold; one that ends with ":SIGN" goes after
that sign. What stands between notes is a direction of kind "kept" whose value is its XML.

An edit moves these elements with their notes. `settle` then drops those that no longer make sense:

1. what depends on the pitch, when the pitch changes;
2. a line that loses one of its ends;
3. the copies on the pieces of a split note: one stays, on the first piece, or on the last for the start of a line.

It says what it dropped and what went with its note, so that nothing is lost in silence."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache

from .model import BREATHS, CAESURAS, Direction, Event, Head, Part, Score, main_at, tie_target

KEPT = "kept"                        # the kind of a direction that holds an element
PITCHED = {"string", "fret", "harmonic", "open-string", "accidental-mark", "hole", "pluck", "bend", "handbell", "arrow"}
# the marks that each sign stands for, when it takes the place of Clefcore's own
SIGNS = {"turn": ("turn",), "inverted-turn": ("inverted-turn",), "mordent": ("mordent",), "inverted-mordent": ("upper-mordent",),
         "trill-mark": ("trill",), "fermata": ("fermata", "fermata-short", "fermata-long"), "breath-mark": BREATHS,
         "caesura": CAESURAS, "harmonic": ("harmonic",)}
NUMBERED = {"bracket", "dashes", "slide", "glissando", "hammer-on", "pull-off", "wavy-line", "slur"}       # lines that can have a number
_PATH = re.compile(r"(=?)(|notations(?:/(?:technical|articulations|ornaments))?)(?::([^@|/]+))?")
# what Clefcore writes itself, which a damaged project could hold as kept
_OWN = set("""grace cue chord pitch rest duration tie voice type dot accidental time-modification stem notehead staff beam notations
 lyric root kind bass degree""".split())
_NOT_A_PLACE = set("note backup forward harmony figured-bass print sound measure part".split())


@dataclass(frozen=True, slots=True)
class Facts:
    name: str                        # the element, as the user reads it
    path: str
    of: str                          # the pitch or the chord symbol it was written for; "": it does not depend on it
    replaces: bool                   # takes the place of Clefcore's own sign
    after: str                       # the sign it goes after
    ends: tuple[tuple[str, str, str], ...]        # (element, number, start | stop | continue); number "": it cannot have one
    xml: str


@lru_cache(4096)
def facts(value: str) -> Facts:
    """What a kept text says. Raises ValueError when it is not one."""
    import xml.etree.ElementTree as ET
    head, bar, xml = ("", "|", value) if value[:1] == "<" else value.partition("|")
    if not bar:
        raise ValueError("a kept element without its XML")
    try:
        e = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise ValueError(f"a kept element that is not XML: {exc}") from None
    path, _, of = head.partition("@")
    place = _PATH.fullmatch(path)
    if place is None or place[1] and e.tag not in SIGNS or e.tag in (_NOT_A_PLACE if value[:1] == "<" else _OWN):
        raise ValueError(f"a kept <{e.tag}> where none can be ({path or 'between the notes'})")
    ends = tuple((x.tag, x.get("number") or ("1" if x.tag in NUMBERED else ""), x.get("type")) for x in e.iter()
                 if x.get("type") in ("start", "stop", "continue"))
    return Facts(_name(e), place[2], of, bool(place[1]), place[3] or "", ends, xml)


def _name(e) -> str:
    if e.tag == "direction":
        return ", ".join(dict.fromkeys(" ".join([y.tag for y in x] or [x.tag]) if x.tag == "dynamics" else x.tag for t in e for x in t))
    if e.tag == "attributes":
        return ", ".join(dict.fromkeys(y.tag for x in e for y in x))
    if e.tag == "barline":
        return ", ".join(f"{x.tag} on a bar line" for x in e)
    return e.tag


@dataclass(frozen=True, slots=True)
class Item:
    part: str
    holder: tuple[str, int]          # (n | r | d, id)
    value: str
    lane: tuple[int, int] | None
    at: int
    event: Event | None = None
    head: Head | None = None
    direction: Direction | None = None

    @property
    def key(self) -> tuple:
        return self.part, self.holder, self.value


def has_kept(part: Part) -> bool:
    return _keeps(part.events, part.directions)


def _keeps(events: tuple[Event, ...], directions: tuple[Direction, ...]) -> bool:
    for d in directions:
        if d.kind == KEPT or d.kept:
            return True
    for e in events:                         # plain loops: every edit runs them
        if e.kept:
            return True
        for h in e.heads:
            if h.kept:
                return True
    return False


def items_of(p: Part) -> list[Item]:
    return _items(p, p.events, p.directions)


def _items(p: Part, events: tuple[Event, ...], directions: tuple[Direction, ...]) -> list[Item]:
    out = []
    for e in events:
        for v in e.kept:
            out.append(Item(p.id, ("r", e.id), v, (e.staff, e.voice), e.onset, e))
        for h in e.heads:
            for v in h.kept:
                out.append(Item(p.id, ("n", h.id), v, (e.staff, e.voice), e.onset, e, h))
    for d in directions:
        if d.kind == KEPT:
            out.append(Item(p.id, ("d", d.id), d.value, None, d.at, direction=d))
        for v in d.kept:
            out.append(Item(p.id, ("d", d.id), v, None, d.at, direction=d))
    return out


def items(score: Score) -> list[Item]:
    return [x for p in score.parts for x in items_of(p)]


def home(d: Direction) -> int:
    """A position in the bar that a direction belongs to: what stands on the right bar line, or only ends lines there,
    is of the bar before."""
    if d.kind == KEPT and d.at:
        if d.value.startswith("<barline"):
            return d.at - (on_bar_line(d.value) == "right")
        if (ends := facts(d.value).ends) and all(typ == "stop" for _, _, typ in ends):
            return d.at - 1
    return d.at


@lru_cache(1024)
def on_bar_line(value: str) -> str:
    """The side of the bar on which a kept bar line stands."""
    import xml.etree.ElementTree as ET
    return "left" if ET.fromstring(value).get("location") == "left" else "right"


def names(x) -> list[str]:
    """The names of what a head, a rest or a direction keeps."""
    return [facts(v).name for v in (*([x.value] if getattr(x, "kind", "") == KEPT else ()), *x.kept)]


# ---- lines ------------------------------------------------------------------------------------------

def _after(x: Item) -> tuple[int, int]:
    """The order of the grace notes after a note, which have its position."""
    return (1, x.event.id) if x.event is not None and x.event.grace == "after" else (0, 0)


def _ends(rows: list[Item]) -> list[tuple]:
    """[(the end's key, its line, lane, position, start | stop | continue)] in the order of the music. A line is
    (part, element, number, staff), with a staff only when nothing else tells two lines apart."""
    out = [((*x.key, k), (x.part, tag, number, x.direction.staff if x.direction and not number else 0), x.lane, x.at, typ)
           for x in sorted(rows, key=_after) for k, (tag, number, typ) in enumerate(facts(x.value).ends)]
    late = {x.key for x in rows if _after(x) != (0, 0)}      # these come after the lines that start on their note
    return sorted(out, key=lambda r: (r[3], r[0][:3] in late, r[0][:3] not in late and r[4] != "stop"))


def _pairs(rows: list[tuple], known: dict | None = None) -> dict:
    """{an end: its other end}, for the ends that have one. `known` pairs are taken as they are."""
    match = dict(known or {})
    for by_lane in (True, False):                       # in the same voice first, then anywhere in the part
        waiting: dict[tuple, list] = {}
        for key, line, lane, _, typ in rows:
            if key in match or typ == "continue":
                continue
            group = (line, lane) if by_lane else line
            if typ == "start":
                waiting.setdefault(group, []).append(key)
            elif waiting.get(group):
                other = waiting[group].pop()
                match[key], match[other] = other, key
    return match


def _loose(rows: list[tuple], match: dict, gone=frozenset()) -> list[tuple]:
    """The ends without another end, and the middles of lines (type continue) that no line covers."""
    at, lines = {r[0]: r[3] for r in rows}, {}
    for key, line, _, pos, typ in rows:
        if typ == "start" and key not in gone:
            lines.setdefault(line, []).append((pos, at[match[key]] if key in match else None))
        elif typ == "stop" and key not in match and key not in gone:
            lines.setdefault(line, []).append((0, pos))
    return [key for key, line, _, pos, typ in rows if
            (key not in match if typ != "continue" else
             not any(a <= pos and (b is None or pos <= b) for a, b in lines.get(line, ())))]


def open_ends(*scores: Score) -> Counter:
    """How many ends of lines are alone in some scores, by the text of their element."""
    out: Counter = Counter()
    for score in scores:
        rows = _ends(items(score))
        out.update(key[2:] for key in _loose(rows, _pairs(rows)))
    return out


def slur_pairs(part: Part) -> list[tuple[Item, tuple, Item, tuple]]:
    """The kept slurs of a part that have both ends: (first item, its end, last item, its end), with ends as in line_numbers."""
    rows = items_of(part)
    of, ends = {x.key: x for x in rows}, _ends(rows)
    match = _pairs(ends)
    return [(of[key[:3]], key[1:], of[match[key][:3]], match[key][1:]) for key, line, _, _, typ in ends
            if typ == "start" and line[1] == "slur" and key in match]


def line_numbers(part: Part, taken: list[tuple[str, int, int, int]]) -> dict[tuple, str]:
    """{(holder, value, which end): number} for the ends whose number another line of the same kind uses at the
    same time, as after a copy. The slurs are numbered with those of Clefcore (slur_pairs). `taken` are Clefcore's own lines: (element, start, end, number)."""
    rows = _ends(items_of(part))
    match, at, out = _pairs(rows), {r[0]: r[3] for r in rows}, {}
    busy = [(tag, a, b, str(n)) for tag, a, b, n in taken]
    for key, line, _, start, typ in rows:
        _, tag, number, _ = line
        if typ != "start" or key not in match or not number or tag == "slur":
            continue
        end = at[match[key]]
        used = {n for t, a, b, n in busy if t == tag and a <= end and start <= b}
        if number in used and (free := next((str(n) for n in range(1, 17) if str(n) not in used), None)):
            inside = [r[0] for r in rows if r[4] == "continue" and r[1] == line and start <= r[3] <= end]
            number = free
            for x in (key, match[key], *inside):
                out.setdefault(x[1:], free)
        busy.append((tag, start, end, number))
    return out


# ---- after an edit ----------------------------------------------------------------------------------

def settle(before: Score, after: Score, pieces: bool = True, removed: bool = True, alone: Counter | None = None) -> tuple[Score, list[str]]:
    """The score after a change, with the kept elements that still make sense, and what went. `pieces`: notes may
    have been split; False: the music was taken over, once or more, as in an excerpt. `removed`: name also what went with
    its note. `alone`: the ends of lines that may be alone, besides those that were so before."""
    runs = _runs(before, after)
    if not any(_keeps(events, directions) for side in runs for _, events, directions in side):
        return after, []
    old, new = ([x for run in side for x in _items(*run)] for side in runs)
    if any(facts(x.value).ends for x in (*old, *new)):   # the other end of a line can be anywhere in the part
        runs = [[(p, p.events, p.directions) for p, _, _ in side] for side in runs]
        old, new = ([x for run in side for x in _items(*run)] for side in runs)
    why: dict[tuple, str] = {}                          # key -> reason; "": another piece of the note has it
    if pieces:
        known = {h.id for _, events, _ in runs[0] for e in events for h in e.heads}
        for p, events, _ in runs[1]:
            _split(p, events, known, why)
    edges = {b.start for b in after.bars} | {after.end}
    for x in new:
        if x.key not in why and (reason := _stale(x, edges)):
            why[x.key] = reason
    for x in new:
        if x.key not in why and x.event is not None and _lost_its_sign(x, why):
            why[x.key] = "its sign was removed"
    # the lines
    rows = _ends(old)
    match = _pairs(rows)
    free = set(_loose(rows, match))                     # alone in the file itself: they stay
    rows = _ends([x for x in new if x.key not in why])
    at = {r[0]: r[3] for r in rows}
    starts = {r[0] for r in rows if r[4] == "start"}
    match = _pairs(rows, {a: b for a, b in match.items() if a in at and b in at
                          and (at[a] <= at[b] if a in starts else at[b] <= at[a])})
    budget = Counter(key[2:] for key in free) + (alone or Counter())
    budget.subtract(key[2:] for key in free if key in at)

    def stays(key: tuple) -> bool:
        if key in free or not pieces and budget[key[2:]] > 0:
            return True
        budget[key[2:]] -= 1
        return budget[key[2:]] >= 0
    gone = {key for key in _loose(rows, match) if key in at and _type(key) != "continue" and not stays(key)}
    gone |= {key for key in _loose(rows, match, gone) if _type(key) == "continue" and not stays(key)}
    for key in gone:
        why[key[:3]] = "its other end is missing"
    # the names
    was, still = {x.key for x in old}, {x.key for x in new} - set(why)
    had, has = Counter((x.part, x.value) for x in old), Counter((part, value) for part, _, value in still)
    out = []
    for x in old:
        which = x.part, x.value
        if x.key not in still and has[which] < had[which]:
            had[which] -= 1
            if x.key in why or removed:
                place = "place" if x.event is None else "note" if x.event.heads else "rest"
                out.append(_say(before, x, why.get(x.key) or f"it was removed with its {place}"))
    out += [_say(after, x, f"not copied, {why[x.key]}") for x in new if why.get(x.key) and x.key not in was]
    return without(after, set(why)) if why else after, out


def _changed(a: tuple, b: tuple) -> tuple[tuple, tuple]:
    """The runs that differ between two versions of a list: an edit leaves the rest, on both sides, as the same objects.
    Whole pieces are compared at once, because every command of a batch does this on every note."""
    if a is b:
        return (), ()
    most, step = min(len(a), len(b)), 1024
    i = 0
    while i < most and a[i:i + step] == b[i:i + step]:
        i += step
    i = min(i, most)
    while i < most and a[i] is b[i]:
        i += 1
    m, n = len(a), len(b)
    while min(m, n) - step >= i and a[m - step:m] == b[n - step:n]:
        m, n = m - step, n - step
    while min(m, n) > i and a[m - 1] is b[n - 1]:
        m, n = m - 1, n - 1
    return a[i:m], b[i:n]


def _runs(before: Score, after: Score) -> list[list[tuple]]:
    """(part, events, directions) of every part that differs, before and after, with only what differs in it."""
    here = {p.id: p for p in after.parts} if before.bars == after.bars else {}
    old, new = [], {q.id: (q, q.events, q.directions) for q in after.parts}
    for p in before.parts:
        if (q := here.get(p.id)) is p:
            del new[p.id]
        elif q is None:
            old.append((p, p.events, p.directions))
        else:
            (events, now), (directions, now_directions) = _changed(p.events, q.events), _changed(p.directions, q.directions)
            old.append((p, events, directions))
            new[p.id] = q, now, now_directions
    return [old, list(new.values())]


def _type(key: tuple) -> str:
    return facts(key[2]).ends[key[3]][2]


def _split(part: Part, events: tuple[Event, ...], known: set[int] | range, why: dict) -> None:
    """Rule 3: a note that was there is tied to a new one with the same elements."""
    index, made = None, set()
    for e in events:
        for h in e.heads:
            if not h.tie or not h.kept or h.id not in known and h.id not in made:
                continue
            index = index or main_at(part)
            target = tie_target(index, e, h)
            t = next((x for x in target.heads if x.pitch.midi == h.pitch.midi), None) if target else None
            if t is None or t.id in known:
                continue
            made.add(t.id)
            for value in set(h.kept) & set(t.kept):
                f = facts(value)
                last = any(typ == "start" for _, _, typ in f.ends) or \
                    f.replaces and not set(SIGNS.get(f.name, ())) & set(e.marks)
                why[part.id, ("n", h.id if last else t.id), value] = ""


def _has_mark(e: Event, sign: str) -> bool:
    return bool(set(SIGNS.get(sign, ())) & set(e.marks))


def _stale(x: Item, edges: set[int]) -> str:
    f = facts(x.value)
    if f.of and x.head is not None and f.of != str(x.head.pitch.midi):
        return "it does not fit the new pitch"
    if f.of and x.direction is not None and f.of != x.direction.value:
        return "it does not fit the new chord"
    if x.direction is not None and x.value.startswith("<barline") and x.at not in edges:
        return "its bar line is gone"
    return "its sign was removed" if x.event is not None and f.replaces and not _has_mark(x.event, f.name) else ""


def _lost_its_sign(x: Item, why: dict) -> bool:
    """Whether the sign that an element goes after, such as the trill of an accidental mark, is no longer there."""
    sign = facts(x.value).after
    return bool(sign) and not _has_mark(x.event, sign) and not any(
        facts(v).name == sign and not facts(v).replaces and (x.part, ("n", h.id), v) not in why for h in x.event.heads for v in h.kept)


def _say(score: Score, x: Item, reason: str) -> str:
    bar = score.bars[score.bar_of(home(x.direction) if x.direction else x.at)]
    return f"{x.part}/b{bar.number}: {facts(x.value).name}: {reason}"


def without(score: Score, keys: set[tuple]) -> Score:
    """The score without some kept elements, each given as (part, holder, value)."""
    return score.derive(parts=tuple(_without(p, keys) if any(k[0] == p.id for k in keys) else p for p in score.parts))


def _without(p: Part, keys) -> Part:
    def rest(kind: str, x) -> tuple[str, ...]:
        return tuple(v for v in x.kept if (p.id, (kind, x.id), v) not in keys)
    events = tuple(replace(e, kept=rest("r", e), heads=tuple(replace(h, kept=rest("n", h)) if h.kept else h for h in e.heads))
                   if e.kept or any(h.kept for h in e.heads) else e for e in p.events)
    directions = tuple(replace(d, kept=rest("d", d)) if d.kept else d for d in p.directions
                       if d.kind != KEPT or (p.id, ("d", d.id), d.value) not in keys)
    return replace(p, events=events, directions=directions)


def one_piece(part: Part, first_new: int) -> Part:
    """Rule 3 for the notes that a reader split: the pieces have ids from `first_new` on."""
    why: dict[tuple, str] = {}
    _split(part, part.events, range(first_new), why)
    return _without(part, why) if why else part


# ---- in a project file ------------------------------------------------------------------------------

def to_json(part: Part, name, time) -> dict:
    """The kept elements of a part, apart from its music, so that a version that does not know them reads the rest.
    `name(letter, id)` writes an id and `time(ticks)` a time."""
    notes = {name(letter, x.id): list(x.kept) for letter, x in
             (*(("r", e) for e in part.events), *(("n", h) for e in part.events for h in e.heads), *(("d", d) for d in part.directions))
             if x.kept}
    places = [{"id": name("d", d.id), "staff": d.staff, "at": time(d.at), "xml": d.value} for d in part.directions if d.kind == KEPT]
    return {**({"notes": notes} if notes else {}), **({"places": places} if places else {})}


def with_notes(events, notes: dict[int, tuple[str, ...]]):
    """The events with the kept elements of their notes and rests, given by id."""
    return tuple(replace(e, kept=notes.get(e.id, ()) if not e.heads else (),
                         heads=tuple(replace(h, kept=notes[h.id]) if h.id in notes else h for h in e.heads))
                 if e.id in notes or any(h.id in notes for h in e.heads) else e for e in events)
