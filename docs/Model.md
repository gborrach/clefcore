# Model

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

How a score is built in memory, from parts and bars to single notes.

The score model is in `src/clefcore/score/model.py`. Every value is a frozen dataclass: an edit
returns a new `Score` and never changes the old one.

## How a score fits together

```mermaid
flowchart TD
    Score --> Bar
    Score --> Part
    Score --> Tempo
    Score --> Group
    Part --> Event
    Part --> Span
    Part --> Direction
    Part --> Tuplet
    Event --> Head
    Event --> Lyric
    Head --> Pitch
```

All parts share the same bar grid. A chord is one event with several heads. A rest has
none. A slur spans two events, while a tie belongs to a specific pitch in a chord.
A tie may join enharmonic spellings of the same sounding pitch. MusicXML import requires
an explicit, unambiguous stop when the written spelling changes.
A system or page break starts at the marked bar and leaves the timing unchanged.

## Time, pitch and ids

- **Time** is exact and stored as integer ticks: every position and length is an `int`, and
  `Score.tpq` is the number of ticks to a quarter note. The resolution is the coarsest one that
  holds every time of the score and a beat of every meter (a 4/4 score of quarters and eighths
  has 2 ticks to the quarter; triplets make it a multiple of 3). `score.quarters(t)` gives a
  time as an exact `Fraction` of a quarter, and `score.ticks(q)` the other way.
- **Conversions are exact or refused.** Internal tick conversions preserve rational values.
  For example, an eighth note is `1/8` of a whole note in bar text and `1/2` of a quarter
  in the project JSON. External [imports](Import-export.md) may quantize a performance.
  When an edit brings a length the grid cannot hold (a quintuplet in a score of eighths), the
  score is rescaled exactly to a finer grid and the edit runs again. Equal tick values share one
  `int` object, as equal pitches share one `Pitch`. Seconds appear only in the performance layer
  (`performance/perform.py`).
- **Pitch** is `(step, alter, octave)` with explicit spelling (`alter` from -2 to 2, in half steps
  of 0.5 for quarter tones: `Gqs4` is G4 raised by one, `Gtqf4` lowered by three); the MIDI number is
  derived (C4 = 60, `Cqs4` = 60.5). A part sounds as it is
  written unless its instrument transposes, or the part has a transposition of its own
  (`transposition trumpet Eb`): (steps, semitones) from written to sounding pitch, from a position on.
  Such parts hold written pitch; keys are
  concert keys, shown transposed for those parts. `written_keys` of a part says which of two keys that sound alike it is written in
  (`written-key clarinet Db`, not C#). A part may have keys of its own from a bar on;
  its accidentals, ornaments, chords and written key signature then use them. These are concert
  keys too: `key clarinet/b1 F` gives a clarinet in B♭ the signature of G major. The notation
  view has notes and keys as they sound, and the graphics view as each player reads them. `Score.concert`
  (`concert-pitch on`) is a choice of the whole score: it is drawn and exported as it sounds, and the parts still hold
  written pitch.
- **Ids** are integers from a counter kept in the score, so replaying the same edits gives the
  same ids. Files, `show --ids`, SVG and messages write them as a letter and at least six digits
  (`n000123`); the letter comes from the kind of object: `e` an event, `r` a rest, `n` a note
  head, `s` a span, `t` a tuplet, `d` a direction. An edit keeps the ids of the notes that
  survive it. `write` replaces a voice in a bar, so all its notes there are new.

## The values

<div align="center">

| Value | Holds |
|:---|:---|
| `Score` | texts of the first page (title, subtitle, composer, arranger, lyricist, poet, translator, copyright), information about the work (work and movement number, movement title, source), parts, bars, meters and keys at bar indices, tempos, rehearsal marks, part groups, voltas, segno, coda and jumps, the id counter |
| `Bar` | number (the address `bN`), start, actual length (a pickup is shorter), bar line (`regular`, `double`, `final`, `dashed`, `dotted`, `heavy`, `heavy-heavy`, `heavy-light`, `short`, `tick`, `none`), repeat start, repeat end (times played), printed numbering, independent system and page breaks |
| `Part` | id, name, abbreviation, instrument (a key of `score/instruments.py`), one or two staves, clef changes, events, spans, directions, explicit tuplets, measure-repeat signs (visual only; the music stays written out), keys of that part alone, transpositions other than the instrument's, sounds (program, volume and pan) other than the usual ones, number of staff lines, and the kit: where percussion sounds stand and their note heads, where they are not the usual ones |
| `Event` | staff, voice (1–4), onset, duration (0 for a grace note), written grace length (`display`), heads (none for a rest), marks, grace type (`acciaccatura` or `appoggiatura` before the note at the same onset, `after` after it), whole-bar and hidden flags, lyrics |
| `Head` | pitch, or percussion sound (`Stroke`: a MIDI key with a name), tie (also into another staff or voice), cautionary, editorial or plain accidental that is not needed, notehead (`diamond`, `cross`, `x`, `slash`, `triangle`, `circle-x`, `paren`, `none`), finger (0–5), velocity (1–127; 0 when the dynamics decide) |
| `Span` | from a position to a position of a staff: slur (also across staves and voices, and from or to grace notes), crescendo and diminuendo hairpins, pedal, octave lines (`8va`, `8vb`, `15ma`, `15mb`), `rit`, `accel` and `rall` lines, `dashes` (words that a dashed line follows), glissando, slide, trill line, two-note tremolo and beam (note to note in one voice) |
| `Direction` | at a position of a staff: a dynamic, text, or a chord symbol (root, kind, degrees and bass, always in one spelling: `Cmi7` is held as `Cm7`, with a look); a dynamic may have a velocity of its own (1–127; 0 for the usual one) |
| `Tuplet` | an explicit ratio over a stretch of one voice, for groupings that lengths cannot express (2:3, 4:3); others are inferred from lengths. Tuplets nest to any depth |
| `Lyric` | verse, syllable text, syllabic (`single`, `begin`, `middle`, `end`), melisma line |

</div>

Event marks: `staccato`, `staccatissimo`, `tenuto`, `accent`, `marcato`, `fermata` (also `-short`, the
angled sign, and `-long`, the square one), `cue` (small, not played), `trill`, `mordent`, `upper-mordent`, `turn`, `inverted-turn`, `breath` (a comma; also `-tick`, `-upbow`, `-salzedo`),
`caesura` (also `-thick`, `-short`, `-curved`, `-single`),
`arpeggio` (also `-up`, `-down`, and `-bracket`, which says not to roll; with `-across` one sign joins the voices of a part
that have it at one place, as in `arpeggio-across-up` and `arpeggio-bracket-across`), `tremolo1` to `tremolo4`, `lv`, `harmonic`,
`up-bow`, `down-bow`, `open-string`, `stopped`, `snap-pizzicato`, `soft-accent`, `spiccato`, `stress`, `unstress`. A rest takes only a fermata,
a breath mark and a caesura. Marks are kept in one fixed order.

A `cresc` or `dim` span without `text` is a hairpin; with it, the words and a dashed line.

## Choices about the look

An event, a note head, a span and a direction can hold choices in `look`, pairs of a name and a value. A
choice that is not there is automatic: the program that draws the score decides.

<div align="center">

| On | Name | Values |
|:---|:---|:---|
| `Event` | `stem` | `up`, `down`, `none`, `double` |
| `Event` | `bracket`, of the tuplet that starts there | `yes`, `no` |
| `Event` | `tuplet`, the side of its number | `above`, `below` |
| `Event` | `tuplet-number` | `none`, `actual` (3), `both` (3:2) |
| `Event` | `tuplet-note`, a note value beside the number | `actual`, `both` |
| `Event` | `point`, of a marcato | `down` |
| `Event` | `cross-staff`, of a note drawn on the other staff of its part; it keeps its staff and voice | `yes` |
| `Event` | `position`, of a rest | steps from the middle line, such as `+4`, `0` |
| `Event` | `size`, of notes drawn small and played | `small` |
| `Event` | `accidental-above`, `accidental-below`, of the note that an ornament plays above or below | `double-flat`, `flat`, `natural`, `sharp`, `double-sharp` |
| `Event` | the name of a mark on it, such as `staccato` or `fermata` | `above`, `below` |
| `Head` | `tie`, `fingering` | `above`, `below` |
| `Head` | `position`, of a percussion note | a place such as `E5` |
| `Head`, `Span`, `Direction` | `color` | `#RRGGBB` |
| `Span`, `Direction` | `placement` | `above`, `below` |
| `Span`: slur, hairpin, glissando, slide | `line` | `solid`, `dashed`, `dotted`, `wavy` |
| `Span`: pedal | `line` | `line`, `signs`, `sign`, `sign-line` |
| `Direction`: chord symbol | `spelling` | what is printed after the root, such as `mi7`; for `N.C.`, in its place |
| `Direction`: text, `Span`: a line with words | `font` | `bold`, `italic`, `bold-italic` |
| `Direction`: text, `Span`: a line with words | `frame` | `rectangle`, `circle` and the other MusicXML enclosures |

</div>

A choice stays with its note when the pitch changes. Page positions are not kept: they would be wrong after
an edit.

## Elements that are not understood

A head, a rest (an `Event` without heads) and a chord symbol can hold elements of a MusicXML file in `kept`, as texts
`PATH@OF|XML`: where the element goes inside the note, the MIDI pitch or the chord symbol it was written for when it depends
on it, and the element. A path that starts with `=` takes the place of Clefcore's own sign, and one that
ends with `:SIGN` goes after that sign. An element that stands
between the notes is a `Direction` of kind `kept`, whose value is its XML. `score/kept.py` moves and drops them after an edit;
[Import and export](Import-export.md#what-clefcore-does-not-understand) gives the rules.

## Indexes

Lookups are built on first use and kept on the immutable value they describe, so they never go
stale: a change makes a new value.

- `Score`: the bar of a position (binary search), the events of a part by bar, and the result of
  validation by part. A score made by an edit (`Score.derive`) keeps the checks of a part's notes
  while its events, tuplets, staves, instrument and the bars are the same objects; only spans and
  directions are checked again within that part. Bar groups survive changes to directions
  when the bars and event tuple are unchanged. Ordered key and meter changes use lazy
  binary-search indexes, reused while their respective maps remain identical.
- `Part.lane(staff, voice)`: the events of one voice, by onset; `Part.window(staff, voice, start,
  end)`: those with `start <= onset < end`, by binary search.

## Voices

Every staff has voice 1 in every bar: where it has nothing to play, it holds rests. Voices 2–4
may be written alone, without anything in voice 1 but its rests; each fills every bar it
appears in, with rests that may be hidden.

The checks a score must pass are in [Invariants](Invariants.md); the text of bars is in [Bar text](Bar-text.md). How the
model is stored: [Files](Files.md). How it sounds in MIDI: [Playback](Playback.md).

<!-- pages -->

---

← [Other libraries](Other-libraries.md) · [Documentation](Home.md) · [Files](Files.md) →
