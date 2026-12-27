# Playback

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

What MIDI export plays, beyond the written notes. The commands are in [Commands](Commands.md).

## Repeats and jumps

MIDI export expands repeats, voltas and jumps by default. Use `export --as-written` to play
the written bars once. For other export formats, `--unfold` expands the music without changing
the project. The `unfold` edit changes the score itself.

- a repeat plays its section as many times as its end bar line says (2 unless given); an end
  repeat with no start repeat goes back to the bar after the previous end repeat or run of voltas,
  or to the first bar of the movement;
- on pass n, the volta that holds n is played; a bar line that closes a volta repeats while a
  later volta of the same run is still to come;
- D.C. goes back to the first bar of its movement and D.S. to the segno, once. A D.C. in a movement without a Fine,
  as a trio, goes back to the last movement before it that has one, as the minuet. Up to the bar of the jump, repeats are
  then not taken again and only the last volta of each run is played. Beyond that bar, as in a coda or
  the next movement, repeats and later jumps are played as usual;
- with two segni or codas, a jump goes to the sign of its name (`jump b9 segno B`, `jump b16 ds B`), or
  else to the nearest: the segno before it, the coda after it;
- "al Fine" stops at the bar marked Fine, and the next movement follows if there is one (plain D.C. and D.S. too, when there is a Fine), and
  "al Coda" goes from To Coda to the coda (plain D.C. and D.S. too, when there is a To Coda and no Fine);
- ties and slurs that the new order cuts are left out, but a tie before the repeat goes on into a second
  ending whose first note receives it (`tie b9.1:C5 from-before`).

An end repeat with no start sign goes back to the bar after the previous repeat. With end repeats at
bars 2 and 4, clefcore plays 1 2 1 2 3 4 3 4. `check` warns about these repeats, because the notation
leaves the place open, and `repair repeat-start` adds the missing sign.

`align --unfold` and `fit --unfold` compare a performance that plays the repeats with the score as
it is played; each bar of the report names the `written_bar` it plays.

## Tempo lines

A `rit`, `rall` or `accel` line works between two tempo marks: MIDI export changes the tempo
by even steps on every beat (the dotted beat in 6/8, 9/8 and 12/8), from the tempo where the line
starts to the first tempo mark after its start, which it reaches on that mark's beat
(`tempo b15 96`, `rit b15.1 b16.4`, `tempo b17 60`). A line with no tempo mark after it goes by the same
steps to three quarters of the last tempo mark at its end, or to four thirds for `accel`, and the music stays there. For an *a tempo*
after it, write the tempo again, printed or not: `tempo b18 96 --hidden`. Tempo marks may also stand inside a bar (`tempo b2.3 100`).

The number of the command is the one that is played. `tempo b1 96 --shown "c. 96"` prints other words after the note value, or another
number, and `tempo b1 96 --hidden` prints no mark.

A metric modulation says how the new beat follows from the old one: `tempo b9 1/4.=1/4` prints *dotted quarter = quarter*, the note value before the mark and the one after
it. Its tempo is worked out from the mark before: after 60 for a dotted quarter the music goes on at 60 for a quarter. When you change the earlier mark,
it follows. Without an earlier mark it starts from the usual 120 for a quarter. `tempo b9 1/4=1/8 144` prints the two note values and plays a tempo of its own.
Import writes this where a file plays another tempo than the sign gives, because some editions print the new value first, and the report names the bar. An excerpt that starts at the
sign, and repeats written out that reach it at another tempo, have an ordinary mark of the same tempo there.

## Hairpins

Hairpins also work between two dynamics: MIDI export spreads the change of loudness (velocity)
evenly over the notes, by their position, from the dynamic where the hairpin starts to the first
dynamic at or after the hairpin's end, which the note there reaches. The hairpin may end wherever
the score shows it (`dyn b1.1 p`, `cresc b1.1 b1.3`, `dyn b2.1 f`). A dynamic inside the hairpin
takes over from where it stands. A hairpin with no dynamic after it makes the notes one dynamic louder or softer by its end
(16 steps of velocity: from *p*, 49, to 65), and they stay there. With no dynamic before it either, nothing changes. A crescendo in words
(`cresc b1.1 b1.3 "cresc."`) is played as a hairpin; `dashes` changes nothing.

Where a repeat goes back, the music goes on as loud and as fast as the first time it came there, so a repeated *rit.* starts again from
the full tempo. A mark at the place the repeat goes back to is not the end of a line before it.

## Dynamics by staff

Dynamics, hairpins and text belong to a staff: `dyn violin/b1.1 pp`, `dyn piano.L/b3.1 sfz`,
`text piano.R/b1.1 "dolce"`. In MIDI each staff plays its own dynamics and hairpins; a staff with
none follows the part's other staves (a dynamic written for the right hand then sets both hands).
`sf`, `sfz`, `sffz`, `fz`, `rf` and `rfz` accent the notes where they stand, and the dynamic goes
on after them; `fp`, `sfp`, `sfzp` and `sfpp` play their notes loud and set the soft dynamic that follows, and `pf` the reverse.
`n` (niente) is as good as silent.

A dynamic can have a loudness of its own: `dyn b1.1 p=40` plays that *p* at velocity 40, where the usual
one is 49. For `fp` and the accents it is the loudness of the notes under the sign. A dynamic in words is
played only when it has one: `dyn b1.1 --text "sotto voce" --velocity 30`. MusicXML keeps it as the
`dynamics` of a `sound` (a percentage of forte, velocity 90).

## The sound of a part

A part plays the General MIDI program of its instrument. `sound` changes that, for the whole part or from
a bar on:

<div align="center">

| Command | Meaning |
|:---|:---|
| `sound violin program 49` | the program, from 1 to 128 as in MusicXML; a MIDI file holds it counted from 0 |
| `sound violin volume 80` | from 0 to 100, MIDI controller CC7 |
| `sound violin pan -30` | in degrees: -90 is left, 0 the middle, 90 right; MIDI controller CC10. Beyond 90 it is behind, which MIDI plays at the side |
| `sound violin/b9 program 46` | from bar 9 on |
| `sound violin volume auto`, `sound violin auto` | as Clefcore plays the instrument |

</div>

MusicXML and MIDI import keep these values where they differ from what Clefcore plays anyway; MIDI import
reads those before the first note. A change of instrument inside a part starts with the usual sound of the new
one. `change instrument` for the whole part drops the program and keeps volume and pan. `view FILE playback`
and `clefcore info FILE` show the sound of each part.

## Grace notes and ornaments

A score holds the sign, never the notes it stands for. MIDI export and `view FILE playback` compute those
notes. `--without-ornaments` leaves grace notes out and plays the
signs as plain notes.

<div align="center">

| Written | Heard |
|:---|:---|
| appoggiatura | on the beat, for its written value, at most half of its note (two thirds of a note longer than an eighth in a compound meter such as 6/8) |
| acciaccatura, or several grace notes before | on the beat, at most a 64th each and half of the note in all |
| grace notes after | at the end of the note, with the limits of an appoggiatura |
| `trill`, or a trill line | the note and the one above in turn, starting on the written note |
| `mordent`, `upper-mordent` | the note, the one below or above, then the note held |
| `turn`, `inverted-turn` | above, note, below (or the reverse), then the note held |
| `glissando`, `slide` | the note for two thirds of its value, then every semitone on the way to the next note. The notes of a chord go to those of the next chord, from the lowest up |
| an ornament with an accidental, `ornament b1.1 trill flat` | with that note above or below, whatever the key and the bar say |
| `tremolo` | the note repeated, or two notes in turn, as fast as its strokes and flags say |
| harmonic on a string instrument | a note with the sign `harmonic`: as written. A diamond over a normal note: that note as it sounds when touched there, two octaves up for a fourth. A diamond alone: as written |
| harmonic on a harp | an octave above the written note |
| `arpeggio` | the notes of the chord one after the other, 60 ms apart at most. With `across`, the notes of all the voices it joins, as one chord. With `bracket`, together |

</div>

The string instruments of the table are violin, viola, cello, double bass, guitar and bass guitar. On other instruments, and
alone, a diamond changes only the note head. To hear a natural harmonic that is written where the string is touched, write the note
where it sounds, with the sign.

The note above or below follows the key and the accidentals before it in the bar, unless the ornament has an
accidental of its own. A trill plays 32nd notes, and 16ths from 200 quarters a minute. A fermata makes it longer
and not slower. Mordents and turns play 64ths below 108 quarters a minute, then 32nds, and 16ths from 200. A short
note divides its length among them.

`set length n000012 1/16` changes the written value of a grace note, and so how long it sounds.
The sound attributes of MusicXML, such as `steal-time-following` and `start-note`, do not change playback. Samples and nuances of a performer are outside clefcore.

## Fermatas

A fermata slows the tempo of every part, from its note or rest to the next note or rest of any part.
The length becomes 2 times for `fermata`, 1.5 for `fermata-short` (the angled sign) and 3 for
`fermata-long` (the square one). Where several meet, the longest counts. The
positions of the notes in quarters do not change. `--without-fermatas` keeps the written tempo, in
`export` to MIDI and in the `playback` view. Breath marks and caesuras add no pause.

A MIDI file holds the slower tempo as tempo changes, and importing it reads them as tempo marks.
Export with `--without-fermatas` a MIDI file to read back as notation.

## MIDI events

MIDI export skips cue notes. Pedal spans emit sustain controller CC64, with 127 at the start and 0 at the end. Use `unfold` to materialize the playback order in the score.

A quarter tone is the semitone below it on a second channel of its part, which a pitch bend raises by
50 cents throughout (bend range 2 semitones). Other notes of the part, in the same chord too, stay in
tune. MIDI has 15 channels for pitched parts: when a large score leaves none free, its parts share one
channel for quarter tones, and each note there sets the sound of its instrument. A MIDI import reads a
bend held at a quarter tone as part of the pitch, and ignores slides and vibrato.

Percussion sounds play on channel 10, at the key of their name; notes with a pitch in the same part keep a channel of their own. A trill or a roll on one repeats its sound.

## Velocity and articulations

A note's own velocity (`velocity b3.1:E5 100`, `E5=100` in a bar, 1 to 127) overrides all of
these. Without one, an `accent` adds 16 to the velocity of the dynamic, a `marcato` 24, a `soft-accent` or a `stress` 8; a
`staccato` or `spiccato` note sounds for half its written length and a `staccatissimo` for a quarter. In a tie
chain the first note sets the velocity and the last the length. MusicXML keeps a note's velocity
in the note's `dynamics` attribute (a percentage of forte, velocity 90).

When two voices tie into the same note, each voice starts its own sound, and both last to the end of that note.

Related: [Model](Model.md) (`Head.velocity`), [Files](Files.md).

<!-- pages -->

---

← [Import and export](Import-export.md) · [Documentation](Home.md) · [Other libraries](Other-libraries.md) →
