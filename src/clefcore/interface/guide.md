# clefcore guide for agents

clefcore keeps a score in a project file (`.clef`) with a history. You write music as text,
every change is validated, and you export MusicXML for any notation program.

`clefcore guide --list` names every operation, edit command and chapter in one line each.
`clefcore guide NAME` explains one of them: its options, accepted values, defaults and examples
(`clefcore guide slur`, `clefcore guide export`, `clefcore guide bar-text`). Add `--json` for data.
Over MCP, call `guide` with `list` or `topic`.

## Workflow

1. `clefcore new song.clef --parts piano --meter 3/4 --key G --bars 8 --title "Waltz" --tempo "120 1/4"`
2. Write bars with `clefcore write` (replace a voice in a bar) or `clefcore append` (continue a voice, or complete one bar).
3. Add dynamics, slurs and other marks with `clefcore edit`.
4. `clefcore show song.clef` (add `--marks` for the signs of the same bars) to read back what you wrote; `clefcore check` to validate.
   When check finds a problem it can fix, `clefcore repair song.clef --dry-run` previews the named repairs and
   `clefcore repair song.clef open-tie,empty-voice,overlap,overlapping-mark,repeat-start,loose-mark,double-note` applies the ones you choose.
   `clefcore repair song.clef repeated-sign` takes out meters, keys, tempos, clefs and instrument changes that say
   what is in force already. It must be named, because an edition may print such signs on purpose.
   When you have a reference (a MusicXML file, a MIDI file or another project), `clefcore compare song.clef
   reference.mid` lists, bar by bar, the missing, extra and wrong-length notes, at sounding pitch,
   in the bars whose written notes differ. It lists the slurs, dynamics, lyrics, tempos and other signs that are missing or extra
   too, except against MIDI, which has none, or with `--kind notes`. `--kind graphics`
   or `--kind playback` looks at how the score looks or sounds, and `--kind all` at everything. `clefcore diff song.clef 3` shows what changed
   since version 3, with the same kinds. What both say is `not compared` differs too. A bar that one score lacks is named once, and the others are compared where they belong.
   `clefcore compare corrected.musicxml original.musicxml` compares two files without a project.
   `clefcore apply-structure song.clef reference.musicxml` copies keys, meters, tempo and rehearsal marks,
   repeats, voltas, jumps and part groups from a reference with the same bars. `clefcore reference song.clef
   reference.mid` stores the reference in the project; then both commands work without the file. `clefcore show --concert`
   shows transposing parts at sounding pitch (for reading only).
5. `clefcore export song.clef song.musicxml` (or `song.mid` for MIDI, `song.krn` for Humdrum **kern).
   `--parts violin,cello` exports those parts only; `--each` writes one file a part (`song-violin.musicxml`, ...).

To write the repeats, voltas and jumps out in the score itself, in the order they are played,
`clefcore unfold song.clef` records the result as a new version (bars numbered from 1 as played).

To start from an existing score, `clefcore import score.musicxml song.clef` (MusicXML, MXL, or MIDI:
notated MIDI is read as it is, a performance is quantised, `--quantize 1/16` forces it and
`--quantize off` turns it off; ABC, `**kern` and MEI when music21 is installed). The result
lists what the score cannot hold (notes without a pitch, …); `--strict` refuses
such files instead. What it lists as `kept` (string numbers, brackets, fret diagrams, …) is not lost: it moves with its notes and
MusicXML export writes it back. An edit names under `dropped` what no longer fits, such as a string after a change of pitch.

With a recording of the music as MIDI, `clefcore align song.clef take.mid` lists, bar by bar, the
notes not played and the notes played but not written, with the tempo (the `[align]` extra).
`clefcore performance song.clef take.mid` stores the recording; `clefcore fit song.clef` then shows the
bars whose written rhythm does not match how they were played.

`clefcore export song.clef song.cleft` writes the score as text, one line per bar and lane, with every
id; `clefcore import song.cleft new.clef` reads it back identically.

To look at what you wrote, `clefcore render song.clef bars.png --bars b1-b8` draws the bars (PNG, or
SVG with `.svg`, where each note head carries its id `n000123` as in `show --ids`); `clefcore proof
song.clef proof.pdf` draws the whole score as A4 pages (`.png` for one image a page). Both need the `[render]` extra.
`--engine musescore` draws with an installed MuseScore 4 instead (no extra needed). `--staff-size 5.5` (millimetres, usually
about 7) puts more bars on a line, when the breaks of the score ask for more than fits.
With Audiveris 5.4 or later installed, `clefcore import scan.pdf song.clef` starts from a PDF or image of printed
music; check the result against the scan with `clefcore compare song.clef scan.pdf`.

Every command accepts `--json`. A batch of edits applies completely or not at all; the error
names every command that failed, the reason and a suggestion. `clefcore log`, `clefcore diff A [B]`, `clefcore blame` and
`clefcore restore N` give the history; `clefcore tag NAME` names a version (restore it by name). Undo a bad
step with `clefcore undo`. `clefcore flatten song.clef clean.clef` writes a copy without the history;
`clefcore compact song.clef --keep-last 20` merges old versions (tagged ones stay). Undo and redo
step between the retained versions; compaction also keeps the active undo target and redo endpoint.

`clefcore info song.clef` lists the parts with their ids, the bars, meters, keys and tempos: start with it
on a score you did not write.

To combine projects, always into a new file: `clefcore merge base.clef mine.clef yours.clef --output
merged.clef` takes the bars each copy changed since `base.clef` and lists as conflicts those both changed;
`clefcore join first.clef second.clef --output both.clef` puts one score after the other, and takes as many as you name, in their order;
`clefcore overlay violin.clef piano.clef --output duo.clef` puts them together as separate parts. Each
previews with `--dry-run`. `merge` and `join` leave out a meter, key, tempo or clef that they made repeat the one in
force, and say so; `--keep-signs` keeps it. `edit` leaves them out too, at the end of the batch; `meter b10 4/4 --force` and `key b10 D --force` print and keep them. `clefcore revert song.clef N` takes back the changes made since version N as a
new version. `clefcore upgrade song.clef` rewrites the history of an older project in the current format.

## See and change one thing

`clefcore view FILE notation|graphics|playback BARS` answers as JSON, with the same note ids in each kind:

- notation: what is written, also when it is not printed, at sounding pitch like playback. A trill is a mark on
  its note. `--written-pitch` gives the pitches each player reads.
- graphics: what is seen, at the pitch each player reads: places on the staff (0 is the bottom line), signs, words and lines.
- playback: what is heard: a trill is many sounds with the id of the one written note and its `ornament`.

Use it after an import or an edit to see what the project holds.

Edit commands take the pitch the player reads: a horn in F that sounds D4 is changed with `A4`.

To change one thing, name it by its id in an edit command. An id finds the right note even when a grace
note has the pitch and beat of its main note, and it stays the same when bars are inserted before it.

| To change | Seen in | Command |
|---|---|---|
| pitch | notation, graphics, playback | `pitch n000012 Eb4` |
| length, also of a grace note | notation, graphics, playback | `set length n000012 1/2` |
| length, and the later notes move | notation, graphics, playback | `set length n000012 1/2 --shift` |
| new notes between others | notation, graphics, playback | `insert notes before n000012: E5/8 D5` |
| the music from a place on, later or earlier | notation, graphics, playback | `shift b3 right 1/4`, `shift b3 left 1/2` |
| articulation, ornament, fermata | notation, graphics, playback | `mark n000012 stacc`, `unmark n000012 stacc` |
| tie | notation, graphics, playback | `tie n000012`, `untie n000012` |
| note head, fingering, courtesy accidental | graphics | `notehead n000012 diamond`, `fingering n000012 2`, `courtesy n000012` |
| harmonic | notation, graphics, playback | `harmonic n000012`, `harmonic n000012 artificial` |
| beam | graphics | `beam n000012 n000016` |
| direction of a stem | graphics | `stem n000012 up`, `stem n000012 auto` |
| side of a sign, words or a line | graphics | `place n000012 stacc below`, `place d000024 above`, `place s000025 auto` |
| kind of line, colour | graphics | `line s000025 dashed`, `color n000012 #C00000` |
| start of a line of music, or of a page | graphics | `bar b3 system-break on`, `bar b4 page-break on` |
| bracket and number of a tuplet | graphics | `bracket n000012 no`, `tuplet-number n000012 none`, `place n000012 tuplet above` |
| font and frame of words | graphics | `font text ADDRESS italic`, `frame text ADDRESS rectangle` |
| small notes that are played | graphics | `size n000012 small`, `size piano/b2 small` |
| rests that are not printed | graphics | `rest piano.R1/b2.3 hidden`, `rest piano.R1/b2-b3 shown` |
| height of a rest | graphics | `position piano.R1/b2.3 +4`, in steps from the middle line |
| texts of the first page | graphics | `meta title "Waltz"`, `meta copyright "© 2026 A. Nonymous"` |
| velocity of one note | playback | `velocity n000012 90`, `velocity n000012 off` |
| velocity of a passage | notation, playback | `dyn ADDRESS mf`, or `dyn ADDRESS mf=70`, with the address the view gives |
| program, volume and pan of a part | playback | `sound flute program 74 volume 80 pan -30`, `sound flute auto` |
| a note, a mark, a line, a tuplet | any | `delete n000012`, `delete n000012 --shift`, `remove d000024`, `remove s000025`, `remove t000026` |

A break moves the music to a new line (a system) or page in every notation program that opens the file.
`clefcore proof FILE out.pdf --engine musescore` draws the breaks; Verovio, the default engine, fills each line instead.

To take anything else away, use `remove` with its kind and the id or the address: `remove fingering n000012`,
`remove color s000025`, `remove key b9`. `clefcore find FILE --kind key` gives both.

## Music without a meter

`meter b5 free` (or `new --meter free`) starts music without a meter. Nothing is printed, and each bar becomes as long as
the notes written in it. Addresses count quarters. The other voices fill the bar with rests. `meter b5 X` prints a large X,
which some notation programs leave out. `meter b9 4/4` prints a meter again. To keep a meter that is not printed, use
`meter b5 7/4 --hidden`.

A cadenza is one free bar of small notes, which are still played (`cue` notes are not):

    meter b5 free
    append violin.11 in b5: G5/8 A5 B5 C6
    append violin.11 in b5: A5/1(tr)
    size violin/b5 small
    text violin/b5.1 "Cadenza"
    meter b6 4/4

Do not write a long bar again to change it. `append VOICE in b5: ...` goes on where the voice ends, and the answer says where
the next note goes. `insert notes before b5.3: ...`, `set length b5.3 1/2 --shift` and `delete b5.3 --shift` move the later
notes of the voice, and the bar becomes longer or shorter. In a bar with a meter they work too, as long as the notes fit.

## Bar text (cleftext)

`clefcore show` prints one line for each voice (`show song.clef b4,b6,b9-b10` only those bars, `--part violin` one part); `clefcore write` reads the same lines. `clefcore describe`
reads the score in full sentences, one paragraph a bar, for screen readers.

    R1 b1: D5/4(stacc) B4+D5/8 C5~ C5/4 r | E5/1
    L1 b1: G2/2. r/4 | C3/2 [4] D3/4

- A line is `VOICE bN: notes | notes`, from bar N on, with `|` between the bars. VOICE is staff and voice: `R1`/`L1` for the right/left hand of a
  keyboard part (`R2` = second voice of the upper staff), `11` for staff 1 voice 1 of other
  instruments. With several parts, prefix the part id: `violin.11`, `piano.L1`. `-` in place of the notes leaves a bar as it is.
- An item is `NOTES[/LENGTH][(MARKS)]`, without spaces inside.
  - NOTES: a pitch `C4` (middle C), `F#5`, `Bb3`, `Cn4` (explicit natural), `E##4`;
    quarter tones `Gqs4` (sharp), `Gqf4` (flat), `Gtqs4` and `Gtqf4` (three quarters); a chord
    `C4+E4+G4`; `r` a rest; `R` a whole-bar rest; `s` and `S` the same, not printed. A `~` after a pitch ties it to the same pitch
    in the next chord of the voice: `C5~`; `C5~R2` (or `~12`) ties it into the chord that starts
    there in another voice or staff. Write a tie into the next bar with both bars in one call, or add it later with `tie`. `F#5?` shows an accidental the key or the bar already
    gives (a courtesy accidental, in parentheses); `F#5??` an editorial one (in brackets);
    `F#5!` shows it plain.
    `E5^2` has the fingering 2 (0 to 5).
    `E5=100` plays that note at velocity 100 (1 to 127), whatever the dynamics; `velocity
    b3.1:E5 100` sets it on a written note.
    `E5_` is a note that is not printed, and is still played and counted; `hide b3.1:E5` hides a written note, and `hide b3.1:E5 off` prints it again.
    Grace notes: `g` (acciaccatura) or `G`
    (appoggiatura) before the pitch, as in `gD5` (an eighth) or `gD5/16`; they come
    before the next note. `a` marks a grace note written after the note before it, as in `C5/2 aD5/16`. MIDI export skips cue notes.
    Percussion has sounds in place of pitches: `kick+hihat`, `snare~`, `gsnare`. In every command a
    sound stands where a pitch would, as in `replace snare clap in b1-b4`. `clefcore guide kit`
    lists the names. Parts: `drums`, or one instrument such as `triangle`. For a sound of its own
    place or note head, use `kit drums hihat G5 x`.
  - LENGTH: `/1` whole, `/2` half, `/4` quarter, `/8`, `/16`, `/32`; dots `/4.` and `/4..`. It holds until the next one in the
    bar, and the first note of a bar always has one. Triplets: `/12` is a triplet eighth, `/6` a triplet quarter,
    `/24` a triplet sixteenth; quintuplet sixteenths are `/20`. Any other length is in whole notes after `*`: `C5*5/8`.
    A tuplet group must be complete. Other groupings and tuplets inside tuplets need the `tuplet` edit command.
  - MARKS, joined by commas: `stacc`, `staccatiss`, `ten`, `acc`, `marc`, `ferm`, `ferm-short`, `ferm-long`, `softacc`, `spicc`,
    `upbow`, `downbow`, `open`, `stopped`, `snap`, `stress`, `unstress`, `harm`, `lv`, `cue`; the ornaments `tr`, `mord`, `prall`, `turn`,
    `invturn`; `trem1` to `trem4`, `arp` and `breath`, `caes`, whose other shapes are under `arpeggio`, `breath` and `caesura`.
- Notes follow each other. A beat is written only after a gap, in brackets: `C3/2 [4] D3/4`. Beats are those printed (in 6/8 the
  beat is the eighth), plus an offset in whole notes, `[2+1/8]`. In a pickup bar, beats start where the printed bar would.
- `clefcore show --long` prints a line for each bar, with the beat and the length of every item, and `write` reads it too:
  `b1 | R1: 1 D5 1/4 stacc; 2 B4+D5 1/8; 2+1/8 C5~ 1/8`. It is much longer, and seldom needed: the beat of a note is the sum of the
  lengths before it, and `--ids` names a note without counting. Items of `append` and `insert notes` have both forms:
  `C5/4 D5` and `C5 1/4; D5 1/4`.
- Pitches are written pitch (what the player reads); spelling is kept as you write it. Key
  signatures do not change what you write: write `F#4` in G major.
- Each voice you write must fill the bar. `--fill` (or `write --fill` in a batch) fills gaps with rests.
- Writing a bar after the last one adds the bars in between, with rests.

## Writing faster

- `clefcore write` takes many lines at once (from arguments or standard input):

      clefcore write song.clef - <<'EOF'
      R1 b1: G4/4 B4 D5 | C5/2.
      L1 b1: G2/2. | C3/2.
      EOF

- `clefcore append song.clef R1 'E5/4 D5/8 C5 B4/2'` continues the voice from its last
  note; notes that cross a bar line are split and tied, and bars are added at the end when
  needed. `--from b5.3` starts at a position over rests.
- One `clefcore edit` call can carry many commands, one per line (standard input or `--file`).
  Commands about one voice can name it once: `violin.11: dyn b5.1 p; slur b5.1 b5.3`.

## Edit commands (`clefcore edit FILE 'command' ...`)

Addresses: `b12` (bar), `b12.3` (beat 3), `b12.3+1/16` (an offset in whole notes),
`b12.3:E4` (a note), `b12.end` (the end of a bar). Prefixes choose part, staff and voice:
`R/b3.1` (upper staff), `L2/b3.1` (lower staff, voice 2), `violin/b4.1`, `piano.L/b4.1`.
Ranges: `b5-b8`, `violin/b1-b4`. The commands about how a note looks or is played (`stem`, `color`, `mark`, `notehead`,
`velocity`, `place`, `size` and others) take a passage where they take a note: `stem R1/b1-b4 up` (whole bars), `mark R1/b1.3-b2.2 stacc`
(from a note to a note), `color b1-b8:F#5 #C00000` (one pitch). Rests, grace notes and notes that cannot have the sign are passed over.
`b5` alone is its first beat; write `b5-b5` for the whole bar.

<!-- edit-commands -->

**Lyrics.** `lyrics ADDRESS "TEXT" [--verse N]` puts one syllable on each note of the voice from the
address on, skipping rests, grace notes and the second note of a tie. A trailing `-` joins a
syllable to the next (`wa- ter`); `_` extends the previous syllable over one more note (a
melisma); `*` skips a note without a syllable; `‿` joins two syllables on one note (an elision).
`clefcore show --marks` lists lyrics, groups, repeats, voltas and jumps as the commands that make them.

Outside `clefcore edit`: `clefcore find FILE "C5 1/4; D5 1/4"` lists where a pattern occurs (a pitch without
octave matches every octave; also `--pitch F#`, `--mark stacc`, `--lyrics sun`, `--out-of-range`,
`--in violin/b1-b8`); `clefcore find FILE --kind slur,dyn` lists every element of those kinds, `--value p` only those
that say so, and `--kind all` everything. The kinds are those of `remove KIND ADDRESS`, listed by `clefcore guide remove`,
and each result has the address, and the id if there is one, that `remove` and the other commands take; `clefcore summary FILE` gives each part's range, note count, empty bars and
dynamics; `clefcore undo FILE` steps back (again to go further) and `clefcore redo FILE` forward again.

`clefcore instruments` lists instrument names. Transposing instruments (clarinet-bb, horn, alto-sax,
trumpet-bb, ...) are written at written pitch; the export adds the transposition. To switch instrument
within a part, `change instrument violin/b3 clarinet-bb`: the written notes stay and the instrument in
effect (its transposition, sounding pitch and MIDI sound) changes from that bar. In B major a clarinet in
B flat reads C sharp major; `written-key clarinet Db` gives it D flat.

A part sounds as it is written, unless its instrument transposes. `transposition trumpet Eb` says so for one
the table does not have: a written C then sounds E♭. `clefcore info FILE` tells how each part sounds.

`concert-pitch on` draws and exports the whole score as it sounds, for a conductor. Go on writing in written pitch: the commands, the bar text and
`export --parts clarinet`, the part for the player, do not change.
