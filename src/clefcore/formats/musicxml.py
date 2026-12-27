"""MusicXML 4.0 partwise writer. Standard library only; deterministic output."""
from __future__ import annotations

import re
import os
import zipfile
from bisect import bisect_right
from collections import defaultdict
from dataclasses import replace
from fractions import Fraction
from itertools import groupby
from math import gcd
from pathlib import Path

from .. import __version__
from ..files import InMemory, replacing, writing
from ..score.harmony import figured_bass_xml, harmony_xml
from ..score.instruments import TABLE as INSTRUMENTS, transposed_name
from ..score.model import (AUTOMATIC, BARLINES, BREATHS, CAESURAS, Sound, TEMPO_LINES, WORD_LINES, JUMP_TEXT, META_FIELDS, OCTAVE_LINES, Event, Part, Score, event_id,
                           excerpt, id_text, lane_rank, main_at, tie_target)
from ..score.notation import explicit, lane_groups, notate_ticks, plain
from ..score.drums import drum_name
from ..score.pitch import CLEFS, STEPS, Key, MusicError, Pitch, Stroke, clef_place
from ..score.concert import at_concert, octaves_only
from ..score.kept import KEPT, facts, has_kept, home, line_numbers, on_bar_line, slur_pairs
from ..score.look import drawn_staff, LINED_SPANS, ORNAMENT_ACCIDENTALS, SIDED_MARKS, chosen, unseen, usual_side
from .musicxml_kept import in_bar_line, in_harmony, in_measure, in_note
from ..score.sound import USUAL_VOLUME, sounds_of

Q = Fraction
NOTE_LINES = {"gliss": "glissando", "slide": "slide", "trill": "wavy-line"}
ARTICULATION = {"staccato": "staccato", "staccatissimo": "staccatissimo", "tenuto": "tenuto", "accent": "accent",
                "marcato": "strong-accent", **{m: m for m in ("soft-accent", "spiccato", "stress", "unstress")}, "breath": "breath-mark", "caesura": "caesura"}
BAR_STYLE = {**{x: x for x in BARLINES}, "double": "light-light", "final": "light-heavy"}
TECHNICAL = {"harmonic": "<harmonic><natural/></harmonic>",
             **{m: f"<{m}/>" for m in ("up-bow", "down-bow", "open-string", "stopped", "snap-pizzicato")}}
ORNAMENT = {"trill": "<trill-mark/>", "mordent": "<mordent/>", "upper-mordent": "<inverted-mordent/>",
            "turn": "<turn/>", "inverted-turn": "<inverted-turn/>", "tremolo1": '<tremolo type="single">1</tremolo>',
            "tremolo2": '<tremolo type="single">2</tremolo>', "tremolo3": '<tremolo type="single">3</tremolo>',
            "tremolo4": '<tremolo type="single">4</tremolo>'}
FERMATA = {"fermata": '<fermata type="upright"/>', "fermata-short": '<fermata type="upright">angled</fermata>',
           "fermata-long": '<fermata type="upright">square</fermata>'}


def _arpeggios(part: Part) -> dict[int, tuple[str, ...]]:
    """Event id -> what each of its heads says about an arpeggio or its bracket. Notes that sound together with the same
    number, or without one, share a sign: signs of their own at one place have different numbers."""
    places = defaultdict(list)
    for e in part.events:
        if e.heads and (mark := next((m for m in e.marks if m.startswith("arpeggio")), "")):
            places[e.onset, e.id if e.grace else 0].append((e, mark))
    out = {}
    for rows in places.values():
        groups = defaultdict(list)
        for e, mark in rows:
            bracket = mark.startswith("arpeggio-bracket")
            groups[bracket, 0 if "across" in mark else e.id].append((e, mark))
        for n, ((bracket, _), members) in enumerate(groups.items(), 1):
            number = f' number="{n}"' if len(rows) > 1 else ""
            if bracket:
                pitches = [h.pitch.midi for e, _ in members for h in e.heads]
                ends = {min(pitches): f'<non-arpeggiate type="bottom"{number}/>', max(pitches): f'<non-arpeggiate type="top"{number}/>'}
                for e, _ in members:
                    out[e.id] = tuple(ends.get(h.pitch.midi, "") for h in e.heads)
            else:
                way = next((f' direction="{w}"' for w in ("up", "down") if any(m.endswith("-" + w) for _, m in members)), "")
                for e, _ in members:
                    out[e.id] = (f"<arpeggiate{number}{way}/>",) * len(e.heads)
    return out

MAX_DIVISIONS = 1_000_000
BEFORE = ("acciaccatura", "appoggiatura")     # grace notes before their note


def escape(text: str) -> str:
    """Text for XML content. The standard library's version loads the network modules with it, which
    would slow every command down."""
    return text.replace("&", "&amp;").replace(">", "&gt;").replace("<", "&lt;")


def _transpose_element(transposition: tuple[int, int]) -> str:
    steps, semis = transposition
    if (steps, semis) == (0, 0):
        return ""
    octave = int(semis / 12)
    out = (f"<transpose><diatonic>{steps - 7 * octave}</diatonic><chromatic>{semis - 12 * octave}</chromatic>"
           + (f"<octave-change>{octave}</octave-change>" if octave else "") + "</transpose>")
    return out


def _heard(part: Part, player: Part, at: int) -> str:
    """How a part sounds from a position on. In a score at concert pitch, `player` is the part as it is read by its player,
    and <for-part> says its transposition and its clefs, where they are not those of the score."""
    transposition = player.transposition_at(at)
    if part is player or octaves_only(transposition):
        return _transpose_element(transposition) or NO_TRANSPOSITION
    sound = _transpose_element(transposition).replace("transpose>", "part-transpose>")
    clefs = [re.sub("<(/?)clef[^>]*>", r"<\1part-clef>", _clef(s, player.clef_at(s, at))) if player.clefs != part.clefs else ""
             for s in range(1, part.staves + 1)]
    return "".join(f"<for-part{f' number={chr(34)}{s}{chr(34)}' if len(clefs) > 1 else ''}>{clef}{sound}</for-part>" for s, clef in enumerate(clefs, 1))


def _clef(number: int, name: str) -> str:
    sign, line, octave = CLEFS.get(name, CLEFS["treble"])
    if sign == "percussion":
        return f'<clef number="{number}"><sign>percussion</sign></clef>'
    return (f'<clef number="{number}"><sign>{sign}</sign><line>{line}</line>'
            + (f"<clef-octave-change>{octave}</clef-octave-change>" if octave else "") + "</clef>")


def _divisions(score: Score) -> int:
    values = [b.start for b in score.bars] + [b.length for b in score.bars]
    for p in score.parts:
        for e in p.events:
            values += [e.onset, e.duration]
        values += [s.start for s in p.spans] + [s.end for s in p.spans] + [x.at for x in p.directions]
        values += [c[0] for c in p.clefs]
    values += [t.at for t in score.tempos]
    d = score.tpq // gcd(score.tpq, *set(values))      # the least that makes every time a whole number
    if d > MAX_DIVISIONS:
        raise MusicError("the rhythms need too fine a time grid for MusicXML")
    return d


def _beam_groups(score: Score, index: int, events: list[Event], meter, beam_spans=()) -> dict[str, str]:
    """Beam values (begin, continue, end) by event id, grouped by beat: dotted beats in compound
    meters, the additive groups in an additive meter such as 3+2+3/8. An explicit beam span
    overrides the meter's grouping for the notes it covers."""
    bar = score.bars[index]
    shift = max(0, score.ticks(meter.length) - bar.length) if index == 0 else 0
    if len(meter.groups) > 1:
        beat = meter.beat * score.tpq                    # ticks of one beat unit
        bounds = []                                     # the tick where each additive group ends
        acc = Q(0)
        for g in meter.groups:
            acc += g
            bounds.append(acc * beat)

        def group_of(p):
            return bisect_right(bounds, p)

        def at_end(p):
            return p in bounds
    else:
        group = meter.beat * 3 if meter.denominator >= 8 and meter.numerator % 3 == 0 and meter.numerator > 3 \
            else max(meter.beat, Q(1))
        ticks, per = (group * score.tpq).as_integer_ratio()     # a group lasts ticks / per

        def group_of(p):
            return p * per // ticks

        def at_end(p):
            return p * per % ticks == 0
    out: dict[str, str] = {}
    run: list[Event] = []

    def flush():
        if len(run) > 1:
            for k, e in enumerate(run):
                out[e.id] = "begin" if k == 0 else "end" if k == len(run) - 1 else "continue"
        run.clear()
    current = None
    for e in events:
        if e.grace:
            continue
        n = notate_ticks(e.duration, score.tpq)
        beamable = not e.is_rest and n is not None and n.type in ("eighth", "16th", "32nd", "64th", "128th")
        g = group_of(e.onset - bar.start + shift)
        if not beamable or g != current:
            flush()
        current = g
        if beamable:
            run.append(e)
            if at_end(e.end - bar.start + shift):
                flush()
                current = None
    flush()
    if beam_spans:
        # An explicit group may span rests and tuplets. Never leave a partial
        # automatic group attached to its neighbours.
        covered = set()
        explicit = {}
        for span in beam_spans:
            for e in events:
                if not e.grace and span.start <= e.onset <= span.end:
                    covered.add(e.id)
                    if e.onset == span.start:
                        explicit[e.id] = "begin"
                    elif e.onset == span.end:
                        explicit[e.id] = "end"
                    elif not e.is_rest:
                        explicit[e.id] = "continue"
        group_ids = []
        for e in events:
            if e.id in out:
                group_ids.append(e.id)
                if out[e.id] == "end":
                    if not covered.isdisjoint(group_ids):
                        for eid in group_ids:
                            del out[eid]
                    group_ids.clear()
        out.update(explicit)
    return out


CREATORS = ("composer", "arranger", "lyricist", "poet", "translator")
# where the texts of the first page go: (fields, x, y, side, vertical side, size), in tenths of an A4 page. The authors
# of one corner are one text, because readers give each kind of text its own place and two of them would overlap.
_CREDITS = ((("title",), 600, 1611, "center", "top", 22), (("subtitle",), 600, 1545, "center", "top", 14),
            (("composer", "arranger"), 1114, 1480, "right", "bottom", 10),
            (("lyricist", "poet", "translator"), 86, 1480, "left", "bottom", 10), (("copyright",), 600, 86, "center", "bottom", 8))


def _credits(meta: dict[str, str]) -> list[str]:
    """The printed texts with their places: without a place, readers draw them over one another."""
    out = []
    for fields, x, y, side, valign, size in _CREDITS:
        given = [f for f in fields if meta.get(f)]
        if given:
            kind = "rights" if fields[0] == "copyright" else fields[0]    # of the corner: MuseScore puts a translator on the right
            words = escape("\n".join(meta[f] for f in given))
            out.append(f'<credit page="1"><credit-type>{kind}</credit-type><credit-words default-x="{x}" default-y="{y}" font-size="{size}" justify="{side}" '
                       f'valign="{valign}">{words}</credit-words></credit>')
    return out


MOVEMENT_ID = "movement."               # how the id of the title of a movement begins, before the number of its first bar


def to_musicxml(score: Score, ids: bool = True, movement_number: int | None = None,
                movement_title: str | None = None, drawing: bool = False) -> str:
    """MusicXML 4.0 partwise. With ids, every measure and note carries a unique `id` attribute
    taken from the score (`PART-bN` for bar N of a part, the head id for a note, the event id
    for a rest), so a program that renders the file can map what is clicked back to the score.
    Ids stay the same across edits that keep the events. `movement_number` and `movement_title`
    name one movement of an opus, in place of the movement number and title of the score.
    The title of each movement is written as words over its first bar, whose id says what they are.
    `drawing` adds what only a page needs: the naturals that cancel an earlier key signature.
    A score at concert pitch is written as it sounds, and says how the player of each part reads it."""
    players = {p.id: p for p in score.parts}
    at_pitch, score = score.concert, at_concert(score)
    div = _divisions(score)
    tpq = score.tpq
    dur = lambda t: t * div // tpq  # noqa: E731   (exact: div holds every denominator of t / tpq)
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="no"?>',
           '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
           '"http://www.musicxml.org/dtds/partwise.dtd">',
           '<score-partwise version="4.0">']
    meta = dict(score.meta)
    work = [f"<{tag}>{escape(meta[field])}</{tag}>" for tag, field in (("work-number", "work-number"), ("work-title", "title"))
            if meta.get(field)]
    if work:
        out.append(f"<work>{''.join(work)}</work>")
    number = movement_number if movement_number is not None else meta.get("movement-number")
    if number:
        out.append(f"<movement-number>{escape(str(number))}</movement-number>")
    title = movement_title if movement_title is not None else meta.get("movement-title")
    if title:
        out.append(f"<movement-title>{escape(title)}</movement-title>")
    out.append("<identification>")
    for role in CREATORS:
        if meta.get(role):
            out.append(f'<creator type="{role}">{escape(meta[role])}</creator>')
    if meta.get("copyright"):
        out.append(f"<rights>{escape(meta['copyright'])}</rights>")
    out.append(f"<encoding><software>clefcore {__version__}</software></encoding>"
               + (f"<source>{escape(meta['source'])}</source>" if meta.get("source") else "")
               + ('<miscellaneous><miscellaneous-field name="subtitle">' + escape(meta["subtitle"]) + "</miscellaneous-field></miscellaneous>"
                  if meta.get("subtitle") else "") + "</identification>")
    if at_pitch:
        out.append("<defaults><concert-score/></defaults>")
    out += _credits(meta)
    out.append("<part-list>")
    numbers = {id(g): n for n, g in enumerate(score.groups, 1)}
    for k, p in enumerate(score.parts, 1):
        for g in score.groups:
            if g.first == p.id:
                name = f"<group-name>{escape(g.name)}</group-name>" if g.name else ""
                name += f"<group-abbreviation>{escape(g.short)}</group-abbreviation>" if g.short else ""
                out.append(f'<part-group type="start" number="{numbers[id(g)]}">{name}'
                           f"<group-symbol>{g.symbol}</group-symbol>"
                           f"<group-barline>{'yes' if g.barline else 'no'}</group-barline></part-group>")
        out.append(f'<score-part id="{p.id}"><part-name>{escape(p.name)}</part-name>'
                   f"<part-abbreviation>{escape(p.abbreviation)}</part-abbreviation>"
                   + "".join(f'<score-instrument id="{xid}"><instrument-name>{escape(name)}</instrument-name>'
                             f"<virtual-instrument><virtual-library>clefcore</virtual-library><virtual-name>{p.instrument if xid == p.id + '-I1' else key}"
                             "</virtual-name></virtual-instrument></score-instrument>"
                             for (key, _), (xid, name) in _instruments(p).items())
                   + "".join(f'<score-instrument id="{_drum_id(p, key)}"><instrument-name>{drum_name(key).replace("-", " ").title()}'
                             "</instrument-name></score-instrument>" for key in _drums(p))
                   + "".join(_midi_instrument(xid, sound) for xid, sound in _declared_sounds(p).items() if sound != AUTOMATIC)
                   + "".join(_midi_instrument(_drum_id(p, key), p.sound_at(0), key) for key in _drums(p))
                   + "</score-part>")
        for g in reversed(score.groups):
            if g.last == p.id:
                out.append(f'<part-group type="stop" number="{numbers[id(g)]}"/>')
    out.append("</part-list>")
    for k, p in enumerate(score.parts, 1):
        out.append(f'<part id="{p.id}">')
        out += _part(score, p, k == 1, div, dur, ids, drawing, players[p.id])
        out.append("</part>")
    out.append("</score-partwise>")
    return "\n".join(out) + "\n"


def _instruments(part: Part) -> dict[tuple[str, tuple[int, int]], tuple[str, str]]:
    """{(instrument, transposition): (XML id, name)} of a part, in the order they are first played. A
    reader follows a change within the part only when each one is declared."""
    out = {(part.instrument_at(0), part.transposition_at(0)): (f"{part.id}-I1", part.name)}
    for at in sorted({at for at, _ in (*part.changes, *part.transpositions)}):
        now = part.instrument_at(at), part.transposition_at(at)
        if now not in out:
            name = INSTRUMENTS[now[0]].name
            if now[1] != INSTRUMENTS[now[0]].transposition:
                name = transposed_name(name, now[1])
            out[now] = f"{part.id}-I{len(out) + 1}", name
    return out


def _quoted(text: str) -> str:
    """A text for an attribute."""
    return escape(text).replace(chr(34), "&quot;")


NO_TRANSPOSITION = "<transpose><chromatic>0</chromatic></transpose>"


def _instrument_change(name: str, xml_id: str) -> str:
    return (f'<sound><instrument-change id="{xml_id}"><virtual-instrument><virtual-library>clefcore</virtual-library>'
            f'<virtual-name>{name}</virtual-name></virtual-instrument></instrument-change></sound>')


def _drums(part: Part) -> list[int]:
    """The keys of the percussion sounds of a part."""
    return sorted({h.pitch.midi for e in part.events for h in e.heads if h.pitch.drum})


def _drum_id(part: Part, key: int) -> str:
    return f"{part.id}-X{key}"


def _declared_sounds(part: Part) -> dict[str, Sound]:
    """The sound of each instrument of the part where it is first played."""
    ids, out = _instruments(part), {}
    for at, _, own in sounds_of(part):
        out.setdefault(ids[part.instrument_at(at), part.transposition_at(at)][0], own)
    return out


def _midi_instrument(xml_id: str, sound: Sound, drum: int | None = None) -> str:
    return (f'<midi-instrument id="{xml_id}">' + ("" if drum is None else "<midi-channel>10</midi-channel>")
            + (f"<midi-program>{sound.program}</midi-program>" if sound.program else "")
            + ("" if drum is None else f"<midi-unpitched>{drum + 1}</midi-unpitched>")
            + (f"<volume>{sound.volume}</volume>" if sound.volume is not None else "")
            + (f"<pan>{sound.pan}</pan>" if sound.pan is not None else "") + "</midi-instrument>")


def _sound_changes(part: Part) -> list[tuple[int, str]]:
    """(position, XML) where the sound differs from the last one that a reader has."""
    if not part.sounds:
        return []
    ids, declared, out = _instruments(part), _declared_sounds(part), []
    changes, now = {at for at, _ in part.changes}, None
    for at, program, own in sounds_of(part):
        xml_id = ids[part.instrument_at(at), part.transposition_at(at)][0]
        if at in changes or now is None:
            now = declared[xml_id]
        if own != now:
            given = Sound(program, USUAL_VOLUME if own.volume is None else own.volume, own.pan or 0)
            out.append((at, f"<sound>{_midi_instrument(xml_id, given)}</sound>"))
            now = own
    return out


def _part(score: Score, part: Part, first_part: bool, div: int, dur, ids: bool, drawing: bool, player: Part) -> list[str]:
    transposition = player.transposition_at(0)
    sound_changes = _sound_changes(player)
    out: list[str] = []
    directions_by_bar = defaultdict(list)
    for direction in part.directions:
        directions_by_bar[score.bar_of(home(direction))].append(direction)
    by_bar: dict[int, list[Event]] = defaultdict(list)
    for e in part.events:
        by_bar[score.bar_of(e.onset)].append(e)
    starts: dict[str, list[tuple[str, int]]] = defaultdict(list)   # event id -> [(type, number)]
    lines: dict[str, list[str]] = defaultdict(list)   # event id -> glissando and trill-line notations
    for k, s in enumerate(x for x in part.spans if x.kind in ("gliss", "slide", "trill")):
        n = k % 6 + 1
        for e in part.events:
            if not e.grace and e.heads and (e.staff, e.voice) == (s.staff, s.voice) and e.onset in (s.start, s.end):
                typ = "start" if e.onset == s.start else "stop"
                lines[e.id].append(f'<{NOTE_LINES[s.kind]} type="{typ}" number="{n}" line-type="{chosen(s.look, "line") or LINED_SPANS[s.kind]}"'
                                   f'{_colour(s)}' + (f">{escape(s.text)}</{NOTE_LINES[s.kind]}>" if s.text and typ == "start" else "/>") if s.kind in ("gliss", "slide")
                                   else f'<ornaments><wavy-line type="{typ}" number="{n}"/></ornaments>')
    for s in (x for x in part.spans if x.kind == "tremolo"):
        strokes = s.text or "3"
        for e in part.events:
            if not e.grace and e.heads and (e.staff, e.voice) == (s.staff, s.voice) and e.onset in (s.start, s.end):
                typ = "start" if e.onset == s.start else "stop"
                lines[e.id].append(f'<ornaments><tremolo type="{typ}">{strokes}</tremolo></ornaments>')
    # XML writes one lane at a time inside each measure. A slur whose musical end is
    # before another start may nevertheless end later in the document (on another lane).
    # Reserve its number for both ranges so a reader can pair either order unambiguously.
    notes_at = main_at(part)
    graces_at = defaultdict(list)
    for e in part.events:
        if e.grace in BEFORE:
            graces_at[(e.staff, e.voice, e.onset)].append(e)
    def xml_position(e):
        return score.bar_of(e.onset), e.staff, e.voice, e.onset, lane_rank(e), e.id

    active_slurs, kept_slurs, slurs = [], {}, []
    for s in part.spans:
        if s.kind == "slur":
            start_key, end_key = (s.staff, s.voice, s.start), (*s.end_lane, s.end)
            slurs.append((s.start, s.end, s, graces_at[start_key][0] if s.from_grace else notes_at[start_key],
                          graces_at[end_key][-1] if s.to_grace else notes_at[end_key]))
    if has_kept(part):
        slurs += [(a.at, b.at, (a_end, b_end), a.event, b.event) for a, a_end, b, b_end in slur_pairs(part)
                  if a.event is not None and b.event is not None]
    for start, stop, s, first, last in sorted(slurs, key=lambda x: x[0]):
        lo, hi = sorted((xml_position(first), xml_position(last)))
        active_slurs = [(n, a, end, left, right) for n, a, end, left, right in active_slurs
                        if right[0] >= lo[0]]
        used = {n for n, a, end, left, right in active_slurs
                if (a <= stop and start <= end) or (left <= hi and lo <= right)}
        n = next((i for i in range(1, 17) if i not in used), None)
        if n is None:
            raise MusicError("MusicXML supports at most 16 simultaneous slurs in a part")
        active_slurs.append((n, start, stop, lo, hi))
        if type(s) is tuple:
            kept_slurs.update(dict.fromkeys(s, str(n)))
            continue
        side, line = chosen(s.look, "placement"), chosen(s.look, "line")
        starts[first.id].append(("start", n, (f' placement="{side}"' if side else "") + (f' line-type="{line}"' if line else "") + _colour(s)))
        starts[last.id].append(("stop", n, ""))
    tied_into: dict[tuple[str, int], bool] = {}   # (event id, midi) receiving a tie -> from a cue note
    index = main_at(part)
    for a in part.events:
        for h in a.heads:
            if h.tie and a.grace != "after":
                b = tie_target(index, a, h)
                if b is not None:
                    tied_into[(b.id, h.pitch.midi)] = "cue" in a.marks
    # Assign wedges numbers by overlapping time ranges. Reusing an active number makes readers
    # pair the wrong start and stop when several staves or dynamics overlap.
    wedge_numbers = {}
    active = {}
    for span in sorted((s for s in part.spans if s.kind in ("cresc", "dim") and not s.text), key=lambda s: s.start):
        active = {n: end for n, end in active.items() if end > span.start}
        number = next((n for n in range(1, 17) if n not in active), None)
        if number is None:
            raise MusicError("MusicXML supports at most 16 simultaneous hairpins in a part")
        wedge_numbers[span.id] = number
        active[number] = span.end
    explicit_beams = defaultdict(list)
    other_spans = []
    for span in part.spans:
        if span.kind == "beam":
            for bi in range(score.bar_of(span.start), score.bar_of(span.end) + 1):
                explicit_beams[bi, span.staff, span.voice].append(span)
        elif span.kind not in ("slur", "gliss", "slide", "trill", "tremolo"):
            other_spans.append(span)
    numbers = _kept_numbers(part, other_spans, kept_slurs) if has_kept(part) else {}
    printed_numbers = score.printed_numbers()
    instruments = dict(part.changes)
    played = _instruments(player)
    own_clefs = {at for at, _, _ in player.clefs} if player.clefs != part.clefs else set()
    arpeggios = _arpeggios(part)
    key_changes = {i for i, _ in score.keys_of(part)}
    keyless = part.unpitched and not all(p.unpitched for p in score.parts)      # a percussion staff has no key signature
    meter_changes = {i for i, _ in score.meters}
    for index, bar in enumerate(score.bars):
        attrs = []
        if index == 0:
            attrs.append(f"<divisions>{div}</divisions>")
        changed = instruments.get(bar.start)
        before, transposition = transposition, player.transposition_at(bar.start)
        moved = changed or transposition != before
        wk = score.written_key(part, index)
        m = score.meter_at(index)
        short = bar.length < score.full_bar(index)
        if not keyless and (index == 0 or index in key_changes or moved and part is player and transposition != before):
            old = score.written_key(part, index - 1).fifths if drawing and index else 0
            cancel = f"<cancel>{old}</cancel>" if old * wk.fifths < 0 or abs(old) > abs(wk.fifths) else ""
            attrs.append(f"<key{' print-object=' + chr(34) + 'no' + chr(34) if wk.hidden else ''}>{cancel}<fifths>{wk.fifths}</fifths><mode>{wk.mode}</mode></key>")
        if index == 0 or index in meter_changes:
            symbol = f' symbol="{m.symbol}"' if m.symbol and not m.free else ""
            beats = "+".join(str(g) for g in m.groups) if len(m.groups) > 1 else str(m.numerator)
            symbol += ' print-object="no"' if m.hidden else ""
            attrs.append(f"<time><senza-misura>{'X' if m.symbol == 'x' else ''}</senza-misura></time>" if m.free else
                         f"<time{symbol}><beats>{beats}</beats><beat-type>{m.denominator}</beat-type></time>")
        if index == 0:
            if part.staves > 1:
                attrs.append(f"<staves>{part.staves}</staves>")
            attrs += [_clef(s, part.clef_at(s, bar.start)) for s in range(1, part.staves + 1)]
            if part.staff_lines != 5:
                attrs += [f'<staff-details number="{s}"><staff-lines>{part.staff_lines}</staff-lines></staff-details>'
                          if part.staves > 1 else f"<staff-details><staff-lines>{part.staff_lines}</staff-lines></staff-details>"
                          for s in range(1, part.staves + 1)]
            t = _heard(part, player, bar.start)
            if t != NO_TRANSPOSITION:
                attrs.append(t)
        else:
            attrs += [_clef(s, c) for at, s, c in part.clefs if at == bar.start and at > 0]
            if moved or bar.start in own_clefs:
                attrs.append(_heard(part, player, bar.start))
        for a, n in part.repeats:       # a measure-repeat sign: visual only, the music stays written out
            if index == a:
                attrs.append(f'<measure-style><measure-repeat type="start">{n}</measure-repeat></measure-style>')
            elif index == a + n:
                attrs.append('<measure-style><measure-repeat type="stop"/></measure-style>')
        implicit = ' implicit="yes"' if bar.number == 0 or not bar.counted else ""
        printed = printed_numbers[index]
        text = f' text="{printed}"' if printed is not None and printed != bar.number else ""
        mid = f' id="{part.id}-b{bar.number}"' if ids else ""
        out.append(f'<measure number="{bar.number}"{text}{implicit}{mid}>')
        if bar.system_break or bar.page_break:
            flags = (' new-system="yes"' if bar.system_break else '') + (' new-page="yes"' if bar.page_break else '')
            out.append(f'<print{flags}/>')
        if attrs:
            out.append("<attributes>" + "".join(attrs) + "</attributes>")
        if moved:
            now = part.instrument_at(bar.start)
            out.append(_instrument_change(now, played[now, transposition][0]))
        volta_start = next((v for v in score.voltas if v.first == index), None)
        volta_end = next((v for v in score.voltas if v.last == index), None)
        bar_lines: dict[str, list[str]] = {"left": [], "right": []}
        for d in directions_by_bar.get(index, ()):
            if d.kind == KEPT and d.value.startswith("<barline"):
                bar_lines[on_bar_line(d.value)].append(d.value)
        left = ""
        if bar.repeat_start or volta_start:
            left = '<barline location="left">'
            if bar.repeat_start:
                left += "<bar-style>heavy-light</bar-style>"
            if volta_start:
                nums = ",".join(map(str, volta_start.numbers))
                left += f'<ending number="{nums}" type="start">{escape(volta_start.text or nums + ".")}</ending>'
            if bar.repeat_start:
                left += '<repeat direction="forward"/>'
            left += "</barline>"
        if bar_lines["left"]:
            left = in_bar_line(left, bar_lines["left"])
        if left:
            out.append(left)
        cursor = bar.start
        # directions first, per staff, positioned with forward/backup
        timed: list[tuple[Q, int, str]] = []
        for d in directions_by_bar.get(index, ()):
            if d.kind == KEPT:
                if not d.value.startswith("<barline"):
                    timed.append((d.at, d.staff, in_measure(d.value, d.staff, numbers.get((("d", d.id), d.value)))))
                continue
            if d.kind == "chord":
                xml = _placed(harmony_xml(d.value, d.staff, chosen(d.look, "spelling"), not any("<inversion" in v for v in d.kept)), d)
                timed.append((d.at, d.staff, in_harmony(xml, d.kept) if d.kept else xml))
                continue
            if d.kind == "figured-bass":
                timed.append((d.at, d.staff, _placed(figured_bass_xml(d.value), d)))
                continue
            if d.kind == "dynamic":
                body = f"<dynamics{_colour(d)}><{d.value}/></dynamics>"
            elif d.kind == "other-dynamics":
                body = f"<dynamics{_colour(d)}><other-dynamics>{escape(d.value)}</other-dynamics></dynamics>"
            else:
                body = f"<words{_font(d)}{_colour(d)}>{escape(d.value)}</words>"
            place = chosen(d.look, "placement") or usual_side(d.kind)
            timed.append((d.at, d.staff, f'<direction placement="{place}"><direction-type>{body}</direction-type>'
                          f"<staff>{d.staff}</staff>{_loudness(d)}</direction>"))
        for k, s in enumerate(other_spans):
            n = wedge_numbers.get(s.id, k % 6 + 1)
            for at, typ in ((s.start, "start"), (s.end, "stop")):
                # A line covers the half-open interval [start, end). At a bar line write its
                # stop after the notes in the preceding bar so note-attaching readers retain it.
                inside = bar.start <= at < bar.end if typ == "start" else bar.start < at <= bar.end
                if not inside:
                    continue
                if s.kind == "pedal":
                    body = f'<pedal type="{typ}"{_PEDAL[chosen(s.look, "line"), typ]}{_colour(s)}/>'
                    place = chosen(s.look, "placement") or "below"
                elif s.kind in OCTAVE_LINES:
                    size = 8 if s.kind.startswith("8") else 15
                    shift = "stop" if typ == "stop" else ("down" if s.kind.endswith("a") else "up")
                    body = f'<octave-shift type="{shift}" number="{n}" size="{size}"{_colour(s)}/>'
                    place = "above" if s.kind.endswith("a") else "below"
                elif s.kind in WORD_LINES and (s.text or s.kind not in ("cresc", "dim")):
                    words = s.text or TEMPO_LINES.get(s.kind, "")
                    body = ((f"<words{_font(s)}{_colour(s)}>{escape(words)}</words></direction-type><direction-type>" if words else "") +
                            f'<dashes type="start" number="{n}"/>') if typ == "start" else f'<dashes type="stop" number="{n}"/>'
                    place = chosen(s.look, "placement") or usual_side(s.kind)
                else:
                    wedge = {"cresc": "crescendo", "dim": "diminuendo"}[s.kind] if typ == "start" else "stop"
                    line = chosen(s.look, "line") if typ == "start" else ""
                    body = f'<wedge type="{wedge}" number="{n}"' + (f' line-type="{line}"' if line else "") + f"{_colour(s)}/>"
                    place = chosen(s.look, "placement") or "below"
                timed.append((at, s.staff, f'<direction placement="{place}"><direction-type>{body}</direction-type>'
                              f"<staff>{s.staff}</staff></direction>"))
        timed += [(at, 1, x) for at, x in sound_changes if bar.start <= at < bar.end]
        if first_part:
            for t in score.tempos:
                if bar.start <= t.at < bar.end:
                    sound = f'<sound tempo="{_pace(t.bpm * t.unit)}"/>'
                    n = None if t.playback_only else plain(t.unit)
                    old = plain(t.old_unit) if t.old_unit else None
                    if not n and not t.text:
                        timed.append((t.at, 1, sound))
                        continue
                    words = f"<direction-type><words>{escape(t.text)}</words></direction-type>" if t.text else ""
                    round_it = t.shown[0] == "(" and t.shown[-1] == ")" if t.shown else False
                    metro = ("<direction-type><metronome>" + "".join(f"<beat-unit>{x.type}</beat-unit>{'<beat-unit-dot/>' * x.dots}" for x in (old, n))
                             + "</metronome></direction-type>") if n and old else (f"<direction-type><metronome{' parentheses=' + chr(34) + 'yes' + chr(34) if round_it else ''}><beat-unit>{n.type}</beat-unit>{'<beat-unit-dot/>' * n.dots}"
                             f"<per-minute>{escape(t.shown[1:-1].strip() if round_it else t.shown) or _pace(t.bpm)}</per-minute></metronome></direction-type>") if n else ""
                    timed.append((t.at, 1, f'<direction placement="above">{words}{metro}<staff>1</staff>'
                                  f"{sound}</direction>"))
            for j in score.jumps:
                if j.bar != index:
                    continue
                if j.kind in ("segno", "coda"):
                    timed.append((bar.start, 1, f'<direction placement="above"><direction-type><{j.kind}/>'
                                  f'</direction-type><staff>1</staff><sound {j.kind}="{_quoted(j.name or j.kind)}"/></direction>'))
                    continue
                sound = {"fine": 'fine="yes"', "tocoda": f'tocoda="{_quoted(j.name or "coda")}"'}.get(
                    j.kind, 'dacapo="yes"' if j.kind.startswith("dc") else f'dalsegno="{_quoted(j.name or "segno")}"')
                timed.append((bar.end, 1, f'<direction placement="above"><direction-type><words>'
                              f"{JUMP_TEXT[j.kind]}</words></direction-type><staff>1</staff><sound {sound}/>"
                              "</direction>"))
            for movement in score.movements:
                if movement.first == index and movement.title:             # the id tells a reader that the words are a title
                    own = f' id="{MOVEMENT_ID}{bar.number}"' if ids else ""
                    timed.append((bar.start, 1, f'<direction placement="above"><direction-type><words font-weight="bold" font-size="14"{own}>'
                                  f"{escape(movement.title)}</words></direction-type><staff>1</staff></direction>"))
            for i, text in score.rehearsal:
                if i == index:
                    timed.append((bar.start, 1, f'<direction placement="above"><direction-type><rehearsal>'
                                  f"{escape(text)}</rehearsal></direction-type><staff>1</staff></direction>"))
        for at, s, c in part.clefs:
            if bar.start < at < bar.end:
                timed.append((at, s, f"<attributes>{_clef(s, c)}{_heard(part, player, at) if at in own_clefs else ''}</attributes>"))
        for at in sorted({at for at, _ in (*player.changes, *player.transpositions) if bar.start < at < bar.end}):
            now, transposition = player.instrument_at(at), player.transposition_at(at)
            timed.append((at, 1, "<attributes>" + _heard(part, player, at) + "</attributes>"
                          + _instrument_change(now, played[now, transposition][0])))
        # notes, lane by lane; the directions of a staff go in line with its first lane, each just
        # before the note at its position (readers that attach a direction to the next note in the
        # document then place it right)
        lanes_here = sorted({(e.staff, e.voice) for e in by_bar.get(index, [])})
        pending: dict[int, list[tuple[Q, str]]] = defaultdict(list)
        for at, st, xml in sorted(timed, key=lambda x: (x[0], x[1],
                0 if '<wedge type="stop"' in x[2] else 1)):
            pending[st if any(ls == st for ls, _ in lanes_here) else 0].append((min(at, bar.end), xml))

        def flush(cursor: Q, staff: int, upto: Q | None) -> Q:
            items = pending[staff]
            while items and (upto is None or items[0][0] <= upto):
                at, xml = items.pop(0)
                cursor = _move(out, cursor, at, dur)
                out.append(xml)
            return cursor
        hosts = {}
        for staff, voice in lanes_here:
            hosts.setdefault(staff, voice)
        accidentals = needed_accidentals(part, wk, by_bar.get(index, []))
        for staff, voice in lanes_here:
            evs = sorted((e for e in by_bar[index] if (e.staff, e.voice) == (staff, voice)),
                         key=lambda e: (e.onset, lane_rank(e)))
            host = hosts[staff] == voice
            tuplet_of, _ = lane_groups(evs, [t for t in part.tuplets if (t.staff, t.voice) == (staff, voice)
                                             and bar.start <= t.start < bar.end], score.tpq)
            beams = _beam_groups(score, index, evs, m, explicit_beams.get((index, staff, voice)))
            mvoice = (staff - 1) * 4 + voice
            for e in evs:
                if host and e.grace != "after":
                    cursor = _move(out, flush(cursor, staff, e.onset), max(cursor, e.onset), dur)
                elif e is evs[0]:
                    cursor = _move(out, cursor, e.onset, dur)
                if e.whole_bar and short and notate_ticks(e.duration, score.tpq) is not None:
                    # readers draw a whole-bar rest as a full bar: in a short bar write its value
                    e = replace(e, whole_bar=False)
                out += _note_xml(e, score.tpq, mvoice, part.staves > 1, dur, tuplet_of.get(e.id), beams.get(e.id), ids,
                                 starts.get(e.id, []), tied_into, accidentals, lines.get(e.id, []),
                                 played[player.instrument_at(e.onset), player.transposition_at(e.onset)][0] if len(played) > 1 else "", numbers, part, arpeggios.get(e.id, ()))
                cursor = max(cursor, e.end)
            if host:
                cursor = flush(cursor, staff, None)
            cursor = _move(out, cursor, bar.start, dur) if (staff, voice) != lanes_here[-1] else cursor
        if pending[0]:
            cursor = flush(cursor, 0, None)
        right = ""
        if bar.barline != "regular" or bar.repeat_end or volta_end:
            style = "light-heavy" if bar.repeat_end else BAR_STYLE[bar.barline]
            right = f'<barline location="right"><bar-style>{style}</bar-style>'
            if volta_end:
                kind = "discontinue" if volta_end.open_end else "stop"
                right += f'<ending number="{",".join(map(str, volta_end.numbers))}" type="{kind}"/>'
            if bar.repeat_end:
                times = f' times="{bar.repeat_end}"' if bar.repeat_end != 2 else ""
                right += f'<repeat direction="backward"{times}/>'
            right += "</barline>"
        if bar_lines["right"]:
            right = in_bar_line(right, bar_lines["right"])
        if right:
            out.append(right)
        out.append("</measure>")
    return out


def _kept_numbers(part: Part, spans: list, slurs: dict) -> dict[tuple, dict[int, str]]:
    """{(holder, value): {which end: number}}: the new numbers of kept lines that would clash with another line."""
    own = [("dashes", s.start, s.end, k % 6 + 1) for k, s in enumerate(spans)
           if s.kind in WORD_LINES and (s.text or s.kind not in ("cresc", "dim"))]
    own += [(NOTE_LINES[s.kind], s.start, s.end, k % 6 + 1)
            for k, s in enumerate(x for x in part.spans if x.kind in NOTE_LINES)]
    out: dict[tuple, dict[int, str]] = defaultdict(dict)
    for (holder, value, end), number in (*line_numbers(part, own).items(), *slurs.items()):
        out[holder, value][end] = number
    return out


def _with_kept(xml: str, e: Event, k: int, numbers: dict) -> str:
    """The <note> of the k-th head of an event (0 for a rest) with its kept elements. What takes the place of a mark
    of Clefcore goes on the first note, where the marks are."""
    def with_marks(h, v) -> bool:
        f = facts(v)
        return f.replaces or bool(f.after) and not any(facts(o).name == f.after and not facts(o).replaces for o in h.kept)
    rows = [(("n", h.id), v) for i, h in enumerate(e.heads) for v in h.kept if (k == 0 if with_marks(h, v) else i == k)]
    rows += [(("r", e.id), v) for v in e.kept]
    return in_note(xml, [v for _, v in rows], {i: numbers[row] for i, row in enumerate(rows) if row in numbers}) if rows else xml


# how a pedal is drawn -> the attributes of its start and its end
_PEDAL = {**dict.fromkeys((("", "start"), ("", "stop")), ' line="yes"'),
          **dict.fromkeys((("signs", "start"), ("signs", "stop"), ("sign", "start")), ' line="no" sign="yes"'),
          ("sign", "stop"): ' line="no" sign="no"', ("sign-line", "start"): ' line="yes" sign="yes"', ("sign-line", "stop"): ' line="yes" sign="no"'}


def _font(x) -> str:
    """The attributes of words in bold or italic, or in a frame."""
    if not x.look:
        return ""
    font, frame = chosen(x.look, "font"), chosen(x.look, "frame")
    return ((' font-style="italic"' if "italic" in font else "") + (' font-weight="bold"' if "bold" in font else "")
            + (f' enclosure="{frame}"' if frame else ""))


def _rest_xml(e: Event, part: Part | None) -> str:
    where, position = ' measure="yes"' if e.whole_bar else "", chosen(e.look, "position") if e.look else ""
    if not position or part is None:
        return f"<rest{where}/>"
    octave, step = divmod(clef_place(part.clef_at(drawn_staff(part, e), e.onset)) + 4 + int(position), 7)
    return f"<rest{where}><display-step>{STEPS[step]}</display-step><display-octave>{octave}</display-octave></rest>" if 0 <= octave <= 9 \
        else f"<rest{where}/>"


def _colour(x) -> str:
    value = chosen(x.look, "color")
    return f' color="{value}"' if value else ""


def _placed(xml: str, d) -> str:
    """A chord symbol or a figured bass on the side chosen for it."""
    side = chosen(d.look, "placement")
    return xml.replace(f'placement="{usual_side(d.kind)}"', f'placement="{side}"', 1) if side else xml


def _sided(xml: str, side: str) -> str:
    """The first element of a sign on a note, with the side chosen for it. A fermata below is also inverted."""
    if not side:
        return xml
    if xml.startswith("<fermata"):
        return xml.replace("upright", "inverted", 1) if side == "below" else xml
    end = min(k for k in (xml.find(c, 1) for c in " />") if k > 0)
    return f'{xml[:end]} placement="{side}"{xml[end:]}'


def _loudness(d) -> str:
    return f'<sound dynamics="{float(round(Fraction(d.velocity * 100, 90), 2)):g}"/>' if d.velocity else ""


def _pace(x: Q) -> str:
    return f"{float(x):.3f}".rstrip("0").rstrip(".")


def _move(out: list[str], cursor: Q, target: Q, dur) -> Q:
    if target > cursor:
        out.append(f"<forward><duration>{dur(target - cursor)}</duration></forward>")
    elif target < cursor:
        out.append(f"<backup><duration>{dur(cursor - target)}</duration></backup>")
    return target


def needed_accidentals(part: Part, key: Key, events: list[Event]) -> dict[int, str]:
    """{id of a head: the accidental to draw} for the notes of one bar that need one. An accidental holds for its line of the staff that
    a note is drawn on, in every voice, to the end of the bar. Two alterations on one line at one moment are both drawn, and so is
    the next one there."""
    given = {step: key.alter_of(step) for step in STEPS}
    if all(h.pitch.drum or h.pitch.alter == given[h.pitch.step] for e in events for h in e.heads):
        return {}                                  # most bars: every note is as the key says
    staves: dict[int, list] = defaultdict(list)
    lane, count, ends = None, 0, 0
    for here, e in sorted((((e.staff, e.voice, e.onset, lane_rank(e)), e) for e in events), key=lambda row: row[0]):
        if lane != here:
            lane, count = here, 0
        count += 1
        if not e.grace:
            ends = e.end
        if e.heads and not unseen(e):              # grace notes sound one after the other: after a note, before a note, the note
            when = (ends, 0, count) if e.grace == "after" else (e.onset, 1, count) if e.grace else (e.onset, 2, 0)
            staves[drawn_staff(part, e)].append((when, e))
    needed = {}
    for rows in staves.values():
        rows.sort(key=lambda row: row[0])
        said: dict[tuple[str, int], int | None] = {}
        for _, moment in groupby(rows, key=lambda row: row[0]):
            heads = [h for _, e in moment for h in e.heads if not h.pitch.drum and not unseen(h)]
            there: dict[tuple[str, int], set] = {}
            for h in heads:
                there.setdefault((h.pitch.step, h.pitch.octave), set()).add(h.pitch.alter)
            for h in heads:
                line = h.pitch.step, h.pitch.octave
                if len(there[line]) > 1 or said.get(line, given[h.pitch.step]) != h.pitch.alter:
                    needed[h.id] = ACCIDENTAL_NAMES[h.pitch.alter]
            for line, alters in there.items():
                said[line] = next(iter(alters)) if len(alters) == 1 else None
    return needed


ACCIDENTAL_NAMES = {-2: "flat-flat", -1: "flat", 0: "natural", 1: "sharp", 2: "double-sharp",
                    -1.5: "three-quarters-flat", -0.5: "quarter-flat", 0.5: "quarter-sharp", 1.5: "three-quarters-sharp"}


def _tuplet_look(e: Event) -> str:
    """The attributes of the tuplet that starts at a note: its side, its number and its note value."""
    return "".join(f' {name}="{value}"' for name, value in (
        ("placement", chosen(e.look, "tuplet")), ("show-number", chosen(e.look, "tuplet-number")),
        ("show-type", chosen(e.look, "tuplet-note"))) if value) if e.look else ""


def _tuplet_xml(role: str, number: int, t, value, bracket: str = "", look: str = "") -> str:
    """A <tuplet> bracket. In a voice with nested tuplets each bracket has a number (1 outer, 2
    inner) and its start says its own ratio, since <time-modification> holds the product."""
    if not number:
        return f'<tuplet type="{role}"' + (f' bracket="{bracket}"' if bracket and role == "start" else "") + look + "/>"
    if role == "stop" or value is None:
        return f'<tuplet type="{role}" number="{number}"/>'
    shown = f"<tuplet-type>{value.type}</tuplet-type>" + "<tuplet-dot/>" * value.dots
    return (f'<tuplet type="start" number="{number}" bracket="{bracket or "yes"}"{look}>'
            f"<tuplet-actual><tuplet-number>{t.actual}</tuplet-number>{shown}</tuplet-actual>"
            f"<tuplet-normal><tuplet-number>{t.normal}</tuplet-number>{shown}</tuplet-normal></tuplet>")


def _ornament_accidentals(e: Event, mark: str) -> str:
    """The accidentals of an ornament, after its sign: of several ornaments, the first that plays the note has them."""
    return "".join(f'<accidental-mark placement="{side[11:]}">{ {"double-flat": "flat-flat"}.get(value, value)}</accidental-mark>'
                   for side, names in ORNAMENT_ACCIDENTALS.items() if e.look and (value := chosen(e.look, side))
                   and mark == next((m for m in e.marks if m in names), ""))


def _note_xml(e: Event, tpq: int, voice: int, multi_staff: bool, dur, tuplet, beam, ids: bool, slurs, tied_into,
              accidentals, lines=(), instrument: str = "", numbers=None, part: Part | None = None, arpeggio: tuple[str, ...] = ()) -> list[str]:
    out = []
    kept = e.kept or any(h.kept for h in e.heads)
    if e.grace:
        n = plain(Q(e.display, tpq))
        type_, dots, mod = n.type, n.dots, None
    elif e.whole_bar:
        type_, dots, mod = None, 0, None
    else:
        n = explicit(Q(e.duration, tpq), tuplet[0], tuplet[1]) if tuplet else None
        n = n or notate_ticks(e.duration, tpq)
        type_, dots, mod = n.type, n.dots, (n.actual, n.normal) if n.tuplet else None
    heads = e.heads or (None,)
    if e.heads and unseen(heads[0]) and not unseen(e):       # what belongs to the chord goes with a note that is printed
        order = sorted(range(len(heads)), key=lambda k: unseen(heads[k]))
        heads, arpeggio = tuple(heads[k] for k in order), arpeggio and [arpeggio[k] for k in order]
    sides = {name: value for name, value in e.look if name in SIDED_MARKS} if e.look else {}
    for k, h in enumerate(heads):
        drum = h is not None and type(h.pitch) is Stroke
        hide = ' print-object="no"' if (e.hidden if h is None else unseen(h)) else ""
        if h is not None and h.velocity:                                   # a percentage of forte (velocity 90)
            hide += f' dynamics="{float(round(Fraction(h.velocity * 100, 90), 2)):g}"'
        if h is not None and h.look:
            hide += _colour(h)
        x = [f'<note id="{id_text("n", h.id) if h is not None else event_id(e)}"{hide}>' if ids else f"<note{hide}>"]
        cue = "cue" in e.marks and not e.grace
        if cue:
            x.append("<cue/>")
        if e.grace:
            x.append('<grace slash="yes"/>' if e.grace == "acciaccatura" else
                     '<grace steal-time-previous="10"/>' if e.grace == "after" else "<grace/>")
        if k:
            x.append("<chord/>")
        if h is None:
            x.append(_rest_xml(e, part))
        elif drum:
            at = part.place(h)
            x.append(f"<unpitched><display-step>{at.step}</display-step><display-octave>{at.octave}</display-octave></unpitched>")
        else:
            alter = f"<alter>{h.pitch.alter}</alter>" if h.pitch.alter else ""
            x.append(f"<pitch><step>{h.pitch.step}</step>{alter}<octave>{h.pitch.octave}</octave></pitch>")
        if not e.grace:
            x.append(f"<duration>{dur(e.duration)}</duration>")
        tie_stop = h is not None and ((e.id, h.pitch.midi) in tied_into or h.tie_stop)
        if tie_stop and not cue and not tied_into.get((e.id, h.pitch.midi), False):   # a cue note has no <tie>, only <tied>
            x.append('<tie type="stop"/>')
        if h is not None and h.tie and not cue:
            x.append('<tie type="start"/>')
        if drum:
            x.append(f'<instrument id="{_drum_id(part, h.pitch.midi)}"/>')
        elif instrument:
            x.append(f'<instrument id="{instrument}"/>')
        x.append(f"<voice>{voice}</voice>")
        if type_:
            x.append((f'<type size="cue">{type_}</type>' if cue or e.look and chosen(e.look, "size") else f"<type>{type_}</type>") + "<dot/>" * dots)
        if h is not None and not drum:
            acc = accidentals.get(h.id)
            if h.courtesy:                    # shown although the key or the bar already says it
                name = ACCIDENTAL_NAMES[h.pitch.alter]
                attr = {"editorial": 'editorial="yes" bracket="yes"', "plain": 'cautionary="yes" parentheses="no"'}.get(
                    h.courtesy, 'cautionary="yes" parentheses="yes"') if acc is None or h.courtesy != "plain" else ""
                x.append(f"<accidental{attr and ' '}{attr}>{name}</accidental>")
            elif acc:
                x.append(f"<accidental>{acc}</accidental>")
        if mod:
            x.append(f"<time-modification><actual-notes>{mod[0]}</actual-notes>"
                     f"<normal-notes>{mod[1]}</normal-notes></time-modification>")
        stem = chosen(e.look, "stem") if e.look and h is not None else ""
        if stem and type_ not in ("whole", "breve"):
            x.append(f"<stem>{stem}</stem>")
        shape = part.shape(h) if h is not None and (h.notehead or drum) else ""
        if shape:
            x.append('<notehead parentheses="yes">normal</notehead>' if shape == "paren" else f"<notehead>{shape}</notehead>")
        if multi_staff:
            x.append(f"<staff>{drawn_staff(part, e)}</staff>")
        if beam and k == 0:
            x.append(f'<beam number="1">{beam}</beam>')
        notations = []
        if tie_stop:
            notations.append('<tied type="stop"/>')
        if h is not None and h.tie:
            side = chosen(h.look, "tie") if h.look else ""
            notations.append('<tied type="start"' + (f' orientation="{"over" if side == "above" else "under"}"' if side else "") + "/>")
        if h is not None and "lv" in e.marks:
            notations.append('<tied type="let-ring"/>')
        if h is not None and h.fingering:
            notations.append(f"<technical>{_sided(f'<fingering>{h.fingering}</fingering>', chosen(h.look, 'fingering'))}</technical>")
        if arpeggio and h is not None and arpeggio[k]:
            notations.append(arpeggio[k])
        if k == 0:
            ornaments = "".join(_sided(ORNAMENT[m], sides.get(m, "")) + _ornament_accidentals(e, m) for m in e.marks if m in ORNAMENT) \
                if e.marks else ""
            if ornaments:
                notations.append(f"<ornaments>{ornaments}</ornaments>")
            technical = "".join(_sided(TECHNICAL[m], sides.get(m, "")) for m in e.marks if m in TECHNICAL) if e.marks else ""
            if technical:
                notations.append(f"<technical>{technical}</technical>")
            for role, number, t, value in (tuplet[2] if tuplet else ()):
                notations.append(_tuplet_xml(role, number, t, value, chosen(e.look, "bracket"), _tuplet_look(e) if role == "start" else ""))
            for typ, n, look in slurs:
                notations.append(f'<slur type="{typ}" number="{n}"{look}/>')
            notations += lines
        if k == 0 and e.marks:
            arts = [_sided(f'<{ARTICULATION[m]}{" type=" + chr(34) + "down" + chr(34) if m == "marcato" and chosen(e.look, "point") else ""}/>', sides.get(m, "")) for m in e.marks if m in ARTICULATION]
            arts += [f"<{sign}>{shape}</{sign}>" for m in e.marks if m not in ARTICULATION and m in (*BREATHS, *CAESURAS)
                     for sign, shape in [(ARTICULATION[m.split("-")[0]], m.split("-")[1])]]
            if arts:
                notations.append("<articulations>" + "".join(arts) + "</articulations>")
            notations += [_sided(FERMATA[m], sides.get(m, "")) for m in e.marks if m in FERMATA]
        if notations:
            x.append("<notations>" + "".join(notations) + "</notations>")
        if k == 0:
            for lyr in e.lyrics:
                pieces = lyr.text.split("‿")
                if len(pieces) == 1:
                    texts = f"<syllabic>{lyr.syllabic}</syllabic><text>{escape(pieces[0])}</text>"
                else:  # an elision ends one word and starts another
                    first = "single" if lyr.syllabic in ("single", "begin") else "end"
                    last = "begin" if lyr.syllabic in ("begin", "middle") else "single"
                    middle = "".join(f"<elision/><syllabic>single</syllabic><text>{escape(t)}</text>"
                                     for t in pieces[1:-1])
                    texts = (f"<syllabic>{first}</syllabic><text>{escape(pieces[0])}</text>{middle}"
                             f"<elision/><syllabic>{last}</syllabic><text>{escape(pieces[-1])}</text>")
                x.append(f'<lyric number="{lyr.verse}">{texts}'
                         + ("<extend/>" if lyr.extend else "") + "</lyric>")
        x.append("</note>")
        xml = "".join(x)
        out.append(_with_kept(xml, e, k, numbers or {}) if kept else xml)
    return out


def write_musicxml(score: Score, path: str | Path) -> None:
    text = to_musicxml(score)
    if isinstance(path, InMemory):
        path.put(text.encode("utf-8"))
        return
    with replacing(path) as new, open(new, "w", encoding="utf-8") as f:
        f.write(text)


def write_mxl(score: Score, path: str | Path) -> None:
    """A compressed MusicXML package (.mxl), deterministic: fixed timestamps, fixed order. A score
    with movements becomes an opus: one score-partwise file per movement, measure numbers restarting
    at 1 in each, listed by an opus.musicxml manifest; a score without movements is a single score
    file. Standard library only."""
    files: dict[str, bytes] = {}
    if score.movements:
        scores = []
        if score.movements[0].first:
            lead = excerpt(score, score.bars[0].number, score.bars[score.movements[0].first - 1].number)
            files["prelude.musicxml"] = to_musicxml(lead).encode("utf-8")
            scores.append("prelude.musicxml")
        for k, m in enumerate(score.movements):
            last = score.movements[k + 1].first - 1 if k + 1 < len(score.movements) else len(score.bars) - 1
            sub = excerpt(score, score.bars[m.first].number, score.bars[last].number)
            sub = replace(sub, bars=tuple(replace(b, number=i + 1) for i, b in enumerate(sub.bars)), movements=())     # the file has the title
            name = f"mvt{k + 1}.musicxml"
            files[name] = to_musicxml(sub, movement_number=k + 1, movement_title=m.title).encode("utf-8")
            scores.append(name)
        opus = ['<?xml version="1.0" encoding="UTF-8" standalone="no"?>',
                '<!DOCTYPE opus PUBLIC "-//Recordare//DTD MusicXML 4.0 Opus//EN" "http://musicxml.org">',
                '<opus version="4.0" xmlns:xlink="http://www.w3.org/1999/xlink">']
        title = score.meta_value("title")
        if title:
            opus.append(f"<title>{escape(title)}</title>")
        opus += [f'<score xlink:href="{name}"/>' for name in scores]
        opus.append("</opus>")
        files["opus.musicxml"] = "\n".join(opus).encode("utf-8")
        root = "opus.musicxml"
    else:
        files["score.musicxml"] = to_musicxml(score).encode("utf-8")
        root = "score.musicxml"
    files["META-INF/container.xml"] = ('<?xml version="1.0" encoding="UTF-8"?>\n<container>\n  <rootfiles>\n'
                                       f'    <rootfile full-path="{root}" '
                                       'media-type="application/vnd.recordare.musicxml+xml"/>\n'
                                       '  </rootfiles>\n</container>\n').encode("utf-8")
    with writing(path) as f, zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        info = zipfile.ZipInfo("mimetype", date_time=(2026, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_STORED
        z.writestr(info, "application/vnd.recordare.musicxml")
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, files[name])
