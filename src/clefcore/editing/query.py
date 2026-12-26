"""Read-only queries: `find` and `summary` (docs/Commands.md)."""
from __future__ import annotations

import re
from collections import Counter
from fractions import Fraction

from ..score.instruments import TABLE as INSTRUMENTS
from ..score.model import Event, Score, event_id, id_text
from ..score.pitch import ACC_PATTERN, MusicError, parse_pitch
from .cleftext import MARK_ALIASES, _bare, address_text, format_whole, parse_range, parse_whole, tempo_mark
from .elements import elements, kind_of

Q = Fraction
_CLASS = re.compile(rf"^[A-G]({ACC_PATTERN})?$")


def _pitch_test(text: str):
    """A test for one pitch: with an octave it is exact, without it any octave matches."""
    if _CLASS.match(text):
        probe = parse_pitch(text + "4")
        return lambda p: (p.step, p.alter) == (probe.step, probe.alter)
    probe = parse_pitch(text)
    return lambda p: p.midi == probe.midi and p == probe


def _item_test(token: str, tpq: int):
    parts = token.split()
    if not parts or len(parts) > 2:
        raise MusicError(f"bad pattern item {token!r}: use e.g. C5 1/4, C5, F#, r 1/8 or C4+E4")
    what, length = parts[0], parse_whole(parts[1]) if len(parts) == 2 else None
    if what in ("r", "s"):                                   # any rest, or one that is not printed
        pitch_ok = lambda e: e.is_rest and (what == "r" or e.hidden)  # noqa: E731
    else:
        tests = [_pitch_test(x) for x in what.split("+")]
        pitch_ok = lambda e: bool(e.heads) and len(tests) == len(e.heads) and all(  # noqa: E731
            any(t(h.pitch) for h in e.heads) for t in tests) if len(tests) > 1 else \
            bool(e.heads) and any(tests[0](h.pitch) for h in e.heads)
    length = None if length is None else length * tpq          # ticks (a Fraction never matches)
    return lambda e: pitch_ok(e) and (length is None or e.duration == length)


def _out_of_range(part, e, h) -> bool:
    instrument = INSTRUMENTS[part.instrument_at(e.onset)]
    if h.pitch.drum:
        return False
    return not instrument.low <= h.pitch.midi + part.transposition_at(e.onset)[1] <= instrument.high


def _notation(score: Score, pid: str | None, staff: int | None, start: int, end: int,
              text: str, rate: Q | None, tempo: str) -> list[dict]:
    """Visit staff directions and global markings without building note lanes."""
    hits = []

    def inside(at):
        return start <= at < end or at == end == score.end

    def add(at, kind, value, why, part="", st=1, name=""):
        address = address_text(score, part or score.parts[0].id, st, at)
        hits.append({"address": address if part else _bare(address), "bar": score.bars[score.bar_of(at)].number,
                     "part": part, "event": value, "kind": kind, "matched_by": why, **({"id": name} if name else {})})

    if text:
        for part in score.parts:
            if pid and part.id != pid:
                continue
            for d in part.directions:
                if d.kind in ("text", "expression", "other-dynamics") and inside(d.at) and (
                        not staff or staff == d.staff) and text in d.value.casefold():
                    add(d.at, "dyn" if d.kind == "other-dynamics" else d.kind, d.value, ["text"], part.id, d.staff, id_text("d", d.id))
    # Global marks apply to every selected part, once per score.
    if not pid or any(p.id == pid for p in score.parts):
        if text:
            for index, label in score.rehearsal:
                at = score.bars[index].start
                if start <= at < end and text in label.casefold():
                    add(at, "rehearsal", label, ["text"])
        for t in score.tempos:
            if not inside(t.at):
                continue
            label = t.text.casefold()
            why = []
            if text and text in label:
                why.append("text")
            if rate == t.bpm:
                why.append("bpm")
            if tempo and tempo in label:
                why.append("tempo")
            if why:
                add(t.at, "tempo", f"{tempo_mark(t, ' per ')} {t.text}".rstrip(), why)
    return hits


def _of_kind(score: Score, names: str, value: str, pid: str | None, staff: int | None, voice: int | None, start: int, end: int,
             everywhere: bool) -> list[dict]:
    """The elements of the kinds named, with the names and addresses that `remove` takes."""
    wanted = None if names.strip() == "all" else dict(kind_of(x.strip()) for x in names.split(",") if x.strip())
    value, hits = value.strip().casefold(), []
    for x in elements(score, pid or "", None if everywhere else (start, end)):
        if wanted is not None and (x.kind not in wanted or wanted[x.kind] and x.value != wanted[x.kind]):
            continue
        if not everywhere and (x.at is None or not (start <= x.at < end or x.at == end == score.end)):
            continue
        if x.part and pid and x.part != pid or x.staff and staff and x.staff != staff or x.voice and voice and x.voice != voice:
            continue
        said = x.value.casefold()
        if value and value != said and value not in re.split(r"[\s=]+", said):
            continue
        hits.append({"address": x.address, **({} if x.at is None else {"bar": score.bars[score.bar_of(x.at)].number}),
                     "part": x.part, "event": x.value, "kind": x.kind, "matched_by": ["kind"], **({"id": x.id} if x.id else {}),
                     **({"verse": x.verse} if x.verse else {})})
    return hits


def find(score: Score, pattern: str = "", pitch: str = "", mark: str = "", lyrics: str = "",
         out_of_range: bool = False, where: str = "", text: str = "", bpm: str | int | float = "",
         tempo: str = "", kind: str = "", value: str = "") -> list[dict]:
    notes = any((pattern, pitch, mark, lyrics, out_of_range))
    text, tempo = text.strip().casefold(), tempo.strip().casefold()
    rate = None
    if bpm != "":
        try:
            rate = Q(str(bpm))
            if rate <= 0:
                raise ValueError
        except (ValueError, ZeroDivisionError):
            raise MusicError("give a positive BPM, e.g. 96 or 72.5") from None
    if value and not kind.strip():
        raise MusicError("--value says which elements of a --kind, e.g. --kind dyn --value p")
    if not (notes or text or tempo or rate or kind.strip()):
        raise MusicError("give a pattern, --kind, --pitch, --mark, --lyrics, --out-of-range, --text, --bpm or --tempo")
    pid = staff = voice = None
    start, end = score.bars[0].start, score.end
    if where:
        pid, staff, voice, a, b = parse_range(where)
        start, end = score.bars[score.bar_index(a)].start, score.bars[score.bar_index(b)].end
    tests = []
    if pattern:
        tests = [_item_test(t.strip(), score.tpq) for t in pattern.split(";") if t.strip()]
    pitch_test = _pitch_test(pitch) if pitch else None
    want_mark = MARK_ALIASES.get(mark, mark) if mark else ""
    hits = _notation(score, pid, staff, start, end, text, rate, tempo) if text or tempo or rate else []
    if kind.strip():
        hits += _of_kind(score, kind, value, pid, staff, voice, start, end, not where)
    if not notes:
        return hits
    lengths: dict[int, str] = {}                     # the text of each length in ticks
    for part in score.parts:
        if pid and part.id != pid:
            continue
        lanes: dict[tuple[int, int], list[Event]] = {}
        for e in part.events:
            if not e.grace and start <= e.onset < end and (not staff or e.staff == staff) and \
                    (not voice or e.voice == voice):
                lanes.setdefault((e.staff, e.voice), []).append(e)
        for (s, v), evs in sorted(lanes.items()):
            evs.sort(key=lambda e: e.onset)
            for k, e in enumerate(evs):
                why = []
                if tests and k + len(tests) <= len(evs) and all(t(x) for t, x in zip(tests, evs[k:k + len(tests)])) \
                        and all(evs[n].end == evs[n + 1].onset for n in range(k, k + len(tests) - 1)):
                    why.append("pattern")
                if pitch_test and any(pitch_test(h.pitch) for h in e.heads):
                    why.append("pitch")
                if want_mark and want_mark in e.marks:
                    why.append("mark")
                if lyrics and any(lyrics.lower() in x.text.lower() for x in e.lyrics):
                    why.append("lyrics")
                if out_of_range and any(_out_of_range(part, e, h) for h in e.heads):
                    why.append("out of range")
                if why:
                    bar = score.bars[score.bar_of(e.onset)].number
                    names = "+".join([h.pitch.name for h in e.heads]) or ("s" if e.hidden else "r")
                    if (length := lengths.get(e.duration)) is None:
                        length = lengths[e.duration] = format_whole(score.quarters(e.duration))
                    hits.append({"address": address_text(score, part.id, s, e.onset, v), "bar": bar,
                                 "part": part.id, "event": f"{names} {length}",
                                 "kind": "note" if e.heads else "rest", "matched_by": why, "id": event_id(e),
                                 **({"notes": [id_text("n", h.id) for h in e.heads]} if e.heads else {})})
    return hits


def summary(score: Score, pid: str = "") -> list[dict]:
    out = []
    for part in score.parts:
        if pid and part.id != pid:
            continue
        heads = [(e, h) for e in part.events for h in e.heads if not e.grace]
        per_bar = Counter(score.bars[score.bar_of(e.onset)].number for e in part.events if e.heads and not e.grace)
        pitched = [x for x in heads if not x[1].pitch.drum]
        low = min(pitched, key=lambda x: x[1].pitch.midi, default=None)
        high = max(pitched, key=lambda x: x[1].pitch.midi, default=None)
        heard = lambda x: x[1].pitch.midi + part.transposition_at(x[0].onset)[1]  # noqa: E731, B023

        def sound(found) -> str:
            return found[1].pitch.transpose(*part.transposition_at(found[0].onset)).name
        out.append({
            "id": part.id, "instrument": part.instrument,
            "note_count": sum(1 for e in part.events if e.heads and not e.grace),
            "grace_note_count": sum(1 for e in part.events if e.grace),
            "rest_count": sum(1 for e in part.events if e.is_rest),
            "lowest": low[1].pitch.name if low else None, "highest": high[1].pitch.name if high else None,
            "lowest_sounding": sound(min(pitched, key=heard)) if low else None,
            "highest_sounding": sound(max(pitched, key=heard)) if high else None,
            **({"sounds": dict(sorted(Counter(h.pitch.name for _, h in heads if h.pitch.drum).items()))} if len(pitched) < len(heads) else {}),
            "out_of_range": sum(1 for e, h in heads if _out_of_range(part, e, h)),
            "empty_bars": [b.number for b in score.bars if b.number not in per_bar],
            "notes_per_bar": {str(b.number): per_bar.get(b.number, 0) for b in score.bars},
            "dynamics": sorted({d.value for d in part.directions if d.kind == "dynamic"}),
        })
    if pid and not out:
        raise MusicError(f"no part {pid!r}; parts: {', '.join(p.id for p in score.parts)}")
    return out
