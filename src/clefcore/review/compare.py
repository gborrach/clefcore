"""Compare a score with a reference.

Notes are compared at sounding pitch, with tie chains merged into one note, part by part (in
order) and bar by bar: missing and extra notes, wrong lengths, and spelling differences when the
reference spells its notes (MusicXML or a project, not MIDI). A difference is reported in the
bar whose written notes differ (a note tied across a bar line counts in each bar it covers), so
a changed bar does not drag in its neighbour; a tie that alone changed is reported where the tied
note starts. Simultaneous unisons count one by one: equal lengths (and spellings) are paired first.
MIDI import merges unisons that start and end together, so against MIDI those count once.
Structure (bars, meters, keys) is compared too, and so are the signs and texts (signs.py), unless the reference is a MIDI
file or only the notes are asked for. The graphics and the playback are compared on request. `same` is about what was compared, and `not_compared` names the rest.
"""
from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from typing import NamedTuple

from ..files import text_of
from ..score.model import Score
from .kinds import WRITING
from .pairing import Pairing, pair_bars
from ..editing.cleftext import _bare, address_text, format_whole

Q = Fraction


class Source(NamedTuple):
    """A score read for a comparison."""
    score: Score
    spelled: bool                    # False: MIDI, which holds notes without their names and no signs
    name: str
    not_read: tuple[str, ...] = ()   # what the file holds and the score does not
    notes: tuple[str, ...] = ()      # of a scan: what the program that read it said


def read_source(path: str) -> Source:
    """A score from any file that `import` reads, or from a .clef project. Nothing is written."""
    low, name = path.lower(), Path(path).name
    if low.endswith(".clef"):
        from ..history.project import Project
        return Source(Project.open(path).score, True, name)
    if low.endswith(".cleft"):
        from ..formats.textformat import loads
        return Source(loads(text_of(path)), True, name)
    from ..adapters.extras import FORMATS, read_other
    from ..adapters.omr import is_scan, read_scan
    from ..formats.midi import read_midi
    from ..formats.musicxml_reader import read_musicxml
    midi, scan = low.endswith((".mid", ".midi")), is_scan(low)
    score, report = (read_midi if midi else read_scan if scan else read_other if Path(low).suffix in FORMATS else read_musicxml)(path)
    lost = [f"{tag} (bars {', '.join(map(str, bars[:8]))}{'…' if len(bars) > 8 else ''})" for tag, bars in sorted(report.not_represented.items())]
    return Source(score, not midi, name, (*lost, *report.altered), tuple(report.notes) if scan else ())


def load_reference(path: str, notes: list[str] | None = None) -> tuple[Score, bool]:
    """(score, spelled) of `read_source`; what was said of a scan goes to `notes`."""
    source = read_source(path)
    if notes is not None:
        notes += source.notes
    return source.score, source.spelled


def sounding_notes(score: Score, part_index: int) -> list[tuple[Q, int, Q, str]]:
    """(onset, sounding MIDI number, length with ties merged, written name), times in quarters
    (scores at different resolutions compare)."""
    return [note[:4] for note in _sounding(score, part_index)]


def _sounding(score: Score, part_index: int) -> list[tuple[Q, int, Q, str, Q]]:
    """The sounding notes, each with the length MIDI export plays as well: a staccato or
    staccatissimo shortens the last note of a tie chain."""
    from ..formats.midi import ARTICULATION_LENGTH
    part = score.parts[part_index]
    events = sorted((e for e in part.events if not e.grace and e.heads and "cue" not in e.marks),
                    key=lambda e: e.onset)
    out = []
    # (staff, voice, midi) a tie lands in -> the notes that start there; two voices may tie into one
    open_ties: dict[tuple[int, int, int], list[tuple[int, str]]] = defaultdict(list)
    base_semis = part.transposition_at(0)[1]
    for e in events:
        semis = part.transposition_at(e.onset)[1] if part.changes or part.transpositions else base_semis
        for h in e.heads:
            midi = h.pitch.midi + semis
            starts = open_ties.pop((e.staff, e.voice, midi), None) or [(e.onset, h.pitch.name)]
            if h.tie:
                open_ties[(*h.tie_lane(e), midi)] += starts
            else:
                cut = min((ARTICULATION_LENGTH.get(m, Q(1)) for m in e.marks), default=Q(1))
                out += [(start, midi, e.end - start, name, e.end - start - e.duration * (1 - cut))
                        for start, name in starts]
    for (_, _, midi), starts in open_ties.items():
        out += [(start, midi, 0, name, 0) for start, name in starts]
    tpq = score.tpq
    return sorted((Q(on, tpq), midi, Q(d, tpq), name, Q(played, tpq)) for on, midi, d, name, played in out)


def _once(notes: list[tuple[Q, int, Q, str, Q]]) -> list[tuple[Q, int, Q, str, Q]]:
    """The notes without the unisons that MIDI import merges: same onset, pitch and played length."""
    return list({(on, midi, played): (on, midi, d, name, played)
                 for on, midi, d, name, played in reversed(notes)}.values())[::-1]


def _pair(mine: list[tuple[Q, str, Q]], theirs: list[tuple[Q, str, Q]], spelled: bool) -> list[tuple]:
    """Pairs of (length, name, played length) for the notes at one onset and pitch, None for a note
    without a partner. Notes equal in length and name are paired first, then notes equal in length
    (against MIDI also as played), then the rest in order of length."""
    agree = [lambda a, b: a[0] == b[0] and a[1] == b[1]] if spelled else []
    agree += [lambda a, b: a[0] == b[0], lambda a, b: not spelled and (a[2] == b[0] or a[0] == b[2]), lambda a, b: True]
    mine, pairs = list(mine), []
    left = list(theirs)
    for test in agree:
        waiting = []
        for b in left:
            a = next((x for x in mine if test(x, b)), None)
            if a is None:
                waiting.append(b)
            else:
                mine.remove(a)
                pairs.append((a, b))
        left = waiting
    return pairs + [(None, b) for b in left] + [(a, None) for a in mine]


def _pieces(score: Score, notes: list[tuple[Q, int, Q, str]]) -> dict[int, defaultdict]:
    """The sounding notes cut at this score's bar lines, counted bar by bar: what each bar holds,
    whatever ties join it to its neighbours."""
    out: dict[int, defaultdict] = defaultdict(lambda: defaultdict(int))
    last = len(score.bars) - 1
    for on, midi, d, _ in notes:
        t0, t1 = on * score.tpq, (on + d) * score.tpq
        i = score.bar_of(min(t0, score.end))
        while True:
            bar = score.bars[i]
            a, b = max(t0, bar.start), min(t1, bar.end) if i < last else t1
            out[i][(a, midi, max(b - a, 0))] += 1
            if t1 <= bar.end or i >= last:
                break
            i += 1
    return out


def _bars_of(score: Score, on: Q, midi: int, d: Q, differing: set[int], others) -> int:
    """The bar a sounding difference belongs to: the first bar it covers whose written content
    differs; when none does (only a tie changed), the bar where the tied note on the other side
    starts, else its own first bar."""
    t0, t1 = on * score.tpq, (on + max(d, 0)) * score.tpq
    first = score.bar_of(min(t0, score.end))
    i = first
    while i < len(score.bars):
        if i in differing:
            return i
        if t1 <= score.bars[i].end:
            break
        i += 1
    for o_on, o_midi, o_d, _ in others:
        if o_midi == midi and o_on < on + max(d, 0) and on < o_on + max(o_d, 0) and o_on != on:
            return score.bar_of(min(o_on * score.tpq, score.end))
    return first


def bar_keys(score: Score, ref: Score) -> tuple[list[tuple], list[tuple]]:
    """A key for each bar of two scores: how long it is, and which notes start in it or go on from the bar before. Bars with the same key are equal."""
    out = []
    for s in (score, ref):
        held: list[set] = [set() for _ in s.bars]
        for k in range(min(len(score.parts), len(ref.parts))):
            notes = sounding_notes(s, k)
            starts = {(at * s.tpq, midi) for at, midi, *_ in notes}
            for i, pieces in _pieces(s, notes).items():
                held[i].update((k, Q(at - s.bars[i].start) / s.tpq, midi, (at, midi) in starts) for at, midi, _ in pieces)
        out.append([(s.quarters(b.length), frozenset(x)) for b, x in zip(s.bars, held)])
    return out[0], out[1]


def compare(score: Score, ref: Score, spelled: bool = True, kinds: tuple[str, ...] = ("notes", "notation"), score_spelled: bool = True) -> dict:
    """What is missing or extra in a score against a reference. When their numbers of bars differ, the bars that are equal in both show where the
    others belong. The time from the start decides instead where no bar is equal, or where more notes match in that way."""
    out = {**_compare(score, ref, spelled, kinds, score_spelled), "bars_missing": [], "bars_extra": [], "bars_unpaired": []}
    if len(score.bars) == len(ref.bars) or not (pairs := pair_bars(score, ref, *bar_keys(score, ref))):
        return out
    paired = _compare(pairs.score, pairs.ref, spelled, kinds, score_spelled, pairs)
    if paired["matched"] < out["matched"]:
        return out
    other = {a: b for a, b in zip(pairs.score_numbers, pairs.ref_numbers) if a != b}
    for row in (*paired["bars"], *paired["signs"]):
        if row["bar"] in other:
            row["reference_bar"] = other[row["bar"]]
    return {**paired, "structure": [_bar_count(score, ref), *paired["structure"]], "reference_notes": out["reference_notes"],
            "score_notes": out["score_notes"], "note_f1": _f1(paired["matched"], out["score_notes"], out["reference_notes"]), "same": False,
            "bars_missing": list(pairs.missing), "bars_extra": list(pairs.extra), "bars_unpaired": list(pairs.unpaired)}


def _bar_count(score: Score, ref: Score) -> str:
    return f"the score has {len(score.bars)} bars, the reference {len(ref.bars)}"


def _f1(matched: int, total_score: int, total_ref: int) -> float:
    precision = matched / total_score if total_score else 1.0
    recall = matched / total_ref if total_ref else 1.0
    return round(2 * precision * recall / (precision + recall) if precision + recall else 0.0, 4)


def _compare(score: Score, ref: Score, spelled: bool, kinds: tuple[str, ...], score_spelled: bool, pairs: Pairing | None = None) -> dict:
    """Two scores by the time from their start. With `pairs` they are what remains of two others, and the bars of the reference are named as there."""
    from .signs import differences, not_held, score_texts, unlisted, writing
    with_signs = [s for s, holds in ((score, score_spelled), (ref, spelled)) if holds] or [score, ref]
    spelled = spelled and score_spelled
    structure: list[str] = []
    if len(score.bars) != len(ref.bars):
        structure.append(_bar_count(score, ref))
    names = [b.number for b in ref.bars] if pairs is None else pairs.ref_numbers
    if score.has_pickup != ref.has_pickup:
        structure.append("one has a pickup bar and the other does not")

    def differ(what: str, a: list[tuple[int, str]], b: list[tuple[int, str]]) -> None:
        if [(score.bars[i].number, t) for i, t in a] != [(ref.bars[i].number, t) for i, t in b]:
            mine, theirs = (", ".join(f"b{n} {t}" for n, t in x) or "none" for x in ([(score.bars[i].number, t) for i, t in a], [(names[i], t) for i, t in b]))
            structure.append(f"{what} differ: score {mine}; reference {theirs}")
    differ("meters", [(i, m.text) for i, m in score.meters], [(i, m.text) for i, m in ref.meters])
    differ("keys", [(i, k.name) for i, k in score.keys], [(i, k.name) for i, k in ref.keys])
    for p, q in zip(score.parts, ref.parts):
        differ(f"keys of {p.id} alone", *([(i, k.name if k else "off") for i, k in x.keys] for x in (p, q)))
    if len(score.parts) != len(ref.parts):
        structure.append(f"the score has {len(score.parts)} parts, the reference {len(ref.parts)}")
    bars = []
    matched = total_ref = total_score = 0
    for k in range(min(len(score.parts), len(ref.parts))):
        part = score.parts[k]
        full_mine, full_theirs = _sounding(score, k), _sounding(ref, k)
        if not spelled:
            full_mine, full_theirs = _once(full_mine), _once(full_theirs)
        mine, theirs = [note[:4] for note in full_mine], [note[:4] for note in full_theirs]
        total_ref += len(theirs)
        total_score += len(mine)
        groups: dict[tuple[Q, int], tuple[list, list]] = defaultdict(lambda: ([], []))
        for side, notes in enumerate((full_mine, full_theirs)):
            for on, midi, *rest in notes:
                groups[(on, midi)][side].append(tuple(rest))
        diffs: dict[int, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        mine_pieces, ref_pieces = _pieces(score, mine), _pieces(score, theirs)
        differing = {i for i in set(mine_pieces) | set(ref_pieces) if mine_pieces[i] != ref_pieces[i]}

        def where(on: Q, name: str, staff: int = 1, midi: int = -1, d: Q = Q(0), others=()) -> tuple[int, str]:
            t = on * score.tpq                    # ticks (a Fraction between this score's ticks)
            index = _bars_of(score, on, midi, d, differing, others) if midi >= 0 else score.bar_of(min(t, score.end))
            return score.bars[index].number, _bare(address_text(score, part.id, staff, t, None, name))
        for (on, midi), (here, there) in sorted(groups.items()):
            for a, b in _pair(here, there, spelled):
                if a is None:
                    d, name, _ = b
                    if on * score.tpq >= score.end:
                        diffs[score.bars[-1].number + 1]["missing"].append(f"after the end: {name} {format_whole(d)}")
                        continue
                    n, addr = where(on, name, midi=midi, d=d, others=mine)
                    diffs[n]["missing"].append(f"{addr} {format_whole(d)}" if d else addr)
                elif b is None:
                    n, addr = where(on, a[1], midi=midi, d=a[0], others=theirs)
                    diffs[n]["extra"].append(addr)
                else:
                    matched += 1
                    (mine_d, mine_name, played), (d, name, ref_played) = a, b
                    n, addr = where(on, mine_name, midi=midi, d=max(d, mine_d)) if mine_d != d else where(on, mine_name)
                    if mine_d != d and (spelled or played != d and ref_played != mine_d):     # MIDI plays staccato short
                        diffs[n]["lengths"].append(f"{addr} is {format_whole(mine_d)}, reference {format_whole(d)}")
                    if spelled and mine_name != name:
                        diffs[n]["spelling"].append(f"{addr} is spelled {mine_name}, reference {name}")
        for n in sorted(diffs):
            bars.append({"bar": n, "part": part.id, **{k: v for k, v in diffs[n].items()}})
    signs: list[dict] = []
    if not spelled:                                   # MIDI holds no signs, so none is missing there or extra here
        not_compared = not_held(with_signs, kinds)
    else:
        structure += score_texts(score, ref) if "notation" in kinds else []
        otherwise = writing(score, ref, {(row["part"], row["bar"]) for row in bars})
        signs = differences(score, ref, kinds, otherwise if "all" in kinds else [])
        not_compared = unlisted(score, ref, kinds) + ([WRITING] if otherwise and "all" not in kinds else [])
    return {"structure": structure, "bars": bars, "signs": signs, "matched": matched, "reference_notes": total_ref,
            "score_notes": total_score, "note_f1": _f1(matched, total_score, total_ref), "same": not structure and not bars and not signs,
            "not_compared": not_compared}


def compare_files(score: Score, reference: str | Path, kinds: tuple[str, ...] = ("notes", "notation")) -> dict:
    ref, spelled = load_reference(str(reference))
    return compare(score, ref, spelled, kinds)
