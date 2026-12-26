"""Humdrum **kern export: one spine per part, staff and voice, tagged with
*staffN so that renderers merge the voices of a staff, as humlib and Verovio read it.

Pitches are sounding pitches, also of a transposing instrument, as the representation asks: *ITr says how far away the
player reads them. Keys and chord symbols are at concert pitch with them.

Written: notes, rests (hidden ones with yy), ties, tuplets (as rational durations), grace
notes, cue notes (*cue / *Xcue), articulations, fermatas, slurs, clefs, keys, meters and tempo;
dynamics and hairpins in a **dynam spine after each staff that has them; lyrics in a **text
spine per voice and verse (begin-, -middle-, -end); the sustain pedal (*ped / *Xped); bar lines
(double, final, repeats); title, composer, lyricist and arranger as reference records; groups
as a system decoration. Text directions, chord symbols, rehearsal marks, voltas, segno, coda and
the jumps are written as layout text (!LO:TX) above the staff: Humdrum has no settled encoding
for them that renderers share, so they are kept as readable text rather than a token no renderer
agrees on. Melisma lines are written as __ in the **text spine under the notes they cover. Not
written: the volta brackets themselves (the numbers are kept as layout text), tremolos, and the sound of a harmonic (its
notes are written). A grace note with a slash is q and one without is qq, as humlib and Verovio read them. A slur that
starts inside another one and ends after it has & before both its signs.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from fractions import Fraction

from ..score.harmony import transpose_symbol
from ..score.look import unseen
from ..score.model import BREATHS, FERMATAS, Event, Score, main_at, tie_target
from ..score.notation import notate
from ..score.pitch import CLEFS, SHARP_ORDER, Pitch
from .midi import sounding_pitch

Q = Fraction
ARTIC = {"staccato": "'", "staccatissimo": "`", "tenuto": "~", "accent": "^", "marcato": "^^", **dict.fromkeys(FERMATAS, ";"),
         # ornaments with a whole-tone interval (the model does not keep the interval), breath, arpeggio
         "trill": "T", "mordent": "M", "upper-mordent": "W", "turn": "S", "inverted-turn": "$", **dict.fromkeys(BREATHS, ","),
         "harmonic": "o", "up-bow": "v", "down-bow": "u", "spiccato": "s", "arpeggio": ":", "arpeggio-up": ":", "arpeggio-down": ":", **dict.fromkeys(("arpeggio-across", "arpeggio-across-up", "arpeggio-across-down"), "::")}


STYLES = {"regular": "", "double": "||", "final": "|!", "dashed": ":", "dotted": ".", "heavy": "!", "heavy-heavy": "!!",
          "heavy-light": "!|", "short": "'", "tick": "`", "none": "-"}


def _shown(h, pitch: Pitch) -> str:
    """A head's sounding pitch; a courtesy accidental is shown (X; n for a natural)."""
    text = kern_pitch(pitch)
    if h.courtesy:
        text += ("n" if pitch.alter == 0 else "") + "X"
    return text


def _slur_levels(slurs: list) -> list[int]:
    """For each slur of a voice, how many & it takes: slurs with as many never overlap without one holding the other."""
    ends = [((x.start, not x.from_grace), (x.end, not x.to_grace)) for x in slurs]
    levels: list[int] = []
    for k, (a, b) in enumerate(ends):              # in order of start
        crossed = {levels[i] for i, (c, d) in enumerate(ends[:k]) if c < a < d < b or a < c < b < d}
        levels.append(next(n for n in range(len(crossed) + 1) if n not in crossed))
    return levels


def kern_pitch(p: Pitch) -> str:
    letter = p.step.lower() * (p.octave - 3) if p.octave >= 4 else p.step.upper() * (4 - p.octave)
    return letter + ("#" * p.alter if p.alter > 0 else "-" * -p.alter)


def recip(d: Q) -> str:
    n = notate(d)
    dots = n.dots if n else 0
    base = d / (2 - Q(1, 2 ** dots))
    r = Q(4) / base
    text = str(r.numerator) if r.denominator == 1 else f"{r.numerator}%{r.denominator}"
    return text + "." * dots


def _key(fifths: int) -> str:
    if fifths >= 0:
        return "*k[" + "".join(s.lower() + "#" for s in SHARP_ORDER[:fifths]) + "]"
    return "*k[" + "".join(s.lower() + "-" for s in SHARP_ORDER[::-1][:-fifths]) + "]"


def _clef(name: str) -> str:
    sign, line, octave = CLEFS[name]
    return f"*clef{sign}{'v' * -octave or '^' * octave}{line}"


REFERENCE = (("title", "OTL"), ("subtitle", "OTA"), ("work-number", "OPS"), ("movement-number", "OMV"), ("movement-title", "OMD"),
             ("composer", "COM"), ("lyricist", "LYR"), ("poet", "LYR"), ("translator", "TRN"), ("arranger", "LAR"),
             ("copyright", "YEM"))
SYLLABLE = {"single": "{}", "begin": "{}-", "middle": "-{}-", "end": "-{}"}


def _plain(value: str) -> str:
    """Text on one line of one spine: no tabs or line breaks."""
    return " ".join(value.split())


def _text(value: str) -> str:
    return _plain(value).replace(":", "&colon;")


def _melisma_covered(part, staff: int, voice: int, verse: int) -> set[int]:
    """The events under a melisma line: the notes after a syllable marked extended, up to the next
    syllable of that verse. The model keeps that a syllable is extended, not over how many notes,
    so the span is read off the notes that carry no syllable of their own."""
    covered: set[int] = set()
    lane = sorted((e for e in part.events if e.staff == staff and e.voice == voice and not e.grace),
                  key=lambda e: e.onset)
    extended = False
    for e in lane:
        if e.is_rest:
            continue
        lyr = next((x for x in e.lyrics if x.verse == verse), None)
        if lyr is not None:
            extended = lyr.extend
        elif extended:
            covered.add(e.id)
    return covered


def to_kern(score: Score) -> str:
    from ..score.model import JUMP_TEXT
    from ..score.pitch import MusicError
    if not score.parts:
        raise MusicError("the score has no parts to write")
    for p in score.parts:
        for e in p.events:
            if any(h.pitch.drum for h in e.heads):
                raise MusicError(f"Clefcore does not write percussion as Humdrum, and {p.id} has some; "
                                 "export MusicXML, or name the other parts with --parts")
            if any(h.pitch.quarter_tone for h in e.heads):
                raise MusicError(f"Humdrum has no quarter tones, and {p.id} has one in b{score.bars[score.bar_of(e.onset)].number}; "
                                 "export MusicXML, or change the pitch")
    tpq = score.tpq
    lanes = []      # (part index, staff, voice), left = lowest staff
    staff_number = {}
    n = 0
    for k, p in enumerate(score.parts):
        for s in range(1, p.staves + 1):
            n += 1
            staff_number[(k, s)] = n
    events = {}
    for k, p in enumerate(score.parts):
        for e in p.events:
            events.setdefault((k, e.staff, e.voice), defaultdict(list))[e.onset].append(e)
    # columns: ("kern", lane), ("text", lane, verse), ("dynam", (part, staff))
    columns: list[tuple] = []
    for k in reversed(range(len(score.parts))):
        p = score.parts[k]
        voices = defaultdict(set)
        verses = defaultdict(set)
        for e in p.events:
            voices[e.staff].add(e.voice)
            for x in e.lyrics:
                verses[(e.staff, e.voice)].add(x.verse)
        loud = {d.staff for d in p.directions if d.kind == "dynamic"} | \
            {x.staff for x in p.spans if x.kind in ("cresc", "dim")}
        for s in reversed(range(1, p.staves + 1)):
            for v in sorted(voices.get(s, {1})):
                lanes.append((k, s, v))
                events.setdefault((k, s, v), defaultdict(list))
                columns.append(("kern", (k, s, v)))
                columns += [("text", (k, s, v), verse) for verse in sorted(verses[(s, v)])]
            if s in loud:
                columns.append(("dynam", (k, s)))
    kern_cols = [i for i, c in enumerate(columns) if c[0] == "kern"]
    lane_col = {columns[i][1]: i for i in kern_cols}
    staff_col = {}                       # (part, staff) -> the column of its first voice, for text
    for i in kern_cols:
        k, s, v = columns[i][1]
        if (k, s) not in staff_col or v < columns[staff_col[(k, s)]][1][2]:
            staff_col[(k, s)] = i
    top = staff_col[(0, 1)]              # score-level text: the top staff
    width = len(columns)

    tied_into = set()
    for p in score.parts:
        index = main_at(p)
        for a in p.events:
            for h in a.heads:
                b = tie_target(index, a, h) if h.tie and a.grace != "after" else None
                if b is not None:
                    tied_into.add((b.id, h.pitch.midi))
    melisma = {}                                       # (lane, verse) -> event ids under a melisma line
    for c in columns:
        if c[0] == "text" and (c[1], c[2]) not in melisma:
            k, s, v = c[1]
            melisma[(c[1], c[2])] = _melisma_covered(score.parts[k], s, v, c[2])
    # Lines exist only where notes start (and at bar starts), so every line has a time that
    # its notes give. Anything else goes on the first line at or after its time; past the last
    # line, to the end of the score (key None).
    row_times = sorted({at for lane in lanes for at in events[lane]} | {b.start for b in score.bars})

    def place(t: Q) -> Q | None:
        k = bisect_left(row_times, t)
        return row_times[k] if k < len(row_times) else None

    def after(t: Q) -> Q | None:
        k = bisect_right(row_times, t)
        return row_times[k] if k < len(row_times) else None
    dynam_col = {c[1]: i for i, c in enumerate(columns) if c[0] == "dynam"}
    opens, closes = defaultdict(str), defaultdict(str)      # (lane, time) -> signs
    grace_opens = defaultdict(str)                           # slurs from the grace notes at (lane, time)
    grace_closes = defaultdict(str)                          # slurs to the grace notes at (lane, time)
    dynam = defaultdict(list)                                # (column, time) -> dynamics
    hairpins = defaultdict(list)                             # (column, time) -> hairpin starts
    ends = defaultdict(list)                                 # (column, time) -> hairpin ends
    interp = defaultdict(list)                               # time -> [(column, token)]
    notes = defaultdict(list)                                # time -> [(column, text)]
    for k, p in enumerate(score.parts):
        slurs = defaultdict(list)
        for x in p.spans:
            if x.kind == "slur":
                slurs[x.staff, x.voice, x.end_lane].append(x)
        for (staff, voice, end_lane), alike in slurs.items():
            for x, level in zip(alike, _slur_levels(alike)):
                (grace_opens if x.from_grace else opens)[((k, staff, voice), x.start)] += "&" * level + "("
                (grace_closes if x.to_grace else closes)[((k, *end_lane), x.end)] += "&" * level + ")"
        for x in p.spans:
            if x.kind in ("cresc", "dim"):
                col, start = dynam_col[(k, x.staff)], place(x.start)
                end = place(x.end) or row_times[-1]
                if start is None:
                    continue
                if end <= start:                 # no line between: end on the next one, if any
                    end = after(start)
                hairpins[(col, start)].append("<" if x.kind == "cresc" else ">")
                if end is not None:
                    ends[(col, end)].append("[" if x.kind == "cresc" else "]")
            elif x.kind == "pedal":
                col = staff_col[(k, x.staff)]
                if place(x.start) is None:
                    continue
                interp[place(x.start)].append((col, "*ped"))
                interp[place(x.end)].append((col, "*Xped"))
        for d in p.directions:
            if d.kind == "kept":
                continue
            placed = place(d.at)
            at = row_times[-1] if placed is None else placed   # place can return 0, the first line
            if d.kind == "dynamic":
                dynam[(dynam_col[(k, d.staff)], at)].append(d.value)
            else:
                style = ":i" if d.kind == "expression" else ""
                value = transpose_symbol(d.value, *p.transposition_at(d.at)) if d.kind == "chord" else d.value
                notes[at].append((staff_col[(k, d.staff)], f"!LO:TX:a{style}:t={_text(value)}"))
    tempos = {}
    for t in score.tempos:
        at = place(t.at)
        if at is not None:
            tempos[at] = t
            if t.text:
                notes[at].append((top, f"!LO:TX:a:B:t={_text(t.text)}"))
    clefs_at = defaultdict(dict)                             # time -> {(part, staff): clef}
    for k, p in enumerate(score.parts):
        for a, st, c in p.clefs:
            if a > 0 and place(a) is not None:
                clefs_at[place(a)][(k, st)] = c
    for index, mark in score.rehearsal:
        notes[score.bars[index].start].append((top, f"!LO:TX:a:B:t={_text(mark)}"))
    for v in score.voltas:
        notes[score.bars[v.first].start].append((top, "!LO:TX:a:t=" + (_text(v.text) if v.text else ", ".join(f"{x}." for x in v.numbers))))
    jump_at = {}
    for j in score.jumps:
        bar = score.bars[j.bar]
        text = JUMP_TEXT.get(j.kind) or j.kind.capitalize()
        if j.kind in ("segno", "coda"):
            notes[bar.start].append((top, f"!LO:TX:a:B:t={_text(text)}"))
        else:
            jump_at.setdefault(j.bar, []).append(f"!LO:TX:a:B:t={_text(text)}")

    rows: list[list[str]] = []

    def line(kind: str, tokens: dict[int, str]) -> None:
        null = {"data": ".", "interp": "*", "comment": "!"}[kind]
        rows.append([tokens.get(i, null) for i in range(width)])

    meta = dict(score.meta)
    head = [f"!!!{code}: {_plain(meta[key])}" for key, code in REFERENCE if meta.get(key)]
    decoration = _decoration(score, staff_number)
    if decoration:
        head.append(f"!!!system-decoration: {decoration}")
    rows.append(["**" + c[0] for c in columns])
    line("interp", {i: f"*staff{staff_number[c[1][:2]] if c[0] != 'dynam' else staff_number[c[1]]}"
                    for i, c in enumerate(columns)})
    line("interp", {i: f'*I"{_plain(score.parts[c[1][0]].name)}' for i, c in enumerate(columns)
                    if c[0] == "kern" and c[1][2] == min(v for kk, ss, v in lanes if (kk, ss) == c[1][:2])})
    line("interp", {i: _transposition(score.parts[columns[i][1][0]].transposition_at(0)) for i in kern_cols})
    line("interp", {i: _clef(score.parts[columns[i][1][0]].clef_at(columns[i][1][1], 0)) for i in kern_cols})
    if rows[-2] == ["*"] * width:
        del rows[-2]
    meters = dict(score.meters)
    keys = {i: dict(score.keys_of(score.parts[columns[i][1][0]])) for i in kern_cols}
    cue = {i: False for i in kern_cols}
    for index, bar in enumerate(score.bars):
        if index:                            # the bar line, then what changes after it
            style = _barline(score.bars[index - 1], bar)
            line("data", {i: f"={bar.number or ''}{style}" for i in range(width)})
        moved = {i: p.transposition_at(bar.start) for i in kern_cols if index and (p := score.parts[columns[i][1][0]])
                 and p.transposition_at(bar.start) != p.transposition_at(bar.start - 1)}
        if moved:
            line("interp", {i: _transposition(t) if t != (0, 0) else "*ITrd0c0" for i, t in moved.items()})
        if any(index in keys[i] for i in kern_cols):
            line("interp", {i: _key(keys[i][index].fifths) for i in kern_cols if index in keys[i]})
        if index in meters:
            line("interp", {i: "*MX" if meters[index].free else f"*M{meters[index].numerator}/{meters[index].denominator}" for i in kern_cols})
        if not index and bar.repeat_start:
            line("data", {i: "=!|:" for i in range(width)})
        times = [t for t in row_times[bisect_left(row_times, bar.start):bisect_left(row_times, bar.end)]]
        empty = {lane for lane in lanes if not any(bar.start <= at < bar.end for at in events[lane])}
        for at in times:
            if at in tempos:
                line("interp", {i: f"*MM{float(tempos[at].bpm * tempos[at].unit):g}" for i in kern_cols})
            clef_changes = clefs_at.get(at, {})
            if any(columns[i][1][:2] in clef_changes for i in kern_cols):
                line("interp", {i: _clef(clef_changes[columns[i][1][:2]]) for i in kern_cols
                                if columns[i][1][:2] in clef_changes})
            changes = {}
            for i in kern_cols:
                main = [e for e in events[columns[i][1]].get(at, []) if not e.grace]
                if main and ("cue" in main[0].marks) != cue[i]:
                    cue[i] = not cue[i]
                    changes[i] = "*cue" if cue[i] else "*Xcue"
            pedal = [(c, t) for c, t in interp.get(at, []) if t == "*Xped"] + \
                [(c, t) for c, t in interp.get(at, []) if t == "*ped"]
            for col, token in pedal:
                line("interp", {col: token})
            if changes:
                line("interp", changes)
            for col, text in notes.get(at, []):
                line("comment", {col: text})
            if at == times[-1] and index in jump_at:
                for text in jump_at[index]:
                    line("comment", {top: text})
            graces = {i: [e for e in events[columns[i][1]].get(at, []) if e.grace and e.grace != "after"]
                      for i in kern_cols}
            for g in range(max((len(x) for x in graces.values()), default=0)):
                line("data", {i: _token(score, columns[i][1][0], x[g], tied_into, grace_opens[(columns[i][1], at)] if g == 0 else "",
                                        grace_closes[(columns[i][1], at)] if g == len(x) - 1 else "")
                              for i, x in graces.items() if g < len(x)})
            data = {}
            for i, c in enumerate(columns):
                if c[0] == "kern":
                    lane = c[1]
                    if lane in empty and at == bar.start:
                        data[i] = f"{recip(Q(bar.length, tpq))}r" + ("yy" if lane[2] > 1 else "")
                        continue
                    e = next((e for e in events[lane].get(at, []) if not e.grace), None)
                    if e is not None:
                        data[i] = _token(score, lane[0], e, tied_into, opens[(lane, at)], closes[(lane, at)])
                elif c[0] == "text":
                    e = next((e for e in events[c[1]].get(at, []) if not e.grace), None)
                    x = next((x for x in e.lyrics if x.verse == c[2]), None) if e is not None else None
                    if x is not None:
                        data[i] = SYLLABLE[x.syllabic].format(_plain(x.text) or ".")
                    elif e is not None and e.id in melisma[(c[1], c[2])]:
                        data[i] = "__"                       # a note under a melisma line
                else:
                    tokens = ends.get((i, at), []) + dynam.get((i, at), []) + hairpins.get((i, at), [])
                    if tokens:
                        data[i] = " ".join(tokens)
            line("data", data)
            after = {i: [e for e in events[columns[i][1]].get(at, []) if e.grace == "after"] for i in kern_cols}
            for g in range(max((len(x) for x in after.values()), default=0)):     # grace notes after the note
                line("data", {i: _token(score, columns[i][1][0], x[g], tied_into) for i, x in after.items() if g < len(x)})
    for col, token in interp.get(None, []):  # a pedal that lifts at the end
        line("interp", {col: token})
    last = score.bars[-1]
    final = "=:|!" if last.repeat_end else "==" if last.barline in ("regular", "final") else "=" + STYLES[last.barline]
    line("data", {i: final for i in range(width)})
    line("interp", {i: "*-" for i in range(width)})
    return "\n".join(head + ["\t".join(r) for r in rows]) + "\n"


def _barline(before, bar) -> str:
    """The style of the bar line between two bars (empty: a plain line)."""
    if bar.repeat_start:
        return ":|!|:" if before.repeat_end else "!|:"
    return ":|!" if before.repeat_end else STYLES[before.barline]


def _decoration(score: Score, staff_number) -> str:
    """Groups as a Verovio system decoration: {} a brace, [] a bracket, () bar lines through."""
    index = {p.id: k for k, p in enumerate(score.parts)}
    out = []
    for g in score.groups:
        a, b = index[g.first], index[g.last]
        staves = ",".join(f"s{staff_number[(k, s)]}" for k in range(a, b + 1)
                          for s in range(1, score.parts[k].staves + 1))
        inner = f"({staves})" if g.barline else staves
        out.append({"brace": "{%s}", "bracket": "[%s]", "square": "[%s]"}.get(g.symbol, "%s") % inner)
    return "".join(out)


def _transposition(transposition: tuple[int, int]) -> str:
    """*ITr gives the written pitch relative to the sounding one (a B-flat clarinet: *ITrd1c2)."""
    steps, semis = transposition
    return f"*ITrd{-steps}c{-semis}" if (steps, semis) != (0, 0) else "*"


def _token(score: Score, k: int, e: Event, tied_into: set, opens: str = "", closes: str = "") -> str:
    tpq, part = score.tpq, score.parts[k]
    shown = [_shown(h, sounding_pitch(score, part, e.onset, h.pitch)) for h in e.heads]
    if e.grace:
        sign = "q" if e.grace == "acciaccatura" else "qq"
        dur = recip(Q(e.display, tpq)) if e.display else "8"
        return opens + " ".join(f"{dur}{pitch}{sign}" for pitch in shown) + closes
    dur = recip(Q(e.duration, tpq))
    if e.is_rest:
        return dur + "r" + (";" if any(m in FERMATAS for m in e.marks) else "") + ("," if any(m in BREATHS for m in e.marks) else "") \
            + ("yy" if e.hidden else "")
    marks = "".join(ARTIC[m] for m in e.marks if m in ARTIC)
    out = []
    for h, pitch in zip(e.heads, shown):
        into = h.tie_stop or (e.id, h.pitch.midi) in tied_into
        start = "[" if h.tie and not into else ""
        end = "_" if h.tie and into else "]" if into else ""
        out.append(f"{start}{dur}{pitch}{end}{marks}" + "yy" * unseen(h))
    out[0] = opens + out[0]
    out[-1] = out[-1] + closes
    return " ".join(out)
