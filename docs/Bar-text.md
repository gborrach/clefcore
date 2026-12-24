# Bar text (cleftext)

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · **Bar text** · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

One line per bar. Within a bar, one block per part, staff and voice. The bar lines printed by `show` are valid input for `write` in the default written pitch view. Omit `--ids` and `--marks` when copying output into `write`.

A bar is a line of text. Each item is a beat, a pitch or chord, and a length in whole notes.

```
b1 | R1: 1 F#5 1/4; 2 A5 1/4; 3 D6 1/4 | L1: 1 D3 1/4; 2 A3+D4+F#4 1/2
```

<p align="center"><img src="assets/figures/bar-text.png" width="700" alt="A bar for piano, with the name and length of each note at its beat. Right hand: F sharp 5, A5 and D6, a quarter note each. Left hand: D3, a quarter note, and the chord A3, D4, F sharp 4, a half note."></p>

Marks follow the length, and a tie follows the pitch:

```
b1 | R1: 1 E5 1/4 stacc; 2 D5+F5 1/8; 2+1/8 C5~ 1/8; 3 C5 1/2 | L1: 1 C3 1/2.; 4 r 1/4
```

## Reading a bar

`R1` is voice 1 on the upper staff and `L1` is voice 1 on the lower staff.
For a violin, use `11` for staff 1, voice 1. In a multi-part score use `violin.11`.
Beat numbers start at 1. The offset in `2+1/8` is an eighth of a whole note after beat 2.
In 6/8 each numbered beat is an eighth note.

<div align="center">

| Token | Meaning |
|:---|:---|
| `C4+E4+G4` | One chord with three heads |
| `C4~`, `C4~R2` | Tie to the next matching pitch in the same voice or in R2 |
| `gD5`, `GD5`, `aD5` | Acciaccatura, appoggiatura, grace after the principal note |
| `F#5?`, `F#5??`, `F#5!` | Accidental that the key or the bar already gives: in parentheses, in brackets, plain |
| `C5^2`, `E5=100` | Fingering or MIDI velocity |
| `kick+hihat` | Percussion sounds, in place of pitches |
| `r`, `R` | Rest or whole-bar rest |

</div>

## Percussion

A stroke is written by the name of its sound, not by its place on the staff:

```
b1 | drums.11: 1 kick+hihat 1/8; 1+1/8 hihat 1/8; 2 snare+hihat 1/4; 3 kick+hihat 1/4; 4 snare+open-hihat 1/4
```

`clefcore guide kit` lists the names, one for each sound of the General MIDI drum map from 27 to 87. `drum97` is MIDI
key 97. The part has a kit, which says where each sound stands and which note head it has. `kit drums hihat G5 x` changes it
for the whole part, `position drums/b1.1:snare E5` and `notehead drums/b1.1:snare slash` for one note. Places are
named as in the treble clef: `E4` is the bottom line of five.

`drums` has five lines. `snare-drum`, `bass-drum`, `cymbals`, `triangle`, `tambourine` and `percussion` have one;
`staff-lines drums 3` sets another number. Commands about pitch leave strokes as they are, and say so when a range holds
nothing else.

## Grammar

```
bar        = "b" int [ " | " ] block { " | " block } ;
block      = [ part "." ] staff voice ":" item { "; " item } ;
staff      = "R" | "L" | int ;                    (* R/L = staff 1/2 of a keyboard part *)
voice      = "1" | "2" | "3" | "4" ;
item       = beat " " content " " duration { " " mark } ;
appended   = content " " duration { " " mark } ;     (* append: no beat, items follow each other *)
beat       = int [ "+" fraction ] ;                (* beats as printed *)
content    = "r" | "R" | [ "g" | "G" | "a" ] head { "+" head } ;
                                                   (* r rest, R whole-bar rest, g acciaccatura, G appoggiatura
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

- A grace note takes no musical time. Its length controls the displayed value. Both
  `gD5 0` and `gD5 1/8` display an eighth note.
- A triplet eighth is `1/12`: tuplets are inferred from consecutive lengths in a beat; other
  groupings use the `tuplet` command.
- Dynamics, hairpins, slurs, lines and pedal are not in the bar text: `show --marks` lists them on
  lines of their own, in the syntax of the commands that write them (`dyn b1.1 p`,
  `slur R1/b1.1 b2.1`).
- `show --ids` adds ids to the bar text (`E5@n000123`).
- `write soprano/b1 abc: "E2 D2 C4"` reads a bar of ABC for the soprano part (with the `[import]` extra).

`clefcore guide` prints the full syntax with addresses and every command.

Related: [Model](Model.md), [Commands](Commands.md), [Files](Files.md) (clefcore/2 adds IDs and score metadata).

<!-- pages -->

---

← [Getting started](Getting-started.md) · [Documentation](Home.md) · [Examples](Examples.md) →
