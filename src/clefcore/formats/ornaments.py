"""The notes heard for a grace note or an ornament sign.

The score holds only what is written: a grace note with its value, or a sign on a note. This module
computes when each note starts and ends, from the written values, the key, the accidentals in the bar
and the tempo. Times are in ticks, exact.

- Grace notes last their written value. One appoggiatura, or grace notes after a note, take at most half
  of it (two thirds of a note longer than an eighth in a compound meter); an acciaccatura or several
  notes before take at most a 64th each. Those before start on the beat and delay the note.
- A trill starts on the written note and alternates with the note above, in 32nds, or 16ths at a very fast tempo. A fermata
  does not slow it. Mordents and turns play their notes, faster in ticks at slow tempos, then hold the written one.
- A note with a glissando or a slide holds two thirds of its value; a chromatic run to the next note takes the rest.
- A tremolo repeats the note, or alternates two; an arpeggio starts the notes of a chord one by one.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from fractions import Fraction as Q
from math import ceil

from ..score.look import ACCIDENTALS, chosen
from ..score.model import NOTE_SPAN_NAMES, Event, Head, Part, Score
from ..score.notation import notate
from ..score.pitch import STEPS, Pitch, written_key

# the notes before the written one: steps above it (1), below it (-1) or itself (0)
TURNS = {"mordent": (0, -1), "upper-mordent": (0, 1), "turn": (1, 0, -1), "inverted-turn": (-1, 0, 1)}
SIGNS = {"trill", *TURNS, "tremolo1", "tremolo2", "tremolo3", "tremolo4", "arpeggio", "arpeggio-up", "arpeggio-down",
         "arpeggio-across", "arpeggio-across-up", "arpeggio-across-down"}
LINES = ("trill", "tremolo", "gliss", "slide")
FLAGS = {"eighth": 1, "16th": 2, "32nd": 3, "64th": 4, "128th": 5, "256th": 6}
MODERATO, PRESTISSIMO = 108, 200               # quarters a minute where ornaments change speed
ROLL = Q(60, 1000)                             # seconds between two notes of an arpeggio, at most


def has_ornaments(part: Part) -> bool:
    return any(e.grace or (e.marks and not SIGNS.isdisjoint(e.marks)) for e in part.events) or \
        any(s.kind in LINES for s in part.spans)


class Ornaments:
    """The ornaments of one part. `tempo` is the list of (position, quarters a minute) as played, and `steady` the same
    without the fermatas."""

    def __init__(self, score: Score, part: Part, tempo, steady):
        self.score, self.part, self.tempo, self.steady, self.tpq = score, part, tempo, steady, score.tpq
        before, after, mains = defaultdict(list), defaultdict(list), {}
        for e in part.events:
            key = e.staff, e.voice, e.onset
            if not e.grace:
                mains[key] = e
            elif e.heads and "cue" not in e.marks:
                (after if e.grace == "after" else before)[key].append(e)
        self.rolled: dict[int, tuple[set[int], bool]] = {}     # onset -> the pitches rolled as one chord, and whether downwards
        for e in mains.values():
            if roll := next((m for m in e.marks if m.startswith("arpeggio-across")), ""):
                pitches, down = self.rolled.get(e.onset, (set(), False))
                self.rolled[e.onset] = pitches | {h.pitch.midi for h in e.heads}, down or roll.endswith("down")
        self.graces: list[tuple[Event, Head, Q, Q]] = []       # played on their own: (event, head, start, end)
        self.delay: dict[int, Q] = {}                          # event id -> how much later it starts
        self.cut: dict[int, Q] = {}                            # event id -> how much earlier it ends
        self.joined: dict[tuple[int, int], tuple[Head, Q]] = {}   # (event id, MIDI pitch) -> the grace note tied to it
        for key in before.keys() | after.keys():
            main = mains.get(key)
            if main is not None and "cue" not in main.marks:
                self._place(main, before.get(key, ()), after.get(key, ()))
        self.trilled = {(e.staff, e.voice, e.onset) for s in part.spans if s.kind == "trill"
                        for e in part.events if (e.staff, e.voice) == (s.staff, s.voice) and s.start <= e.onset <= s.end}
        self.runs: dict[int, tuple[str, dict[int, int]]] = {}  # event id -> glissando or slide, and how far each MIDI pitch goes
        for s in part.spans:
            if s.kind in ("gliss", "slide"):
                a, b = mains.get((s.staff, s.voice, s.start)), mains.get((*s.end_lane, s.end))
                if a is not None and b is not None:
                    self.runs[a.id] = NOTE_SPAN_NAMES[s.kind], self._distances(a, b)
        self.pairs: dict[int, tuple[int, int, int, Q]] = {}    # event id -> (0 first or 1 second, start, end, step)
        for s in part.spans:
            if s.kind == "tremolo":
                a, b = mains.get((s.staff, s.voice, s.start)), mains.get((*s.end_lane, s.end))
                if a is not None and b is not None and a is not b:
                    step = self._stroke(2 * a.duration, int(s.text or 3))        # each is written at twice its length
                    self.pairs[a.id], self.pairs[b.id] = (0, a.onset, b.end, step), (1, a.onset, b.end, step)

    # ---- grace notes ----
    def _place(self, main: Event, before, after) -> None:
        length = Q(main.duration)
        taken, values = self._share(main, length, before)
        start = Q(main.onset)
        pitches = {h.pitch.midi for h in main.heads}
        for e, value in zip(before, values):
            for h in e.heads:
                if h.tie and h.pitch.midi in pitches:
                    self.joined[main.id, h.pitch.midi] = h, start
                else:
                    self.graces.append((e, h, start, start + value))
            start += value
        if taken:
            self.delay[main.id] = taken
        taken, values = self._share(main, length - taken, after)
        start = main.end - taken
        if taken:
            self.cut[main.id] = taken
        for e, value in zip(after, values):
            self.graces += [(e, h, start, start + value) for h in e.heads]
            start += value

    def _share(self, main: Event, length: Q, group) -> tuple[Q, list[Q]]:
        """The time a group of grace notes takes, and how long each lasts."""
        if not group:
            return Q(0), []
        written = [Q(e.display or self.tpq // 2) for e in group]
        if group[0].grace == "after" or (len(group) == 1 and group[0].grace == "appoggiatura"):
            meter = self.score.meter_at(self.score.bar_of(main.onset))
            compound = meter.numerator % 3 == 0 and meter.numerator > 3
            most = length * (Q(2, 3) if compound and 2 * length > self.tpq else Q(1, 2))
        else:
            most = min(Q(len(group) * self.tpq, 16), length / 2)
        total = sum(written)
        taken = min(total, most)
        return taken, [w * taken / total for w in written]

    # ---- signs ----
    def _distances(self, a: Event, b: Event) -> dict[int, int]:
        """How many semitones each note of a chord goes, as it sounds: the lowest to the lowest, and so on up. Of chords with more notes
        than the other, the notes left over stay."""
        low, high = (sorted(h.pitch.midi for h in e.heads if not h.pitch.drum) for e in (a, b))
        moved = self.part.transposition_at(b.onset)[1] - self.part.transposition_at(a.onset)[1]       # another instrument
        return {p: q + moved - p for p, q in zip(low, high)}

    def play(self, first: Event, head: Head, start, end, length: Q, last: Event | None = None):
        """(name of the ornament, [(start, end, semitones from the note)]) of a note that sounds from start to
        end; ("", None) for a plain one. `length` is the part of each sound that is held (a staccato)."""
        signs = [m for m in first.marks if m in SIGNS]
        name = ""
        roll = next((m for m in signs if m.startswith("arpeggio")), "")
        pitches, down = self.rolled[first.onset] if roll.startswith("arpeggio-across") else (
            {h.pitch.midi for h in first.heads}, roll == "arpeggio-down")
        if roll and len(pitches) > 1:
            name, order = "arpeggio", sorted(pitches, reverse=down)
            step = min(ROLL * self._tempo(first.onset) / 60 * self.tpq, Q(end - start) / len(order))
            start += order.index(head.pitch.midi) * step
        if first.id in self.pairs:
            turn, begin, stop, step = self.pairs[first.id]
            count = max(2, round(Q(stop - begin) / step))
            step = Q(stop - begin) / count
            return "tremolo", [(begin + k * step, begin + (k + length) * step, 0) for k in range(turn, count, 2)]
        whole = Q(end - start)
        strokes = next((int(m[-1]) for m in signs if m.startswith("tremolo")), 0)
        if strokes:
            count = max(1, round(whole / self._stroke(first.duration, strokes)))
            return "tremolo", self._row(start, whole / count, (0,) * count, length)
        if "trill" in signs or (first.staff, first.voice, first.onset) in self.trilled:
            pairs = int(whole / self._trill(first.onset) / 2)
            if pairs:
                up = self._neighbour(first, head, 1)
                return "trill", self._row(start, whole / (2 * pairs), (0, up) * pairs, length)
        turn = next((m for m in signs if m in TURNS), "")
        if turn and whole > Q(self.tpq, 16):
            steps = TURNS[turn]
            step = min(self._speed(first.onset), whole / (len(steps) + 1))
            played = self._row(start, step, [self._neighbour(first, head, x) if x else 0 for x in steps], length)
            held = start + len(steps) * step
            return turn, [*played, (held, held + (end - held) * length, 0)]
        line, distances = self.runs.get((last or first).id) or self.runs.get(first.id, ("", {}))
        far = distances.get(head.pitch.midi, 0)
        if count := max(0, ceil(abs(far)) - 1):                  # the semitones between the two notes
            begins = Q(start if last is None or last is first else last.onset)      # of tied notes, the last one runs
            held = begins + (end - begins) * Q(2, 3)
            step = (end - held) / count
            return line, [(start, held, 0), *((held + k * step, held + (k + 1) * step, k + 1 if far > 0 else -k - 1) for k in range(count))]
        if name:
            return name, [(start, start + whole * length, 0)]
        return "", None

    @staticmethod
    def _row(start, step, offsets, length) -> list[tuple]:
        return [(start + k * step, start + (k + length) * step, x) for k, x in enumerate(offsets)]

    def _tempo(self, at, points=None) -> Q:
        points = self.tempo if points is None else points
        k = bisect_right(points, at, key=lambda point: point[0])
        return points[k - 1][1] if k else Q(120)             # before the first mark, as MIDI players do

    def _speed(self, at) -> Q:
        """How long each note of a mordent or a turn lasts: a 64th, a 32nd or a 16th as the tempo grows."""
        tempo = self._tempo(at)
        return Q(self.tpq, 16 if tempo < MODERATO else 8 if tempo < PRESTISSIMO else 4)

    def _trill(self, at) -> Q:
        """How long each note of a trill lasts: a 32nd, or a 16th in a very fast tempo. Under a fermata the notes keep their speed, so
        there are more of them."""
        steady = self._tempo(at, self.steady)
        return Q(self.tpq, 8 if steady < PRESTISSIMO else 4) * self._tempo(at) / steady

    def _stroke(self, duration: int, strokes: int) -> Q:
        """How long one stroke of a tremolo lasts, from the flags or beams of the written note."""
        value = notate(Q(duration, self.tpq))
        if value is None:
            return Q(self.tpq, 2 ** strokes)
        return Q(self.tpq, 2 ** (strokes + FLAGS.get(value.type, 0))) * value.normal / value.actual

    def _neighbour(self, e: Event, h: Head, steps: int) -> int:
        """Semitones from a note to the next step above or below, as the key and the bar alter it."""
        if h.pitch.drum:                                # a trill on a drum is a roll
            return 0
        at = STEPS.index(h.pitch.step) + 7 * h.pitch.octave + steps
        step, octave = STEPS[at % 7], at // 7
        index = self.score.bar_of(e.onset)
        given = chosen(e.look, "accidental-above" if steps > 0 else "accidental-below") if e.look else ""
        alter = ACCIDENTALS.get(given)
        latest = -1
        for x in self.score.bar_events(self.part.id)[index] if alter is None else ():
            if x.staff == e.staff and latest <= x.onset <= e.onset:
                for other in x.heads:
                    if (other.pitch.step, other.pitch.octave) == (step, octave):
                        alter, latest = other.pitch.alter, x.onset
        if alter is None:
            transposition = self.part.transposition_at(e.onset)
            alter = written_key(self.score.key_of(self.part, index), transposition, self.part.written_keys).alter_of(step)
        distance = Pitch(step, alter, octave).midi - h.pitch.midi
        return distance if distance * steps > 0 else steps
