# Commands

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · **Commands** · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

Every edit that Clefcore can make, with examples.

Pass each edit as one quoted argument to `clefcore edit`. Commands in a batch run in order.
Clefcore validates the result before saving one new version. A command that cannot be read, or that has a word or an option it
has no use for, is refused with the reason, and then none of the batch is saved.

```bash
clefcore new phrase.clef --parts violin --bars 2
clefcore edit phrase.clef 'write b1 | 11: 1 C5 1/2; 3 D5 1/2' 'copy b1 to b2' 'transpose b2 up M2'
clefcore show phrase.clef
```

The tables below use the same catalog as `clefcore guide`. Each example assumes a score
with the named parts, voices and bars. For example, `piano.R1/b2.3` means beat 3 in bar 2,
right hand, voice 1 of the piano. See [Bar text](Bar-text.md) for note syntax.

The commands about how a note looks or is played take a passage where they take a note:

<div align="center">

| Passage | Example |
|:---|:---|
| whole bars of a voice, a staff, a part or the score | `stem R1/b1-b4 up`, `velocity violin/b1-b8 90` |
| from a note to a note, both included | `mark R1/b1.3-b2.2 stacc` |
| the notes of one pitch | `color b1-b8:F#5 #C00000` |

</div>

They are `mark`, `unmark`, `ornament`, `stem`, `place`, `color`, `point`, `size`, `cross-staff`, `position`, `fingering`, `velocity`,
`notehead`, `courtesy`, and `remove` with these kinds. Rests, grace notes and notes that cannot have the sign, such as a whole note for `stem`,
are passed over. When no note can have it, the command is refused. `b5` alone is the first beat of the bar, except for `size` and `cross-staff`:
write `b5-b5` for the whole bar.

Project operations such as `find`, `summary`, `undo` and `redo` run directly.
Try `clefcore find phrase.clef --pitch C` or `clefcore summary phrase.clef`.

## Search the score

```bash
clefcore find phrase.clef --text "sotto voce"
clefcore find phrase.clef --bpm 120
clefcore find phrase.clef --tempo "Allegro con brio" --in b1-b2
clefcore find phrase.clef --kind slur,dyn
clefcore find phrase.clef --kind key --value D
```

`--kind` finds every kind of element: notes, signs, lines, keys, bar lines, colours, texts of the title page and the
others. The names are those of `remove KIND ADDRESS`, and `clefcore guide remove` lists them. `--value` keeps only the
elements that say this. Each result gives the address, and the id if there is one, for the next command: a slur
found with the id `s000025` goes with `remove slur s000025`.

Text searches match part of a phrase regardless of case. `--text` includes staff
words, textual dynamics, rehearsal marks and tempo labels. Use `--lyrics` for sung
words. `--tempo` matches only labels attached to tempo marks. A standalone
MusicXML words direction without tempo information remains searchable with `--text`.

`--bpm` matches the exact written value, including decimals or fractions. For
example, a dotted quarter at 72 matches 72. The result includes the beat unit.
Searches return the marks themselves, once at their written positions, even
when a part is silent. Global marks appear once across the selected parts.
Multiple filters return any match, with all matching reasons on the same hit.

## Changing meter

Choose how to handle the music from the selected bar up to the next meter change.
For example, consider two full bars of 2/4 changing to 3/4.

<div align="center">

| Command | Result |
|:---|:---|
| `meter b1 3/4` | Redistribute the music across new barlines. The first beat of the second bar moves into the first bar. |
| `meter b1 3/4 --keep-bars` | Keep both bars two quarters long under the new signature. |
| `meter b1 3/4 --pad-bars` | Keep the original beats and add a quarter rest to each bar. The second bar starts one quarter later. |

</div>

Use one flag at a time. Both preserve bar numbering and layout and refuse bars
longer than the requested meter. Padding leaves a pickup short, extends whole-bar
rests and fills each active voice. A tie across a new rest ends at the silence.
Note-anchored slurs follow their notes. A hairpin ending at the old barline
stops before the added rest. Later bars and tempo changes move with the music.

<!-- reference:start -->

## Notes and rhythm

<div align="center">

| Action | Examples and behaviour |
|:---|:---|
| write a bar | `write R1 b5: E5/2 D5` (`write --fill ...` fills gaps) |
| append to a voice | `append R1: E5/4 D5`, `append R1 in b5: ...` (completes that bar and never goes past it; without a meter the bar grows) or `append R1 from b5.3: ...` |
| write ABC (needs music21) | `write soprano/b1-b4 abc: "E2 D2 C4 \| G6 E2 \| ..."` (meter and key from the score, L:1/8 unless given) |
| change a pitch | `pitch b4.2:E4 Eb4` |
| add a note to a chord | `add note b3.1 G4` (on a rest, it becomes a note) |
| insert notes | `insert notes before b3.2: E5/8 D5`, `insert notes violin.11 after b3.2: ...` (the later notes of the voice move inside the bar; without a meter the bar grows) |
| change a length | `set length b3.1 1/2` (later notes in the bar give way; within the bar), `set length b3.1 1/2 --shift` (they move instead) |
| delete a note | `delete b4.2:E4` (a whole chord, or the last note, becomes a rest); `delete b4.2 --shift` (the later notes take its place); `delete b3-b4` empties whole bars |
| tie / untie | `tie b4.4:C5`, `untie b4.4:C5`, `untie b4.4:C5 --chain` (the full connected tie chain), `tie R1/b2.4:C5 to R2` (target voice), `tie b9.1:C5 from-before` (a second ending receives the tie from before the repeat) |
| octave line | `ottava b5.1 b8.4 8va` (also 8vb, 15ma, 15mb; `octave line` works too): from a note to the last note under the line; pitches stay as they sound by default. Add `--keep-written` to shift playback instead for all voices of the staff |
| glissando, slide, trill line | `glissando b3.1 b3.3` from a note to the next, a wavy line (alias `gliss`), `slide b3.1 b3.3` a straight one; both are played as a chromatic run in the last third of the first note; `trill b4.1 b5.1` a trill line over the notes (add `ornament b4.1 trill` for the tr sign) |
| tempo-change line | `rit b15.1 b16.4`, `accel b3.1 b4.1`, `rall b30.1 b32.1`; between two tempo marks, MIDI changes the tempo on every beat and reaches the next mark on its beat (`tempo b15 96`, `rit b15.1 b16.4`, `tempo b17 60`); without a tempo mark after it, the tempo goes to three quarters at the end of the line (four thirds for `accel`) and stays there |
| ornament | `ornament b3.1 trill` (also mordent, upper-mordent, turn, inverted-turn); in a bar: `tr`, `mord`, `prall`, `turn`, `invturn`. `ornament b3.1 trill flat` gives the accidental of the note that the ornament adds, `ornament b3.1 turn flat sharp` those of the notes above and below, and it is played so |
| words with a dashed line | `dashes b1.1 b2.4 "espress."`; `cresc b1.1 b2.3 "cresc."` and `rit b3.1 b4.1 "poco rit."` write words and a line for a crescendo or a tempo line, and play it |
| arpeggio | `arpeggio b3.1` on a chord, `arpeggio b3.1 up` or `down`, `arpeggio b3.1 across` (one sign over both staves, rolled as one chord), `arpeggio b3.1 bracket` (a bracket: do not roll); in a bar: `arp`, `arp-up`, `arp-down`, `arp-bracket`, `arp-across` |
| tremolo | `tremolo b3.1 3` on one note (1 to 4 strokes); `tremolo b3.1 b4.1 3` a two-note tremolo joining two notes of one voice (strokes default to 3); in a bar: `trem1` to `trem4` |
| beam | `beam b3.1 b3.4` (beam those notes together, overriding the meter's grouping; it stays within one bar and one voice, and replaces any beam it overlaps) |
| breath mark, caesura | `breath b4.4`, `caesura b8.4` (after that note or rest); other shapes: `breath b4.4 tick` (tick, upbow, salzedo), `caesura b8.4 thick` (thick, short, curved, single); in a bar: `breath`, `breath-tick`, `caes`, `caes-thick` |
| harmonic | `harmonic b2.1` (the small circle, on the sounding note), `harmonic b2.1 artificial` (a diamond a fourth above, heard two octaves up), `harmonic b2.1 off`; in a bar: `harm`, `A4+D5/diamond`; a diamond alone changes only the note head |
| let ring | `lv b2.1` (a tie into nothing; also `let-ring b2.1`); in a bar: `lv` |
| stem | `stem b3.1 up` (up, down, none, double), `stem R1/b1-b4 up` for every note of a passage; it stays when the pitch changes; `stem b3.1 auto`: as the drawing program decides |
| side of a sign or line | `place b3.1 stacc below`, `place dyn b1.1 above`, `place slur b1.1 below`, `place d000024 above`, `place b3.1:E5 tie above`, `place b3.1 fingering below`, `place b4.1 tuplet above`; `auto`: the usual side |
| kind of line | `line slur b1.1 dashed` (solid, dashed, dotted, wavy; slurs, hairpins, glissandos, slides), `line slur b1.1 auto`; `line pedal b1.1 signs` (line, signs: Ped. and a star, sign: Ped. alone, sign-line) |
| colour | `color b3.1 #C00000`, `color b3.1:E5 #C00000`, `color dyn b1.1 #0000C0`, `color b3.1 auto` |
| tuplet bracket | `bracket b4.1 no` (the tuplet of the note there; yes, no, auto) |
| tuplet number | `tuplet-number b4.1 none` (none, actual: 3, both: 3:2), `tuplet-note b4.1 actual` (a note value beside it), `auto` |
| font and frame of words | `font text b1.1 italic` (bold, italic, bold-italic), `frame text b1.1 rectangle` (or circle and others), `auto` |
| notes on the other staff | `cross-staff L/b3.2 yes` (in a part with two staves the note stays in its voice, with its beam and tuplet, and is drawn on the other staff; an address, or a range such as `L/b3-b4`), `cross-staff L/b3.2 auto` |
| rests | `rest R2/b1.2 hidden` (not printed, for one that only fills its voice), `rest R2/b1-b8 hidden` (every rest of a passage), `rest R2/b1-b8 shown`; in a bar: `s/4`, or `S` for the whole bar |
| hidden notes | `hide violin/b3.1`, `hide b3.1:E5` (one note of a chord), `hide 12/b3` (all of a voice in a bar, rests too), `hide 12/b3-b4 off`; they are not printed, and are still played, checked and counted; in a bar: `E5_`. A key, a meter and a tempo mark take `--hidden` |
| small notes | `size b5 small` (notes that are drawn small and played, as in a cadenza; an address, or a range), `size b5 auto` |
| direction of a marcato | `point b3.1 down`, `point b3.1 auto` |
| fingering | `fingering b3.1:C5 2`, `fingering b3.1 off`; in a bar: `C5^2` |
| velocity of a note | `velocity b3.1:E5 100` (1 to 127, as in MIDI; it overrides the dynamics), `velocity b3.1 off` (every note there); in a bar: `E5=100`, `C4+E4=90+G4` |
| notehead | `notehead b3.1 diamond` (diamond, cross, x, slash, triangle, circle-x, paren, none), `notehead b3.1 off`; in a bar: `C5/diamond` |
| regroup rhythms to the meter | `regroup b5-b8` (ties cut along the beats, held notes joined; what sounds stays the same) |
| courtesy accidental | `courtesy b5.1:F#5` (in parentheses), `courtesy b5.1:F#5 editorial` (in brackets), `courtesy b5.1:F#5 plain` (without either), `courtesy b5.1 off`; in a bar: `F#5?`, `F#5??` and `F#5!` |
| grace notes | `grace b1.2 A5` (an eighth-note acciaccatura), `grace b1.2 G5 1/16 appoggiatura`, `grace b1.2 E5 after`; `remove grace b1.2` (all before), `remove grace b1.2:A5` (only A5), `remove grace b1.2 after` (all after) |
| explicit tuplet | `tuplet 2:3 b1.1 b1.2+1/16` (a duplet in 6/8: write the notes at their sounding length, then group first to last); `tuplet 3:2 b1.1 b1.1+7/36 3:2 b1.1+1/12 b1.1+7/36` (a triplet inside a triplet: the outer one, then each inner one); `remove tuplet b1.1` |
| spelling | `enharmonic b3.1` (F# becomes Gb, the whole tie chain follows; naturals change only to a single accidental, E to Fb), `enharmonic b1-b8 flats` or `sharps` |
| replace pitches | `replace B4 Bb4 in b1-b8`, `replace F# F` (every octave, to the nearest sound) |
| transpose | `transpose b1-b8 up M2`, `transpose violin/b1-b4 down P8` (P, M, m, A, d) |
| octave | `octave up R1/b1-b4`, `octave down b5` |

</div>

## Voices and chords

<div align="center">

| Action | Examples and behaviour |
|:---|:---|
| move to a voice or staff | `set voice b3.1 2`, `set staff R1/b3.1 L` (the target must be free there) |
| chords and voices | `split chord b3.1` (the top note stays, the rest go to the next voice; `--voice N`), `swap voices R1 R2 in b1-b8`, `join voices R1 R2` (same rhythm only) |

</div>

## Copy and paste

<div align="center">

| Action | Examples and behaviour |
|:---|:---|
| move the music | `shift b5.3 right 1/4` (rests come in at the place, for the whole score), `shift b5.3 left 1/4` (the music from there on takes the place of the quarter before it), `shift violin/b5 right 1/2` (one part, staff or voice alone). The bars stay, with their meters, keys, repeats, endings and rehearsal marks; notes over a bar line are split and tied, and dynamics, lines, lyrics and chord symbols go with the notes. A tuplet that would cross a bar line is refused. `insert bars` and `delete bars` move whole bars with their signs |
| copy, cut, paste | `copy violin/b1-b4` (to the project's clipboard), `cut b3-b4` (leaves rests), `paste flute/b9`, `paste b9 --octave up`; pasting into a transposing instrument keeps the sound |

</div>

## Marks and text

<div align="center">

| Action | Examples and behaviour |
|:---|:---|
| dynamic | `dyn b1.1 p` (pppppp-ffffff, mp, mf, sf, sfz, sffz, fp, sfp, rfz, fz); for one instrument or staff: `dyn violin/b1.1 pp`, `dyn piano.L/b3.1 sfz`. `dyn b1.1 p=40` plays it at velocity 40. Add words with `dyn b1.1 --text "sotto voce"` and remove only those words with `remove dyn b1.1 --text`. Each staff plays its own dynamics (one with none follows the others); sf, sfz, fz, rf, rfz and sffz accent their notes only; fp, sfp and sfpp are loud on their notes, then soft |
| hairpin | `cresc b1.1 b2.3`, `dim b3.1 b4.end`; MIDI spreads the change of loudness over the notes, from the dynamic where the hairpin starts to the first dynamic at or after its end (`dyn b1.1 p`, `cresc b1.1 b1.3`, `dyn b2.1 f`); without a dynamic after it, the notes get one dynamic louder or softer by its end and stay there |
| articulation | `mark b3.1:E5 stacc acc`, `unmark b3.1 stacc`, `mark b4.3 ferm` (`ferm-short` is the angled sign, `ferm-long` the square one), `mark b2.1 cue` (a small note that is not played). Also `softacc`, `spicc`, `stress` and `unstress` |
| playing technique | `mark b1.1 upbow` or `downbow` (one takes the place of the other), `open` (open string, a small o), `stopped` (a cross +: stopped horn, or left-hand pizzicato), `snap` (snap pizzicato) |
| slur | `slur R1/b1.1 b2.3` (first and last note of one voice); `slur R1/b4.1 L1/b4.3` ends in another staff or voice. Use `from-grace` or `to-grace` for a preceding grace group |
| chord symbol | `chord symbol b1.1 Dm7`, `chord symbol b2.3 Bb7/D`, `chord symbol b5.1 C7b9`, `chord symbol b5.2 N.C.` (root, then m, 7, maj7, m7, dim, dim7, m7b5, aug, 6, m6, 9, sus2, sus4, ...), then added, altered or missing degrees (add9, b9, #11, no3), then /BASS. Other spellings (`Cmi7`, `CM7`, `C+`, `C7sus`) are the same chords and are printed as you write them |
| spelling of a chord symbol | `spelling chord b1.1 "mi7"` prints Dmi7 for a Dm7, `spelling chord b1.1 auto` Dm7 again |
| figured bass | `figured-bass b1.1 6 #4` (figures below the staff: each number is the interval above the bass note, optionally prefixed with #, b or n; one of these alone is about the third) |
| pedal | `pedal L/b1.1 b1.4` |
| text | `text b1.1 "dolce"`, `text piano.L/b5.1 "marcato"` (above the staff named) |
| lyrics | `lyrics soprano/b1.1 "Sun- light on the wa- ter"` |
| remove a mark | `remove dyn b1.1`, `remove chord symbol b1.1`, `remove kept b1.1` (what an import kept there without understanding it), `remove slur R1/b1.1`, `remove cresc b1.1`, `remove lyrics soprano/b5.1 --verse 2` (to the end of the voice), `remove lyric b5.1` (one syllable only), `remove rehearsal b9`, `remove group violin`, `remove repeat b1-b8`, `remove volta b7`, `remove jump b8 fine`, `remove meter b9`, `remove key b9`, `remove key violin/b9`, `remove clef L/b5`, `remove tempo b9`, `remove instrument violin/b3` (the change there); what was in force before holds on; the same form takes every other kind away: `remove stacc b3.1`, `remove fingering b3.1:C5`, `remove tie b1.4:C5`, `remove color b3.1`, `remove barline b4`, `remove page-break b9`, `remove voice R2/b3`, `remove title`; `remove s000025` removes the one note, mark, line or tuplet with that id in `clefcore view` |

</div>

## Bars and structure

<div align="center">

| Action | Examples and behaviour |
|:---|:---|
| bars | `insert bars 2 after b8`, `insert bars 1 before b1`, `insert bars 4 at end`, `delete bars b5-b6`, `copy b1-b4 to b9` (in the same parts; `copy` and `paste` for another part) |
| pickup | `add pickup 1/4` (a quarter-note upbeat before bar 1) |
| meter | `meter b1 3/4` (rebar up to the next meter change), `meter b1 3/4 --keep-bars` (retain bar lengths), `meter b1 3/4 --pad-bars` (fill short bars with rests, preserve the pickup and break ties across the new silence). Both flags refuse longer bars. Use `C`, `C\|` or additive groups like `3+2/8`. `--hidden` keeps the meter in force without printing it. `meter b1 free` writes music without a meter: each bar becomes as long as its notes; `meter b1 X` prints a large X there. `--force` prints a meter that is in force already, which is left out otherwise. See `clefcore guide free-meter` |
| key | `key b1 D`, `key b9 Bbm`, `key b1 -3`; `key b9 D --force` prints it also where it is in force already, `key b9 D --hidden` keeps it in force without printing it |
| clef | `clef L/b5 treble`, `clef b3.3 bass` (treble, bass, alto, tenor, treble8vb, ...) |
| tempo | `tempo b1 96`, `tempo b1 60 1/4. "Andante"`; `tempo b1 96 --shown "c. 96"` prints words with the number or another number than the one played, `--shown "(96)"` prints the mark in parentheses, and `--hidden` prints none; `tempo b9 1/4.=1/4` is a metric modulation, the old note value and the new one, and its tempo is worked out from the mark before |
| rehearsal mark | `rehearsal b9 A` |
| bar line | `barline b8 double`, `barline b16 final`, `barline b4 dashed` (also dotted, heavy, heavy-heavy, heavy-light, short, tick, none; `regular` for the plain line) |
| short bar | `bar b8 length 3/4` (a short bar: a split bar, or before a repeat), `bar b8 length full`; `bar b8 count off` leaves the bar out of the printed bar numbers (addresses still count it), `bar b8 count on` |
| new line or page | `bar b5 system-break on` (bar 5 starts a new line of music, a system), `bar b9 page-break on` (a new page); `off` in place of `on` takes the break away. `render` and `proof` draw breaks with `--engine musescore` |
| repeat | `repeat b1-b8` (start and end repeat; `repeat b1-b8 3` is played three times) |
| volta (ending) | `volta b7-b8 1`, `volta b9 2 --open` (`1,2` for several passes), `volta b7-b8 1 --text "First time only"` |
| jump or marker | `jump b1 segno`, `jump b12 coda`, `jump b8 fine`, `jump b11 tocoda`, `jump b16 ds-al-coda` (also dc, ds, dc-al-fine, dc-al-coda, ds-al-fine); with two segni or codas, `jump b9 segno B` and `jump b16 ds B` |
| movement | `movement b9 "Adagio"` (a movement begins at bar 9; each movement has its own heading and its bar numbering restarts there); `remove movement b9` |
| unfold | `unfold` (repeats, voltas, D.C. and D.S. written out in the order they are played; new bars numbered from 1; each pass sings the verse matching it, falling back to the last verse at or before the pass) |
| score text | `meta title "Waltz"`, `meta composer "Anon."` (printed on the first page: title, subtitle, composer, arranger, lyricist, poet, translator, copyright; information about the work: work-number, movement-number, movement-title, source) |

</div>

## Instruments

<div align="center">

| Action | Examples and behaviour |
|:---|:---|
| transposition | `transposition trumpet Eb` (a written C sounds E♭, in the octave nearest to the usual sound of the instrument), `transposition horn down M9` (with the octave), `transposition horn sounding` (written as it sounds), `transposition horn off` (as the instrument again): what sounds stays, and the written notes and chord symbols follow; `transposition clarinet/b9 A` from a bar on: the written notes stay |
| score at concert pitch | `concert-pitch on` (the whole score is drawn and exported as it sounds; parts that sound octaves away, such as a double bass, stay as they are), `concert-pitch off`. Addresses, bar text and edits keep the written pitch, and `export --parts clarinet` gives the part that the player reads. To read a transposed score as it sounds, `clefcore show --concert` |
| spelling of a written key | `written-key clarinet Db` (the player reads D flat where it would be C sharp; also F#/Gb and B/Cb), `written-key clarinet flats`, `written-key clarinet auto`. The notes keep their spelling: `enharmonic clarinet/b1-b8 flats` |
| sound | `sound violin program 49 volume 80 pan -30` (the General MIDI program from 1 to 128, the volume from 0 to 100, the pan from -90 left to 90 right), `sound violin volume auto` or `sound violin auto` (as Clefcore plays the instrument), `sound violin/b9 program 46` from a bar on |
| percussion | `kit drums hihat G5 x` (where a sound is written in the part, and its note head), `kit drums hihat auto`, `staff-lines drums 1`, `position drums/b1.1:snare E5` (one note only), `position b1.2 +4` (a rest, in steps from the middle line); sounds have names in place of pitches in every command, e.g. `write b1 | drums.11: 1 kick+hihat 1/4; 2 snare+hihat 1/4; 3 r 1/2` |
| instruments | `add instrument clarinet-bb --name "Clarinet"`, `remove instrument clarinet`, `rename instrument violin "Violin I"`, `change instrument violin viola` (keeps the sound), `change instrument violin/b3 clarinet-bb` (an instrument change within the part: the written notes stay, the instrument in effect changes from that bar), `change instrument clarinet concert` (write sounding pitches and chord symbols, keep the instrument and playback), `move instrument flute before violin` (part groups keep their members), `duplicate instrument violin --name "Violin II"` |
| part group | `group violin cello bracket "Strings" --short "Str."` (bracket, brace, line, square; `--no-barline`) |

</div>

## Composition aids

<div align="center">

| Action | Examples and behaviour |
|:---|:---|
| composition aids | `augment b1-b2 to b5` (double lengths), `diminish b1-b4` (halve): lyrics, slurs, hairpins and dynamics move with the notes, and whole bars the result reaches are overwritten; `invert b1-b4 around E4` (diatonic, in the key; one axis for every voice, the first note by default); `retrograde b1-b4` (notes and articulations; slurs in the range are dropped). Ties cut by the edge of a range are dropped |

</div>

<!-- reference:end -->

## Editing details

- `remove grace b1.2:A5 after` removes only A5 from the following grace group.
  Removing the last preceding grace also removes slurs attached to that group.
- `slur 11/b1.1 b1.1 from-grace` connects a grace group to its principal note.
- `untie b2.4:C5 --chain` follows links in both directions, including changes of staff or voice.
- `lyrics b1.1 "Sun- light"` spreads syllables over notes. A hyphen joins syllables of one word.
- System and page breaks are independent. Switch each one off with the same command and `off`.

See [Playback](Playback.md) for how marks affect MIDI and [Model](Model.md) for score values.

<!-- pages -->

---

← [Examples](Examples.md) · [Documentation](Home.md) · [Invariants](Invariants.md) →
