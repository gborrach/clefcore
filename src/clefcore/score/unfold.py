"""Repeats, voltas and jumps played out: the order in which the bars sound, and the score written
that way (for MIDI, alignment with a performance, or as an edit).

Conventions:
- a repeat plays its section as many times as its end bar line says (2 unless given);
- an end repeat with no start sign goes back to the bar after the previous end repeat or run of
  voltas, or to the first bar of the movement. The notation leaves
  this open (missing_starts names these places);
- on pass n of a section, the volta that holds n is played and the others are skipped; a bar line
  that closes a volta repeats while a later volta of the group is still to come;
- D.C. goes back to the first bar of its movement and D.S. to the segno, once; after that jump repeats are not
  taken again and only the last volta of each group is played;
- a D.S. or To Coda with a name goes to the segno or coda of that name, else to the nearest one: the segno
  before it, the coda after it;
- a bar after the jump is played as if there had been none: its repeats are taken, and so is a later jump;
- a D.C. in a movement without a Fine, as a trio, goes back to the movement before it that has one, as the minuet;
- "al Fine" stops at the bar marked Fine, where the next movement follows if there is one, and plain D.C. and D.S. do too when there is a Fine;
  "al Coda" goes from the bar marked To Coda to the coda, and so do plain D.C. and D.S. when there is a To
  Coda and no Fine. Fine and To Coda count only after the jump.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import replace

from .model import NOTE_SPANS, Bar, Event, Head, Part, Score, Volta, plain_tempos, sorted_events, span_order, tidy_keys, tidy_part
from .pitch import MusicError


def playing_order(score: Score) -> list[int]:
    """The bar indices in the order they are played."""
    return _playing_order(score)[0]


def missing_starts(score: Score) -> list[tuple[int, int]]:
    """The repeats that go back to a bar with no start sign, other than the first of the score or of a
    movement: (index of that bar, index of the bar with the end sign). A start sign added there leaves
    the playing order as it is; places where it would not, as in endings drawn wrong, are left out."""
    if not any(b.repeat_end for b in score.bars):
        return []
    found: dict[int, int] = {}
    order, _ = _playing_order(score, found)
    out = []
    for start, end in sorted(found.items()):
        signed = replace(score, bars=tuple(replace(b, repeat_start=True) if i == start else b
                                           for i, b in enumerate(score.bars)))
        if _playing_order(signed)[0] == order:
            out.append((start, end))
            score = signed
    return out


def _playing_order(score: Score, unmarked: dict[int, int] | None = None) -> tuple[list[int], list[int]]:
    """The bar indices in the order they are played, and for each the pass of its section: the
    first time a section plays is pass 1, the second pass 2, and so on. A bar after a repeat or a
    jump starts a fresh count at 1. `unmarked` receives the repeats with no start sign: {the bar they
    go back to: the bar with the end sign}."""
    bars = score.bars
    n = len(bars)
    voltas = sorted(score.voltas, key=lambda v: v.first)
    volta_at = {}
    for v in voltas:
        for i in range(v.first, v.last + 1):
            volta_at[i] = v
    later = {v.first: [w for w in voltas if w.first > v.last and _same_group(voltas, v, w)] for v in voltas}
    ends: dict[int, dict[str, str]] = {}          # bar index -> jump kinds at its end, with their names
    for j in score.jumps:
        if j.kind not in ("segno", "coda"):
            ends.setdefault(j.bar, {})[j.kind] = j.name
    to_coda = all(any(j.kind == k for j in score.jumps) for k in ("tocoda", "coda"))
    order: list[int] = []
    passes_out: list[int] = []
    i, start, passes, jumped, mode = 0, 0, 1, False, ""
    jumps_taken: set[int] = set()
    # Pair explicitly marked repeats in written order. A skipped first
    # ending may have contained the closing repeat, so playback state alone
    # cannot distinguish a subsequent section from an inner repeat.
    pending = []
    closes = {}
    for index, bar in enumerate(bars):
        if bar.repeat_start:
            pending.append(index)
        if bar.repeat_end and pending:
            closes[pending.pop()] = index
    enclosing = []
    active = False
    openings = {0, *(m.first for m in score.movements)}
    begins = sorted(openings)

    def movement(at: int) -> int:
        """The first bar of the movement of a bar."""
        return begins[bisect_right(begins, at) - 1]

    def da_capo(at: int, sign: str) -> int:
        """Where a D.C. at the end of a bar goes: to its movement, or to the last one before it that has the sign."""
        marked = {movement(k) for k, kinds in ends.items() if sign in kinds}
        own = movement(at)
        return own if own in marked else max((b for b in marked if b < own), default=own)

    def section_ends(v: Volta, index: int, done: int) -> bool:
        """Whether the run of voltas that v closes ends its section on pass `done`, because an end repeat
        with no start sign follows from `index`. The run must hold an end repeat of its own: the bar
        that repeats a volta drawn too short stands after it."""
        if later[v.first] or not any(bars[k].repeat_end for w in voltas if w is v or _same_group(voltas, w, v)
                                     for k in range(w.first, w.last + 1)):
            return False
        for k in range(index, n):
            w = volta_at.get(k)
            if bars[k].repeat_start or (w is not None and w.first == k and done in w.numbers):
                return False
            if bars[k].repeat_end:
                return True
        return False

    limit = 64 * max(n, 1)
    while i < n:
        if len(order) > limit:
            raise MusicError("the repeats and jumps do not come to an end")
        if i in openings and start < i:               # a movement begins: nothing goes back before it
            start, passes, active = i, 1, False
            enclosing.clear()
        if jumped and (not mode or i in openings) and i > max(jumps_taken):       # past the jump
            jumped, mode = False, ""
            start, passes, active = i, 1, False
        v = volta_at.get(i)
        if v is not None and i == v.first:
            wanted = (not later[v.first]) if jumped else passes in v.numbers
            if not wanted:
                i = v.last + 1
                if not jumped and passes > max(v.numbers) and section_ends(v, i, passes):
                    start, passes, active = (*enclosing.pop(), True) if enclosing else (i, 1, False)
                continue
        if bars[i].repeat_start and (i != start or not active):
            if active and closes.get(start, -1) > i:
                enclosing.append((start, passes))
            start, passes, active = i, 1, True
        order.append(i)
        passes_out.append(passes)
        kinds = ends.get(i, {})
        if jumped and "fine" in kinds and mode == "fine":
            following = next((b for b in begins if b > max(jumps_taken)), None)
            if following is None:
                break
            i = following
            continue
        if jumped and "tocoda" in kinds and mode == "coda":
            to = jump_target(score, "coda", kinds["tocoda"], i)
            if to is None:
                raise MusicError(f"To Coda at bar {bars[i].number} has no coda to go to")
            i = to
            mode = ""
            continue
        times = bars[i].repeat_end
        if v is not None and times and later[v.first]:
            times = max(times, max(v.numbers) + 1)
        if times and not jumped and passes < times:
            if unmarked is not None and not bars[start].repeat_start and start not in openings:
                unmarked[start] = i
            passes += 1
            i = start
            continue
        if times or (v is not None and i == v.last and not jumped and section_ends(v, i + 1, passes)):
            if enclosing:
                start, passes = enclosing.pop()
                active = True
            else:
                start, passes, active = i + 1, 1, False
        jump = next((k for k in kinds if k.startswith(("dc", "ds"))), None)
        if jump and not jumped and i not in jumps_taken:
            jumped = True
            jumps_taken.add(i)
            fine = any("fine" in k and movement(b) <= movement(i) for b, k in ends.items())
            mode = "coda" if jump.endswith("coda") else "fine" if jump.endswith("fine") or fine else "coda" if to_coda else ""
            if jump.startswith("ds"):
                to = jump_target(score, "segno", kinds[jump], i)
                if to is None:
                    raise MusicError(f"D.S. at bar {bars[i].number} has no segno to go back to")
                i = to
            else:
                i = da_capo(i, "tocoda" if mode == "coda" else "fine")
            start, passes, active = i, 1, False
            enclosing.clear()
            continue
        i += 1
    return order, passes_out


def jump_target(score: Score, kind: str, name: str, at: int) -> int | None:
    """The bar of the segno or coda that a jump at the end of bar `at` goes to: the one with its name, or the nearest."""
    signs = [j for j in score.jumps if j.kind == kind]
    found = sorted(j.bar for j in [j for j in signs if name and j.name == name] or signs)
    if kind == "segno":
        return next((b for b in reversed(found) if b <= at), found[0] if found else None)
    return next((b for b in found if b > at), found[-1] if found else None)


def _same_group(voltas: list[Volta], v: Volta, w: Volta) -> bool:
    """Whether w follows v in one run of endings (each starts where the previous one ends)."""
    k = voltas.index(v)
    for a, b in zip(voltas[k:], voltas[k + 1:]):
        if b.first != a.last + 1:
            return False
        if b is w:
            return True
    return False


def unfold(score: Score, sources: dict[int, int] | None = None) -> tuple[Score, list[int]]:
    """The score with its repeats, voltas and jumps written out, and for each of its bars the
    index of the bar it comes from. Notes get new ids; a tie or a span that the new order cuts
    is left out. Each pass sings the verse that matches it: the first pass the first verse, the
    second pass the second, and so on, falling back to the last verse at or before the pass when
    a verse is missing. `sources`, when given, receives the id of the written note head of each
    new one."""
    order, passes_out = _playing_order(score)
    if order == list(range(len(score.bars))) and not score.voltas and not score.jumps \
            and not any(b.repeat_start or b.repeat_end for b in score.bars):
        return score, order
    from .change import fix_ties
    from .kept import home, settle
    bars, starts, t = [], [], 0
    for k, i in enumerate(order):
        b = score.bars[i]
        last = k == len(order) - 1
        bars.append(Bar(k + 1, t, b.length, "final" if last else "regular" if b.barline == "final" else b.barline,
                        False, 0, True, b.system_break, b.page_break))
        starts.append(t)
        t += b.length
    segments = []                                  # runs of bars played one after the other
    for k, i in enumerate(order):
        if segments and order[k - 1] == i - 1:
            segments[-1][1] = k
        else:
            segments.append([k, k])
    meters, keys, rehearsal = [], [], []
    printed_meters, printed_keys = dict(score.meters), dict(score.keys)
    for k, i in enumerate(order):
        m, key = score.meter_at(i), score.key_at(i)
        if not meters or meters[-1][1] != m or m.forced and i in printed_meters:
            meters.append((k, replace(m, forced=m.forced and i in printed_meters)))
        if not keys or keys[-1][1] != key or key.forced and i in printed_keys:
            keys.append((k, replace(key, forced=key.forced and i in printed_keys)))
        rehearsal += [(k, text) for j, text in score.rehearsal if j == i]
    shift = [starts[k] - score.bars[i].start for k, i in enumerate(order)]
    tempos = []
    for k, i in enumerate(order):
        b = score.bars[i]
        tempos += [replace(x, at=x.at + shift[k]) for x in score.tempos if b.start <= x.at < b.end]
    tempos = plain_tempos(tempos)
    counter = [score.next_id]

    def new_id() -> int:
        counter[0] += 1
        return counter[0] - 1

    parts = []
    for p in score.parts:
        by_bar = score.bar_events(p.id)
        events: list[Event] = []
        changes = []
        own_keys = []
        transpositions, sounds = [], []
        clefs: list[tuple[int, int, str]] = []
        for k, i in enumerate(order):
            b = score.bars[i]
            if p.keys:
                own = p.own_key(i)
                own_keys.append((k, replace(own, forced=own.forced and i in dict(p.keys)) if own else None))
            if p.transpositions:
                inside = {at for at, _ in (*p.changes, *p.transpositions) if b.start < at < b.end}
                transpositions += [(at + shift[k], p.transposition_at(at)) for at in (b.start, *sorted(inside))]
            if p.sounds:
                inside = {at for at, _ in (*p.changes, *p.sounds) if b.start < at < b.end}
                sounds += [(at + shift[k], p.sound_at(at)) for at in (b.start, *sorted(inside))]
            if p.changes:
                inst = p.instrument_at(b.start)
                if inst != (changes[-1][1] if changes else p.instrument):
                    changes.append((starts[k], inst))
                changes.extend((at + shift[k], name) for at, name in p.changes if b.start < at < b.end)
            cut = k + 1 == len(order) or order[k + 1] != i + 1
            for e in by_bar[i]:
                eid = new_id()
                heads = tuple(Head(new_id(), *_head_rest(h)) for h in e.heads)
                if sources is not None:
                    sources.update((new.id, h.id) for new, h in zip(heads, e.heads))
                # A matching pitch after a jump need not be the original
                # destination. Only retain ties that follow the written order, and
                # those into a note that says it receives one, as in a second ending.
                if cut and e.end == b.end and any(h.tie for h in heads):
                    receive = _receivers(by_bar[order[k + 1]], score.bars[order[k + 1]].start) if k + 1 < len(order) else {}
                    heads = tuple(_tied_to(h, e, receive.get(h.pitch.midi)) for h in heads)
                if k and any(h.tie_stop for h in heads):
                    heads = tuple(replace(h, tie_stop=False) for h in heads)
                events.append(replace(e, id=eid, onset=e.onset + shift[k], heads=heads,
                                      lyrics=_verse_for_pass(e, passes_out[k])))
            for s in range(1, p.staves + 1):
                clef = p.clef_at(s, b.start)                  # the clef in force where the bar starts
                if k == 0 or _clef_before(p, clefs, s) != clef:
                    clefs.append((starts[k], s, clef))
            clefs += [(a + shift[k], s, c) for a, s, c in p.clefs if b.start < a < b.end]
        spans, directions, tuplets = [], [], []
        for first, last in segments:
            lo, hi = score.bars[order[first]].start, score.bars[order[last]].end
            d = shift[first]
            for x in p.spans:
                if lo <= x.start < hi and x.end <= hi and not (x.end == hi and x.kind in NOTE_SPANS):
                    spans.append(replace(x, id=new_id(), start=x.start + d, end=x.end + d))
            for x in p.directions:
                if lo <= home(x) < hi or x.at == hi == score.end:
                    directions.append(replace(x, id=new_id(), at=x.at + d))
            for x in p.tuplets:
                if lo <= x.start < hi and x.end <= hi:
                    tuplets.append(replace(x, id=new_id(), start=x.start + d, end=x.end + d))
        parts.append(tidy_part(replace(p, clefs=tuple(clefs), events=sorted_events(events), repeats=(),
                          spans=tuple(sorted(spans, key=span_order)),
                          directions=tuple(sorted(directions, key=lambda x: (x.at, x.staff, x.id))),
                          tuplets=tuple(sorted(tuplets, key=lambda x: (x.start, x.staff, x.voice))), changes=tuple(changes),
                          keys=tidy_keys(own_keys), transpositions=tuple(transpositions), sounds=tuple(sounds))))
    out = Score(score.meta, tuple(parts), tuple(bars), tuple(meters), tuple(keys),
                tuple(sorted(tempos, key=lambda x: x.at)), tuple(rehearsal), counter[0], score.groups, (), (),
                score.tpq, movements=tuple(replace(m, first=order.index(m.first)) for m in score.movements if m.first in order), concert=score.concert)
    done = settle(score, fix_ties(out), pieces=False)[0]
    first = {i: starts[k] for k, i in reversed(list(enumerate(order)))}
    done.__dict__["returns"] = tuple((starts[a], first[order[a]]) for a, _ in segments if first[order[a]] < starts[a])
    return done, order


def _verse_for_pass(e: Event, pass_n: int) -> tuple:
    """The lyric this pass sings: the verse matching the pass, or the last verse at or before it
    when that verse is missing. A note with no verse at or before the pass keeps no lyric, so a
    melisma line and its syllable boundaries stay with the verse that was chosen."""
    if not e.lyrics:
        return ()
    chosen = next((x for x in e.lyrics if x.verse == pass_n), None)
    if chosen is None:
        earlier = [x for x in e.lyrics if x.verse <= pass_n]
        chosen = max(earlier, key=lambda x: x.verse) if earlier else None
    return (chosen,) if chosen is not None else ()


def _receivers(events, start) -> dict[int, tuple[int, int]]:
    """The notes at the start of a bar that receive a tie over a repeat or a jump: MIDI key -> (staff, voice)."""
    return {h.pitch.midi: (e.staff, e.voice) for e in events if e.onset == start and not e.grace for h in e.heads if h.tie_stop}


def _tied_to(h: Head, e: Event, lane: tuple[int, int] | None) -> Head:
    if not h.tie or lane is None:
        return replace(h, tie=False, tie_staff=0, tie_voice=0)
    return replace(h, tie_staff=lane[0] if lane[0] != e.staff else 0, tie_voice=lane[1] if lane[1] != e.voice else 0)


def _head_rest(h: Head) -> tuple:
    """A head's fields after its id."""
    return (h.pitch, h.tie, h.tie_staff, h.tie_voice, h.courtesy, h.notehead, h.fingering, h.velocity, h.tie_stop, h.tie_open, h.look, h.kept)


def _clef_before(part: Part, clefs: list, staff: int):
    """The clef in force on a staff at the end of what is written so far."""
    found = None
    for _, s, c in clefs:
        if s == staff:
            found = c
    return found
