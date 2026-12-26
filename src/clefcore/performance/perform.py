"""The performance layer (`[align]` extra): notes played in seconds, and
their alignment with the written notes. NumPy is imported only when aligning.

Alignment is deterministic, with no inference:
1. Written notes (sounding pitch, ties merged, grace notes included, cue notes left out) are
   grouped into chords by position; played notes into clusters of onsets within 35 ms.
2. Dynamic time warping over the two sequences, the cost of a pair being 1 minus the Dice
   similarity of their pitch sets, with a penalty for steps that skip a chord or a cluster. Long
   pieces are searched in a band around the diagonal; each row is computed with NumPy at once.
3. Pairs of the path that agree well give a monotone map from score position to seconds.
4. Anchors whose tempo is out of line with their neighbours' (slow on one side, fast on the
   other: a chord paired with the next one) are dropped.
5. Each written note is paired with the nearest unpaired played note of its pitch, within half a
   quarter of its expected time (at least 120 ms), closest pairs first. The time map is then made
   again from the notes paired, cleaned the same way, and the notes are paired again. Written
   notes left over were not played (missing); played notes left over are extra.

Repeats are aligned as written: a performance that plays them shows their second pass as extra
notes, unless align and fit unfold the score first (score/unfold.py).
"""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from ..collector import resume
from ..files import InMemory, read_bytes
from ..adapters.extras import MissingComponent
from ..score.harmonics import has_harmonics, sounds
from ..score.model import Score, id_text, main_at, tie_target
from ..score.pitch import MusicError, whole

Q = Fraction
CLUSTER_S = 0.035
STEP_PENALTY = 0.25
MAX_CELLS = 4_000_000          # DTW cells; beyond it a band around the diagonal is searched
CONFIDENT = 0.5                # Dice similarity of a path pair used as a time anchor


@dataclass(frozen=True)
class Played:
    id: str                    # p000001, in order of onset
    onset: float               # seconds
    offset: float
    pitch: int | float         # MIDI number, x.5 for a quarter tone
    velocity: int


@dataclass(frozen=True)
class Written:
    id: str                    # the note head's id
    part: str
    onset: Q                   # quarters
    pitch: int | float         # sounding MIDI number
    name: str                  # written name


@dataclass(frozen=True)
class Alignment:
    pairs: tuple[tuple[str, str], ...]     # (head id, played id)
    missing: tuple[str, ...]               # head ids not played
    extra: tuple[str, ...]                 # played ids not written
    anchors: tuple[tuple[float, float], ...]   # (quarters, seconds) of the time map
    written: int
    played: int

    @property
    def recall(self) -> float:
        return len(self.pairs) / self.written if self.written else 1.0

    @property
    def precision(self) -> float:
        return len(self.pairs) / self.played if self.played else 1.0


# ---- the performance -------------------------------------------------------------------------

def read_performance(path: str | Path) -> list[Played]:
    """The notes of a MIDI file in seconds, through its tempo map (all tracks and channels but
    percussion), in order of onset."""
    from ..formats.midi import parse_smf
    tpq, tracks, metas = parse_smf(read_bytes(path))
    tempos = sorted((tick, values[0]) for tick, kind, values in metas if kind == "tempo")
    marks, seconds, tick0, usq = [0], [0.0], 0, 500_000          # 120 a quarter until a tempo
    for tick, value in tempos:
        seconds.append(seconds[-1] + (tick - tick0) * usq / tpq / 1e6)
        marks.append(tick)
        tick0, usq = tick, value
    rates = [500_000] + [v for _, v in tempos]

    def at(tick: int) -> float:
        k = bisect_right(marks, tick) - 1
        return seconds[k] + (tick - marks[k]) * rates[k] / tpq / 1e6
    notes = sorted((at(s), at(e), pitch, velocity) for track in tracks for s, e, pitch, ch, velocity in track.notes
                   if ch != 9)
    return [Played(f"p{k + 1:06d}", round(s, 6), round(e, 6), pitch, v) for k, (s, e, pitch, v) in enumerate(notes)]


# ---- the written notes -----------------------------------------------------------------------

def written_notes(score: Score, parts: list[str] | None = None) -> list[Written]:
    """The notes a player attacks, at sounding pitch: a tied note counts once, at its start, and a harmonic as it sounds.
    Percussion strokes are left out, as they are of a performance."""
    out = []
    for part in score.parts:
        if parts and part.id not in parts:
            continue
        index = main_at(part)
        base_semis, harmonics = part.transposition_at(0)[1], has_harmonics(part)
        tied_into = set()
        for e in part.events:
            for h in e.heads:
                if h.tie and e.grace != "after":
                    target = tie_target(index, e, h)
                    if target is not None:
                        tied_into.update(x.id for x in target.heads if x.pitch.midi == h.pitch.midi)
        for e in part.events:
            if not e.heads or "cue" in e.marks:
                continue
            semis = part.transposition_at(e.onset)[1] if part.changes or part.transpositions else base_semis
            pitches = [h.pitch.midi + semis for h in e.heads]
            if harmonics:
                pitches = sounds(part.instrument_at(e.onset), e.marks, [(p, h.notehead == "diamond") for p, h in zip(pitches, e.heads)])
            for h, pitch in zip(e.heads, pitches):
                if h.id not in tied_into and not h.pitch.drum and pitch is not None:
                    out.append(Written(id_text("n", h.id), part.id, score.quarters(e.onset), pitch, h.pitch.name))
    out.sort(key=lambda w: (w.onset, w.pitch, w.id))
    return out


# ---- alignment -------------------------------------------------------------------------------

def _numpy():
    resume()
    try:
        import numpy  # noqa: PLC0415
    except ImportError:
        raise MissingComponent("alignment needs NumPy: pip install 'clefcore[align]'") from None
    return numpy


def _groups(keys: list, tolerance: float | None = None) -> list[list[int]]:
    """Indices grouped by equal keys, or by keys within `tolerance` of a group's first."""
    groups, current = [], []
    for k in sorted(range(len(keys)), key=lambda k: keys[k]):
        if current and (keys[k] != keys[current[0]] if tolerance is None else keys[k] - keys[current[0]] > tolerance):
            groups.append(current)
            current = []
        current.append(k)
    if current:
        groups.append(current)
    return groups


def _profiles(np, groups, pitches):
    out = np.zeros((len(groups), 128), dtype=np.float32)
    for g, members in enumerate(groups):
        for k in members:
            out[g, int(pitches[k])] += 1
    return out


def _dtw(np, a, b) -> list[tuple[int, int]]:
    """The path of least cost from (0, 0) to the last pair, inside a band around the diagonal.
    Within a row, a step from the left is a running minimum: acc[j] = T[j] + min over k <= j of
    (base[k] - T[k]), T being the cumulative cost of steps to the right."""
    n, m = len(a), len(b)
    sa, sb = a.sum(1), b.sum(1)
    band = max(n, m) if n * m <= MAX_CELLS else max(50, MAX_CELLS // (2 * max(n, m)))
    inf = np.inf
    lows, rows, moves = [0], [np.array([0.0])], [np.zeros(1, dtype=np.int8)]
    for i in range(1, n + 1):
        centre = round(i * m / n)
        lo, hi = max(1, centre - band), min(m, centre + band)
        if lo > hi:
            lo = hi = min(m, max(1, centre))
        cols = np.arange(lo, hi + 1)
        inter = np.minimum(a[i - 1], b[lo - 1:hi]).sum(1)
        cost = 1.0 - 2.0 * inter / np.maximum(sa[i - 1] + sb[lo - 1:hi], 1)
        plo, prow = lows[-1], rows[-1]

        def prev(c):
            k = c - plo
            ok = (k >= 0) & (k < len(prow))
            return np.where(ok, prow[np.clip(k, 0, len(prow) - 1)], inf)
        diag, up = prev(cols - 1), prev(cols) + STEP_PENALTY
        base = cost + np.minimum(diag, up)
        steps = np.cumsum(cost + STEP_PENALTY)
        best = np.minimum.accumulate(base - steps)
        acc = steps + best
        move = np.where(base - steps > best, 2, np.where(diag <= up, 0, 1)).astype(np.int8)
        lows.append(lo)
        rows.append(acc)
        moves.append(move)
    i, j = n, m
    if not (lows[n] <= m < lows[n] + len(rows[n])) or rows[n][m - lows[n]] == inf:
        j = int(lows[n] + np.argmin(rows[n]))        # the band missed the end: nearest reachable cell
    path = []
    while i > 0 and j > 0:
        path.append((i - 1, j - 1))
        mv = moves[i][j - lows[i]]
        i, j = (i - 1, j - 1) if mv == 0 else ((i - 1, j) if mv == 1 else (i, j - 1))
    return path[::-1]


def align(written: list[Written], played: list[Played]) -> Alignment:
    np = _numpy()
    if not written or not played:
        return Alignment((), tuple(w.id for w in written), tuple(p.id for p in played), (), len(written), len(played))
    wg = _groups([w.onset for w in written])
    pg = _groups([p.onset for p in played], CLUSTER_S)
    a = _profiles(np, wg, [w.pitch for w in written])
    b = _profiles(np, pg, [p.pitch for p in played])
    path = _dtw(np, a, b)
    sa, sb = a.sum(1), b.sum(1)
    qs, ts = [], []
    for i, j in path:
        similarity = 2.0 * float(np.minimum(a[i], b[j]).sum()) / max(float(sa[i] + sb[j]), 1.0)
        if similarity < CONFIDENT:
            continue
        q = float(written[wg[i][0]].onset)
        t = float(np.mean([played[k].onset for k in pg[j]]))
        if (qs and q <= qs[-1]) or (ts and t <= ts[-1]):
            continue
        qs.append(q)
        ts.append(t)
    qs, ts = _clean(qs, ts)
    if len(qs) < 2:                       # no usable anchors: one tempo over the whole piece
        qs = [float(written[0].onset), float(written[-1].onset) + 1e-6]
        ts = [played[0].onset, played[-1].onset + 1e-6]
    pairs = _pair(np, written, played, qs, ts)
    # a second pass: the time map from the notes paired (one anchor a written position), cleaned
    by_q: dict[float, list[float]] = defaultdict(list)
    onset = {p.id: p.onset for p in played}
    position = {w.id: float(w.onset) for w in written}
    for w, p in pairs:
        by_q[position[w]].append(onset[p])
    qs2, ts2 = [], []
    for q in sorted(by_q):
        t = float(np.median(by_q[q]))
        if not ts2 or t > ts2[-1]:
            qs2.append(q)
            ts2.append(t)
    qs2, ts2 = _clean(qs2, ts2)
    if len(qs2) >= 2:
        qs, ts = qs2, ts2
        pairs = _pair(np, written, played, qs, ts)
    paired_w, paired_p = {w for w, _ in pairs}, {p for _, p in pairs}
    return Alignment(tuple(pairs), tuple(w.id for w in written if w.id not in paired_w),
                     tuple(p.id for p in played if p.id not in paired_p),
                     tuple(zip(qs, ts)), len(written), len(played))


def _clean(qs: list[float], ts: list[float], window: int = 8, ratio: float = 1.5) -> tuple[list, list]:
    """Drop anchors whose tempo disagrees with their neighbours': slow on one side and fast on the
    other (a chord paired with the next one). Repeated until none is dropped."""
    for _ in range(10):
        if len(qs) < 4:
            return qs, ts
        slopes = [(ts[k + 1] - ts[k]) / (qs[k + 1] - qs[k]) for k in range(len(qs) - 1)]
        drop = set()
        for k in range(1, len(qs) - 1):
            around = sorted(slopes[max(0, k - window):k + window])
            median = around[len(around) // 2]
            before, after = slopes[k - 1], slopes[k]
            if (before > ratio * median and after * ratio < median) or (after > ratio * median and before * ratio < median):
                drop.add(k)
        if not drop:
            return qs, ts
        qs = [q for k, q in enumerate(qs) if k not in drop]
        ts = [t for k, t in enumerate(ts) if k not in drop]
    return qs, ts


def _pair(np, written: list[Written], played: list[Played], qs: list[float], ts: list[float]) -> list:
    """Each written note to the nearest unpaired played note of its pitch near its expected time."""
    qa, ta = np.array(qs), np.array(ts)
    slopes = np.diff(ta) / np.maximum(np.diff(qa), 1e-9)          # seconds a quarter between anchors
    by_pitch = defaultdict(list)
    for k, p in enumerate(played):
        by_pitch[p.pitch].append(k)
    candidates = []
    for r, w in enumerate(written):
        q = float(w.onset)
        k = int(np.clip(np.searchsorted(qa, q) - 1, 0, len(slopes) - 1))
        t = expected_time(np, qa, ta, slopes, q)
        tolerance = max(0.12, 0.5 * float(slopes[k]))
        for p in by_pitch.get(w.pitch, ()):
            d = abs(played[p].onset - t)
            if d <= tolerance:
                candidates.append((d, r, p))
    candidates.sort()
    used_w, used_p, pairs = set(), set(), []
    for _, r, p in candidates:
        if r in used_w or p in used_p:
            continue
        used_w.add(r)
        used_p.add(p)
        pairs.append((r, played[p].id))
    pairs.sort()
    return [(written[r].id, p) for r, p in pairs]


def expected_time(np, qa, ta, slopes, q: float) -> float:
    if q < qa[0]:
        return float(ta[0] + (q - qa[0]) * slopes[0])
    if q > qa[-1]:
        return float(ta[-1] + (q - qa[-1]) * slopes[-1])
    return float(np.interp(q, qa, ta))


def position_of(anchors: tuple[tuple[float, float], ...], t: float) -> float:
    """The score position (quarters) of a time, through the anchors (extended at both ends)."""
    if not anchors:
        return 0.0
    if len(anchors) == 1:
        return anchors[0][0]
    qs, ts = [a[0] for a in anchors], [a[1] for a in anchors]
    k = min(max(bisect_right(ts, t) - 1, 0), len(ts) - 2)
    span = ts[k + 1] - ts[k]
    return qs[k] + (t - ts[k]) * (qs[k + 1] - qs[k]) / span if span else qs[k]


def time_of(anchors: tuple[tuple[float, float], ...], q: float) -> float | None:
    if len(anchors) < 2:
        return None
    qs, ts = [a[0] for a in anchors], [a[1] for a in anchors]
    k = min(max(bisect_right(qs, q) - 1, 0), len(qs) - 2)
    span = qs[k + 1] - qs[k]
    return ts[k] + (q - qs[k]) * (ts[k + 1] - ts[k]) / span if span else ts[k]


# ---- report ----------------------------------------------------------------------------------

def report(score: Score, written: list[Written], played: list[Played], result: Alignment) -> dict:
    """Per bar: written and paired notes, missing notes (by id and name), extra played notes
    (placed through the time map), and the bar's start in seconds and its tempo."""
    from ..formats.midi import spell
    by_id = {w.id: w for w in written}
    played_by_id = {p.id: p for p in played}
    bars: dict[int, dict] = {}

    def bar_of(q: float) -> int:
        t = Q(q).limit_denominator(1 << 16) * score.tpq                   # ticks
        return score.bar_of(min(max(t, score.bars[0].start), score.bars[-1].end - Q(1, 1 << 16)))

    def entry(i: int) -> dict:
        if i not in bars:
            bars[i] = {"bar": score.bars[i].number, "written": 0, "paired": 0, "missing": [], "extra": []}
        return bars[i]
    for w in written:
        entry(score.bar_of(w.onset * score.tpq))["written"] += 1
    paired = {w for w, _ in result.pairs}
    for w in written:
        if w.id in paired:
            entry(score.bar_of(w.onset * score.tpq))["paired"] += 1
    for wid in result.missing:
        w = by_id[wid]
        entry(score.bar_of(w.onset * score.tpq))["missing"].append({"id": w.id, "part": w.part, "name": w.name})
    for pid in result.extra:
        p = played_by_id[pid]
        q = position_of(result.anchors, p.onset)
        i = bar_of(q)
        entry(i)["extra"].append({"id": p.id, "name": spell(p.pitch, score.key_at(i)).name,
                                  "time": round(p.onset, 3)})
    for i, b in bars.items():
        start, end = (time_of(result.anchors, float(score.quarters(score.bars[i].start))),
                      time_of(result.anchors, float(score.quarters(score.bars[i].end))))
        if start is not None and end is not None and end > start:
            b["start_s"] = round(start, 3)
            b["tempo"] = round(60 * float(score.quarters(score.bars[i].length)) / (end - start), 1)     # quarters a minute
    return {"written_notes": result.written, "played_notes": result.played, "paired": len(result.pairs),
            "recall": round(result.recall, 4), "precision": round(result.precision, 4),
            "missing_count": len(result.missing), "extra_count": len(result.extra),
            "bars": [bars[i] for i in sorted(bars)]}


def from_stored(notes: list) -> list[Played]:
    """Played notes from a project's performance.json ([onset, offset, pitch, velocity], in order)."""
    return [Played(f"p{k + 1:06d}", float(on), float(off), whole(pitch), int(vel))
            for k, (on, off, pitch, vel) in enumerate(sorted(notes))]


def to_stored(played: list[Played]) -> list:
    return [[p.onset, p.offset, p.pitch, p.velocity] for p in played]


def check_file(path: str | Path) -> None:
    if "://" in str(path):
        raise MusicError("a performance is a local file, not an address")
    if Path(path).suffix.lower() not in (".mid", ".midi", ".match"):
        raise MusicError("a performance is a MIDI file (.mid) or a match file (.match); audio is transcribed "
                         "first, by a transcription program")


def load_performance(path: str | Path) -> tuple[list[Played], dict | None]:
    """The played notes of a MIDI or match file, and the match file's own alignment (None for MIDI)."""
    check_file(path)
    if Path(path).suffix.lower() == ".match":
        if isinstance(path, InMemory):
            raise MusicError("a match file is read from a file, not from memory")
        from .matchfile import read_match
        return read_match(path)
    return read_performance(path), None


def align_notes(score: Score, played: list[Played], parts: list[str] | None = None) -> dict:
    written = written_notes(score, parts)
    return report(score, written, played, align(written, played))


def fit(score: Score, played: list[Played], parts: list[str] | None = None) -> dict:
    """How well each bar's written rhythm explains the played times: within a
    bar, the played onsets of the paired notes (one time a written position, the median) are fitted
    to a steady pulse, t = a + b·q; a note's deviation is its distance from the line in beats of
    the meter. Badness = mean + half the largest deviation; fit = 1 / (1 + 4·badness), 1.0 being
    a bar played exactly as written at a steady tempo. A bar with fewer than three paired positions
    has no fit."""
    np = _numpy()
    written = written_notes(score, parts)
    result = align(written, played)
    onset = {p.id: p.onset for p in played}
    by_bar: dict[int, dict[Q, list[float]]] = defaultdict(lambda: defaultdict(list))
    note = {w.id: w for w in written}
    for wid, pid in result.pairs:
        w = note[wid]
        by_bar[score.bar_of(w.onset * score.tpq)][w.onset].append(onset[pid])
    rows = []
    for i in sorted(by_bar):
        points = sorted((float(q), float(np.median(ts))) for q, ts in by_bar[i].items())
        row = {"bar": score.bars[i].number, "positions": len(points)}
        if len(points) >= 3:
            q, t = np.array([p[0] for p in points]), np.array([p[1] for p in points])
            b, a = np.polyfit(q, t, 1)
            beat_s = float(b) * float(score.meter_at(i).beat)
            if beat_s > 0:
                dev = np.abs(t - (a + b * q)) / beat_s
                badness = float(dev.mean()) + 0.5 * float(dev.max())
                row.update(fit=round(1 / (1 + 4 * badness), 3), mean_dev=round(float(dev.mean()), 3),
                           max_dev=round(float(dev.max()), 3), tempo=round(60 / float(b), 1))
        rows.append(row)
    fits = [r["fit"] for r in rows if "fit" in r]
    return {"bars": rows, "mean_fit": round(float(np.mean(fits)), 3) if fits else None,
            "paired": len(result.pairs), "written_notes": result.written, "played_notes": result.played}


def align_file(score: Score, path: str | Path, parts: list[str] | None = None) -> dict:
    check_file(path)
    return align_notes(score, read_performance(path), parts)
