# Changelog

## Unreleased

- A trill plays 32nd notes at every tempo below 200 quarters a minute. Below 108 it played 20 notes to a quarter, 33 a second at 100. A fermata makes it longer
  and not slower.
- The source archive has `docs/`, and the README links to its pages and images by their path, so both can be read without a network.
- The `[match]` extra asks for partitura 1.9 or later. Older versions import `pkg_resources` or pandas, which a new environment may not have, and
  clefcore then said that partitura was missing.
- An edit names every bar that a line, a repeat or an ending covers, and `blame` too: `slur b1.1 b3.1` changes bars 1-3, and no longer bar 1 alone. `show --marks`
  with a range leaves out a hairpin or a tempo line that ends where the range starts.
- **An edit command refuses what it has no use for**: a word too many (`copy b1 to b2 now`), an option it does not have (`delete b1 --shfit`), a part that
  is not there (`tempo tuba/b1 90`) and a range it cannot read (`replace C5 D5 on b2`, which changed the whole score). They were left aside without a word.
  Words without quotes are still one text, as in `text b1.1 dolce cantabile`.
- `insert bars` stops at 10000 bars, as the other commands do, the numbers of a `volta` go from 1 to 99, and `tempo` from 1 to 10000. A tempo slower
  than MIDI can write is exported as the slowest one; the export failed.
- A project with a damaged score is always called damaged (exit code 6). Some damages gave an internal error.
- **Rests can be hidden and shown**: `rest R2/b3.2 hidden` for one, `rest R2/b1-b8 hidden` for those of a passage, `shown` to print them again. In bar
  text `s` and `S` are a rest and a whole-bar rest that are not printed. `show` printed them as `r` and `R`, so a bar written back printed them.
- `render` and `proof` take `--staff-size`, the height of a staff in millimetres, with Verovio and with MuseScore. A smaller staff puts more bars on
  a line, for example when a line that ends with a break has more music than fits.
- An unknown edit command is answered with the example that fits it: `system-break b4` with `bar b3 system-break on`, and no longer with the length of a
  bar. `guide invisible` and `guide zoom` find what `guide hidden` and `guide size` find.
- A tie that reaches no note is refused with what follows it, such as `a rest follows in b2`, and with how to write a tie into the next bar. Over MCP, a
  missing argument is answered with what it takes.
- **The commands about how a note looks or is played take a passage**: `stem R1/b1-b4 up`, from a note to a note `mark R1/b1.3-b2.2 stacc`, or one pitch
  `color b1-b8:F#5 #C00000`. So do `unmark`, `ornament`, `place`, `point`, `size`, `cross-staff`, `position`, `fingering`, `velocity`, `notehead`,
  `courtesy`, and `remove` with these kinds. Notes that cannot have the sign are passed over.
- `size` and `cross-staff` on a range where nothing can change are refused. They did nothing, without a word.
- `join` takes more than two scores in one call: `clefcore join a.clef b.clef c.clef --output all.clef`, `more` in Python and over MCP. The answer has `more`,
  with the file, the first bar and the parts of each further score, and the score that cannot follow is named.
- `join` and `merge` leave out a meter or a key that is not printed when it is in force already, as they do with printed ones. A scan or a file without a
  printed meter left it in the middle of the joined score. `repair repeated-sign` takes out those of older projects.
- **`guide` finds a command by what it does**: `clefcore guide staccato` explains `mark`, `clefcore guide "first ending"` explains `volta`, and a word that
  several entries speak of, such as `hairpin`, lists them with the line that has it (`matches` in the answer). Names work as before.
- An unknown edit command is answered with the command for that word and an example. An argument that cannot be read is answered with the forms of the
  command, bar text with a wrong length says how a triplet is written, and over MCP an unknown argument is answered with the accepted ones.
- `copy violin/b1 to viola/b2` is refused, and the message says to use `paste`. It ignored the other part and wrote over bar 2 of the violin.
- **The MCP tool list is less than half as long**: it has the 14 common tools, and `run`, which calls any other. `guide` finds those by a name or a word,
  such as `pdf`, and shows the call. They can still be called by name, and `clefcore mcp --all-tools` lists them all from
  the start. The list says in short what each argument is, and `guide` with the
  name of the tool gives the rest. The instructions say first how to look up a command or an option.
- **The views have new names**: `view` takes `notation` in place of `text`, and `playback` in place of `audio`, and the answer uses the same
  names. `graphics` stays, and its older name `image` is gone. The old names are refused with a message that gives the new one.
- A project from a later version of clefcore is refused when it holds something that this version does not know, and the message says which
  version to install. It opened, and the next save left out what was not known. Projects of all earlier versions open as before.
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
  - Exit code 3 is only a defect of Clefcore. A score that cannot be exported, such as one with jumps that lead nowhere, gives 2.
  - The edit commands `part add`, `part remove` and `part rename` are gone: `add instrument`, `remove instrument` and `rename instrument` do the same.
- **Two programs that change a project at the same moment both keep their changes.** One of them was lost, without a word. An operation now starts
  again when the file changed after it was read.
- A read-only project or export is refused. It was replaced. Files keep their permissions, and new ones can be read as widely as those of other programs.
- `edit` refuses commands given both as words and with `--file`: the words were ignored. `--file -` reads standard input, and the mark that some
  editors put at the start of a file no longer breaks the first command.
- In Python and over MCP, a string with several lines gives `edit` a command on each line, as on the command line. Only the first was applied.
- The printed bar numbers start again at each movement, also in the graphics view and in a MusicXML file. `blame` says when a bar is not there.
- MusicXML export is faster: it no longer works out the accidentals of the bars where every note is as the key says.
- MusicXML import, MIDI export and `find` are faster too, with the same results.
- `align --match` writes the notes of every part. A score with several parts gave an internal error, and so did a performance without notes.
- **`show` prints a shorter bar text**, a line for each voice: `R1 b1: C5/4(stacc) D5/8 E5 | F5/1`. A length follows its note and holds until the
  next one in the bar, and beats are written only after a gap. `write`, `append` and `insert notes` read it, and go on reading the long form,
  which `show --long` prints. Programs that take the output of `show` apart need `--long`, or `long=True` in Python.
- `show --marks` lists the signs of the bars asked for, and no longer those of the whole score. Commands of one voice can name it once, as in
  `violin.11: dyn b5.1 p; slur b5.1 b5.3`.
- `show song.clef b4,b6,b9-b10` prints bars that do not follow each other. `diff` prints only the voices that changed in a bar, in the compact
  form, and a new instrument no longer makes every bar differ.
- MCP answers leave out the fields that are empty and the name of the schema, and `view` and `find` give their lists as tables. `--json` and
  Python keep every field.
- An edit after `revert` or `merge` could delete notes in other bars or be refused, and `undo` could not go back to that version, when a part had
  more than one voice or staff. Projects that 0.3.0a1 or an earlier version saved this way open again with all their versions.
- `copy`, `paste`, `cut`, `delete` and `remove voice` on one voice or staff leave the lines and dynamics of the others alone. Dynamics, words and
  hairpins go with a voice where it is the only one of its staff. `swap voices`, `join voices`, `set voice` and `set staff` treat glissandos,
  slides, trill lines, tremolos and beams as they treat slurs, and name the lines that go. Emptying a bar keeps a line that passes over it. A
  meter change keeps a fermata on a rest, or says that it is gone.
- After D.C. al Fine the later movements are played, and stay in the score with `unfold`. A D.C. goes back to its own movement, or from a trio to
  the minuet that has the Fine. `unfold` keeps the headings of the movements, the kit and staff lines of percussion and the written keys.
- MusicXML import. A note without a voice before the start of its bar no longer makes the import go on for ever, a triad with two altered
  degrees, `C(b5,b9)`, no longer stops it, and divisions that change after the last note of a bar are read. A key stays when the instrument
  changes in the same bar, a meter before the second voice of a bar is printed, a chord that only its text names is kept, and a triangle or
  another percussion part of one sound plays that sound.
- `export --bars` works when a slur or another line crosses the edge of the range: the line is left out. A transposition or an instrument that
  changes inside a bar is written where it changes, and quotes are allowed in the name of a segno or coda.
- `shift` keeps the two-note tremolos that it does not move, and names the words and chord symbols over the time that it takes. In a bar without
  a meter, writing one voice again keeps the rests of the others, so that what `show` prints can be written back.
- MIDI. Notes with a pitch in a part that also has percussion sound as notes and no longer as drums, a drum triplet before a rest is read as
  written, and a glissando arrives at the right pitch when the instrument changes. `align` and `fit` leave percussion out, and expect a
  harmonic at the pitch that it sounds.
- A fraction that divides by zero, an address with an id that is not there and a `restore` that cannot be saved get a message in place of an
  internal error. The same octave line written twice is stored once, `remove grace` takes the address that `find` gives, and `diff` prints
  `place dyn`, which `edit` reads.
- Humdrum export writes sounding pitches for transposing instruments, as Humdrum asks, with chord symbols at the same pitch. Before, the notes
  were those that the player reads, and other programs played them at the wrong pitch. Slurs that overlap, a tie from before `--bars` and grace
  notes without a slash are written too.
- An accidental now holds for every voice of a staff, as a player reads it: a natural after the sharp of another voice is drawn, in MusicXML,
  in the drawn score and in the `graphics` view.
- `render` and `proof` draw naturals before a key signature that takes sharps or flats away, with Verovio and with MuseScore.
- `render`, `proof` and MEI export. Each staff has its own key signature where keys change: Verovio put the one of the first part on all of
  them, wrong for transposing instruments and for parts with a key of their own. A percussion staff has no key signature, and movement titles
  are drawn. With MuseScore, file names may have accents and brackets, and a range has no title or earlier tempo.
- `describe` says the key that each part reads, or with `--concert` the chord symbols as they sound, the beat of a tempo inside a bar, the
  written values of tuplets with a ratio of their own, the end of a line that ends with the score, and what belongs to a staff whose first
  voice is hidden.
- Scans. `compare`, `reference` and `apply-structure` give the notes and warnings of Audiveris, as `import` does. The report has the number of
  pages of a scan with one page, and the warnings in their order, with how many are left out. After the time limit, programs that Audiveris
  started are stopped too.
- The MCP server keeps the project of its session in memory and reads the file again only when it changed, so that reading a few bars of a
  large score takes a few milliseconds. `find` with a range looks only at those bars. The command line and the server pause Python's garbage
  collector during an operation.
- Percussion. `write b1 | drums.11: 1 kick+hihat 1/4; 2 snare+hihat 1/4` writes strokes by the name of their sound, and every
  command takes the name where it takes a pitch. New instruments: `drums`, on five lines, and `snare-drum`, `bass-drum`,
  `cymbals`, `triangle`, `tambourine` and `percussion`, on one. `kit` says where a sound stands and which note head it has,
  `position` moves one note, `staff-lines` sets the number of lines of a part. MusicXML import and export keep unpitched
  notes, which were left out before, and MIDI reads and writes channel 10. An earlier version reports a project with
  percussion as damaged; the file is intact.
- New fields of a score, beside title, subtitle, composer, arranger and lyricist: `poet`, `translator`, `copyright`,
  `work-number`, `movement-number`, `movement-title` and `source`, as in `meta copyright "© 2026 A. Nonymous"`. MusicXML has
  them all, Humdrum all but the source, and MIDI export the title and the copyright. A movement title is no longer read as the subtitle.
- Music without a meter: after `meter b5 free` each bar becomes as long as the notes written in it, and `meter b5 X` prints a
  large X. `meter b5 7/4 --hidden` keeps a meter in force without printing it. MusicXML import and export keep all three. The
  meter that import gives to a bar longer than the file's own meter is now hidden, because the file does not print it.
- `append VOICE in b5: ...` (`--in b5`, `bar` in MCP and Python) completes one bar after the last note of the voice and never
  goes past it. Without a meter the bar grows. The answer of `append` says where the next note goes.
- `insert notes before ADDRESS: ...` puts notes between others. It moves the later notes of the voice in the bar, as do
  `set length ADDRESS LENGTH --shift` and `delete ADDRESS --shift`. Without `--shift`, `set length` now names the notes that gave way.
- `size ADDRESS small` draws notes small and plays them, as in a cadenza. MusicXML import dropped the size of such notes. An earlier
  version reports a project with a free meter or small notes as damaged; the file is intact.
- Words with a dashed line: `cresc b1.1 b2.4 "poco cresc."` and `dim`, `rit`, `accel` and `rall` take words, and
  `dashes b1.1 b2.4 "espress."` writes any others. A crescendo in words is played as a hairpin. MusicXML import dropped the line.
- `arpeggio b1.1 across` writes one sign over both staves and rolls their notes as one chord; `bracket` says not to roll. MusicXML
  import keeps both. Export now gives separate arpeggios at one place different numbers, so that programs do not join them. An
  earlier version reports a project with these signs as damaged; the file is intact.
- `shift b5.3 right 1/4` moves the music from there on to the right and brings in rests; `shift b5.3 left 1/4` moves it to the left,
  over what stood there. It takes the whole score, or one part, staff or voice. The bars stay with their meters, keys and repeats;
  notes are split and tied at the bar lines, and signs, lyrics and lines go with them.
- `tempo b1 112 --shown 92` prints another number than the tempo played, `--shown "c. 96"` or `--shown "60-72"` prints words with it,
  `--shown "(96)"` puts the mark in parentheses, and `--hidden` plays a tempo without a mark. MusicXML import keeps all of them. It
  played the number of the mark where the file plays another, and joined *about 96* to the title of the tempo or dropped it.
- `key b1 D --hidden` keeps a key in force without printing it, for the score or for one part. MusicXML import printed such keys. An
  earlier version prints these marks and keys in the usual way.
- `cross-staff L/b3.2 yes` draws a note on the other staff of a piano and leaves it in its voice, with its beam, tuplet and slurs; a range
  as `L/b3-b4` does it for a passage. MusicXML import keeps such voices whole. It cut them in two, with hidden rests in the gaps, lost
  the beams across the staves and rounded some tuplets. An earlier version reports a project with such notes as damaged; the file is intact.
- `size` takes an address with an offset, such as `size b1.2+1/8 small`.
- MusicXML import reads more files as they are meant, and says so where it has to choose:
  - Gaps that a file leaves in the first voice are hidden rests. They were printed.
  - Pedals, octave lines and dashed lines that end earlier in the file than they start, on the other staff, or two at a time with
    one number are no longer dropped. A pedal pressed again ends the one before.
  - A staff may have more than four voice numbers in a piece, as long as no bar has more than four voices; notes were lost. Notes
    without a voice that overlap become two voices.
  - A key or a meter after the last note of a bar belongs to the next bar. A key inside a bar goes to a bar line, and is reported.
  - An `<offset>` moves a tempo mark but not the tempo, as MusicXML says, except in files of MuseScore, which mean the place.
  - Lengths with a part of a division, notes on a second staff that is not declared, rounded lengths that lead back past the start
    of a bar, and signs between the notes of a chord are read. A note without a length is reported.
  - A tablature staff with the same notes as the staff above it is left out, and the report says so. Every note was played twice.
  - The title and the composer come from the texts of the first page when the file names neither, and the report says so.
  - Verses with names, as *part1verse2* or *chorus*, keep their verse through the piece, and each note of a chord can have its own.
  - *allarg.* with a dashed line is played as *rall.* is.
  - A chord symbol for which the format has no kind, as E7alt, keeps its root and its text; it became N.C. or was dropped.
  - A transposition without its steps, a syllable on a grace note and a grace note that is a rest no longer stop the import or a
    view. A key that is neither major nor minor, and staves that transpose differently, are reported.
- `figured-bass b1.1 6 #` takes an accidental alone, for the third. MusicXML import dropped all the figures at such a place. An
  earlier version reports a project with one as damaged; the file is intact.
- MusicXML export wrote the staff in `<figured-bass>`, where the format has none, and MuseScore did not come to an end on such a
  file. Import read the figures of other programs on the first staff; they now go to the staff of the note that follows.
- After a D.C. or D.S. the bars beyond the jump have their repeats and endings again, and a later jump is played too. They were
  played once to the end of the piece, so that a coda, or the finale after a minuet, lost its repeats. Plain D.C. and D.S. go to
  the coda when there is a To Coda and no Fine.
- Two segni or codas can have names: `jump b9 segno B`, `jump b16 ds B`. Without a name a jump goes to the nearest sign; it went
  to the last one. MusicXML import and export keep the names, and import reads a segno or coda on a bar line, in words, or only
  in the playback of the file, where D.S. had no place to go to.
- `volta b7-b8 1 --text "First time only"` prints words over an ending, and `tie b9.1:C5 from-before` lets the first note of a second
  ending receive the tie from before the repeat, so that it is not struck again. MusicXML import dropped both without a word. An
  earlier version ignores the names and the texts.
- `written-key clarinet Db` writes a part in D flat where it would have C sharp, and `written-key clarinet flats` does so for F# too.
  MusicXML import keeps the key of the file; it used to change it without a word. An earlier version ignores the choice.
- A slur, hairpin or other line written again on the same notes takes the place of the first one: `slide b1.1 b1.2 "gliss."` adds the
  words to the slide that is there. It used to add a second line on top of it. A `gliss` and a `slide` replace each other.
- The key signature of a transposing part no longer stays at concert pitch when the transposed key would have more than seven
  sharps or flats: in F# major a clarinet in B flat reads A flat, not F#. MusicXML import read such keys wrongly too.
- Chord symbols keep their spelling. `chord symbol b1.1 Cmi7`, `CM7`, `C+`, `C7sus`, `C7(b9)` and other common ones are read, held
  as one chord (`Cm7`) and printed as written; `spelling chord b1.1 "mi7"` changes only the print. MusicXML import dropped these
  spellings, and turned a text such as *H7* on an empty chord into N.C. New: `C(b5)`, and `Cno3` for a missing note.
- The view `text` and `describe` name the inversion of a chord symbol, C/E being the first, and MusicXML has it. An altered note
  that the chord does not have, as in `C7b9`, is exported as an added one, as MusicXML asks. An earlier version reports a project
  with a spelling, `(b5)` or `no3` as damaged; the file is intact.
- `slide b1.1 b1.2` draws a straight line between two notes, and `glissando` a wavy one. MIDI and `audio` play both as a chromatic
  run in the last third of the first note. Both can have words along the line, as in `glissando b1.1 b1.2 "gliss."`. MusicXML
  import reads slides from note to note, which it only kept, and the words, which it dropped from glissandos. An earlier version
  reports a project with slides as damaged; the file is intact.
- Accidentals on ornaments: `ornament b3.1 trill flat`, or `ornament b3.1 turn flat sharp` for the notes above and below. They are
  played, printed and described, and MusicXML import, which only kept them, reads them.
- Marks for strings and others: `upbow`, `downbow`, `open`, `stopped`, `snap`, `softacc`, `spicc`, `stress` and `unstress`, in bar text
  and with `mark`, and the dynamics `n`, `pf` and `sfzp`. `place` chooses their side, and spiccato, soft accents, stress and the
  dynamics are heard. MusicXML import only kept these signs as they were. An earlier version reports a project with them as
  damaged; the file is intact.
- `meter b10 4/4 --force` and `key b10 D --force` print a meter or a key that is in force already, and keep it whatever changes
  before it. Without `--force` the sign is left out as before, and the answer names the command. MusicXML import keeps such signs
  of a file, which it dropped.
- `meter` over bars without notes keeps their number, also when notes follow after the next meter change. With notes it lays
  the music out again in as few bars as hold it, as before.
- On a score without notes `meter` changes the bars only up to the next meter change, as it does with notes. It gave the new
  length to all the bars to the end and failed, and it dropped the tempo marks, words and lines after that bar.
- MIDI export no longer stops on a bar of more than 255 beats, which an imported score without a meter can have.
- The MCP server tells an agent the workflow, the bar text and the addresses as it connects, not only to call `guide`.
- Harmonics: `harmonic ADDRESS` writes the small circle, `harmonic ADDRESS artificial` a diamond a fourth above the note, and
  `harm` is a mark in bar text. MIDI and `audio` play artificial string harmonics where they sound, also those of an
  imported score. A diamond alone changes only the note head. MusicXML import reads the sign instead of only keeping it.
- An accidental that the key or the bar already gives can be shown without parentheses: `courtesy ADDRESS plain`, or `F#5!` in
  bar text. MusicXML import dropped these, and put parentheses around those that a file asks to show without them.
- More choices about the look, kept from MusicXML and set by commands: `font` and `frame` for words, `place` for ties, finger
  numbers and tuplets, `tuplet-number` and `tuplet-note`, `position` for rests, `line pedal` (a line, Ped. and a star, or
  both), `point` for a marcato that points down, `notehead none`, and `group ... --short "Str."` for the short name of a group.
- MusicXML export gives the title and the authors a place on the page. MuseScore drew them over one another below the music.
- Humdrum export writes the arranger as `!!!LAR`, not `!!!ARR`, and the subtitle as `!!!OTA`.
- MusicXML import loses fewer slurs. Those that start or end on a rest are kept beside the notes and written back, those of
  notes that are rounded follow them, and grace notes written in another voice than their note are no longer dropped.
- Import no longer gives a score with errors when a tuplet without brackets goes on over a bar line, when a bracket holds a
  dotted note, or when rounded lengths go past the bar by a hair. It also leaves out an ending numbered 0, a tempo at the very end
  and a beam without its notes, which stopped `find`, `remove` or `export`.
- A chord symbol with a degree that is not a number no longer refuses the whole file: the report names the degree.
- Import keeps the clef that a file gives last when it gives two at one place, and the spaces inside titles. It does not report
  a syllable written twice, and says when a D.S. has no segno.
- Commands on a project say when the file is MusicXML or MIDI, and how to import it. They said that it was damaged.
- `render --engine musescore` draws some bars with an installed MuseScore, as `proof` could, without opening a window.
  Both draw the system and page breaks of the score. With Verovio, which fills each line, the answer says how many
  breaks are not drawn.
- The guide explains how to start a new line of music or a new page, also when asked for `system-break`, `line break` or
  `layout`.
- `join` and `merge` leave out a meter, key, tempo or clef that repeats the one in force, and list it under `left_out`.
  `--keep-signs` keeps it. `repair repeated-sign` takes such signs out of a score, only when it is named.
- `remove meter b9`, `remove key b9`, `remove key violin/b9`, `remove clef L/b5`, `remove tempo b9` and
  `remove instrument violin/b3` remove a change of these signs. Before, no command could.
- `key`, `clef`, `tempo`, `change instrument`, `meter` and `delete bars` no longer leave a sign that says what is in force
  already: going back to the earlier key takes the change away. The answer lists such signs under `left_out`. They go at
  the end of the batch, so the order of its commands does not matter.
- `find --kind slur,dyn` finds every kind of element, under the names that `remove` takes, `--value` only those that say
  something, such as `--kind key --value D`. Results give the id to use in the next command, those for notes too.
  Dynamics in words are now of the kind `dyn`, which was `other-dynamics`.
- `remove KIND ADDRESS` takes away every kind of element, under the same names as the rest of Clefcore: signs on a note,
  fingerings, note heads, velocities, ties, colours and the other choices about the look, bar lines, breaks, sounds,
  transpositions, voices, title texts. An id can take the place of the address. The other forms (`unmark`, `off`,
  `auto`, `barline b4 regular`) stay. A refusal says what is true: `remove stacc b1.1` said that none starts there also
  when there was one. Expression words and measure-repeat signs, which come from files, could not be removed at all.
- `repair` has two new corrections: `loose-mark` removes a line without its notes, `double-note` a pitch that a chord
  holds twice.
- A folder given in place of a file is named as such. `import`, `compare` and `apply-structure` reported an internal
  error, also for a file that cannot be read, project commands said that there was no project file, and `export` that it
  could not write in the folder.
- `import` says when the file is a Clefcore project already, whatever its name, and when a compressed file holds no
  score. It named a missing `META-INF/container.xml`.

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
