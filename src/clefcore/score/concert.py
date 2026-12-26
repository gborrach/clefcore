"""A score at concert pitch: every instrument written as it sounds, for a conductor. The project keeps the parts as their
players read them, and `Score.concert` says how the whole score is drawn and exported. Instruments that sound one or more
octaves away, such as the double bass and the piccolo, stay as they are written, as is usual and as MusicXML says."""
from __future__ import annotations

from dataclasses import replace

from .harmony import transpose_symbol
from .model import Part, Score, tidy_part
from .pitch import MusicError, Pitch

LOW = 60                                         # a part that sounds below middle C on average is read in the bass clef


def octaves_only(transposition: tuple[int, int]) -> bool:
    """Whether an instrument sounds as written, or whole octaves away."""
    steps, semitones = transposition
    return not semitones % 12 and steps * 12 == semitones * 7


def _moved(pitch: Pitch, steps: int, semitones: int) -> Pitch:
    """A pitch moved by an interval, on the next line or space where it would need more than a double sharp or flat."""
    for near in (0, 1, -1):
        try:
            return pitch.transpose(steps + near, semitones)
        except MusicError:
            continue
    return pitch.transpose(steps, semitones)


def _rewritten(score: Score, old: Part, new: Part) -> Part:
    """`new` with the notes and chord symbols of `old`, written so that they sound as before. They follow the key signature, also
    where that of a transposing part is the one that sounds alike: A flat for a clarinet in B flat, in F sharp."""
    known: dict[tuple, tuple[int, int]] = {}

    def interval(at: int) -> tuple[int, int]:
        a, b, index = old.transposition_at(at), new.transposition_at(at), score.bar_of(min(at, score.end - 1))
        if a == b:
            return 0, 0
        if (a, b, index) not in known:
            semitones = a[1] - b[1]
            fifths = score.written_key(old, index).fifths - score.written_key(new, index).fifths
            steps, rest = divmod(fifths + 7 * semitones, 12)
            known[a, b, index] = (a[0] - b[0] if rest else steps, semitones)
        return known[a, b, index]
    events = tuple(replace(e, heads=tuple(replace(h, pitch=_moved(h.pitch, *by)) for h in e.heads))
                   if e.heads and (by := interval(e.onset)) != (0, 0) else e for e in old.events)
    directions = tuple(replace(d, value=transpose_symbol(d.value, *by)) if d.kind == "chord" and (by := interval(d.at)) != (0, 0) else d
                       for d in old.directions)
    return replace(new, events=events, directions=directions)


def _clefs(part: Part) -> tuple[tuple[int, int, str], ...]:
    """The clefs of a part at concert pitch: the bass clef for the treble one, where an instrument that sounds more than an octave
    lower, such as a bass clarinet, would need many ledger lines."""
    pitches = [h.pitch.midi for e in part.events for h in e.heads if not h.pitch.drum]
    if part.staves > 1 or not pitches or sum(pitches) >= LOW * len(pitches):
        return part.clefs
    return tuple((at, staff, "bass" if clef == "treble" else clef) for at, staff, clef in part.clefs)


def at_concert(score: Score) -> Score:
    """The score as it is drawn when it is at concert pitch; any other score as it is."""
    if not score.concert:
        return score
    parts = []
    for p in score.parts:
        rows = {at: p.transposition_at(at) for at in {0, *(at for at, _ in (*p.changes, *p.transpositions))}}
        if all(map(octaves_only, rows.values())):
            parts.append(p)
            continue
        shown = tuple(sorted((at, tr if octaves_only(tr) else (0, 0)) for at, tr in rows.items()))
        new = _rewritten(score, p, replace(p, transpositions=shown, written_keys=()))
        parts.append(replace(new, clefs=_clefs(new)) if any(tr[1] < -12 for tr in rows.values()) else new)
    return score.derive(parts=tuple(parts), concert=False)


def from_concert(score: Score, players: dict[str, tuple[dict, dict]]) -> Score:
    """A score read from a file at concert pitch, with its parts as their players read them. `players`: part id ->
    ({position: transposition}, {(position, staff): clef}), positions in quarters, where the player's part differs."""
    score = score.fit(*(at for rows, clefs in players.values() for at in (*rows, *(at for at, _ in clefs))))
    players = {name: ({score.ticks(at): tr for at, tr in rows.items()}, {(score.ticks(at), staff): clef for (at, staff), clef in clefs.items()})
               for name, (rows, clefs) in players.items()}
    parts = []
    for p in score.parts:
        rows, clefs = players.get(p.id, ({}, {}))
        if not rows:
            parts.append(p)
            continue
        new = _rewritten(score, p, replace(p, transpositions=tuple(sorted(rows.items()))))
        given, last, kept = {(at, staff): clef for at, staff, clef in p.clefs} | clefs, {}, []
        for (at, staff), clef in sorted(given.items()):
            if last.get(staff) != clef:
                kept.append((at, staff, clef))
                last[staff] = clef
        parts.append(tidy_part(replace(new, clefs=tuple(kept))))
    return score.derive(parts=tuple(parts), concert=True)
