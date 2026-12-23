"""clefcore/2: the score's structure as JSON and its
music as one cleftext line per bar and lane, lossless.

    b1 R1: 1 E4 1/16 #e001601; 1+1/16 E5 1/16; 1+1/8 D4 1/16; ...

An item is `BEAT CONTENT LENGTH [marks] [!flags] [#id]`, as `clefcore write` reads it, plus:
- ids: an event's id (`#e…`, `#r…` for a rest) and a head's (`C4@n…`) are written only when they do
  not follow the previous id of the line; the first ids of a line are always written, so every
  line reads on its own. A part whose notes were numbered before their event (by import) says
  `"ids": "event-last"`;
- `!whole` (a note that fills its bar), `!hidden`, and `!lyric:VERSE:SYLLABIC[:extend]:"text"`, the
  text as a JSON string without spaces or semicolons.

clefcore/1 stays the format of score.json and defines the hash; clefcore/2 is the format of history
chunks (patches replace lines) and of `.cleft` files.
"""
from __future__ import annotations

import json
import re
from dataclasses import replace
from fractions import Fraction
from functools import lru_cache

from ..score.model import (NOTEHEADS, event_id, ordered_marks, Event, Head, Lyric, Part, Score, _f, _q, _t, document, from_dict,
                           kept_notes, id_number, id_text, needed_tpq, rescale, sorted_events)
from ..score.pitch import ACC_PATTERN, DRUM_PATTERN, MusicError, parse_pitch_cached
from ..score.text import COURTESY, GRACE_PREFIX, GRACE_TEXT, MARK_SHORT, decor_text, format_whole, parse_whole

Q = Fraction
FORMAT = "clefcore/2"
SHORT_MARK = {v: k for k, v in MARK_SHORT.items()}
_HEAD = re.compile(rf"^([A-G](?:{ACC_PATTERN}|x)?-?\d+|{DRUM_PATTERN})(\?\??|!)?(?:/([a-z-]+))?(?:\^([0-5]))?(?:=(\d{{1,3}}))?"
                   r"(~(?:[RL1-9][1-4])?)?(?:@([a-z]\d+))?$")


# ---- small cached conversions ----------------------------------------------------------------

@lru_cache(maxsize=4096)
def _whole(q: Q) -> str:
    return format_whole(q)


@lru_cache(maxsize=4096)
def _parse_whole(text: str) -> Q:
    return parse_whole(text)


@lru_cache(maxsize=1 << 14)
def _beat(offset: Q, unit: Q, shift: Q) -> str:
    printed = offset + shift
    beat = int(printed // unit) + 1
    rest = printed - (beat - 1) * unit
    if not rest:
        return str(beat)
    x = rest / 4
    return f"{beat}+{x.numerator}/{x.denominator}" if x.denominator != 1 else f"{beat}+{x.numerator}"


@lru_cache(maxsize=1 << 14)
def _offset(text: str, unit: Q, shift: Q) -> Q:
    b, _, frac = text.partition("+")
    return (int(b) - 1) * unit + (Q(frac) * 4 if frac else Q(0)) - shift


def _bar_frame(score: Score, index: int) -> tuple[Q, Q, int]:
    """(beat unit, pickup shift) of a bar in quarters, as cleftext counts beats, and the ticks per
    quarter of the score."""
    meter = score.meter_at(index)
    bar = score.bars[index]
    length = Q(bar.length, score.tpq)
    shift = meter.length - length if index == 0 and not meter.free and length < meter.length else Q(0)
    return meter.beat, shift, score.tpq


def _lane(part: Part, staff: int, voice: int) -> str:
    return (("R" if staff == 1 else "L") if part.keyboard else str(staff)) + str(voice)


def _tie(part: Part, e: Event, h: Head) -> str:
    if not h.tie:
        return ""
    if not (h.tie_staff or h.tie_voice):
        return "~"
    staff, voice = h.tie_lane(e)
    return "~" + _lane(part, staff, voice)


class _Ids:
    """The previous id of a line; ids that follow it are left out."""
    __slots__ = ("last",)

    def __init__(self) -> None:
        self.last: int | None = None

    def put(self, number: int, prefix: str) -> str:
        implicit = self.last is not None and number == self.last + 1
        self.last = number
        return "" if implicit else id_text(prefix, number)

    def get(self, written: str, prefix: str) -> int:
        if written:
            self.last = id_number(written)
            return self.last
        if self.last is None:
            raise MusicError("an id is missing at the start of a line")
        self.last += 1
        return self.last


def _event_last(part: Part) -> bool:
    """Whether most notes of the part were numbered after their heads (as the MusicXML reader does)."""
    before = after = 0
    for e in part.events:
        if e.heads:
            if e.id > e.heads[-1].id:
                after += 1
            else:
                before += 1
    return after > before


# ---- writing ---------------------------------------------------------------------------------

def _item(part: Part, e: Event, bar_start: int, frame: tuple, ids: _Ids, event_last: bool) -> str:
    unit, shift, tpq = frame
    beat = _beat(Q(e.onset - bar_start, tpq), unit, shift)
    if e.is_rest:
        eid = ids.put(e.id, "r")
        content = "R" if e.whole_bar else "r"
    else:
        if event_last:
            hids = [ids.put(h.id, "n") for h in e.heads]
            eid = ids.put(e.id, "e")
        else:
            eid = ids.put(e.id, "e")
            hids = [ids.put(h.id, "n") for h in e.heads]
        heads = "+".join(h.pitch.name + decor_text(h) + _tie(part, e, h) + (f"@{hid}" if hid else "")
                         for h, hid in zip(e.heads, hids))
        content = GRACE_TEXT.get(e.grace, "") + heads
    out = [beat, content, _whole(Q(e.display if e.grace else e.duration, tpq))]
    out += [MARK_SHORT.get(m, m) for m in e.marks]
    if e.whole_bar and not e.is_rest:
        out.append("!whole")
    if e.hidden:
        out.append("!hidden")
    for i, h in enumerate(e.heads, 1):
        if h.tie_stop:
            out.append(f"!tie-stop:{i}")
        if h.tie_open:
            out.append(f"!tie-open:{i}")
    for x in e.lyrics:
        text = json.dumps(x.text, ensure_ascii=False).replace(" ", "\\u0020").replace(";", "\\u003b")
        out.append(f"!lyric:{x.verse}:{x.syllabic}{':extend' if x.extend else ''}:{text}")
    if eid:
        out.append("#" + eid)
    return " ".join(out)


def _groups(score: Score, part: Part):
    """(bar index, staff, voice, events) runs, in the order of the part's events."""
    bars = score.bars
    out, current, run, bi = [], None, [], 0
    for e in part.events:                    # sorted by staff, voice, onset
        if not (bars[bi].start <= e.onset < bars[bi].end):
            bi = score.bar_of(e.onset)
        key = (bi, e.staff, e.voice)
        if key != current:
            if run:
                out.append((*current, run))
            current, run = key, []
        run.append(e)
    if run:
        out.append((*current, run))
    return out


def _group_key(score: Score, bi: int, staff: int, voice: int, run: list, event_last: bool) -> tuple:
    bar = score.bars[bi]
    return (bar.number, bar.start, bar.length, score.meter_at(bi), event_last, staff, voice, tuple(map(id, run)))


def _lines(score: Score, part: Part, event_last: bool, reuse: dict) -> list[str]:
    lines = []
    for bi, staff, voice, run in _groups(score, part):
        found = reuse.get(_group_key(score, bi, staff, voice, run, event_last)) if reuse else None
        if found is None:
            ids, bar, frame = _Ids(), score.bars[bi], _bar_frame(score, bi)
            found = f"b{bar.number} {_lane(part, staff, voice)}: " + "; ".join(
                _item(part, e, bar.start, frame, ids, event_last) for e in run)
        lines.append(found)
    return lines


def _reusable(score: Score, doc: dict) -> dict:
    """Lines of a score's clefcore/2 document by the identity of their events, for reuse by a
    later score that shares them. The score must be alive while the result is used (ids)."""
    out = {}
    for part, pd in zip(score.parts, doc["parts"]):
        groups = _groups(score, part)
        if len(groups) != len(pd["music"]):
            return {}
        event_last = pd.get("ids") == "event-last"
        for (bi, staff, voice, run), line in zip(groups, pd["music"]):
            if not line.startswith(f"b{score.bars[bi].number} {_lane(part, staff, voice)}: "):
                return {}                                # a document that `invert` or `merge` of 0.3.0a1 wrote bar by bar
            out[_group_key(score, bi, staff, voice, run, event_last)] = line
    return out


def to_document(score: Score, previous: Score | None = None, previous_doc: dict | None = None) -> dict:
    """The score as a new clefcore/2 document. With the previous score and its document, the
    lines of bars whose events are the same objects are reused instead of written again."""
    reuse = _reusable(previous, previous_doc) if previous is not None and previous_doc is not None else {}
    doc = dict(document(score))
    runs: list[list] = []
    marks: dict[str, dict] = {}
    for b in score.bars:
        length = _t(b.length, score.tpq)
        if runs and runs[-1][1] == length:
            runs[-1][0] += 1
        else:
            runs.append([1, length])
        x = {k: v for k, v in (("barline", b.barline if b.barline != "regular" else None),
                               ("repeat_start", b.repeat_start or None), ("repeat_end", b.repeat_end or None),
                               ("counted", False if not b.counted else None),
                               ("system_break", b.system_break or None),
                               ("page_break", b.page_break or None)) if v is not None}
        if x:
            marks[str(b.number)] = x
    numbers = [b.number for b in score.bars]
    first = numbers[0] if numbers else 1
    bars: dict = {"first": first, "lengths": runs}
    if numbers != list(range(first, first + len(numbers))):
        bars["numbers"] = numbers
    if score.bars and score.bars[0].start != 0:
        bars["start"] = _t(score.bars[0].start, score.tpq)
    if marks:
        bars["marks"] = marks
    doc["bars"] = bars
    doc["format"] = FORMAT
    parts = []
    for part, pd in zip(score.parts, doc["parts"]):
        event_last = _event_last(part)
        pd = {k: v for k, v in pd.items() if k != "events"}
        if event_last:
            pd["ids"] = "event-last"
        pd["music"] = _lines(score, part, event_last, reuse)
        look = {**{event_id(e): dict(e.look) for e in part.events if e.look},
                **{id_text("n", h.id): dict(h.look) for e in part.events for h in e.heads if h.look}}
        if look:                                  # beside the music, so that a version that does not know it reads the rest
            pd["look"] = look
        parts.append(pd)
    doc["parts"] = parts
    return doc


def dumps(doc: dict) -> str:
    """A clefcore/2 document as text: indented JSON, one music line per text line."""
    return json.dumps(doc, sort_keys=True, ensure_ascii=False, indent=1) + "\n"


# ---- reading ---------------------------------------------------------------------------------

def from_document(doc: dict, as_written: bool = False) -> Score:
    """A score from a clefcore/2 document. `as_written` leaves the events in the order of the lines, for the hash of a version
    that `invert` or `merge` of 0.3.0a1 stored bar by bar."""
    if doc.get("format") != FORMAT:
        raise MusicError(f"not a {FORMAT} document ({doc.get('format')!r})")
    try:
        return _read(doc, as_written)
    except (KeyError, IndexError, ValueError, TypeError, AttributeError) as exc:
        raise MusicError(f"damaged {FORMAT} document: {exc}") from None


def _read(doc: dict, as_written: bool = False) -> Score:
    spec = doc["bars"]
    bars, start = [], _f(spec.get("start", "0"))           # quarters, as written
    numbers = iter(spec["numbers"]) if "numbers" in spec else None
    n = spec["first"]
    marks = spec.get("marks", {})
    for count, length in spec["lengths"]:
        for _ in range(count):
            number = next(numbers) if numbers else n
            bars.append({"number": number, "start": _q(start), "length": length, **marks.get(str(number), {})})
            start += _f(length)
            n += 1
    skeleton = from_dict({**doc, "format": "clefcore/1", "bars": bars,
                          "parts": [{**{k: v for k, v in pd.items() if k not in ("music", "ids")}, "events": []}
                                    for pd in doc["parts"]]})
    by_number = {b.number: i for i, b in enumerate(skeleton.bars)}
    parts = []                                    # events read with times in quarters (Fractions)
    for part, pd in zip(skeleton.parts, doc["parts"]):
        event_last = pd.get("ids") == "event-last"
        lanes = {_lane(part, s, v): (s, v) for s in range(1, part.staves + 1) for v in range(1, 5)}
        events = []
        for line in pd["music"]:
            head, body = line.split(": ", 1)
            number, lane = head.split(" ")
            bi = by_number[int(number[1:])]
            staff, voice = lanes[lane]
            bar = skeleton.bars[bi]
            frame = _bar_frame(skeleton, bi)
            ids = _Ids()
            for item in body.split("; "):
                events.append(_parse_item(part, lanes, skeleton.quarters(bar.start), frame, staff, voice, item, ids,
                                          event_last))
        if "look" in pd:
            chosen = {id_number(k): tuple(sorted(v.items())) for k, v in pd["look"].items()}
            events = [replace(e, look=chosen.get(e.id, ()), heads=tuple(replace(h, look=chosen.get(h.id, ())) for h in e.heads))
                      for e in events]
        parts.append((part, kept_notes(tuple(events), pd)))
    # one resolution for the skeleton's times and the events' times; then every time as ticks
    times = {x for _, events in parts for e in events for x in (e.onset, e.duration, e.display) if x is not None}
    tpq = needed_tpq(skeleton.tpq, times)
    skeleton = rescale(skeleton, tpq // skeleton.tpq)
    ticks = {x: int(x * tpq) for x in times}
    out = []
    for (_, events), part in zip(parts, skeleton.parts):
        out.append(replace(part, events=(tuple if as_written else sorted_events)(
            replace(e, onset=ticks[e.onset], duration=ticks[e.duration],
                    display=None if e.display is None else ticks[e.display]) for e in events)))
    return replace(skeleton, parts=tuple(out))


def _parse_item(part, lanes, bar_start, frame, staff, voice, item, ids, event_last) -> Event:
    """An event with its times in quarters (bar_start in quarters); _read converts them to ticks."""
    tokens = item.split(" ")
    eid = tokens.pop()[1:] if tokens[-1].startswith("#") else ""
    whole = hidden = False
    lyrics = []
    tie_stops, tie_opens = set(), set()
    while tokens[-1].startswith("!"):
        flag = tokens.pop()[1:]
        if flag == "whole":
            whole = True
        elif flag == "hidden":
            hidden = True
        elif flag.startswith("tie-stop:"):
            tie_stops.add(int(flag.split(":")[1]))
        elif flag.startswith("tie-open:"):
            tie_opens.add(int(flag.split(":")[1]))
        elif flag.startswith("lyric:"):
            _, verse, syllabic, rest = flag.split(":", 3)
            extend = rest.startswith("extend:")
            text = json.loads(rest[7:] if extend else rest)
            lyrics.insert(0, Lyric(int(verse), text, syllabic, extend))
        else:
            raise ValueError(f"unknown flag !{flag}")
    marks = []
    while len(tokens) > 3:
        marks.insert(0, SHORT_MARK.get(tokens[-1], tokens[-1]))
        tokens.pop()
    marks = list(ordered_marks(marks))
    beat, content, length = tokens
    onset = bar_start + _offset(beat, frame[0], frame[1])
    q = _parse_whole(length)
    if content in ("r", "R"):
        if tie_stops or tie_opens:
            raise ValueError("tie endpoint on a rest")
        return Event(ids.get(eid, "r"), staff, voice, onset, q, (), tuple(marks), whole_bar=content == "R",
                     hidden=hidden)
    grace = ""
    if content[0] in GRACE_PREFIX and _HEAD.match(content.split("+")[0]) is None:
        grace, content = GRACE_PREFIX[content[0]], content[1:]
    if not event_last:
        event_id = ids.get(eid, "e")
    heads = []
    for i, text in enumerate(content.split("+"), 1):
        m = _HEAD.match(text)
        if m is None:
            raise ValueError(f"bad note {text!r}")
        tie = m.group(6)
        tie_staff = tie_voice = 0
        if tie and len(tie) > 1:
            s, v = lanes[tie[1:]]
            tie_staff, tie_voice = (s if s != staff else 0), (v if v != voice else 0)
        courtesy = COURTESY[m.group(2) or ""]
        if m.group(3) and m.group(3) not in NOTEHEADS:
            raise ValueError(f"unknown notehead {m.group(3)!r}")
        velocity = int(m.group(5) or 0)
        if not 0 <= velocity <= 127 or m.group(5) == "0":
            raise ValueError(f"bad velocity in {text!r}: use 1 to 127")
        heads.append(Head(ids.get(m.group(7) or "", "n"), parse_pitch_cached(m.group(1)), bool(tie),
                          tie_staff, tie_voice, courtesy, m.group(3) or "", m.group(4) or "", velocity, i in tie_stops, i in tie_opens))
    if not (tie_stops | tie_opens) <= set(range(1, len(heads) + 1)):
        raise ValueError("tie endpoint names an absent chord head")
    if event_last:
        event_id = ids.get(eid, "e")
    return Event(event_id, staff, voice, onset, Q(0) if grace else q, tuple(heads), tuple(marks), grace,
                 q if grace else None, whole, hidden, tuple(lyrics))


def loads(text: str) -> Score:
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as exc:
        raise MusicError(f"not a {FORMAT} file: {exc}") from None
    if not isinstance(doc, dict):
        raise MusicError(f"not a {FORMAT} file")
    return from_document(doc)
