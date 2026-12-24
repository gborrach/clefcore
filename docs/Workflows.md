# Workflows

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

Five jobs from start to end: [correct a score](#correct-a-score), [review a scan](#review-a-scan),
[write a cadenza](#write-a-cadenza), [print a meter or a key again](#print-a-meter-or-a-key-again) and [edit many files](#edit-many-files). Run the steps of a job in order, in an empty directory.

## Correct a score

You have a MusicXML file and a mistake to fix, and nothing else in the file may change.
This script writes a short file to practise on. With a file of your own, start from the next step.

```python
from clefcore import Project

score = Project.new("source.clef", parts="violin", meter="3/4", key="G", bars=4)
score.write("""b1 | 11: 1 D5 1/4; 2 G4 1/8; 2+1/8 A4 1/8; 3 B4 1/8; 3+1/8 C5 1/8
b2 | 11: 1 D5 1/4; 2 G4 1/4; 3 G4 1/4
b3 | 11: 1 E5 1/4; 2 C5 1/8; 2+1/8 D5 1/8; 3 E5 1/8; 3+1/8 F#5 1/8
b4 | 11: 1 G5 1/4; 2 G4 1/4; 3 G4 1/4""")
score.export("minuet.musicxml")
```

Import the file. `--strict` refuses it when something would be lost, and the error names what.
Without the option, the import goes on and reports the same names.

```bash
clefcore import minuet.musicxml minuet.clef --strict
```

Find the place. The answer gives addresses that edit commands accept.

```bash
clefcore find minuet.clef 'G4 1/4; G4 1/4'
```

```
11/b2.2  G4 1/4  (pattern)
11/b4.2  G4 1/4  (pattern)
2 found
```

Try the change with `--dry-run`, which writes nothing.

```bash
clefcore edit minuet.clef 'pitch b2.3:G4 A4' 'dyn b3.1 f' --dry-run
```

```
would change bars 2-3:
b2 | 11: 1 D5 1/4; 2 G4 1/4; 3 A4 1/4
b3 | 11: 1 E5 1/4; 2 C5 1/8; 2+1/8 D5 1/8; 3 E5 1/8; 3+1/8 F#5 1/8
```

If one command of a batch is wrong, none is applied.

```bash
clefcore edit minuet.clef 'pitch b2.3:G4 A4' 'dyn b9.1 f'
```

```
error: no bar 9; bars are 1-4
  command 2: dyn b9.1 f
```

Apply the change with a message, and read what differs from the imported file.

```bash
clefcore edit minuet.clef 'pitch b2.3:G4 A4' 'dyn b3.1 f' --message 'Correct bar 2'
clefcore diff minuet.clef 0
```

```
version 1: changed bars 2-3
- b2 | 11: 1 D5 1/4; 2 G4 1/4; 3 G4 1/4
+ b2 | 11: 1 D5 1/4; 2 G4 1/4; 3 A4 1/4
+ dyn b3.1 f
```

Compare the notes with the original file as a second check, then export. `clefcore undo minuet.clef` takes the edit back.

```bash
clefcore compare minuet.clef minuet.musicxml
clefcore export minuet.clef corrected.musicxml
```

```
b2 violin: missing: b2.3:G4 1/4 | extra: b2.3:A4
15 of 16 reference notes matched; 16 notes in the score; note F1 0.9375
wrote corrected.musicxml
```

## Review a scan

Audiveris 5.4 or later, installed on your computer, reads a PDF or an image of printed music. Its result needs a review:
notes can be missing or wrong. In this example the scan holds the four bars above, and the reading
was prepared with two mistakes. A scan of yours will have others, or none.

```bash
clefcore import scan.pdf scan.clef
clefcore show scan.clef
```

```
created scan.clef (version 0): parts violin, 4 bars
recognised by Audiveris from scan.pdf: 1 page(s), 1 part(s), 4 bar(s); check it (compare with the source, proof)
b1 | 11: 1 D5 1/4; 2 G4 1/8; 2+1/8 A4 1/8; 3 B4 1/8; 3+1/8 C5 1/8
b2 | 11: 1 D5 1/4; 2 G4 1/4
b3 | 11: 1 E5 1/4; 2 C5 1/8; 2+1/8 D5 1/8; 3 E5 1/8; 3+1/8 F5 1/8
b4 | 11: 1 G5 1/4; 2 G4 1/4; 3 G4 1/4
```

Bar 2 is a beat short in 3/4: a note was not read. `clefcore check` accepts it, because short bars are allowed. Give the bar
its full length and write it as printed.

```bash
clefcore edit scan.clef 'bar b2 length full' 'write b2 | 11: 1 D5 1/4; 2 G4 1/4; 3 G4 1/4' --message 'Bar 2: a note was missing'
```

A wrong pitch leaves no trace in the rhythm. Draw the score and read it next to the scan, or read it in words.

```bash
clefcore proof scan.clef proof.pdf
clefcore describe scan.clef b3
```

```
wrote proof.pdf
Bar 3. Key G major, one sharp. 3 4 time. Treble clef. Beat 1: E 5, quarter note. Beat 2: C 5, eighth note. Beat 2 and a half: D 5, eighth note. Beat 3: E 5, eighth note. Beat 3 and a half: F 5, eighth note.
```

With a second source of the same piece, such as a MIDI or MusicXML file (`minuet.mid` here), `compare` finds the wrong notes.

```bash
clefcore compare scan.clef minuet.mid
```

```
b3 violin: extra: b3.3+1/8:F5 | missing: b3.3+1/8:F#5 1/8
15 of 16 reference notes matched; 16 notes in the score; note F1 0.9375
```

Correct the note, compare again and mark the version as reviewed.

```bash
clefcore edit scan.clef 'pitch b3.3+1/8:F5 F#5' --message 'Bar 3: F sharp'
clefcore compare scan.clef minuet.mid
clefcore tag scan.clef reviewed
```

```
version 2: changed bars 3
same as the reference
16 of 16 reference notes matched; 16 notes in the score; note F1 1.0
tagged version 2 as reviewed
```

The recognised score stays in version 0, so `clefcore diff scan.clef 0` always shows what the review changed.

## Write a cadenza

After `meter b2 free` a bar is as long as its notes, and nothing is printed in place of the meter. The accompaniment rests
for as long as the solo plays.

```python
from clefcore import Project

concerto = Project.new("concerto.clef", parts="violin,piano", bars=3)
concerto.edit([
    "meter b2 free",
    "write b2 | violin.11: 1 G5 1/8; 1+1/8 A5 1/8; 2 B5 1/8; 2+1/8 C6 1/8; 3 D6 1/2; 5 E6 1/4; 6 A5 1/1 tr",
    "size violin/b2 small",          # small notes that are played
    'text violin/b2.1 "Cadenza"',
    "meter b3 4/4",                  # the meter is printed again
])
print(concerto.show("b2")["text"])
```

Go on and correct it without writing the bar again. The later notes move, and the bar changes its length.

```python
from clefcore import Project

concerto = Project.open("concerto.clef")
print(concerto.append("violin.11", "G5 1/8; F5 1/8; G5 1/2", bar="b2")["notes"])     # where the next note goes
concerto.edit([
    "insert notes before violin/b2.3: E6 1/8; F6 1/8",
    "set length violin/b2.1 1/4 --shift",
    "delete violin/b2.2 --shift",
    "size violin/b2 small",
])
print(concerto.show("b2")["text"])
```

`meter b2 X` prints a large X instead of nothing. MusicXML holds it, but MuseScore and Verovio do not draw it. To print no
meter and still count in one, use `meter b2 7/4 --hidden`.

## Print a meter or a key again

A sign that says what is in force already is left out, and the answer says so. `--force` prints it. It stays in its place
when the signs before it change.

```python
from clefcore import Project

score = Project.new("again.clef", parts="violin", bars=20)
score.edit(["meter b10 4/4 --force", "key b10 C --force"])
score.edit(["meter b5 5/4", "key b5 G"])      # bars 5 to 9; b10 goes back to 4/4 and C
print(score.info()["meters"], score.info()["keys"])
```

With notes in bars 5 to 9 the music keeps its place: five bars of 4/4 become four of 5/4, and the forced 4/4 stands at bar 9. MusicXML holds both signs.
Verovio draws both; MuseScore draws the meter, but not a key that is in force already.

## Edit many files

Apply the same edit to a folder of MusicXML files. Each file has a project and a history of its own. A file that cannot
be read, or an edit that does not fit, stops that file alone, and its original is never touched.

This script writes three files to practise on. The last one holds a note without a pitch, which Clefcore does not keep.

```python
from pathlib import Path

from clefcore import Project

Path("songs").mkdir()
for name, bars in (("first", 4), ("second", 2), ("third", 4)):
    song = Project.new(f"{name}.clef", parts="voice", bars=bars)
    song.write("b1 | 11: 1 G4 1/4; 2 A4 1/4; 3 B4 1/2")
    song.export(f"songs/{name}.musicxml")

third = Path("songs/third.musicxml")
microtone = "<pitch><step>G</step><alter>0.25</alter><octave>4</octave></pitch>"
third.write_text(third.read_text().replace("<pitch><step>G</step><octave>4</octave></pitch>", microtone, 1))
```

Transpose every song down a tone and add a dynamic to bar 3.

```python
from pathlib import Path

from clefcore import ClefcoreError, Project

out = Path("transposed")
out.mkdir()
for source in sorted(Path("songs").glob("*.musicxml")):
    try:
        song = Project.import_file(source, out / f"{source.stem}.clef", strict=True)
        last = song.info()["bars"]["last"]
        song.edit([f"transpose b1-b{last} down M2", "dyn b3.1 p"], message="Down a tone")
        song.export(str(out / source.name))
        print(f"{source.name}: done")
    except ClefcoreError as error:
        print(f"{source.name}: {error.message}")
```

```
first.musicxml: done
second.musicxml: no bar 3; bars are 1-2
third.musicxml: the file holds elements this version does not represent (strict mode)
```

The two songs that need attention have no exported file. `second.clef` still holds the song as it was
imported, since its whole batch was refused. `error.to_dict()` gives the details: the command that failed, or what the import would lose.

<!-- pages -->

---

← [Invariants](Invariants.md) · [Documentation](Home.md) · [History](History.md) →
