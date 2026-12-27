"""Descriptive text: the score in full sentences, for screen readers.

One paragraph a bar. It opens with what changes at the bar start (key, time signature, tempo,
repeat, ending, rehearsal mark, segno or coda), then reads each part, staff and voice in order,
moment by moment: the beat, then what starts there (dynamics, words, slurs, hairpins, pedal),
then the note, chord or rest with its value, articulations, ties and lyric syllable. It closes
with what is at the bar end (bar line, end of repeat, jumps).

Words, not symbols: "F sharp 5", "dotted quarter", "triplet eighth", "beat 2 and a half" ("during
beat 2" for a mark placed off any written grid; marks a hair off a note go with the note). Pitch
and key are as a player reads them; concert=True gives them as they sound. A voice that rests for
the whole bar is said in one sentence; a hidden rest is not read.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from fractions import Fraction
from math import prod

from ..editing.cleftext import bar_shift
from ..score.kept import KEPT, home, names as kept_names
from ..formats.midi import sounding_pitch
from ..score.harmony import NO_CHORD, inversion, transpose_symbol
from ..score.look import ORNAMENT_ACCIDENTALS, chosen, unseen
from ..score.model import BREATHS, CAESURAS, Event, Score
from ..score.notation import explicit, lane_groups, notate
from ..score.pitch import Pitch

Q = Fraction

ALTER = {-2: " double flat", -1: " flat", 0: "", 1: " sharp", 2: " double sharp", -1.5: " three-quarter flat", -0.5: " quarter flat", 0.5: " quarter sharp",
         1.5: " three-quarter sharp"}
VALUE = {"breve": "breve", "whole": "whole note", "half": "half note", "quarter": "quarter note",
         "eighth": "eighth note", "16th": "sixteenth note", "32nd": "32nd note", "64th": "64th note",
         "128th": "128th note"}
REST = {"breve": "breve rest", "whole": "whole rest", "half": "half rest", "quarter": "quarter rest",
        "eighth": "eighth rest", "16th": "sixteenth rest", "32nd": "32nd rest", "64th": "64th rest",
        "128th": "128th rest"}
TUPLET = {(3, 2): "triplet", (5, 4): "quintuplet", (6, 4): "sextuplet", (7, 4): "septuplet", (2, 3): "duplet",
          (4, 3): "quadruplet", (9, 8): "nonuplet"}
MARKS = {"staccato": "staccato", "staccatissimo": "staccatissimo", "tenuto": "tenuto", "accent": "accent",
         "marcato": "marcato", "fermata": "fermata", "fermata-short": "short fermata", "fermata-long": "long fermata",
         "cue": "cue note, not played", "trill": "trill",
         "mordent": "mordent", "upper-mordent": "upper mordent", "turn": "turn", "inverted-turn": "inverted turn",
         "breath": "then a breath", "caesura": "then a caesura",
         "breath-tick": "then a breath (tick)", "breath-upbow": "then a breath (like an up-bow)", "breath-salzedo": "then a breath (Salzedo)",
         "caesura-thick": "then a thick caesura", "caesura-short": "then a short caesura", "caesura-curved": "then a curved caesura",
         "caesura-single": "then a caesura with one stroke", "arpeggio": "arpeggiated",
         "arpeggio-up": "arpeggiated upwards", "arpeggio-down": "arpeggiated downwards",
         "arpeggio-bracket": "not arpeggiated", "arpeggio-across": "arpeggiated with the notes of the other staff or voice",
         "arpeggio-across-up": "arpeggiated upwards with the notes of the other staff or voice",
         "arpeggio-across-down": "arpeggiated downwards with the notes of the other staff or voice",
         "arpeggio-bracket-across": "not arpeggiated, with the notes of the other staff or voice",
         "tremolo1": "tremolo, one stroke", "tremolo2": "tremolo, two strokes", "tremolo3": "tremolo, three strokes",
         "tremolo4": "tremolo, four strokes",
         "lv": "let ring", "harmonic": "harmonic", "up-bow": "up-bow", "down-bow": "down-bow", "open-string": "open string",
         "stopped": "stopped", "snap-pizzicato": "snap pizzicato", "soft-accent": "soft accent", "spiccato": "spiccato", "stress": "stressed", "unstress": "unstressed"}
ORNAMENTS = {m for names in ORNAMENT_ACCIDENTALS.values() for m in names}
NOTEHEAD_WORDS = {"none": "no head", "diamond": "diamond head", "cross": "cross head", "x": "x head", "slash": "slash head",
                  "triangle": "triangle head", "circle-x": "circled x head", "paren": "in parentheses"}
DYNAMICS = {"pppppp": "pianissississississimo", "ppppp": "pianississississimo", "pppp": "pianissississimo",
            "ppp": "pianississimo", "pp": "pianissimo", "p": "piano", "mp": "mezzo piano", "mf": "mezzo forte",
            "f": "forte", "ff": "fortissimo", "fff": "fortississimo", "ffff": "fortissississimo",
            "fffff": "fortississississimo", "ffffff": "fortissississississimo", "sf": "sforzando",
            "sfz": "sforzato", "sffz": "sforzatissimo", "fp": "forte piano", "sfp": "sforzando piano",
            "rfz": "rinforzando", "rf": "rinforzando", "fz": "forzando", "sfpp": "sforzando pianissimo", "sfzp": "sforzato piano",
            "pf": "piano forte", "n": "niente"}
CLEFS = {"treble": "treble clef", "bass": "bass clef", "alto": "alto clef", "tenor": "tenor clef",
         "treble8vb": "treble clef, an octave lower", "treble8va": "treble clef, an octave higher",
         "bass8vb": "bass clef, an octave lower", "percussion": "percussion clef", "soprano": "soprano clef",
         "mezzo": "mezzo-soprano clef", "baritone": "baritone clef",
         "bass8va": "bass clef, an octave higher", "treble15ma": "treble clef, two octaves higher",
         "treble15mb": "treble clef, two octaves lower", "bass15ma": "bass clef, two octaves higher",
         "bass15mb": "bass clef, two octaves lower", "french": "French violin clef",
         "baritone-c": "baritone C clef", "subbass": "subbass clef"}
JUMPS = {"segno": "segno", "coda": "coda", "fine": "Fine", "tocoda": "to coda", "dc": "da capo",
         "ds": "dal segno", "dc-al-fine": "da capo al fine", "dc-al-coda": "da capo al coda",
         "ds-al-fine": "dal segno al fine", "ds-al-coda": "dal segno al coda"}
BARLINES = {"double": "double bar line", "final": "final bar line", "dashed": "dashed bar line",
            "dotted": "dotted bar line", "heavy": "heavy bar line", "none": "no bar line", "heavy-heavy": "two heavy bar lines",
            "heavy-light": "heavy and light bar line", "short": "short bar line", "tick": "bar line at the top of the staff"}
SPANS = {"slur": ("slur begins", "slur ends"), "cresc": ("crescendo begins", "crescendo ends"),
         "dim": ("diminuendo begins", "diminuendo ends"), "pedal": ("pedal down", "pedal up"),
         "8va": ("octave higher begins", "octave higher ends"), "8vb": ("octave lower begins", "octave lower ends"),
         "15ma": ("two octaves higher begins", "two octaves higher ends"),
         "15mb": ("two octaves lower begins", "two octaves lower ends"),
         "gliss": ("glissando begins", "glissando ends"), "slide": ("slide begins", "slide ends"), "trill": ("trill line begins", "trill line ends"),
         "rit": ("ritardando begins", "ritardando ends"), "accel": ("accelerando begins", "accelerando ends"),
         "rall": ("rallentando begins", "rallentando ends"),
         "tremolo": ("two-note tremolo begins", "two-note tremolo ends"),
          "beam": ("beam begins", "beam ends")}
NUMBERS = ["no", "one", "two", "three", "four", "five", "six", "seven"]
NOT_UNDERSTOOD = "also here, not understood: "        # before the names of what is kept from a file


def pitch_words(p: Pitch) -> str:
    if p.drum:
        return p.drum.replace("-", " ")
    return f"{p.step}{ALTER[p.alter]} {p.octave}"


def value_words(d: Q, rest: bool = False, tuplets: tuple[tuple[int, int], ...] = ()) -> str:
    """'dotted quarter note', 'triplet eighth note', 'half rest'; a value that needs ties: in quarters. `tuplets` are the ratios
    of those that the note is in, the outer first: 'triplet sixteenth note inside a triplet'."""
    n = explicit(d, prod(a for a, _ in tuplets), prod(b for _, b in tuplets)) if tuplets else None
    outer = "".join(f" inside a {TUPLET.get(x, f'tuplet of {x[0]} in the time of {x[1]}')}" for x in reversed(tuplets[:-1])) if n else ""
    n = replace(n, actual=tuplets[-1][0], normal=tuplets[-1][1]) if n else notate(d)
    if n is None:
        return f"{d} quarters" + (" of rest" if rest else "")
    name = (REST if rest else VALUE)[n.type]
    dots = ("dotted ", "double dotted ", "triple dotted ")[n.dots - 1] if n.dots else ""
    tuplet = ""
    if n.tuplet:
        tuplet = TUPLET.get((n.actual, n.normal), f"{n.actual} in the time of {n.normal}") + " "
    return tuplet + dots + name + outer


def beat_words(score: Score, index: int, offset: int) -> str:
    """The beat of a position `offset` ticks into a bar, in words."""
    unit = score.meter_at(index).beat
    printed = score.quarters(offset + bar_shift(score, index))
    beat = int(printed // unit) + 1
    rest = (printed - (beat - 1) * unit) / unit
    if not rest:
        return f"beat {beat}"
    named = {Q(1, 2): "and a half", Q(1, 4): "and a quarter", Q(3, 4): "and three quarters",
             Q(1, 3): "and a third", Q(2, 3): "and two thirds"}
    if rest in named:
        return f"beat {beat} {named[rest]}"
    if rest.denominator > 32:             # off any written grid (a mark placed inside a held note)
        return f"during beat {beat}"
    return f"beat {beat} and {rest.numerator}/{rest.denominator}"


def key_words(key) -> str:
    tonic = key.name.rstrip("m")
    tonic = tonic[0] + {"#": " sharp", "b": " flat", "": ""}[tonic[1:]]
    count = abs(key.fifths)
    signs = "no sharps or flats" if not count else f"{NUMBERS[count]} {'sharp' if key.fifths > 0 else 'flat'}" \
        + ("s" if count > 1 else "")
    return f"{tonic} {key.mode}, {signs}" + (", not printed" if key.hidden else "")


def _lane_names(p, staff: int, voice: int, voices: int) -> str:
    if p.staves == 2:
        where = "right hand" if staff == 1 else "left hand"
    elif p.staves > 2:
        where = f"staff {staff}"
    else:
        where = ""
    if voices > 1:
        where = f"{where}, voice {voice}" if where else f"voice {voice}"
    return where


def _event_words(e: Event, tpq: int, tuplets: tuple[tuple[int, int], ...] = ()) -> str:
    after = [m for m in e.marks if m in (*BREATHS, *CAESURAS)]     # said last: they come after the note
    if e.is_rest:
        words = "rest for the whole bar" if e.whole_bar else value_words(Q(e.duration, tpq), rest=True, tuplets=tuplets)
        return words + "".join(f", {MARKS.get(m, m)}" for m in e.marks if m not in after) \
            + "".join(f", {MARKS[m]}" for m in after)
    heads = []
    for h in e.heads:
        w = pitch_words(h.pitch)
        if h.courtesy:
            w += f" ({'editorial' if h.courtesy == 'editorial' else 'courtesy'} accidental)"
        if h.notehead:
            w += f" ({NOTEHEAD_WORDS.get(h.notehead, h.notehead)})"
        if h.fingering:
            w += f" (finger {h.fingering})"
        if h.tie and len(e.heads) > 1 and not all(x.tie for x in e.heads):
            w += " tied to the next"
        if h.tie_stop:
            w += " (tied from before)"
        if unseen(h):
            w += " (not printed)"
        heads.append(w)
    notes = heads[0] if len(heads) == 1 else "chord of " + ", ".join(heads[:-1]) + " and " + heads[-1]
    if e.grace:
        kind = {"acciaccatura": "acciaccatura", "after": "grace note after it,"}.get(e.grace, "appoggiatura")
        words = f"{kind} {notes}, {value_words(Q(e.display, tpq) if e.display else Q(1, 2)).replace(' note', '')}"
    else:
        words = f"{notes}, {value_words(Q(e.duration, tpq), tuplets=tuplets)}"
    given = [f"a {value.replace('-', ' ')} {name[11:]}" for name, value in e.look if name in ORNAMENT_ACCIDENTALS]
    words += "".join(f", {MARKS.get(m, m)}" + (" with " + " and ".join(given) if given and m in ORNAMENTS else "")
                     for m in e.marks if m not in after)
    if e.look and chosen(e.look, "cross-staff"):
        words += ", drawn on the other staff"
    if len(e.heads) == 1 and e.heads[0].tie:
        words += ", tied to the next"
    elif len(e.heads) > 1 and all(h.tie for h in e.heads):
        words += ", all tied to the next"
    for ly in sorted(e.lyrics, key=lambda x: x.verse):
        verse = f"verse {ly.verse} " if ly.verse > 1 or len(e.lyrics) > 1 else ""
        dash = "-" if ly.syllabic in ("begin", "middle") else ""
        words += f", {verse}syllable \"{ly.text}{dash}\"" + (", held" if ly.extend else "")
    return words + "".join(f", {MARKS[m]}" for m in after)


def _ratios(e: Event, tuplets, groups) -> tuple[tuple[int, int], ...]:
    """The ratios of the tuplets that a note is in, the outer first: those written, or the one that its length implies."""
    if e.grace or e.whole_bar or e.id not in groups:
        return ()
    around = sorted((t for t in tuplets if t.start <= e.onset < t.end), key=lambda t: (t.start, -t.end))
    return tuple((t.actual, t.normal) for t in around) or (groups[e.id][:2],)


def _sentence(text: str) -> str:
    text = text.strip()
    return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")


def _key_sentences(score: Score, parts, index: int, opening: bool, concert: bool) -> list[str]:
    """The key signature of a bar where one is printed or the text begins: once when the parts share it, otherwise the key at
    concert pitch and that of each part that reads another one, or has one of its own."""
    def key_for(p, i):
        return score.key_of(p, i) if concert else score.written_key(p, i)
    pitched = [p for p in parts if not p.unpitched]
    now, changed = score.key_at(index), index in dict(score.keys)
    read = {(k.fifths, k.mode, k.hidden) for k in (key_for(p, index) for p in pitched)}
    shared = len(read) == 1 and not any(p.own_key(index) for p in pitched)
    if shared:
        now = key_for(pitched[0], index)
        changed |= bool(index) and key_for(pitched[0], index - 1).fifths != now.fifths
    out = [("key signature " if changed else "key ") + key_words(now)] if changed or opening else []
    for p in pitched:
        name, key = p.name or p.instrument, key_for(p, index)
        here = index in dict(p.keys)
        if p.own_key(index):
            if here or opening or key.fifths != key_for(p, index - 1).fifths:
                out.append(f"{name}, its own key {key_words(key)}")
            continue
        if here and not opening:
            out.append(f"{name} in the key of the other parts again")
        if not shared and key.fifths != now.fifths and (here or changed or opening or key.fifths != key_for(p, index - 1).fifths):
            out.append(f"{name}, written in {key_words(key)}")
    return out


def describe(score: Score, first: int | None = None, last: int | None = None, part: str | None = None,
             concert: bool = False) -> str:
    """Bars first..last (numbers; default all) as paragraphs of sentences."""
    parts = [p for p in score.parts if not part or p.id == part]
    out = []
    numbers = [b.number for b in score.bars]
    i0 = next((k for k, n in enumerate(numbers) if first is None or n >= first), len(numbers))
    i1 = max((k for k, n in enumerate(numbers) if last is None or n <= last), default=-1)
    if i0 == 0:
        head = []
        title, composer = score.meta_value("title"), score.meta_value("composer")
        if title:
            head.append(f"{title}" + (f", by {composer}" if composer else ""))
        elif composer:
            head.append(f"By {composer}")
        names = [p.name or p.instrument for p in parts]
        head.append(f"{len(score.bars)} bars, for {', '.join(names[:-1]) + ' and ' + names[-1] if len(names) > 1 else names[0]}"
                    if names else f"{len(score.bars)} bars")
        if score.has_pickup:
            head.append("The music starts with a pickup bar")
        out.append(" ".join(_sentence(x) for x in head))
    volta_at = {v.first: v for v in score.voltas}
    volta_end = {v.last: v for v in score.voltas}
    movement_at = {m.first: (n, m) for n, m in enumerate(score.movements, 1)}
    meters = dict(score.meters)
    rehearsal = dict(score.rehearsal)
    clefs_said: dict[tuple[str, int], str] = {}
    for index in range(i0, i1 + 1):
        bar = score.bars[index]
        if index in movement_at:
            n, m = movement_at[index]
            out.append(f"Movement {n}: {m.title}")
        s: list[str] = [f"Bar {bar.number}" + (" (pickup)" if index == 0 and score.has_pickup else "")]
        if index in rehearsal:
            s.append(f"rehearsal mark {rehearsal[index]}")
        s += _key_sentences(score, parts, index, index == i0, concert)
        if index in meters or index == i0:
            m = score.meter_at(index)
            name = {"common": "common time", "cut": "cut time", "free": "no meter", "x": "no meter, a large X"}.get(m.symbol)
            if name is None:
                name = f"{m.text} time" if len(m.groups) > 1 else f"{m.numerator} {m.denominator} time"
            s.append(name + (", not printed" if m.hidden else ""))
        for t in score.tempos:
            if bar.start <= t.at < bar.end:
                words = t.text + ", " if t.text else ""
                where = f", from {beat_words(score, index, t.at - bar.start)}" if t.at > bar.start else ""
                if t.old_unit:
                    s.append(f"tempo {words}{value_words(t.old_unit).replace(' note', '')} of before equals {value_words(t.unit).replace(' note', '')}, "
                             f"played at {float(t.bpm):g}{where}")
                    continue
                s.append((f"tempo {words}{value_words(t.unit).replace(' note', '')} equals {t.printed}"
                         + (f", played at {float(t.bpm):g}" if t.plays_otherwise else ", not printed" if t.playback_only else "")
                         if t.bpm else f"tempo {t.text}") + where)
        if bar.repeat_start:
            s.append("repeat begins")
        if index in volta_at:
            v = volta_at[index]
            s.append(f"ending {' and '.join(str(n) for n in v.numbers)} begins" + (f", {v.text}" if v.text else ""))
        for j in score.jumps:
            if j.bar == index and j.kind in ("segno", "coda"):
                s.append(f"{JUMPS[j.kind]} {j.name}".rstrip())
        out_bar = [" ".join(_sentence(x) for x in s)]
        closing: list[str] = []                   # what is kept from a file at the end of the bar
        for p in parts:
            evs = score.bar_events(p.id)[index]
            lanes: dict[tuple[int, int], list[Event]] = defaultdict(list)
            for e in evs:
                lanes[(e.staff, e.voice)].append(e)
            voices = defaultdict(int)
            for staff, voice in lanes:
                voices[staff] += 1
            said_part = False
            seen = {lane: any(not (e.is_rest and e.hidden) for e in rows) for lane, rows in lanes.items()}
            speaks = {}                               # staff -> the voice that says what belongs to the staff
            for staff, voice in sorted(lanes, key=lambda lane: (not seen[lane], lane)):
                speaks.setdefault(staff, voice)
            for (staff, voice), lane in sorted(lanes.items()):
                first_lane = speaks[staff] == voice
                if not seen[staff, voice] and not first_lane:
                    continue
                tuplets = [t for t in p.tuplets if (t.staff, t.voice) == (staff, voice) and bar.start <= t.start < bar.end]
                groups, _ = lane_groups(lane, tuplets, score.tpq)
                if concert:
                    lane = [replace(e, heads=tuple(replace(h, pitch=sounding_pitch(score, p, e.onset, h.pitch)) for h in e.heads)) for e in lane]
                moments: dict[Q, list[str]] = defaultdict(list)
                clef = p.clef_at(staff, bar.start)
                opening = ""                      # a clef is said once, and again when it changes
                if clefs_said.get((p.id, staff)) != clef and first_lane:
                    opening = CLEFS.get(clef, f"{clef} clef") + ". "
                    clefs_said[(p.id, staff)] = clef
                for at, st, c in p.clefs:
                    if st == staff and bar.start < at < bar.end and first_lane:
                        moments[at].append(CLEFS.get(c, f"{c} clef"))
                        clefs_said[(p.id, staff)] = c
                if first_lane:
                    for d in p.directions:
                        if d.kind == KEPT and d.at == bar.end and (home(d) < d.at or d.at == score.end) and d.staff == staff:
                            closing.append((f"{p.name or p.instrument}, " if len(parts) > 1 else "") + NOT_UNDERSTOOD + ", ".join(kept_names(d)))
                        if d.staff == staff and bar.start <= d.at < bar.end and home(d) >= bar.start:
                            if d.kind == "dynamic":
                                moments[d.at].append(DYNAMICS.get(d.value, d.value))
                            elif d.kind == "chord":
                                spelled = chosen(d.look, "spelling")
                                place = ("first", "second", "third", "fourth", "fifth", "sixth")[inversion(d.value) - 1] if inversion(d.value) else ""
                                symbol = transpose_symbol(d.value, *p.transposition_at(d.at)) if concert else d.value
                                moments[d.at].append(f"chord symbol {symbol}" + (f", {place} inversion" if place else "")
                                                     + (f', written "{spelled.strip()}"' if spelled and d.value == NO_CHORD else ""))
                            elif d.kind == "figured-bass":
                                moments[d.at].append(f"figured bass {d.value}")
                            elif d.kind == KEPT:
                                moments[d.at].append(NOT_UNDERSTOOD + ", ".join(kept_names(d)))
                            else:
                                moments[d.at].append(f"the words \"{d.value}\"")
                for x in p.spans:
                    # hairpins and pedal belong to the staff (voice 0): said with its first voice
                    mine = (x.staff, x.voice) == (staff, voice) or (x.voice == 0 and x.staff == staff and first_lane)
                    if mine and bar.start <= x.start < bar.end:
                        moments[x.start].append(f'"{x.text}" with a line begins' if x.kind == "dashes" else SPANS.get(x.kind, (x.kind + " begins",))[0])
                    end_lane = x.end_lane if x.voice else (x.staff, voice if first_lane else -1)
                    if end_lane == (staff, voice) and bar.start <= x.end and x.end != x.start and (x.end < bar.end or x.end == score.end):
                        ends = f'"{x.text}" ends' if x.kind == "dashes" else SPANS.get(x.kind, ("", x.kind + " ends"))[1]
                        if x.end < bar.end:
                            moments[x.end].append(ends)
                        else:                     # with the last bar: no other one says it
                            where = [p.name or p.instrument] * (len(parts) > 1) + [_lane_names(p, staff, voice, 1)] * (p.staves > 1)
                            closing.append(" ".join([", ".join(where) + ":"] * bool(where) + [ends]))
                onsets = sorted({e.onset for e in lane if not (e.is_rest and e.hidden)})
                for at in [t for t in moments if t not in onsets and onsets]:
                    near = min(onsets, key=lambda o: abs(o - at))
                    if abs(near - at) <= Q(score.tpq, 16):        # placed a hair off a note in the source
                        moments[near] = moments.pop(at) + moments.get(near, [])
                notes: dict[Q, list[str]] = defaultdict(list)
                for e in lane:
                    if e.is_rest and e.hidden:
                        continue
                    notes[e.onset].append(_event_words(e, score.tpq, _ratios(e, tuplets, groups)))
                    if own := [n for x in (e, *e.heads) if x.kept for n in kept_names(x)]:
                        notes[e.onset].append(NOT_UNDERSTOOD + ", ".join(own))
                phrases = []
                for at in sorted(set(moments) | set(notes)):
                    words = moments.get(at, []) + notes.get(at, [])
                    if len(lane) == 1 and lane[0].whole_bar and not moments:
                        phrases.append(words[0])
                    else:
                        phrases.append(f"{beat_words(score, index, at - bar.start)}: " + "; ".join(words))
                if not phrases and not opening:
                    continue
                who = _lane_names(p, staff, voice, voices[staff])
                name = p.name or p.instrument
                if len(parts) > 1 and not said_part:
                    who = f"{name}, {who}" if who else name
                    said_part = True
                said = ([opening.rstrip(". ")] if opening else []) + phrases
                said = [x if k == 0 and who else _sentence(x)[:-1] for k, x in enumerate(said)]
                out_bar.append(_sentence((who + ": " if who else "") + ". ".join(said)))
        end = []
        if bar.repeat_end:
            times = bar.repeat_end
            end.append("repeat ends" + (f", played {times} times" if times > 2 else ""))
        elif bar.barline in BARLINES:
            end.append(BARLINES[bar.barline])
        if index in volta_end and not volta_end[index].open_end:
            end.append("ending closes")
        for j in score.jumps:
            if j.bar == index and j.kind not in ("segno", "coda"):
                end.append(f"{JUMPS.get(j.kind, j.kind)} {j.name}".rstrip())
        end += closing
        if end:
            out_bar.append(_sentence("End of the bar: " + ", ".join(end)))
        out.append(" ".join(out_bar))
    return "\n\n".join(out)
