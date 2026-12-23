# Work with music21, Verovio and partitura

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

Clefcore edits and checks a score. Three Python libraries that it can use as extras do other jobs:
music21 analyses music and reads more formats, Verovio engraves, and partitura prepares scores and performances
for computation. Scores move between them as MusicXML.

```bash
python -m pip install --pre "clefcore[import,render,align,match]"
```

Run the examples in order, in an empty directory.

## music21

Write a stream as MusicXML and import it. The report says what the score does not hold.

```python
from music21 import key, meter, note, stream

from clefcore import Project

melody = stream.Stream([meter.TimeSignature("3/4"), key.Key("G")])
for pitch, quarters in (("G4", 1), ("B4", 1), ("D5", 1), ("C5", 2), ("A4", 1)):
    melody.append(note.Note(pitch, quarterLength=quarters))
melody.write("musicxml", fp="melody.musicxml")

tune = Project.import_file("melody.musicxml", "tune.clef", strict=True)
print(tune.show()["text"])
```

```
b1 | 11: 1 G4 1/4; 2 B4 1/4; 3 D5 1/4
b2 | 11: 1 C5 1/2; 3 A4 1/4
```

In the other direction, export the project and parse the file.

```python
from music21 import converter

from clefcore import Project

tune = Project.open("tune.clef")
tune.edit(["pitch b2.3:A4 F#4", "dyn b1.1 mf"])
tune.export("tune.musicxml")

parsed = converter.parse("tune.musicxml")
print(parsed.analyze("key"))
print([n.nameWithOctave for n in parsed.recurse().notes])
```

```
G major
['G4', 'B4', 'D5', 'C5', 'F#4']
```

music21 gives its notes ids of its own. To apply the result of an analysis, name a note by its bar, beat and pitch,
as in `pitch b2.3:A4 F#4`.

The `[import]` extra uses music21 to read ABC, `**kern`, MEI and other formats: `clefcore import song.abc song.clef`.
See [Import and export](Import-export.md#choose-a-format).

## Verovio

`render`, `proof` and MEI export use Verovio through the `[render]` extra.

```bash
clefcore render tune.clef tune.svg
clefcore export tune.clef tune.mei
```

You can also load the exported MusicXML in a Verovio toolkit of your own, to choose its options.
Notes keep their Clefcore ids there, and edit commands accept them. This example finds the note that sounds after
1.2 seconds and colours it red.

```python
import verovio

from clefcore import Project

tune = Project.open("tune.clef")
tune.export("tune.musicxml")

toolkit = verovio.toolkit()
toolkit.setOptions({"scale": 60, "adjustPageHeight": True})
toolkit.loadFile("tune.musicxml")
toolkit.renderToMIDI()                                  # Verovio computes the times here
sounding = toolkit.getElementsAtTime(1200)["notes"][0]
tune.edit([f"color {sounding} #C00000"])

found = tune.view("text")["text"]["parts"][0]["notes"]
print([note["pitch"] for note in found if note["id"] == sounding])
```

```
['D5']
```

## partitura

partitura turns a score into a NumPy array with a row for each note. The ids are Clefcore's again.

```python
import partitura

from clefcore import Project

tune = Project.open("tune.clef")
tune.export("tune.musicxml")

notes = partitura.load_musicxml("tune.musicxml").note_array()
longest = notes[notes["duration_beat"].argmax()]
tune.edit([f"mark {longest['id']} ten"])
print(tune.show("b2")["text"])
```

```
b2 | 11: 1 C5 1/2 ten; 3 F#4 1/4
```

`align` pairs the notes of a MIDI performance with the written ones. With `match` it also writes the
result as a match file, which partitura reads. Here the performance is an export of the score itself.

```python
import partitura

from clefcore import Project

tune = Project.open("tune.clef")
tune.export("take.mid")
result = tune.align("take.mid", match="take.match")
print(result["paired"], "of", result["written_notes"], "notes paired")

performance, alignment = partitura.load_match("take.match")
print(len(performance.note_array()), {pair["label"] for pair in alignment})
```

```
5 of 5 notes paired
5 {'match'}
```

`performance` stores a match file in a project, and `align` then uses the pairs it holds.

<!-- pages -->

---

← [Import and export](Import-export.md) · [Documentation](Home.md) · [Model](Model.md) →
