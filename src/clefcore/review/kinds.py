"""What `compare` and `diff` look at: the same words for both, which are those of `view` with `notes` and `all`.

`diff` prints voices as bar text and signs as edit commands. `changed_voices` and `changed_lines` tell which of them differ in the kinds that
were asked for, and which kinds differ besides.
"""
from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import replace
from fractions import Fraction

from ..editing.cleftext import lane_events
from ..editing.compact import _bar
from ..score.look import EVENT_LOOK, HEAD_LOOK, MARK_LOOK, ORNAMENT_ACCIDENTALS, is_side
from ..score.model import Event, Score
from ..score.pitch import MusicError

KINDS = ("notes", "notation", "playback", "graphics", "all")          # notes are always looked at
NOTATION = "notation: signs and texts"
PLAYBACK = "playback: programs, volume, pan and velocities"
GRAPHICS = "graphics: stems, sides, beams, colours, fonts, hidden rests, line breaks and bar numbers"
WRITING = "writing: voices, staves, rests and tied values of the same notes"
_LOOKS = {name for known in (EVENT_LOOK, HEAD_LOOK, MARK_LOOK) for name in known if not is_side(name) and name not in ORNAMENT_ACCIDENTALS}
_LOOKS |= {"place", "beam", "written-key", "concert-pitch"}
_VELOCITY = re.compile(r"=(\d+)$| --velocity (\d+)$")
Facets = dict[str, object]              # what a line or a voice says of each kind
_SILENT: Facets = {"notes": "", "notation": [], "playback": [], "graphics": []}


def kinds_of(text: str) -> tuple[str, ...]:
    """The kinds of a list with commas, such as "notation,graphics"; "all" gives every one, itself included."""
    kinds = tuple(dict.fromkeys(k.strip() for k in text.split(",")))
    for kind in kinds:
        if kind not in KINDS:
            raise MusicError(f"no kind of difference {kind!r}; use {', '.join(KINDS)}, or several joined by commas")
    return KINDS if "all" in kinds else tuple(dict.fromkeys(("notes", *kinds)))


def _line_facets(line: str) -> Facets:
    """What a line of `show_marks` or `show_settings` says of each kind."""
    verb, _, rest = line.partition(" ")
    if verb in ("meter", "key") or verb == "bar" and " length " in line:
        return {"notes": line}
    if verb in _LOOKS or verb == "bar" and rest.split()[1:2] in (["count"], ["system-break"], ["page-break"]):
        return {"graphics": line}
    if verb == "sound":
        return {"playback": line}
    if verb == "tempo":                         # written and heard
        return {"notation": line, "playback": line}
    if verb == "dyn" and _VELOCITY.search(line):
        return {"notation": _VELOCITY.sub("", line), "playback": line}
    return {"notation": line}


def plain_text(score: Score, index: int, events: list[Event], keyboard: bool) -> str:
    """The bar text of a voice with nothing but notes, rests and ties. A rest that is not printed is a rest."""
    plain = [replace(e, marks=(), hidden=False, heads=tuple(replace(h, velocity=0, courtesy="", notehead="", fingering="") for h in e.heads))
             for e in events if not e.grace and "cue" not in e.marks]
    return _bar(score, index, plain, False, keyboard)


def _voice_facets(score: Score, index: int, events: list[Event], keyboard: bool) -> Facets:
    """What a voice of a bar says of each kind: its notes, the signs that bar text holds, the velocities, and the rests that are not printed."""
    start = score.bars[index].start

    def at(e: Event) -> Fraction:
        return score.quarters(e.onset - start)
    signs: list[tuple] = [(at(e), e.marks) for e in events if e.marks]
    signs += [(at(e), e.grace, score.quarters(e.display or 0), [h.pitch.name for h in e.heads]) for e in events if e.grace or "cue" in e.marks]
    signs += [(at(e), k, h.courtesy, h.notehead, h.fingering) for e in events for k, h in enumerate(e.heads) if h.courtesy or h.notehead or h.fingering]
    return {"notes": plain_text(score, index, events, keyboard), "notation": signs,
            "playback": [(at(e), k, h.velocity) for e in events for k, h in enumerate(e.heads) if h.velocity],
            "graphics": [at(e) for e in events if e.hidden]}


def changed_lines(before: Collection[str], after: Collection[str], kinds: Collection[str]) -> tuple[list[str], list[str], set[str]]:
    """The lines that only the later score has, and those that only the earlier one has, in the kinds asked for; and every kind that differs."""
    removed, added = sorted(set(before) - set(after)), sorted(set(after) - set(before))
    sides = [[(line, _line_facets(line)) for line in lines] for lines in (added, removed)]
    said = [{facet for _, facets in side for facet in facets.items()} for side in sides]
    shown, differing = [], set()
    for side, others in zip(sides, reversed(said)):
        kept = []
        for line, facets in side:
            new = {kind for kind, text in facets.items() if (kind, text) not in others}
            if new & set(kinds):
                kept.append(line)
            if not line.startswith("tempo "):
                differing |= new
            elif not new & set(kinds):          # one of its two kinds is enough to show a tempo, and to name it
                differing.add("notation")
        shown.append(kept)
    return shown[0], shown[1], differing


def changed_voices(a: Score, b: Score, keys: Collection[tuple[int, str, int, int]], kinds: Collection[str]) -> tuple[set, set[str]]:
    """Of the voices whose bar text differs, by (number of the bar, part, staff, voice), those that differ in the kinds asked for; and
    every kind that differs."""
    sides = []
    for score in (a, b):
        wanted, found = {key[:2] for key in keys}, {}
        for index, bar in enumerate(score.bars):
            for p in score.parts:
                if (bar.number, p.id) in wanted:
                    for lane, events in lane_events(score, p, index):
                        if (key := (bar.number, p.id, *lane)) in keys:
                            found[key] = _voice_facets(score, index, events, p.keyboard)
        sides.append(found)
    shown, differing = set(), set()
    for key in keys:
        x, y = (side.get(key, _SILENT) for side in sides)
        new = {kind for kind in _SILENT if x[kind] != y[kind]}
        differing |= new
        if new & set(kinds):
            shown.add(key)
    return shown, differing


def besides(differing: Collection[str], kinds: Collection[str]) -> list[str]:
    """The kinds that differ and were not asked for, in words."""
    return [text for kind, text in (("notation", NOTATION), ("playback", PLAYBACK), ("graphics", GRAPHICS)) if kind in differing and kind not in kinds]
