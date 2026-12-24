# Views

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

A project keeps one score. `view` computes from it what is written, what is seen and what is heard, as JSON. The command line,
Python and MCP have the same operation.

<p align="center"><img src="assets/figures/note-views.png" width="700" alt="One trill in the three views. Represented: B4, a quarter note with a trill. Seen: the note on the staff with tr above it. Heard: B and C in turn."></p>

<div align="center">

| Kind | Holds |
|:---|:---|
| notation | what is written, also when it is not printed, at sounding pitch: pitches and values, grace notes, rests, ties, marks, lyrics, dynamics, words, slurs, tuplets, keys, meters, tempos, repeats |
| graphics | what is seen, at the pitch each player reads: note types and dots, places on the staff, accidentals, note heads, beams, signs, lyrics, words, slurs and other lines, clefs, key signatures as printed, bar lines, brackets, breaks, and the choices made for stems, sides, lines and colours |
| playback | what is heard: MIDI pitches, start and length in quarters and seconds, velocities, the notes of grace notes and ornaments, tempo, pedal, the program of each part (1 to 128), and its volume and pan when they are given |

</div>

## Ids

Edit commands accept the ids that `view` gives. This example changes the first note and nothing else.

```python
from clefcore import Project

song = Project.new("waltz.clef", meter="3/4", bars=4)
song.write("R1 b1: G4/4 B4 D5\nL1 b1: G2/2.")
found = song.view("graphics,playback", "b1-b4", part="piano")
heard = {note["id"]: note["seconds"] for note in found["playback"]["parts"][0]["notes"]}

first = found["graphics"]["parts"][0]["notes"][0]["id"]       # change that note alone
song.edit([f"pitch {first} A4", f"velocity {first} 90"])
```

A note has the same `id` in every view, and in the MusicXML and SVG files Clefcore writes. Tied notes
sound as one: `playback` gives the first id and the others in `tied`. Repeats are played, so a note can
appear twice, unless `as_written=True`. Cue notes are not in `playback`, as in MIDI export, and
`without_ornaments=True` leaves out what [grace notes and ornaments](Playback.md#grace-notes-and-ornaments) add. `start` and `length` are in quarters, and `value` is a note value as in [bar text](Bar-text.md).

Up to 0.3, `notation` was called `text` and `playback` was called `audio`. `graphics` was also `image`. Those names no longer work.

After an import or an edit, `view` shows what the project holds, and an id from it names what to
change. `clefcore guide view-and-change` lists the command for each kind of information.

## Written and sounding pitch

A horn in F that plays the D above middle C, in a piece in D major, reads an A with three sharps:

<div align="center">

| | Pitch | Key |
|:---|:---|:---|
| notation | `D4` | `D` |
| playback | 62 (D4) | |
| graphics | `A4` | 3 sharps |

</div>

`written_pitch=True` (`--written-pitch`) gives the notation the pitches, keys and chord symbols that each player
reads. Edit commands and bar text always take these written pitches, so take a pitch to type from
graphics or from the notation with this option.

## Ornaments and places

A trill on G4 is one note with the mark `trill` in notation, the same note with the sign `trill` in graphics, and
G4 A4 G4 A4… in playback, where each sound has the id of the written note and `"ornament": "trill"`. In graphics,
`staff_position` is 0 on the bottom line, 1 in the space above it, and 8 on the top line. A note that is drawn on the other staff of a
piano has `drawn_on_staff`, and its `staff_position` is on that staff; `staff` is still the staff of its voice.

A bar where a new line of music or a new page starts has `"system_break": true` or `"page_break": true` in graphics. Set
them with `bar b5 system-break on` and `bar b9 page-break on`; see [Visual output](Import-export.md#visual-output).

A percussion note has the name of its sound as `pitch` in notation, such as `snare`. Graphics gives its place on the staff and
its note head, with `staff_lines` for a part that has not five lines, and playback its MIDI key and `sound`.

`heading` in graphics has the texts printed on the first page: title, subtitle, composer, arranger, lyricist, poet,
translator and copyright. `meta` in notation has these and what is not printed: work number, movement number and title, source.

Positions on the page are in the SVG that `render` draws.

<!-- pages -->

---

← [History](History.md) · [Documentation](Home.md) · [CLI](CLI.md) →
