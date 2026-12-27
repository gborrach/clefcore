# Changelog

## 0.4.0b2

### What to change when you upgrade

Projects of every earlier version open as before.

- **`compare` looks at the signs too**, so `same` can be false where it was true. `--kind notes`, or `kind="notes"`, compares as before.
- **Over MCP, `run_read` and `run_write` take the place of `run`.** Each refuses the tools of the other and names the right one.
- **Some MIDI files change**: a hairpin with no dynamic after it, and a *rit.*, *rall.* or *accel.* with no tempo mark after it, are now played.
- **`import --strict` refuses more files**, since the report names details that were left out in silence.
- **Upgrade every program that shares a project.** 0.4.0b1 refuses to edit a score with hidden notes, and the file is intact. When it edits one with a metric modulation or at
  concert pitch, it keeps the tempo as a number and leaves out the sign and the choice, without a word.

### New

- `compare` lists the signs that are missing or extra, such as slurs, dynamics, articulations, lyrics, chord symbols, grace notes, tempos and clefs, and the
  texts, names and instruments that differ. It looked at notes, bars, meters and keys only, and said "same as the reference" when a slur was
  missing. The answer has two new fields: `signs`, by bar and part, and `not_compared`, which names what may still differ. `same` is
  false where a sign differs.
- `compare` and `diff` take the same options. `--kind`, or `kind=` in Python and over MCP, says what to look at: `notes`, `notation`, `playback`, `graphics` or
  `all`, or several joined by commas. `compare` starts from `notation`, and `notes` compares as before; `diff` starts from `all`, as before. What
  differs and was not asked for is named under `not_compared`, which `diff` has too, with `same`. `--exit-code` ends with 7 when there are differences
  ([#220](https://github.com/gborrach/clefcore/issues/220)).
- `compare` takes any two files that Clefcore reads, without a project: `clefcore compare corrected.musicxml original.musicxml`. The second is the
  reference, and nothing is written. In Python it is `Project.compare_files(score, reference)`, over MCP `compare_files`. A `.cleft` file can be a
  reference too. The answer has two new fields: `score_name`, and `not_read` for what a file holds and Clefcore could not read
  ([#221](https://github.com/gborrach/clefcore/issues/221)).
- A type checker reads the types of `Project` and `ClefcoreError` in the programs that use them: the package has `py.typed`, and both are typed in full. Files are given
  as text or as a `pathlib.Path` ([#222](https://github.com/gborrach/clefcore/issues/222)).
- Over MCP, `run_read` and `run_write` replace `run`. The first calls the tools that only read, such as `diff`, `log` and `compare`, and is marked so: a client can allow
  it without asking. Each refuses the tools of the other and names the right one. Every tool has a title for people, and the instructions send an agent to `diff` and
  `compare` ([#225](https://github.com/gborrach/clefcore/issues/225)).
- `edit`, `write` and `append` say what they changed with `--diff`, or `diff=True` in Python and over MCP: the voices before and after, and the signs added and removed, as
  `diff` gives them. With `--dry-run` it shows the same before anything is saved ([#229](https://github.com/gborrach/clefcore/issues/229)).
- `edit`, `write` and `append` take the bars and the parts that may change, with `--only-bars b5-b8` and `--only-parts violin`. If anything outside them would change, nothing is
  applied, and the message names the command and the first place. A slur that ends outside counts, and so does a meter, key or clef that holds after the bars
  ([#228](https://github.com/gborrach/clefcore/issues/228)).
- Metric modulations: `tempo b9 1/4.=1/4` prints *dotted quarter = quarter*, and the new tempo is worked out from the mark before and follows it when it changes. MusicXML import and
  export have the sign, and playback and MIDI the tempo. Where a file plays another tempo than the sign gives, that one is kept and the report says so
  ([#210](https://github.com/gborrach/clefcore/issues/210)).
- A hairpin with no dynamic after it is played: the notes get one dynamic louder or softer (16 steps of velocity) by its end and stay there. A *rit.*, *rall.* or *accel.* with no tempo
  mark after it goes to three quarters or four thirds of the last tempo mark. Both changed nothing. Where a mark follows, it is still the end of the line
  ([#218](https://github.com/gborrach/clefcore/issues/218)).
- Notes can be hidden: `hide violin/b3.1`, one note of a chord with `hide b3.1:E5`, or a passage, and `hide ... off`. They are not printed, and are still played, checked and counted.
  `show` writes them with a low line, `E5_/4`, which `write` reads. MusicXML import and export keep them; import printed them like the others
  ([#211](https://github.com/gborrach/clefcore/issues/211)).
- A score can be drawn at concert pitch, for a conductor: `concert-pitch on`. The drawing, the graphics view and the exported score are then as the instruments sound. The sound, the commands
  and the bar text do not change, and `export --parts clarinet` still gives the part that the player reads. MusicXML import and export keep the choice, with the transposition and the clef
  of each part; it was reported as `concert-score` ([#213](https://github.com/gborrach/clefcore/issues/213)).
- Every field of every answer is described: its type, its meaning, and whether it is always there. The package holds the description as a JSON Schema,
  `answers.schema.json`, and as types for Python: `Project.compare` gives a `clefcore.answers.CompareAnswer`, so an editor offers its fields and a type checker finds a
  misspelt one. The guide names the fields of each operation, and [Answers](docs/Answers.md) lists them all ([#230](https://github.com/gborrach/clefcore/issues/230)).
- A project can be in memory, with the same operations, history and errors as one in a file: `Project.from_bytes(data)` for the content of a MusicXML, MXL, MIDI, `.cleft` or `.clef`
  file, `Project.new()` without a path, and `Project()` for the result of a `join` or a `merge`. `to_bytes("musicxml")` gives the content of an export, and `save` writes the project
  to a file with its history. No file is made on the way. A reference and a performance can be given as bytes too, and `imported` keeps what import said
  ([#231](https://github.com/gborrach/clefcore/issues/231)).
- A batch that fails says every command that failed, not only the first: `failed` has the number, the text, the error and the suggestion of each, up to 20, and `may_follow` marks an
  error that may be there only because an earlier command failed. It is the same for `edit` and `write`, with `--dry-run`, and from the command line, Python and MCP. The exit code and
  the fields of the first error are as before ([#239](https://github.com/gborrach/clefcore/issues/239)).
- `Tools` gives the tools of the MCP server to a program that calls a model itself, without MCP: `definitions` lists them in the forms that the APIs of models expect, and `call` runs one and
  returns the same answer as the server, errors included. A call can read and write only in the folder that the program gives, and without one it works on a project in memory. The new page
  [Tool calling](docs/Tool-calling.md) has a complete program ([#232](https://github.com/gborrach/clefcore/issues/232)).
- `clefcore mcp --folder DIR` holds the server to one folder: names are relative to it, and a file outside it is refused, also through a link
  ([#232](https://github.com/gborrach/clefcore/issues/232)).
- One file installs the MCP server in a desktop application that supports `.mcpb`, such as Claude Desktop: open it and choose the folder with the scores. Python and the packages come by
  themselves. It is built for each release with `tools/build_bundle.py` ([#232](https://github.com/gborrach/clefcore/issues/232)).
- The folder `plugin` gives the MCP server and a short skill to the agents that people use, in the open Agent Plugins format and in those of Claude Code and Gemini CLI. The files come from
  one source and start a fixed version of the package with `uvx`. The new page [Agents](docs/Agents.md) has the steps for each client and says which were tried
  ([#223](https://github.com/gborrach/clefcore/issues/223)).
- The new page [Build on Clefcore](docs/Embedding.md) shows how to use it inside another program: a complete example, errors that a person or an agent can correct, several programs on one
  project, and what may change during the beta. A table made from the source has the name of each operation in Python, the command line and MCP
  ([#227](https://github.com/gborrach/clefcore/issues/227)).
- The README says why Clefcore exists and shows a score as text, an edit and what it changed. Then it explains how to use Clefcore from an agent, Python or the
  command line, why an edit can be trusted, and what is covered or lost ([#226](https://github.com/gborrach/clefcore/issues/226)). The timings are in the Performance page.

### Corrected

- Import keeps the rhythm of a tuplet that does not last a power of two, such as five dotted 16ths in the time of four or a syncopated triplet over three
  quarters. It rounded the notes to 64ths ([#206](https://github.com/gborrach/clefcore/issues/206)).
- A plain MusicXML file has the title of each movement, as words over its first bar, and import reads them back as movements. They were left out, so a score with
  movements differed from its own export.
- `compare` and `diff` find the bar that is missing or extra, and compare the bars after it with the right ones. They listed every bar after it as different. New fields:
  `bars_missing`, `bars_extra`, `bars_unpaired` and `reference_bar` in `compare`, `bars_added`, `bars_removed` and `old_bar` in `diff`. The note F1 of such scores
  rises, since only the notes of that bar count as missing ([#238](https://github.com/gborrach/clefcore/issues/238)).
- Import keeps tuplets in tuplets when every note is in an inner one, such as nine 16ths under a bracket with a bracket over each three: it reads 3:2 in 3:2. One group
  of brackets that cannot be read no longer takes the others of its voice with it ([#209](https://github.com/gborrach/clefcore/issues/209)).
- The import report names details that were left out in silence: a rest that counts several bars in one sign, the name of a verse, lyrics in italics, the frame of a
  rehearsal mark, repeats with wings, and other drawings of the segno and the coda. `--strict` refuses a file with one of them, as with any other loss
  ([#219](https://github.com/gborrach/clefcore/issues/219)).
- A MIDI file with a tempo after its last note is read. It was refused, also when Clefcore had written it from a score that ends with empty bars. Such a tempo, and a
  key or a meter there, is left out and named in the report: the file does not say how many empty bars follow.
- `clefcore compare-files` and `clefcore open`, which exist in Python and over MCP only, say what to use on the command line: `clefcore compare SCORE REFERENCE`, and any
  command with the file. The message was "unknown command 'compare-files'; did you mean compare-files or compare?". The guide says so too.
- A project opened through a symbolic link is saved in the file that the link leads to. The link was replaced by a separate file, and the project itself stayed at the version
  before. An export to a link is written in the same way.
- PNG and PDF images show the words beside a music sign with resvg-py 0.6: the number of a metronome mark, the letters of a chord symbol such as Bb7, and words with a dynamic
  such as *molto f*. On macOS they were boxes. The images are the same with 0.5.

## 0.4.0b1

The first beta.

### What to change when you upgrade

Projects of every earlier version open as before.

- **`show` prints a shorter bar text**, a line for each voice: `R1 b1: C5/4(stacc) D5/8 E5 | F5/1`. A length follows its note and holds until the
  next one in the bar, and beats are written only after a gap. `write`, `append` and `insert notes` read it, and go on reading the long form,
  which `show --long` prints. Programs that take the output of `show` apart need `--long`, or `long=True` in Python. `show --marks` lists the
  signs of the bars asked for, and no longer those of the whole score.
- **The views have new names**: `view` takes `notation` in place of `text`, and `playback` in place of `audio`, and the answer uses the same
  names. `graphics` stays, and its older name `image` is gone.
- **One name for each thing** in Python, over MCP, on the command line and in the answers. Old names are gone:
  - Python: `export(format=)` for `fmt`, `output` for `out` in `export`, `render`, `proof` and `flatten`, `guide(list=)` for `topics`,
    `view(kind)` for `kinds`, `revert(version)` for `to`, `find(range=)` for `where`. Options are given by name, as in `write(text, fill=True)`:
    only what a method works on can be given by position.
  - Answers: `schema` is `clefcore-answer/1`. `bar_count` says how many bars there are, and `bars` lists them. `info` has `first_bar`, `last_bar`,
    `pickup` and `not_counted` beside it. The versions of `log` and `blame` have `version` for `n`. `export` always gives `files`. A text that says why nothing
    changed is `reason`, for `note`. `apply-structure` has `changed`, true or false, and `changes`. `summary` has `id`, `note_count`,
    `rest_count` and `grace_note_count`; `align` has `missing_count` and `extra_count`; `find` has `matched_by` for the inner `found`; `compare` has
    `reference_name`; `revert` has `state_of` for `to`; `compact` has `kept_versions`; `overlay` names a `part`; `guide` gives the version of the program as `clefcore`;
    a stored reference has `bar_count` and a stored performance `note_count`. `dry_run` is there after every dry run.
  - The operation `invert`, which undoes the changes made after a version, is called `revert`. `invert` is now only the edit command that mirrors a
    melody.
  - The edit commands `part add`, `part remove` and `part rename` are gone: `add instrument`, `remove instrument` and `rename instrument` do the same.
  - Dynamics in words are of the kind `dyn` in `find`, which was `other-dynamics`.
- **An edit command refuses what it has no use for**: a word too many (`copy b1 to b2 now`), an option it does not have (`delete b1 --shfit`), a part that
  is not there (`tempo tuba/b1 90`) and a range it cannot read (`replace C5 D5 on b2`, which changed the whole score). They were left aside without a word.
  `copy violin/b1 to viola/b2` is refused too, and names `paste`: it wrote over bar 2 of the violin. So are commands given both as words and with
  `--file`: the words were ignored.
- **The MCP tool list is less than half as long**: it has the 14 common tools, and `run`, which calls any other. `guide` finds those by a name or a word,
  such as `pdf`, and shows the call. They can still be called by name, and `clefcore mcp --all-tools` lists them all from the start. MCP answers
  leave out the fields that are empty and the name of the schema, and `view` and `find` give their lists as tables.
- `key`, `clef`, `tempo`, `change instrument`, `meter` and `delete bars` no longer leave a sign that says what is in force already: going back to
  the earlier key takes the change away. `join` and `merge` leave out such signs of theirs, unless `--keep-signs` is given. The answer lists them under `left_out`.
- Exit code 3 is only a defect of Clefcore. A score that cannot be exported, such as one with jumps that lead nowhere, gives 2, and a damaged
  project always 6.
- A read-only project or export is refused. It was replaced.
- The `[match]` extra asks for partitura 1.9 or later. Older versions import `pkg_resources` or pandas, which a new environment may not have, and
  clefcore then said that partitura was missing.
- **Upgrade every program that shares a project.** 0.3.0a1 and earlier refuse to open or to edit a project with most of the new notation, such as percussion,
  bars without a meter, small notes, notes on the other staff, slides or the new marks; the file is intact. When they edit one with a hidden or forced
  meter or key, or with the name of a segno or coda, they leave that out without a word. From this version on, a project from a later version is
  refused when it holds something that is not known here, and the message says which version to install.

### New notation

- **Percussion**: `write b1 | drums.11: 1 kick+hihat 1/4; 2 snare+hihat 1/4` writes strokes by the name of their sound, and every command takes the
  name where it takes a pitch. The instruments are `drums`, on five lines, and `snare-drum`, `bass-drum`, `cymbals`, `triangle`, `tambourine` and
  `percussion`, on one. `kit` says where a sound stands and which note head it has, `position` moves one note, and `staff-lines` sets the number of
  lines. MusicXML and MIDI, on channel 10, keep it both ways.
- **Music without a meter**: after `meter b5 free` each bar becomes as long as the notes written in it, and `meter b5 X` prints a large X.
  `meter b5 7/4 --hidden` keeps a meter in force without printing it, and `key b1 D --hidden` a key.
- **Notes on the other staff**: `cross-staff L/b3.2 yes` draws a note on the other staff of a piano and leaves it in its voice, with its beam, tuplet
  and slurs. MusicXML import cut such voices in two.
- `size ADDRESS small` draws notes small and plays them, as in a cadenza.
- Rests can be hidden and shown: `rest R2/b3.2 hidden` for one, `rest R2/b1-b8 hidden` for a passage, `shown` to print them again. In bar text `s` and
  `S` are a rest and a whole-bar rest that are not printed.
- `tempo b1 112 --shown 92` prints another number than the tempo played, `--shown "c. 96"` or `--shown "60-72"` prints words with it,
  `--shown "(96)"` puts the mark in parentheses, and `--hidden` plays a tempo without a mark.
- `meter b10 4/4 --force` and `key b10 D --force` print a meter or a key that is in force already, and keep it whatever changes before it.
- Words with a dashed line: `cresc b1.1 b2.4 "poco cresc."` and `dim`, `rit`, `accel` and `rall` take words, and
  `dashes b1.1 b2.4 "espress."` writes any others.
- `arpeggio b1.1 across` writes one sign over both staves and rolls their notes as one chord; `bracket` says not to roll.
- `slide b1.1 b1.2` draws a straight line between two notes, and `glissando` a wavy one. Both can have words along the line.
- Accidentals on ornaments: `ornament b3.1 trill flat`, or `ornament b3.1 turn flat sharp` for the notes above and below.
- Harmonics: `harmonic ADDRESS` writes the small circle, `harmonic ADDRESS artificial` a diamond a fourth above the note, and `harm` is a mark in bar text.
- Marks for strings and others: `upbow`, `downbow`, `open`, `stopped`, `snap`, `softacc`, `spicc`, `stress` and `unstress`, in bar text and with
  `mark`, and the dynamics `n`, `pf` and `sfzp`.
- An accidental that the key or the bar already gives can be shown without parentheses: `courtesy ADDRESS plain`, or `F#5!` in bar text.
- Chord symbols keep their spelling: `Cmi7`, `CM7`, `C+`, `C7sus`, `C7(b9)` and other common ones are read, held as one chord (`Cm7`) and printed as
  written. `spelling chord b1.1 "mi7"` changes only the print. New: `C(b5)`, and `Cno3` for a missing note.
- `figured-bass b1.1 6 #` takes an accidental alone, for the third.
- Two segni or codas can have names: `jump b9 segno B`, `jump b16 ds B`. Without a name a jump goes to the nearest sign; it went to the last one.
- `volta b7-b8 1 --text "First time only"` prints words over an ending, and `tie b9.1:C5 from-before` lets the first note of a second ending receive the
  tie from before the repeat, so that it is not struck again.
- `written-key clarinet Db` writes a part in D flat where it would have C sharp, and `written-key clarinet flats` does so for F# too.
- More choices about the look: `font` and `frame` for words, `place` for ties, finger numbers and tuplets, `tuplet-number` and `tuplet-note`,
  `position` for rests, `line pedal` (a line, Ped. and a star, or both), `point` for a marcato that points down, `notehead none`, and
  `group ... --short "Str."` for the short name of a group.
- New fields of a score: `poet`, `translator`, `copyright`, `work-number`, `movement-number`, `movement-title` and `source`, as in
  `meta copyright "© 2026 A. Nonymous"`. MusicXML has them all, Humdrum all but the source, and MIDI export the title and the copyright. A movement
  title is no longer read as the subtitle.

### Editing and finding

- **The commands about how a note looks or is played take a passage**: `stem R1/b1-b4 up`, from a note to a note `mark R1/b1.3-b2.2 stacc`, or one pitch
  `color b1-b8:F#5 #C00000`. So do `unmark`, `ornament`, `place`, `point`, `size`, `cross-staff`, `position`, `fingering`, `velocity`, `notehead`,
  `courtesy`, and `remove` with these kinds. Notes that cannot have the sign are passed over.
- **`guide` finds a command by what it does**: `clefcore guide staccato` explains `mark`, `clefcore guide "first ending"` explains `volta`, and a word that
  several entries speak of, such as `hairpin`, lists them. Names work as before.
- `append VOICE in b5: ...` (`--in b5`, `bar` in MCP and Python) completes one bar after the last note of the voice and never goes past it. The answer
  of `append` says where the next note goes.
- `insert notes before ADDRESS: ...` puts notes between others and moves the later notes of the voice in the bar, as do
  `set length ADDRESS LENGTH --shift` and `delete ADDRESS --shift`. Without `--shift`, `set length` now names the notes that gave way.
- `shift b5.3 right 1/4` moves the music from there on to the right and brings in rests; `shift b5.3 left 1/4` moves it to the left, over what stood
  there. It takes the whole score, or one part, staff or voice, and splits and ties notes at the bar lines.
- `remove KIND ADDRESS` takes away every kind of element, also by its id: signs on a note, colours, bar lines, breaks, sounds, texts, and the changes of
  meter, key, clef, tempo and instrument, which no command could remove.
- `find --kind slur,dyn` finds every kind of element, under the names that `remove` takes, and `--value` only those that say something, such as
  `--kind key --value D`. Results give the id to use in the next command.
- `join` takes more than two scores in one call: `clefcore join a.clef b.clef c.clef --output all.clef`, `more` in Python and over MCP. The score that
  cannot follow is named.
- `repair` has new corrections: `loose-mark` removes a line without its notes, `double-note` a pitch that a chord holds twice, and `repeated-sign`,
  only when it is named, the signs that say what is in force already.
- `show song.clef b4,b6,b9-b10` prints bars that do not follow each other. `diff` prints only the voices that changed in a bar, and a new instrument no
  longer makes every bar differ.
- An edit names every bar that a line, a repeat or an ending covers, and `blame` too: `slur b1.1 b3.1` changes bars 1-3, and no longer bar 1 alone.
- Commands of one voice can name it once, as in `violin.11: dyn b5.1 p; slur b5.1 b5.3`. In Python and over MCP, a string with several lines gives `edit` a
  command on each line; only the first was applied. `--file -` reads standard input.
- Errors help more. An unknown command is answered with an example that fits it, an argument that cannot be read with the forms of the command, a tie that
  reaches no note with what follows it and how to write it, and a folder or a file of another kind with what it is.
- `meter` over bars without notes keeps their number. On a score without notes it changes the bars only up to the next meter change, as it does with notes.
  It gave the new length to all the bars to the end and failed, and it dropped the tempo marks, words and lines after that bar.
- `copy`, `paste`, `cut`, `delete` and `remove voice` on one voice or staff leave the lines and dynamics of the others alone. `swap voices`, `join voices`,
  `set voice` and `set staff` treat glissandos, trill lines, tremolos and beams as they treat slurs, and name the lines that go.
- A slur, hairpin or other line written again on the same notes takes the place of the first one. It added a second line on top of it.
- `insert bars` stops at 10000 bars, as the other commands do, the numbers of a `volta` go from 1 to 99, and `tempo` from 1 to 10000.
- `describe` says more: the key that each part reads, the inversion of a chord symbol, the beat of a tempo inside a bar, the written values of tuplets with a
  ratio of their own, and what belongs to a staff whose first voice is hidden.
- The MCP server tells an agent the workflow, the bar text and the addresses as it connects.

### Drawing

- `render --engine musescore` draws some bars with an installed MuseScore, as `proof` could, without opening a window.
- `render` and `proof` take `--staff-size`, the height of a staff in millimetres, with Verovio and with MuseScore. A smaller staff puts more bars on a line.
- MuseScore draws the system and page breaks of the score. With Verovio, which fills each line, the answer says how many breaks are not drawn.
- Each staff has its own key signature where keys change: Verovio put the one of the first part on all of them, wrong for transposing instruments. Naturals
  stand before a key signature that takes sharps or flats away. A percussion staff has no key signature, and movement titles are drawn.
- With MuseScore, file names may have accents and brackets, and a range has no title or earlier tempo.

### MusicXML, MIDI and Humdrum

- **MusicXML import keeps all the new notation above.** It dropped much of it, or kept it only as it was.
- MusicXML import reads more files as they are meant, and says so where it has to choose:
  - Gaps that a file leaves in the first voice are hidden rests. They were printed.
  - Pedals, octave lines and dashed lines that end earlier in the file than they start, on the other staff, or two at a time with
    one number are no longer dropped.
  - A staff may have more than four voice numbers in a piece, as long as no bar has more than four voices; notes were lost.
  - A key or a meter after the last note of a bar belongs to the next bar. A key inside a bar goes to a bar line, and is reported.
  - An `<offset>` moves a tempo mark but not the tempo, as MusicXML says, except in files of MuseScore, which mean the place.
  - Lengths with a part of a division, notes on a second staff that is not declared, and signs between the notes of a chord are read. A note
    without a length is reported.
  - A tablature staff with the same notes as the staff above it is left out, and the report says so. Every note was played twice.
  - The title and the composer come from the texts of the first page when the file names neither, and the report says so.
  - Verses with names, as *part1verse2* or *chorus*, keep their verse through the piece, and each note of a chord can have its own.
  - Slurs that start or end on a rest, on notes that are rounded, or on grace notes in another voice are no longer lost.
  - A segno or coda is read on a bar line, in words, or only in the playback of the file.
  - Meters and keys that a file prints again stay, and the tempo played is that of the file, not the number of its mark.
- Files that stopped the import, or made it go on for ever, are read: a note without a voice before the start of its bar, a triad with two altered degrees,
  a degree that is not a number, a transposition without its steps, a syllable on a grace note, and others. Import no longer gives a score
  with errors when a tuplet goes on over a bar line or rounded lengths go past the bar by a hair.
- An accidental holds for every voice of a staff, as a player reads it: a natural after the sharp of another voice is written, also in the drawn score.
- The key signature of a transposing part no longer stays at concert pitch when the transposed key would have more than seven sharps or flats: in F# major a
  clarinet in B flat reads A flat.
- MusicXML export gives the title and the authors a place on the page. MuseScore drew them over one another below the music. It no longer writes a staff in
  `<figured-bass>`, on which MuseScore did not come to an end.
- `export --bars` works when a slur or another line crosses the edge of the range: the line is left out.
- Humdrum export writes sounding pitches for transposing instruments, as Humdrum asks, with chord symbols at the same pitch. It wrote the notes that the
  player reads, and other programs played them at the wrong pitch. The arranger is `!!!LAR`, not `!!!ARR`, and the subtitle `!!!OTA`.
- Scans: `compare`, `reference` and `apply-structure` give the notes and warnings of Audiveris, as `import` does. After the time limit, programs that
  Audiveris started are stopped too.

### Playback

- Glissandos and slides are played as a chromatic run in the last third of the first note, ornaments with the accidental they show, artificial string
  harmonics where they sound, and a crescendo in words as a hairpin. Spiccato, soft accents and stress are heard.
- A trill plays 32nd notes at every tempo below 200 quarters a minute. Below 108 it played 20 notes to a quarter, 33 a second at 100. A fermata makes it
  longer and not slower.
- After a D.C. or D.S. the bars beyond the jump have their repeats and endings again, and a later jump is played too. They were played once to the
  end of the piece, so that a coda, or the finale after a minuet, lost its repeats. Plain D.C. and D.S. go to the coda when there is a To Coda and no Fine.
- After D.C. al Fine the later movements are played, and stay in the score with `unfold`. A D.C. goes back to its own movement, or from a trio to the minuet
  that has the Fine.
- MIDI export no longer stops on a bar of more than 255 beats, and a tempo slower than MIDI can write is exported as the slowest one.
- `align --match` writes the notes of every part. A score with several parts gave an internal error, and so did a performance without notes. `align` and
  `fit` leave percussion out.

### Projects

- **Two programs that change a project at the same moment both keep their changes.** One of them was lost, without a word. An operation now starts
  again when the file changed after it was read.
- An edit after the old `invert` or after `merge` could delete notes in other bars or be refused, and `undo` could not go back to that version, when a part
  had more than one voice or staff. Projects that 0.3.0a1 or an earlier version saved this way open again with all their versions.
- Files keep their permissions, and new ones can be read as widely as those of other programs.
- The printed bar numbers start again at each movement, also in the graphics view and in a MusicXML file.

### Speed and package

- MusicXML import and export, MIDI export and `find` are faster, with the same results. The MCP server keeps the project of its session in memory and reads the
  file again only when it changed, so that reading a few bars of a large score takes a few milliseconds.
- The source archive has `docs/`, and the README links to its pages and images by their path, so both can be read without a network.
- The package has keywords, so that a search on PyPI can find it.

## 0.3.0a1

### What a MusicXML file keeps

- MusicXML import keeps what Clefcore does not understand, such as bowings, strings, bracket lines, fret diagrams and
  elements it has never seen, and MusicXML export writes it back in its place. It moves with its notes. An edit
  drops only what no longer makes sense, such as a string number after a change of pitch or half a line, and its answer
  names it under `dropped`. The import report lists these elements under `kept`, `--strict` accepts them, `view` and
  `describe` name them, and `remove kept b1.1` takes them away. Earlier versions read these projects without them.
- Every kind of bar line, breath mark and caesura of MusicXML can be written, read and exported: `barline b4 dashed`,
  `breath b4.4 tick`, `caesura b8.4 thick`, and `breath-tick` or `caes-thick` in a bar. Kern export writes the bar lines
  too. `unmark b8.4 caesura` removes any shape, as it now does for breath marks and fermatas. Earlier versions open a
  project that uses the new kinds, but refuse to edit it, and their MusicXML leaves those signs out.
- A score can hold choices about its look: `stem b3.1 up`, `place dyn b1.1 above`, `line slur b1.1 dashed`,
  `color b3.1 #C00000` and `bracket b4.1 no`, with `auto` to undo each. MusicXML import keeps those that differ
  from the usual look, which it ignored or reported before, and export writes them. Earlier versions read these
  projects without the choices.
- A part can have a sound of its own: `sound violin program 49 volume 80 pan -30`, also from a bar on, and
  `sound violin auto` for the usual one. A dynamic can have a loudness of its own: `dyn b1.1 p=40`. MusicXML
  and MIDI import keep these values, which they ignored before, and export writes them. The import report names
  a loudness without a sign, swing and notes for one pass of a repeat only. Earlier versions read
  these projects without the sounds.
- Figured basses that follow one another under one note keep their places. They were all read at the start of the note.

### Import report

- The import report names more of what the score cannot hold: bar lines inside a bar, other pedal
  signs, tempo ranges and equivalences, modes, bracket lines, dashed lines, hidden and small notes,
  lyrics on rests, dynamics inside notes, and other details. It also names repeats, tempos, rehearsal marks and
  meters that only a later part has, and what applies to one staff only. A part with more than two staves is no
  longer called lossless. `--strict` refuses these files, which it accepted before.
- The import report names what MusicXML import still dropped without saying so: signs that are not printed, pedals and
  other effects that only `<sound>` asks for, the attack and release of notes, parentheses around note heads of other shapes, lines after
  figured basses, jumps in the printed bar numbers, and rights, sources and creators that have no field. `--strict`
  refuses files with such signs, sounds or lines.
- Notes with a triple sharp or flat keep their sound with a simpler spelling, and the import report names
  them. MusicXML export of such a score stopped with an internal error.

### Views, editing and output

- The view of what is seen is called `graphics`. `image`, its old name, works until 1.0.
- `view FILE audio` counts MIDI programs from 1 to 128, as `sound` and MusicXML do. It counted from 0. It also
  gives the volume and pan of a part when they are set.
- `diff` shows changes of bar lines, keys, tempos, rehearsal marks, clefs, instruments, sounds, looks and the texts of the
  score, as edit commands. It said "no differences" for them. `edit`, `log` and `blame` name the bars where they are.
- `merge`, `invert`, `join`, `overlay` and `unfold` print text on the command line, as the other commands do. `--json` gives
  the same data as before.
- PNG and PDF images show the note of a metronome mark, the accidentals of chord symbols and dynamics inside words. They were
  empty boxes, or missing.
- `let-ring` is another name of `lv`, and `remove glissando` works as `remove gliss` does.

### Fixes and speed

- MusicXML files ordered by measure (`score-timewise`) with more than one bar are read. Import refused
  them, saying that a part had 0 measures.
- A major chord with an altered degree is no longer read as another chord: C major with a sharp fifth became
  C#5, a chord on C sharp. It is read as an augmented chord, and other alterations are reported.
- MusicXML import reads whole numbers written as decimals, such as a duration of `2.0`. These, a tempo of 0 and
  invalid numbers stopped import with an internal error.
- MusicXML import reads one measure at a time and counts in whole ticks. A large piano score takes about
  a fifth less time and a little over half the memory at its peak. Scores and reports are the same.

### Documentation

- New guides: [workflows](docs/Workflows.md) to correct a score, review a scan and edit many files, and
  [work with music21, Verovio and partitura](docs/Other-libraries.md).
- The documentation has a home that lists every page, the pages [History](docs/History.md) and [Views](docs/Views.md),
  figures, and a menu on the wiki.
- The README shows how bar text becomes notes, a rejected edit and a diff, and lists the use cases, how the core works and what
  Clefcore leaves to other programs.

## 0.2.0a1

### Notation

- Quarter tones: `Gqs4` is a quarter sharp, `Gqf4` a quarter flat, `Gtqs4` and `Gtqf4` three quarters.
  MusicXML import and export keep them, where import rounded them to a semitone. MIDI export plays
  them on a second channel of the part, tuned 50 cents up, and MIDI import reads held bends of a
  quarter tone. Humdrum export refuses them. Projects with quarter tones need this version or a later
  one. The import report names accidental signs of other microtonal systems.
- One part can have a key of its own: `key violin/b3 F` sets it and `key violin/b9 off` goes back to
  the key of the other parts. MusicXML import and export and Humdrum export keep these keys. When
  the parts of a file differ, the score takes the key that most of them share. Earlier versions
  read these projects without the keys of single parts.
- A part can have a transposition of its own: `transposition trumpet Eb` for a trumpet in E♭,
  `transposition horn/b9 E` from a bar on. MusicXML import keeps any transposition and reads the part as
  the instrument it names. It read a horn in E♭ as an alto saxophone, and changed the written notes of a
  trumpet in E. `info` and the text view tell how a transposing part sounds. `change instrument` moves
  chord symbols with the notes. Projects with such parts need this version or a later one.
- More clefs: `bass8va`, treble and bass clefs two octaves higher or lower (`treble15ma`, `treble15mb`,
  `bass15ma`, `bass15mb`), the French violin clef (`french`), the baritone C clef (`baritone-c`) and the
  subbass clef (`subbass`). MusicXML import replaced them with plain clefs. Projects with these clefs
  need this version or a later one.
- `set length` changes the written value of a grace note, named by its id.

### Views and playback

- `view` returns the score's information by kind: `text` (what is written), `image` (what is seen) and
  `audio` (what is heard), for any bars, part and version. Note ids connect the three. `text` is at
  sounding pitch, like `audio`, and `--written-pitch` gives what each player reads, like `image`.
- MIDI export and the audio view play grace notes, trills, mordents, turns, tremolos and arpeggios.
  `--without-ornaments` gives the earlier MIDI files, which `compare` and
  reading MIDI back as notation need. `Project.export` in Python takes the options of `export`.
- Fermatas slow the tempo in MIDI export and the audio view. The new marks
  `ferm-short` and `ferm-long` are the angled and square signs, read from and written to MusicXML.
  MIDI files of scores with fermatas change, and `--without-fermatas` gives the earlier tempo. Files
  with the new marks need this version or a later one.
- MIDI export and the audio view play both attacks when two voices tie into the same note. They kept
  only one.

### Editing and Python

- Edit commands accept the ids of notes, chords and rests in place of addresses, grace notes
  included, and `remove` accepts the id of a mark, a line or a tuplet.
- `check` warns about an end repeat with no start sign after an earlier repeat, and
  `repair repeat-start` adds the sign. A repeat no longer goes back before the
  first bar of its movement, and a section that follows first and second endings is repeated when only
  its end is marked.
- The Python `Project` class has every operation and option of the command line: `undo`, `redo`,
  `merge`, `invert`, `join`, `overlay`, `summary`, `compact`, `upgrade`, `flatten`, `guide`,
  `instruments`, `quantize` for `import_file` and `unfold` for `align` and `fit`.

### Import and export

- The import report lists what used to be dropped in silence: details of ornaments, glissando lines
  and grace notes, rare fermata shapes, fermatas, segnos and codas on bar lines, keys that one staff
  has of its own, chords written across two staves and notes repeated in a chord. `--strict`
  refuses files with these.
- The MusicXML import report gives the right bar for elements it cannot represent. It named the bar
  before, except in scores with a pickup.
- MusicXML export declares every instrument of a part and names it on each note, so that a
  change within the part keeps its transposition when the file is opened elsewhere.

### Fixes and speed

- Instrument changes within a part, measure-repeat signs and movement headings follow their bars when
  bars are inserted or deleted, a pickup is added or the meter changes. They stayed at their old
  place, so an instrument change could transpose the wrong notes. In empty bars, clef changes follow a
  new meter too, and an excerpt starts with the instrument in effect. A meter that would put an
  instrument change or a movement inside a bar is refused.
- MCP results that hold long lists inside other fields are cut at 50,000 characters too.
- MIDI and MusicXML export, MusicXML import and the start of every command are faster. Files are
  unchanged.

## 0.1.0a3

### Protect projects

- `export`, `render`, `proof` and `align --match` refuse to overwrite a project. In earlier versions
  `export` with an explicit format and a `.clef` destination replaced the project and its history.
- Undo and redo work after `compact`, across the versions it keeps.
- Projects from both earlier alphas are tested, and the documentation states which files are
  supported and how migrations and deprecations work before 1.0.

### Agents and MCP

- `clefcore guide --list` names every command and `clefcore guide NAME` explains one, with its
  options, accepted values and examples. The MCP `guide` tool takes `list` and `topic`.
- `clefcore help` shows the same pages, and a misspelled name returns the closest matches.
- MCP descriptions, errors and the guide name tools and arguments. Schemas describe every argument
  and list fixed values, and annotations mark tools that only read or that can replace data.
- The MCP server answers malformed messages with an error and keeps running.
- MCP results over 50,000 characters are cut after a whole line or item and marked `truncated`.

### Errors

- A batch whose result is invalid names the command that caused it and lists every problem.
- Overlaps and gaps give the beat, file errors name the folder or file, and unknown marks and tempos
  show what is accepted.
- `ClefcoreError` is importable from `clefcore`, and its text holds the command and the suggestion.
  Arguments of the wrong type are reported by name, and paths can be `pathlib` objects.

### Corrections

- `compare` counts simultaneous unisons one by one, so its counts and bar differences agree.
- MCP messages, piped commands and redirected output use UTF-8 whatever the system's locale.
- The error for a missing Audiveris names the project's official releases.

### Changed behaviour

- The error for an unknown edit command names the closest commands instead of all of them.
- An internal error exits with code 3. It used to exit with 1, the code of an invalid score.
- `command_index` and `command` are filled in when the result of a batch is invalid.
- The MCP `guide` tool returns text only. The structured entries remain in `clefcore guide --json`.

### Alpha limitations

The limitations of 0.1.0a2 still apply. MIDI export plays one attack when two voices tie into the
same note. `compare` reports a difference where MIDI import merges unisons of different lengths.
The Python `Project` class leaves out some operations and options, which `clefcore.interface.ops`
provides.

## 0.1.0a2

- Add compatibility fixtures from the first published alpha.
- Retain explicit incoming and outgoing excerpt ties in imports and project history.
- Preserve shorter untied chord members in spare voices and diagnose contradictory durations.
- Preserve nested repeat playback order and close unambiguous ending stops without a number.
- Reduce generated invisible rests through compact binary grouping and stable primary voices across staves.
- Improve package description links and badges.

### Alpha limitations

Review import diagnostics for mixed-duration chords with contradictory durations,
ties, tuplets or no spare voice. Repeat expansion follows supported explicit
navigation and may need manual review when restart marks or alternate endings are
ambiguous. Generated invisible rests can fill gaps required by voice continuity.
Project files, commands and APIs may evolve during the alpha series.

## 0.1.0a1

First alpha for Python 3.10 through 3.15. The project format, Python
API and commands may change during the alpha series. Keep original scores and
back up projects before upgrading.

### Highlights

- Create and edit scores through the CLI, Python API or local MCP server.
- Validate edits as atomic batches and inspect, tag and restore project versions.
- Import MusicXML, compressed MusicXML and MIDI. Review import diagnostics
  before editing scores that use unsupported notation.
- Export MusicXML, MIDI, Humdrum `**kern` and lossless Clefcore text.
- Install optional extras separately for rendering, additional import formats,
  performance alignment and matching.
- Preview and apply selected score repairs, including overlapping hairpins.
- Merge edits to a common base, invert batches, join independent scores and
  overlay parts on a shared timeline.
- Preserve custom beams, instrument changes, additive meters and movement
  boundaries in supported MusicXML packages.
- Reuse validation results for repeated musical sections.

### Alpha limitations

Review imported scores for differences in absolute timing, repeat expansion,
invisible rests and ties at excerpt boundaries. Structural changes to the part
set or bar grid require manual reconciliation before a three-way merge.
