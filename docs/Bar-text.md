# Bar text (cleftext)

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · **Bar text** · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

One line for each voice, with its bars divided by `|`. What `show` prints is valid input for `write` in the default written pitch view. Omit `--ids` and `--marks` when copying output into `write`.

A line starts with a voice and its first bar. The notes follow, each with its length.

```
R1 b1: F#5/4 A5 D6
L1 b1: D3/4 A3+D4+F#4/2
```

<p align="center"><img src="assets/figures/bar-text.png" width="700" alt="A bar for piano, with the name and length of each note at its beat. Right hand: F sharp 5, A5 and D6, a quarter note each. Left hand: D3, a quarter note, and the chord A3, D4, F sharp 4, a half note."></p>

Marks follow the length in parentheses, and a tie follows the pitch:

```
R1 b1: E5/4(stacc) D5+F5/8 C5~ C5/2
L1 b1: C3/2. r/4
```

## Reading a bar

`R1` is voice 1 on the upper staff and `L1` is voice 1 on the lower staff.
For a violin, use `11` for staff 1, voice 1. In a multi-part score use `violin.11`.

- **Lengths** follow the note: `/4` is a quarter, `/4.` a dotted quarter, `/1` a whole note. Any other length is written in whole
  notes after `*`, as in `C5*5/8`. A length holds until the next one in the bar, and each bar starts with one.
- **Beats** are not written, because the notes follow each other. After a gap the beat stands in brackets: `C5/4 [3] D5`. Beat numbers start
  at 1, and the offset in `[2+1/8]` is an eighth of a whole note after beat 2. In 6/8 each numbered beat is an eighth note.
- **Bars** are divided by `|`: `11 b5: C5/4 D5 E5/2 | F5/1` holds bars 5 and 6. `-` leaves a bar as it is.
- **Marks** are joined by commas: `C5/8(stacc,acc)`.

`show` starts new lines after eight bars, so that the voices of a passage stay near each other.

<div align="center">

| Token | Meaning |
|:---|:---|
| `C4+E4+G4/2` | One chord with three heads, a half note |
| `C4~`, `C4~R2` | Tie to the next matching pitch in the same voice or in R2 |
| `gD5`, `GD5`, `aD5` | Acciaccatura, appoggiatura, grace after the principal note |
| `F#5?`, `F#5??`, `F#5!` | Accidental that the key or the bar already gives: in parentheses, in brackets, plain |
| `C5^2`, `E5=100` | Fingering or MIDI velocity |
| `E5_` | A note that is played and not printed |
| `kick+hihat` | Percussion sounds, in place of pitches |
| `r`, `R` | Rest or whole-bar rest |
| `s`, `S` | The same, not printed: a rest that only fills its voice |

</div>

A tie into the next bar needs its second note: write both bars in one call, `write R1 b1: C5/2 D5~ | D5/2 r`, or leave out `~` and add
`tie R1/b1.3:D5` when the note is there.

## Percussion

A stroke is written by the name of its sound, not by its place on the staff:

```
drums.11 b1: kick+hihat/8 hihat snare+hihat/4 kick+hihat snare+open-hihat
```

`clefcore guide kit` lists the names, one for each sound of the General MIDI drum map from 27 to 87. `drum97` is MIDI
key 97. The part has a kit, which says where each sound stands and which note head it has. `kit drums hihat G5 x` changes it
for the whole part, `position drums/b1.1:snare E5` and `notehead drums/b1.1:snare slash` for one note. Places are
named as in the treble clef: `E4` is the bottom line of five.

`drums` has five lines. `snare-drum`, `bass-drum`, `cymbals`, `triangle`, `tambourine` and `percussion` have one;
`staff-lines drums 3` sets another number. Commands about pitch leave strokes as they are, and say so when a range holds
nothing else.

## The long form

`show --long` prints a line for each bar, and each item with its beat and its length. `write` reads both forms, and `append` reads
its items in both. It is about twice as long. To find the beat of a note without it, add the lengths before the note, or name the note by its id.

```
b1 | R1: 1 E5 1/4 stacc; 2 D5+F5 1/8; 2+1/8 C5~ 1/8; 3 C5 1/2 | L1: 1 C3 1/2.; 4 r 1/4
```

An item is `BEAT NOTES LENGTH [MARKS]`, and lengths are parts of a whole note: `1/4`, `1/4.`, `1`.

## Grammar

```
line       = voice-name " b" int ":" cell { "|" cell } ;
cell       = "-" | note { " " note } ;             (* - leaves the bar as it is *)
note       = [ "[" beat "] " ] content [ length ] [ "(" mark { "," mark } ")" ] ;
length     = "/" int { "." } | "*" fraction { "." } ;   (* left out: as the note before; a grace note: an eighth *)
voice-name = [ part "." ] staff voice ;

(* the long form *)
bar        = "b" int [ " | " ] block { " | " block } ;
block      = [ part "." ] staff voice ":" item { "; " item } ;
staff      = "R" | "L" | int ;                    (* R/L = staff 1/2 of a keyboard part *)
voice      = "1" | "2" | "3" | "4" ;
item       = beat " " content " " duration { " " mark } ;
appended   = content " " duration { " " mark } ;     (* append: no beat, items follow each other *)
beat       = int [ "+" fraction ] ;                (* beats as printed *)
content    = "r" | "R" | "s" | "S" | [ "g" | "G" | "a" ] head { "+" head } ;
                                                   (* r rest, R whole-bar rest, s and S the same but not printed, g acciaccatura, G appoggiatura
                                                      before the note at that beat, a grace note after it *)
head       = ( step [ accidental ] octave | sound ) [ "?" | "??" | "!" ] [ "/" notehead ] [ "^" finger ] [ "=" velocity ]
             [ "~" [ staff voice ] ] ;
             (* ? cautionary accidental, ?? editorial, ! plain; =velocity 1 to 127; ~ ties to the next chord of the voice,
                ~R2 or ~L1 to the chord in that staff and voice *)
sound      = "snare" | "kick" | "hihat" | ... | "drum" int ;   (* percussion *)
accidental = "#" | "##" | "b" | "bb" | "n"
           | "qs" | "qf" | "tqs" | "tqf" ;         (* a quarter tone sharp or flat, three quarters sharp or flat *)
duration   = fraction { "." } | "0" ;              (* whole notes: 1/4 is a quarter; 0 for grace notes *)
mark       = "stacc" | "staccatiss" | "ten" | "acc" | "marc" | "ferm" | "ferm-short" | "ferm-long" | "cue" | "tr" | "mord" | "prall"
           | "turn" | "invturn" | "breath" | "breath-tick" | "breath-upbow" | "breath-salzedo"
           | "caes" | "caes-thick" | "caes-short" | "caes-curved" | "caes-single" | "arp" | "arp-up" | "arp-down"
           | "arp-bracket" | "arp-across" | "arp-across-up" | "arp-across-down" | "arp-bracket-across"
           | "trem1" | "trem2" | "trem3" | "trem4" | "lv" | "harm"
           | "upbow" | "downbow" | "open" | "stopped" | "snap" | "softacc" | "spicc" | "stress" | "unstress" ;
```

- A grace note takes no musical time. Its length controls the displayed value, an eighth when it has none: `gD5`, `gD5/16`.
- A whole-bar rest is `R`, without a length.
- `s` and `S` are rests that fill a voice and are not printed. `rest R2/b1-b8 hidden` hides the rests that are there, and `shown` prints them again.
- A triplet eighth is `/12`: tuplets are inferred from consecutive lengths in a beat; other
  groupings use the `tuplet` command.
- Dynamics, hairpins, slurs, lines and pedal are not in the bar text: `show --marks` lists them on
  lines of their own, in the syntax of the commands that write them (`dyn b1.1 p`,
  `slur R1/b1.1 b2.1`), for the bars asked for. Several commands of one voice name it once: `R1: slur b1.1 b2.1; slur b3.1 b3.4`.
  `edit` reads that form too.
- `show --ids` adds ids to the bar text (`E5@n000123/4`).
- `write soprano/b1 abc: "E2 D2 C4"` reads a bar of ABC for the soprano part (with the `[import]` extra).

`clefcore guide` prints the full syntax with addresses and every command.

Related: [Model](Model.md), [Commands](Commands.md), [Files](Files.md) (clefcore/2 adds IDs and score metadata).

<!-- pages -->

---

← [Getting started](Getting-started.md) · [Documentation](Home.md) · [Examples](Examples.md) →
