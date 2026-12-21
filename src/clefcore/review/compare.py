"""Compare a score with a reference.

Notes are compared at sounding pitch, with tie chains merged into one note, part by part (in
order) and bar by bar: missing and extra notes, wrong lengths, and spelling differences when the
reference spells its notes (MusicXML or a project, not MIDI). A difference is reported in the
bar whose written notes differ (a note tied across a bar line counts in each bar it covers), so
a changed bar does not drag in its neighbour; a tie that alone changed is reported where the tied
note starts. Structure (bars, meters, keys) is compared too.
"""
from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from pathlib import Path

from ..score.instruments import TABLE as INSTRUMENTS
from ..score.model import Score
from ..editing.cleftext import _bare, address_text, format_whole

Q = Fraction


def load_reference(path: str) -> tuple[Score, bool]:
    """(score, spelled): a MusicXML/MXL file, a notated MIDI file, a .clef project, or a PDF or
    image of printed music (through Audiveris)."""
    low = path.lower()
    if low.endswith((".mid", ".midi")):
        from ..formats.midi import read_midi
        return read_midi(path)[0], False
    if low.endswith(".clef"):
        from ..history.project import Project
        return Project.open(path).score, True
    from ..adapters.omr import is_scan, read_scan
    if is_scan(low):
        return read_scan(path)[0], True
    from ..formats.musicxml_reader import read_musicxml
    return read_musicxml(path)[0], True


def sounding_notes(score: Score, part_index: int, played: bool = False) -> list[tuple[Q, int, Q, str]]:
    """(onset, sounding MIDI number, length with ties merged, written name), times in quarters
    (scores at different resolutions compare). With `played`, the length as MIDI export plays
    it: a staccato or staccatissimo shortens the last note."""
    from ..formats.midi import ARTICULATION_LENGTH
    part = score.parts[part_index]
    events = sorted((e for e in part.events if not e.grace and e.heads and "cue" not in e.marks),
                    key=lambda e: e.onset)
    out = []
    open_ties: dict[tuple[int, int, int], tuple[Q, str]] = {}    # (staff, voice, midi) a tie lands in
    base_semis = INSTRUMENTS[part.instrument].transposition[1]
    for e in events:
        semis = INSTRUMENTS[part.instrument_at(e.onset)].transposition[1] if part.changes else base_semis
        for h in e.heads:
            midi = h.pitch.midi + semis
            start, name = open_ties.pop((e.staff, e.voice, midi), (e.onset, h.pitch.name))
            if h.tie:
                open_ties[(*h.tie_lane(e), midi)] = (start, name)
            else:
                cut = min((ARTICULATION_LENGTH.get(m, Q(1)) for m in e.marks), default=Q(1)) if played else Q(1)
                out.append((start, midi, e.end - start - e.duration * (1 - cut), name))
    for (_, _, midi), (start, name) in open_ties.items():
        out.append((start, midi, 0, name))
    tpq = score.tpq
    return sorted((Q(on, tpq), midi, Q(d, tpq), name) for on, midi, d, name in out)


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


def compare(score: Score, ref: Score, spelled: bool = True) -> dict:
    structure = []
    if len(score.bars) != len(ref.bars):
        structure.append(f"the score has {len(score.bars)} bars, the reference {len(ref.bars)}")
    if score.has_pickup != ref.has_pickup:
        structure.append("one has a pickup bar and the other does not")
    for label, a, b in (("meter", [(score.bars[i].number, m.text) for i, m in score.meters],
                         [(ref.bars[i].number, m.text) for i, m in ref.meters]),
                        ("key", [(score.bars[i].number, k.name) for i, k in score.keys],
                         [(ref.bars[i].number, k.name) for i, k in ref.keys])):
        if a != b:
            structure.append(f"{label}s differ: score {', '.join(f'b{n} {t}' for n, t in a)}; "
                             f"reference {', '.join(f'b{n} {t}' for n, t in b)}")
    if len(score.parts) != len(ref.parts):
        structure.append(f"the score has {len(score.parts)} parts, the reference {len(ref.parts)}")
    bars = []
    matched = total_ref = total_score = 0
    for k in range(min(len(score.parts), len(ref.parts))):
        part = score.parts[k]
        mine = sounding_notes(score, k)
        theirs = sounding_notes(ref, k)
        total_ref += len(theirs)
        total_score += len(mine)
        by_key = {(on, midi): (d, name) for on, midi, d, name in mine}
        as_played = {} if spelled else {(on, midi): d for on, midi, d, _ in sounding_notes(score, k, played=True)}
        ref_keys = {(on, midi): (d, name) for on, midi, d, name in theirs}
        diffs: dict[int, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        mine_pieces, ref_pieces = _pieces(score, mine), _pieces(score, theirs)
        differing = {i for i in set(mine_pieces) | set(ref_pieces) if mine_pieces[i] != ref_pieces[i]}

        def where(on: Q, name: str, staff: int = 1, midi: int = -1, d: Q = Q(0), others=()) -> tuple[int, str]:
            t = on * score.tpq                    # ticks (a Fraction between this score's ticks)
            index = _bars_of(score, on, midi, d, differing, others) if midi >= 0 else score.bar_of(min(t, score.end))
            return score.bars[index].number, _bare(address_text(score, part.id, staff, t, None, name))
        for (on, midi), (d, name) in ref_keys.items():
            if (on, midi) not in by_key:
                if on * score.tpq >= score.end:
                    diffs[score.bars[-1].number + 1]["missing"].append(f"after the end: {name} {format_whole(d)}")
                    continue
                n, addr = where(on, name, midi=midi, d=d, others=mine)
                diffs[n]["missing"].append(f"{addr} {format_whole(d)}" if d else addr)
                continue
            matched += 1
            mine_d, mine_name = by_key[(on, midi)]
            n, addr = where(on, mine_name, midi=midi, d=max(d, mine_d), others=()) if mine_d != d else where(on, mine_name)
            if mine_d != d and as_played.get((on, midi)) != d:     # a MIDI reference plays staccato short
                diffs[n]["lengths"].append(f"{addr} is {format_whole(mine_d)}, reference {format_whole(d)}")
            if spelled and mine_name != name:
                diffs[n]["spelling"].append(f"{addr} is spelled {mine_name}, reference {name}")
        for (on, midi), (d, name) in by_key.items():
            if (on, midi) not in ref_keys:
                n, addr = where(on, name, midi=midi, d=d, others=theirs)
                diffs[n]["extra"].append(addr)
        for n in sorted(diffs):
            bars.append({"bar": n, "part": part.id, **{k: v for k, v in diffs[n].items()}})
    precision = matched / total_score if total_score else 1.0
    recall = matched / total_ref if total_ref else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"structure": structure, "bars": bars, "matched": matched, "reference_notes": total_ref,
            "score_notes": total_score, "note_f1": round(f1, 4), "same": not structure and not bars}


def compare_files(score: Score, reference: str | Path) -> dict:
    ref, spelled = load_reference(str(reference))
    return compare(score, ref, spelled)
