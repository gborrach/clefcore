"""The information of a score by kind, computed from the one score a project keeps:

- notation: what is written, also when it is not printed, at sounding pitch as in playback, or at the pitch
  each player reads when asked;
- graphics: what is seen, as a notation program draws it, at the pitch each player reads: places on the staff, signs and words (positions
  on the page need a drawing engine, see render.py);
- playback: what is heard, with the notes of grace notes and ornaments (the calculations of MIDI export).

A note head has the same id in every view and in the MusicXML and SVG files clefcore writes. Times
are in quarters from the start of the music, as exact text ("4", "1/3"); `value` is a written length
in whole notes, as in cleftext ("1/8.").
"""
from __future__ import annotations

from bisect import bisect_right
from fractions import Fraction

from ..editing.cleftext import _bare, address_text, kept_address, tie_text
from ..formats.midi import sounding, sounding_pitch, tempo_points
from ..formats.musicxml import ACCIDENTAL_NAMES, _beam_groups, needed_accidentals
from ..score.harmony import transpose_symbol, inversion
from ..score.concert import at_concert
from ..score.kept import KEPT, facts, has_kept, home, items_of
from ..score.look import drawn_staff, ORNAMENT_ACCIDENTALS, chosen, head_look, is_side, unseen
from ..score.model import NOTE_SPANS, OCTAVE_LINES, PRINTED_META, Part, Event, Score, event_id, id_text, lane_rank, sound_dict
from ..score.notation import explicit, lane_groups, notate_ticks, plain
from ..score.pitch import STEPS, MusicError, Pitch, clef_place
from ..score.sound import sounds_of
from ..score.text import format_beat, format_whole
from ..score.unfold import unfold

KINDS = ("notation", "graphics", "playback")
OLD_NAMES = {"text": "notation", "image": "graphics", "audio": "playback"}      # refused with the name of today


def views(score: Score, kinds: tuple[str, ...], first: int | None = None, last: int | None = None,
          part: str | None = None, as_written: bool = False, ornaments: bool = True, fermatas: bool = True,
          written_pitch: bool = False) -> dict:
    """{kind: its view} for bars first..last (numbers; default all) and one part or all of them."""
    for kind in kinds:
        if kind in OLD_NAMES:
            raise MusicError(f"the view {kind!r} is now called {OLD_NAMES[kind]!r}")
        if kind not in KINDS:
            raise MusicError(f"no kind of information {kind!r}; use {', '.join(KINDS)}, or several joined by commas")
    lo = 0 if first is None else score.bar_index(first)
    hi = len(score.bars) - 1 if last is None else score.bar_index(last)
    parts = [score.part(part)] if part else list(score.parts)
    make = {"notation": lambda *a: _notation(*a, written_pitch), "graphics": _graphics, "playback": lambda *a: _playback(*a, as_written, ornaments, fermatas)}
    return {kind: make[kind](score, parts, lo, hi) for kind in dict.fromkeys(kinds)}


def _quarters(score: Score, ticks) -> str:
    return str(Fraction(ticks, score.tpq))


def _in_bars(score: Score, part: Part, lo: int, hi: int):
    """(bar index, event) of a part in bars lo..hi, voice by voice in each bar."""
    by_bar = score.bar_events(part.id)
    for index in range(lo, hi + 1):
        for e in sorted(by_bar[index], key=lambda e: (e.staff, e.voice, e.onset, lane_rank(e), e.id)):
            yield index, e


def _place(score: Score, index: int, e) -> dict:
    """Where an event is: bar, printed beat, staff and voice."""
    return {"bar": score.bars[index].number, "beat": format_beat(score, index, e.onset - score.bars[index].start),
            "staff": e.staff, "voice": e.voice}


def _given(**fields) -> dict:
    """The fields that say something: empty ones are left out."""
    return {k: v for k, v in fields.items() if v not in ("", None, False, 0, [], (), {})}


def _overlaps(score: Score, lo: int, hi: int):
    start, end = score.bars[lo].start, score.bars[hi].end
    return lambda a, b: a < end and (b > start or a == b == start)


# ---- notation ----------------------------------------------------------------------------------

def transposition_rows(p: Part) -> list[tuple[int, str]]:
    """(position, what a written C4 sounds) of a part at its start and where it changes; empty when
    the part sounds as written throughout."""
    rows: list[tuple[int, tuple[int, int]]] = []
    for pos in sorted({0} | {pos for pos, _ in (*p.changes, *p.transpositions)}):
        if not rows or rows[-1][1] != p.transposition_at(pos):
            rows.append((pos, p.transposition_at(pos)))
    return [(pos, Pitch("C", 0, 4).transpose(*t).name) for pos, t in rows] if any(t != (0, 0) for _, t in rows) else []


def _ornament_accidentals(e: Event) -> dict:
    """The accidentals of the ornament of a note, as {"ornament_accidentals": {"above": "flat"}}."""
    found = {name[11:]: value for name, value in e.look if name in ORNAMENT_ACCIDENTALS}
    return {"ornament_accidentals": found} if found else {}


def _printed_keys(score: Score, p: Part) -> list:
    """The (bar index, key) changes of a part as it is printed, for the instrument in effect. A percussion staff has none."""
    if p.unpitched:
        return []
    at = {i for i, _ in score.keys_of(p)} | {score.bar_of(pos) for pos, _ in (*p.changes, *p.transpositions)}
    return [(i, score.written_key(p, i)) for i in sorted(at)]


def kept_at(score: Score, x) -> int:
    """A position in the bar that a kept element belongs to, also at the end of the score."""
    return min(home(x.direction) if x.direction else x.at, score.end - 1)


def _notation(score: Score, parts: list[Part], lo: int, hi: int, written: bool) -> dict:
    bars, inside = score.bars, _overlaps(score, lo, hi)
    number = lambda i: bars[i].number  # noqa: E731
    out = {
        "meta": dict(score.meta), "pitch": "written" if written else "sounding",
        "bars": [{"bar": b.number, "start": _quarters(score, b.start), "length": _quarters(score, b.length),
                  **_given(repeat_start=b.repeat_start, repeat_end=b.repeat_end)} for b in bars[lo:hi + 1]],
        "meters": _in_force(score.meters, lo, hi, lambda i, m: {"bar": number(i), "meter": m.text, **_given(hidden=m.hidden)}),
        **({} if written else {"keys": _in_force(score.keys, lo, hi, lambda i, k: {"bar": number(i), "key": k.name, **_given(hidden=k.hidden)})}),
        "tempos": [{"at": _bare(address_text(score, score.parts[0].id, 1, t.at)), "bpm": float(t.bpm),
                    "unit": format_whole(t.unit), **_given(old_unit=format_whole(t.old_unit) if t.old_unit else "", own=t.own, text=t.text, shown=t.shown, not_printed=t.playback_only)} for t in _from(score.tempos, bars[lo].start, bars[hi].end, lambda t: t.at)],
        "rehearsal": [{"bar": number(i), "text": text} for i, text in score.rehearsal if lo <= i <= hi],
        "voltas": [{"first": number(v.first), "last": number(v.last), "numbers": list(v.numbers), **_given(open=v.open_end, text=v.text)}
                   for v in score.voltas if v.first <= hi and v.last >= lo],
        "jumps": [{"bar": number(j.bar), "kind": j.kind, **_given(name=j.name)} for j in score.jumps if lo <= j.bar <= hi],
        "movements": [{"bar": number(m.first), "title": m.title} for m in score.movements if lo <= m.first <= hi],
        "parts": [],
    }
    for p in parts:
        notes, rests = [], []
        for index, e in _in_bars(score, p, lo, hi):
            place = {**_place(score, index, e), "start": _quarters(score, e.onset),
                     "value": format_whole(score.quarters(e.display if e.grace else e.duration))}
            if not e.heads:
                rests.append({"id": event_id(e), **place, **_given(whole_bar=e.whole_bar, hidden=e.hidden, marks=list(e.marks))})
                continue
            lyrics = [{"verse": x.verse, "text": x.text, "syllabic": x.syllabic, **_given(extend=x.extend)}
                      for x in e.lyrics]
            for k, h in enumerate(e.heads):
                notes.append({"id": id_text("n", h.id), "event": event_id(e), **place,
                              "pitch": h.pitch.name if written else sounding_pitch(score, p, e.onset, h.pitch).name,
                              **_given(**_ornament_accidentals(e), tie=h.tie, tie_to=tie_text(e, h, p.keyboard)[1:], tie_from_before=h.tie_stop,
                                       tie_past_end=h.tie_open, hidden=unseen(h), grace=e.grace, marks=list(e.marks), lyrics=lyrics if not k else [])})
        at = lambda staff, pos, voice=None: address_text(score, p.id, staff, pos, voice)  # noqa: E731, B023
        out["parts"].append({
            "id": p.id, "name": p.name, "instrument": p.instrument,
            **_given(instrument_changes=[{"address": at(1, pos), "instrument": name} for pos, name in p.changes],
                     transposition=[{"address": at(1, pos), "written": "C4", "sounding": sounding}
                                    for pos, sounding in transposition_rows(p)],
                     keys=_in_force(_printed_keys(score, p) if written else score.keys_of(p), lo, hi,
                                    lambda i, k: {"bar": number(i), "key": k.name, **_given(hidden=k.hidden)}) if written or p.keys else []),
            "notes": notes, "rests": rests,
            "directions": [{"id": id_text("d", d.id), "kind": d.kind, "address": at(d.staff, d.at), **_given(velocity=d.velocity),
                            "value": d.value if written or d.kind != "chord" else
                            transpose_symbol(d.value, *p.transposition_at(d.at)),
                            **(_given(spelling=chosen(d.look, "spelling"), inversion=inversion(d.value)) if d.kind == "chord" else {})}
                           for d in p.directions if d.kind != KEPT and inside(d.at, d.at + 1)],
            "spans": [{"id": id_text("s", s.id), "kind": s.kind,
                       "from": at(s.staff, s.start, s.voice if s.kind in NOTE_SPANS else None),
                       "to": at(s.end_lane[0], s.end, s.end_lane[1] if s.kind in NOTE_SPANS else None),
                       **_given(text=s.text, from_grace=s.from_grace, to_grace=s.to_grace)}
                      for s in p.spans if s.kind not in (*OCTAVE_LINES, "beam") and inside(s.start, s.end)],
            "tuplets": [{"id": id_text("t", t.id), "from": at(t.staff, t.start, t.voice),
                         "to": at(t.staff, max(e.onset for e in p.window(t.staff, t.voice, t.start, t.end)), t.voice),
                         "ratio": f"{t.actual}:{t.normal}"}
                        for t in p.tuplets if inside(t.start, t.end)],
            **_given(kept=[{"id": id_text(x.holder[0], x.holder[1]), "element": facts(x.value).name,
                            "address": kept_address(score, x)}
                           for x in items_of(p) if inside(at_ := kept_at(score, x), at_ + 1)] if has_kept(p) else []),
        })
    return out


def _from(items, start, end, at) -> list:
    """The items from the one in force at `start` up to `end`, in order."""
    items = sorted(items, key=at)
    before = [x for x in items if at(x) <= start]
    return before[-1:] + [x for x in items if start < at(x) < end]


def _in_force(changes, lo: int, hi: int, row) -> list[dict]:
    """The value in force at bar index lo, then the changes up to hi."""
    before = [(i, x) for i, x in changes if i <= lo]
    return [row(lo, x) for _, x in before[-1:]] + [row(i, x) for i, x in changes if lo < i <= hi]


# ---- graphics ----------------------------------------------------------------------------------

def _graphics(score: Score, parts: list[Part], lo: int, hi: int) -> dict:
    concert, score = score.concert, at_concert(score)
    parts = [score.part(p.id) for p in parts]
    bars, printed = score.bars, score.printed_numbers()
    number = lambda i: bars[i].number  # noqa: E731
    out = {
        "heading": {k: v for k, v in score.meta if k in PRINTED_META} if lo == 0 else {}, **_given(concert_pitch=concert),
        "bars": [{"bar": b.number, "printed_number": printed[lo + k], "barline": b.barline,
                  **_given(repeat_start=b.repeat_start, repeat_end=b.repeat_end, system_break=b.system_break,
                           page_break=b.page_break)} for k, b in enumerate(bars[lo:hi + 1])],
        "meters": _in_force(score.meters, lo, hi, lambda i, m: {"bar": number(i), "meter": m.text, **_given(hidden=m.hidden)}),
        "tempos": [{"at": _bare(address_text(score, score.parts[0].id, 1, t.at)), "bpm": float(t.bpm),
                    "unit": format_whole(t.unit), **_given(old_unit=format_whole(t.old_unit) if t.old_unit else "", own=t.own, text=t.text, shown=t.shown)}
                   for t in score.tempos if bars[lo].start <= t.at < bars[hi].end and not t.playback_only],
        "above": [{"bar": number(i), "rehearsal": text} for i, text in score.rehearsal if lo <= i <= hi]
        + [{"bar": number(j.bar), "sign": j.kind} for j in score.jumps if lo <= j.bar <= hi]
        + [{"bar": number(m.first), "movement": m.title} for m in score.movements if lo <= m.first <= hi and m.title],
        "voltas": [{"first": number(v.first), "last": number(v.last), "text": v.text or ", ".join(f"{n}." for n in v.numbers),
                    **_given(open=v.open_end)} for v in score.voltas if v.first <= hi and v.last >= lo],
        "groups": [{"first": g.first, "last": g.last, "symbol": g.symbol, "barline": g.barline, **_given(name=g.name, short=g.short)}
                   for g in score.groups],
        "parts": [],
    }
    inside = _overlaps(score, lo, hi)
    for p in parts:
        notes, rests = [], []
        beam_spans = [s for s in p.spans if s.kind == "beam"]
        lanes: dict[tuple[int, int, int], list] = {}
        by_bar: dict[int, list] = {}
        for index, e in _in_bars(score, p, lo, hi):
            lanes.setdefault((index, e.staff, e.voice), []).append(e)
            by_bar.setdefault(index, []).append(e)
        accidentals = {index: needed_accidentals(p, score.written_key(p, index), events) for index, events in by_bar.items()}
        for (index, staff, voice), events in lanes.items():
            bar = bars[index]
            tuplets, _ = lane_groups(events, [t for t in p.tuplets if (t.staff, t.voice) == (staff, voice)
                                              and bar.start <= t.start < bar.end], score.tpq)
            beams = _beam_groups(score, index, events, score.meter_at(index),
                                 [s for s in beam_spans if (s.staff, s.voice) == (staff, voice)
                                  and s.start < bar.end and s.end >= bar.start])
            transposition = p.transposition_at(bar.start)
            for e in events:
                shape = _shape(score, e, tuplets.get(e.id))
                on = drawn_staff(p, e)
                place = {**_place(score, index, e), **_given(drawn_on_staff=on if on != e.staff else 0), **shape}
                if not e.heads:
                    if not e.hidden:
                        rests.append({"id": event_id(e), **place, **_given(signs=list(e.marks), position=chosen(e.look, "position"), small=bool(chosen(e.look, "size")))})
                    continue
                staff_place, part_place = _staff_place(p, on, e.onset), p.place
                for k, h in enumerate(h for h in e.heads if not unseen(h)):
                    notes.append({"id": id_text("n", h.id), **place, "pitch": h.pitch.name,
                                  "staff_position": staff_place(part_place(h)), **_given(
                        beam=beams.get(e.id) if not k else "", small=bool(e.grace) or "cue" in e.marks or bool(chosen(e.look, "size")),
                        slash=e.grace == "acciaccatura", tie=h.tie or h.tie_open,
                        signs=[m for m in e.marks if m != "cue"] if not k else [],
                        lyrics=[{"verse": x.verse, "text": x.text + ("-" if x.syllabic in ("begin", "middle") else ""),
                                 **_given(line=x.extend)} for x in e.lyrics] if not k else [],
                        accidental=ACCIDENTAL_NAMES[h.pitch.alter] if h.courtesy else accidentals[index].get(h.id, ""), courtesy=h.courtesy,
                        notehead=p.shape(h), fingering=h.fingering, stem=chosen(e.look, "stem"), color=chosen(h.look, "color"),
                        **{name.replace("-", "_"): chosen(e.look, name) for name in ("bracket", "tuplet-number", "tuplet-note", "point") if e.look and not k}, **(_ornament_accidentals(e) if not k else {}),
                        sides={m: side for m, side in ((*e.look, *head_look(h)) if not k else head_look(h)) if is_side(m)})})
        at = lambda staff, pos, voice=None: address_text(score, p.id, staff, pos, voice)  # noqa: E731, B023
        start = bars[lo].start
        out["parts"].append({
            "id": p.id, "label": p.name, "abbreviation": p.abbreviation, "staves": p.staves,
            **_given(staff_lines=p.staff_lines if p.staff_lines != 5 else 0),
            "clefs": [{"address": at(s, start), "staff": s, "clef": p.clef_at(s, start)} for s in range(1, p.staves + 1)]
            + [{"address": at(s, pos), "staff": s, "clef": clef} for pos, s, clef in p.clefs if start < pos < bars[hi].end],
            "keys": _in_force(_printed_keys(score, p), lo, hi, lambda i, key: {"bar": number(i), **_signature(key)}),
            "notes": notes, "rests": rests,
            "words_and_signs": [{"id": id_text("d", d.id), "kind": d.kind, "address": at(d.staff, d.at), "value": d.value,
                                 **dict(d.look)}
                                for d in p.directions if d.kind != KEPT and inside(d.at, d.at + 1)],
            "lines": [{"id": id_text("s", s.id), "kind": s.kind,
                       "from": at(s.staff, s.start, s.voice if s.kind in NOTE_SPANS else None),
                       "to": at(s.end_lane[0], s.end, s.end_lane[1] if s.kind in NOTE_SPANS else None),
                       **_given(text=s.text, from_grace=s.from_grace, to_grace=s.to_grace), **dict(s.look)}
                      for s in p.spans if s.kind not in (*OCTAVE_LINES, "beam") and inside(s.start, s.end)],
            "set_beams": [{"id": id_text("s", s.id), "from": at(s.staff, s.start, s.voice), "to": at(s.staff, s.end, s.voice)}
                          for s in beam_spans if inside(s.start, s.end)],
            "octave_lines": [{"id": id_text("s", s.id), "kind": s.kind, "from": at(s.staff, s.start),
                              **dict(s.look), "to": at(s.staff, max((e.onset for e in p.events if e.staff == s.staff and e.heads
                                                     and s.start <= e.onset < s.end), default=s.start))} for s in p.spans if s.kind in OCTAVE_LINES and inside(s.start, s.end)],
            "measure_repeats": [{"bar": bars[i].number, "bars": n} for i, n in p.repeats if i <= hi and i + n > lo],
        })
    return out


def _signature(key) -> dict:
    """The accidentals of a key signature, as drawn."""
    return {"sharps" if key.fifths >= 0 else "flats": abs(key.fifths), **_given(hidden=key.hidden)}


SHIFT = {"8va": -7, "8vb": 7, "15ma": -14, "15mb": 14}


def _staff_place(part: Part, staff: int, onset: int):
    """A function from a pitch to its place on the staff: 0 on the bottom line, 1 in the space above it, and so on;
    8 is the top line. An octave line moves the note it covers."""
    bottom = clef_place(part.clef_at(staff, onset))
    moved = next((SHIFT[s.kind] for s in part.spans if s.kind in SHIFT and s.staff == staff and s.start <= onset < s.end), 0)
    return lambda pitch: STEPS.index(pitch.step) + 7 * pitch.octave - bottom + moved


def _shape(score: Score, e, tuplet) -> dict:
    """The note value drawn: its type and dots, and its tuplet's ratio."""
    if e.whole_bar:
        return {"type": "whole", "whole_bar": True}
    if e.grace:
        value = plain(score.quarters(e.display))
    else:
        value = explicit(score.quarters(e.duration), *tuplet[:2]) if tuplet else None
        value = value or notate_ticks(e.duration, score.tpq)
    if value is None:
        return {}
    return {"type": value.type, **_given(dots=value.dots, tuplet=f"{value.actual}:{value.normal}" if value.tuplet else "")}


# ---- playback ----------------------------------------------------------------------------------

def _playback(score: Score, parts: list[Part], lo: int, hi: int, as_written: bool, ornaments: bool,
           fermatas: bool) -> dict:
    """As played, with repeats, voltas and jumps, unless as_written. `bar` is always the written bar;
    a note played twice appears twice, with the same id."""
    sources: dict[int, int] = {}
    played, order = (score, list(range(len(score.bars)))) if as_written else unfold(score, sources)
    tempo = tempo_points(played, fermatas)
    clock = _seconds(played, tempo)
    chosen = [k for k, i in enumerate(order) if lo <= i <= hi]
    if not chosen:
        return {"played": not as_written, "tempos": [], "parts": []}
    keep = set(chosen)
    points = tempo
    if len(chosen) < len(order):
        first, last = played.bars[chosen[0]], played.bars[chosen[-1]]
        points = _from(points, first.start, last.end, lambda x: x[0])
    out = {"played": not as_written,
           "tempos": [{"start": str(Fraction(at) / played.tpq), "seconds": clock(at), "quarters_per_minute": round(float(v), 3)}
                      for at, v in points],
           "parts": []}
    for p in parts:
        part = played.part(p.id)
        notes = []
        for start, (end, per), pitch, velocity, heads, ornament in sounding(played, part, ornaments, tempo):
            index = played.bar_of(int(start))
            if index not in keep:
                continue
            ids = [id_text("n", sources.get(h.id, h.id)) for h in heads]
            begins, ends = clock(start), clock(Fraction(end, per))
            notes.append((start, pitch, {
                "id": ids[0], **_given(tied=ids[1:]), "bar": score.bars[order[index]].number,
                "start": _quarters(played, start), "length": _quarters(played, Fraction(end, per) - start),
                "seconds": begins, "duration": round(ends - begins, 6), "pitch": pitch, "velocity": velocity,
                **_given(sound=heads[0].pitch.drum, ornament=ornament, own_velocity=bool(heads[0].velocity))}))
        out["parts"].append({
            "id": p.id, **_sound(sounds_of(part)[0]),
            "notes": [row for _, _, row in sorted(notes, key=lambda x: x[:2])],
            **_given(programs=[{"start": _quarters(played, row[0]), **_sound(row)} for row in sounds_of(part)[1:]]),
            "pedal": [{"start": _quarters(played, s.start), "end": _quarters(played, s.end), "seconds": clock(s.start),
                       "duration": round(clock(s.end) - clock(s.start), 6)}
                      for s in part.spans if s.kind == "pedal" and played.bar_of(s.start) in keep],
        })
    return out


def _sound(row) -> dict:
    _, program, own = row
    return {**sound_dict(own), "program": program}


def _seconds(score: Score, tempo):
    """A function from a position in ticks to seconds from the start, following the tempo as played."""
    points = [(float(at), 60 / float(v) / score.tpq) for at, v in tempo]
    if points[0][0] > 0:
        points.insert(0, (0.0, 60 / 120 / score.tpq))        # before the first mark: 120, as MIDI players do
    elapsed = [0.0]
    for (a, rate), (b, _) in zip(points, points[1:]):
        elapsed.append(elapsed[-1] + (b - a) * rate)
    starts = [at for at, _ in points]

    def at(ticks) -> float:
        k = max(0, bisect_right(starts, float(ticks)) - 1)
        return round(elapsed[k] + (float(ticks) - starts[k]) * points[k][1], 6)
    return at
