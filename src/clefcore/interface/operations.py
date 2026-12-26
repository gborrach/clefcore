"""The operations of clefcore, declared once.

Each operation names the function in ops.py that does the work, its parameters with their types
and help, and how they appear on the command line (`clefcore`) and as MCP tool arguments. cli.py and
mcp.py build their parsers, schemas and calls from this table, so the two interfaces cannot
drift apart.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Callable

from . import ops
from ..collector import paused
from ..score.model import PRINTED_META


@dataclass(frozen=True)
class Param:
    """One argument of an operation. `arg` is its name everywhere: in Python, over MCP, on the command line and in ops.py."""
    arg: str
    kind: str = "str"                 # str | int | number | bool | text (CLI: words or standard input) | commands | ranges (CLI: words) | paths
    help: str = ""
    default: Any = None
    required: bool = False
    positional: bool = False          # a positional argument of the `clefcore` subcommand
    optional_positional: bool = False  # positional that may be left out
    cli: str = ""                     # the flag or the name of the positional argument on the command line, where another one reads better
    short: str = ""                   # e.g. -m
    values: tuple[str, ...] = ()      # the accepted values, when they are a fixed list
    mcp_help: str = ""                # the help over MCP, where it differs
    file: bool = False                # the name of a file, or names of files, that the operation reads or writes

    @property
    def description(self) -> str:
        """The help with the accepted values and the default."""
        return self.describe(self.help)

    def describe(self, text: str) -> str:
        if self.values:
            text += f"; one of: {', '.join(self.values)}"
        if self.default not in (None, "", False):
            text += f" (default {self.default})"
        return text


@dataclass(frozen=True)
class Operation:
    name: str                         # the `clefcore` subcommand
    summary: str
    fn: Callable[..., dict]
    params: tuple[Param, ...] = ()
    project: bool = True              # works on the project: CLI `file`, MCP the session's project
    author: bool = False              # records an author
    tool: str | None = ""             # MCP tool name ("" = same as name with _ for -, None = CLI only)
    tool_summary: str = ""            # MCP description, if not the summary
    opens: str = ""                   # the argument naming a project this operation creates or opens
    cli: bool = True                  # offered by `clefcore`
    extra: dict = field(default_factory=dict)
    examples: tuple[str, ...] = ()    # complete command lines
    effect: str = "adds"              # reads, adds (a version or a new file) or replaces (a file or stored data)

    @property
    def tool_name(self) -> str | None:
        if self.tool is None:
            return None
        return self.tool or self.name.replace("-", "_")


MESSAGE = Param("message", help="the version's message", default="", short="-m")
KEEP_SIGNS = Param("keep_signs", "bool", "keep a meter, key, tempo or clef that says what is in force already", False)
DRY_RUN = Param("dry_run", "bool", "report what would change and change nothing", False)
AT = Param("version", "int", "an earlier version (default: the current one)", cli="--at")
COMPARED = Param("kind", help="what to look at: notes (with bars, meters and keys), notation (also signs and texts), playback (also programs, velocities "
                 "and tempos), graphics (also stems, sides and breaks) or all, or several joined by commas", default="notation")
EXIT_CODE_HELP = "exit with 7 when there are differences, for scripts"
DIFF = Param("diff", "bool", "say what changed, before and after; the same as `clefcore diff`", False)
ONLY = (Param("only_bars", help="the bars that may change, e.g. b5-b8; refuse everything if another would change", default=""),
        Param("only_parts", help="the parts that may change, e.g. violin,cello; refuse everything if another would change", default=""))
PARTS = Param("parts", help="part ids separated by commas (default all)", default="")
ENGINE = Param("engine", help="the program that draws; verovio needs the [render] extra; musescore needs an installed MuseScore 4, runs it without "
               "a window and draws the system and page breaks", default="verovio", values=("verovio", "musescore"))
STAFF_SIZE = Param("staff_size", "number", "the height of a staff in millimetres, from 4 to 9.5; a smaller one puts more bars on a line (default: about 7)")
PART = Param("part", help="one part id, as listed by info (default all)", default="")
FILE_HELP = "the project (.clef)"
AUTHOR_HELP = "who makes the change (default: $CLEFCORE_AUTHOR, or user)"
COMMAND_FILE_HELP = "read commands from a file, one per line"
JSON_HELP = "print the result as JSON (schema clefcore-answer/1)"

OPERATIONS: tuple[Operation, ...] = (
    Operation("guide", "workflow and syntax for agents, or one command or topic", ops.guide, (
        Param("topic", help="a command, an edit command, a topic or a word for what you want, e.g. export, slur, bar-text or "
                            "staccato (default: the whole guide)", default="", positional=True, optional_positional=True),
        Param("list", "bool", "list every topic and command, one line each", False),
    ), project=False, examples=("clefcore guide --list", "clefcore guide slur", "clefcore guide export --json"),
        tool_summary="Look up a command, an option or a value. topic takes a name (slur, export, bar-text) or any English "
                     "word for what you want (staccato, hairpin, first ending) and answers with the syntax, options, "
                     "accepted values and examples, or with the few entries that speak of it. list names every entry in "
                     "one line each; with neither, the whole guide, which is long."),
    Operation("new", "create a project file (.clef) with empty bars", ops.new, (
        Param("path", file=True, help="the project to create (.clef)", required=True, positional=True, cli="file"),
        Param("meter", help="e.g. 3/4, 6/8, C or 3+2/8; free for music without a meter", default="4/4"),
        Param("key", help="e.g. C, G, Bb, F#m, Ebm or -3", default="C"),
        Param("bars", "int", "number of empty bars", 4),
        Param("parts", help="instruments separated by commas; `clefcore instruments` lists them", default="piano"),
        Param("pickup", help="length of a pickup bar in whole notes, e.g. 1/4", default=""),
        Param("tempo", help='e.g. "96" or "96 1/4. Andante"', default=""),
        *(Param(f, help=f"the {f} printed on the score", default="")
          for f in PRINTED_META),
    ), project=False, author=True, opens="path",
        tool_summary="Create a project file (.clef) with empty bars and make it the session's project."),
    Operation("open", "make an existing project the session's project", ops.info, (
        Param("path", file=True, help="the project to open (.clef)", required=True, positional=True),
    ), project=False, opens="path", cli=False, tool_summary="Make an existing .clef project the session's project.",
        extra={"on_command_line": "every command names the project, as in `clefcore info FILE`"}),
    Operation("import", "create a project from a MusicXML, MXL or MIDI file (a performance is quantised)", ops.import_file, (
        Param("source", file=True, help="the file to import: MusicXML, MXL, MIDI or .cleft; ABC, kern and MEI with the [import] extra; "
                             "PDF or an image with Audiveris", required=True, positional=True),
        Param("path", file=True, help="the project to create (.clef)", required=True, positional=True, cli="file"),
        Param("strict", "bool", "refuse files with elements the score cannot hold", False),
        Param("quantize", help="for MIDI: auto, off, or the grid of a performance as a note value, 1/8, 1/16 or 1/32 (auto "
                               "quantises a performance and reads notated MIDI as it is)", default="auto"),
    ), project=False, author=True, opens="path",
        tool_summary="Create a project from a MusicXML, MXL or MIDI file and make it the project of the session. The report lists what the score cannot hold."),
    Operation("info", "parts, bars, meters, keys and tempos", ops.info),
    Operation("show", "print bars as text, a line for each voice (the format `write` reads)", ops.show_text, (
        Param("bars", "ranges", "e.g. b5, b5-b8 or b4,b6,b9-b10", default="", positional=True, optional_positional=True),
        PART,
        Param("ids", "bool", "add the ids of notes and rests (leave them out of text for write)", False),
        Param("marks", "bool", "also list the dynamics, text, slurs, hairpins and pedal of the bars", False),
        AT,
        Param("concert", "bool", "show sounding pitch (for reading; write takes written pitch)", False),
        Param("long", "bool", "a line for each bar, with the beat and the length of every item", False),
    ), tool_summary="Bars as text, a line for each voice: `R1 b5: C5/4 D5/8 E5 | G5/1`. `long` writes every beat; `marks` lists dynamics, slurs, hairpins, pedal and text."),
    Operation("describe", "the score in full sentences, one paragraph a bar, for screen readers", ops.describe, (
        Param("bars", help="e.g. b5 or b5-b8", default="", positional=True, optional_positional=True),
        PART, AT,
        Param("concert", "bool", "sounding pitch instead of written pitch", False),
    ), tool_summary="The score in full sentences, for screen readers."),
    Operation("view", "the score's information by kind, as JSON: notation (what is written), graphics (what is seen), playback (what is heard)", ops.view, (
        Param("kind", help="notation, graphics or playback, or several joined by commas; note ids are the same in each",
              required=True, positional=True),
        Param("bars", help="e.g. b5 or b5-b8", default="", positional=True, optional_positional=True),
        PART, AT,
        Param("as_written", "bool", "playback: the music once, as written, without playing the repeats", False),
        Param("without_ornaments", "bool", "playback: leave out grace notes and play ornament signs as plain notes", False),
        Param("without_fermatas", "bool", "playback: do not slow the tempo down under fermatas", False),
        Param("written_pitch", "bool", "notation: the pitches, keys and chord symbols each player reads, not those heard", False),
    ), tool_summary="The score as data, one kind or several: notation (what is written), graphics (what is seen), playback (what is heard, with times in seconds). Note ids are the same in each. Name bars to keep it short."),
    Operation("write", "replace voices in bars, with a line for each voice or for each bar", ops.write, (
        Param("text", "text", "lines of bar text, or - (or nothing) to read standard input", required=True, positional=True,
              mcp_help="a line for each voice, e.g. R1 b1: C5/2 D5 | E5/1; or for each bar, e.g. b1 | R1: 1 C5 1/2; 3 D5 1/2"),
        Param("fill", "bool", "fill gaps with rests", False), DRY_RUN, MESSAGE, DIFF, *ONLY,
    ), author=True, tool_summary="Replace voices in bars, with the text that `show` prints (all or nothing). Lengths, chords, rests and "
                                              "triplets: guide with topic bar-text."),
    Operation("append", "continue a voice; notes are split and tied across bar lines, bars are added", ops.append, (
        Param("lane", help="e.g. R1, L1, 11, violin.11", required=True, positional=True),
        Param("text", "text", "notes one after the other, e.g. 'C4/4 D4/8 E4'", required=True, positional=True),
        Param("start", help="start at an address, over rests, e.g. b5.3", default="", cli="--from"),
        Param("bar", help="go on in this bar and not past it, e.g. b5; the bar after the last is added", default="", cli="--in"),
        DRY_RUN, MESSAGE, DIFF, *ONLY,
    ), author=True, tool_summary="Continue a voice with notes one after the other; ties across bar lines and adds bars. `bar` completes one bar. "
                     "The answer says where the next note goes."),
    Operation("edit", "apply edit commands as one atomic batch", ops.edit, (
        Param("commands", "commands", "commands, or - (or nothing) to read one per line from standard input",
              required=True, positional=True, mcp_help="edit commands, one per item, e.g. slur R1/b1.1 b2.1"),
        DRY_RUN, MESSAGE, DIFF, *ONLY,
    ), author=True, extra={"command_file": True},
        tool_summary="Apply edit commands as one batch, all or nothing. To find a command, call guide with a word for what you "
                     "want as topic, e.g. staccato."),
    Operation("unfold", "write the repeats, voltas and jumps out in the order they are played", ops.unfold, (
        DRY_RUN, MESSAGE,
    ), author=True,
        tool_summary="Write the repeats, voltas, D.C. and D.S. out in the order they are played, as a new "
                     "version; bars are numbered from 1 as played."),
    Operation("performance", "store a performance (MIDI) in the project, show it, or remove it with --clear",
              ops.performance, (
                  Param("source", file=True, help="the MIDI or match file; leave out to show the stored one", default="",
                        positional=True, optional_positional=True),
                  Param("clear", "bool", "remove the stored performance", False),
              ), tool_summary="Store a performance (MIDI) in the project for align and fit, show it (no file) or "
                              "remove it (clear)."),
    Operation("align", "align a performance (MIDI; default: the stored one) with the score: notes paired, missing "
              "and extra, bar by bar, with tempo (the [align] extra)", ops.align, (
                  Param("performance", file=True, help="a MIDI or match file; leave out to use the stored performance",
                        default="", positional=True, optional_positional=True),
                  PARTS, AT,
                  Param("match", file=True, help="also write the alignment as a match file (the [match] extra)", default=""),
                  Param("unfold", "bool", "play the repeats, voltas and jumps out first (bars numbered as played)", False),
              ), tool_summary="Compare a played performance with the score: missing notes, extra notes and tempo, bar by bar."),
    Operation("fit", "how well each bar's written rhythm explains the performance (default: the stored one); "
              "1.0 is exact at a steady tempo (the [align] extra)", ops.fit, (
                  Param("performance", file=True, help="a MIDI file; leave out to use the stored performance", default="",
                        positional=True, optional_positional=True),
                  PARTS, AT,
                  Param("unfold", "bool", "play the repeats, voltas and jumps out first (bars numbered as played)", False),
              ), tool_summary="Per-bar fit of the written rhythm to the performance (1.0 exact): finds bars whose "
                              "rhythm is written wrong."),
    Operation("reference", "store a reference in the project (MusicXML, MXL, notated MIDI or a .clef project), "
              "show it, or remove it with --clear", ops.reference, (
                  Param("source", file=True, help="the reference file; leave out to show the stored one", default="",
                        positional=True, optional_positional=True),
                  Param("clear", "bool", "remove the stored reference", False),
              ), tool_summary="Store a reference file in the project for compare and apply_structure, show it "
                              "(no file) or remove it (clear)."),
    Operation("compare", "what is missing or extra against a reference (MusicXML, MXL, notated MIDI, .cleft or a .clef project; "
              "default: the stored reference); the score can be such a file as well", ops.compare, (
        Param("reference", file=True, help="a file to use in place of the stored one; leave out to use the reference stored in the project", default="",
              positional=True, optional_positional=True), AT,
        COMPARED,
    ), tool_summary="What is missing or extra against a reference file (MusicXML, MXL, notated MIDI, .cleft or .clef), or against the stored "
                    "reference, bar by bar: notes, signs and texts, and with `kind` how it looks or sounds. `diff` compares two versions of the project.",
        extra={"file_help": "the score: a project (.clef), or a file that `import` reads", "exit_code": True}),
    Operation("compare-files", "what is missing or extra in a score against a reference, both files of any kind that `import` reads or .clef projects",
              ops.compare_files, (
        Param("score", file=True, help="the score: MusicXML, MXL, notated MIDI, .cleft or .clef", required=True, positional=True),
        Param("reference", file=True, help="the file to compare it with", required=True, positional=True),
        COMPARED,
    ), project=False, cli=False, tool_summary="`compare` for two files, without a project: what is missing or extra in the score against "
                                              "the reference. Nothing is written.",
        extra={"on_command_line": "`clefcore compare SCORE REFERENCE` takes two files as well"}),
    Operation("apply-structure", "copy keys, meters, tempo and rehearsal marks, repeats, voltas, jumps and part "
              "groups from a reference with the same bars (default: the stored reference)", ops.apply_structure, (
                  Param("reference", file=True, help="a file to use in place of the stored one; leave out to use the reference stored in the project", default="",
                        positional=True, optional_positional=True), DRY_RUN,
              ), author=True),
    Operation("check", "validate the score", ops.check),
    Operation("repair", "preview or apply targeted repairs for score diagnostics", ops.repair, (
        Param("codes", help="repairs to make, separated by commas: open-tie, empty-voice, overlap, overlapping-mark, "
                            "repeat-start, loose-mark, double-note, repeated-sign (default: all but repeated-sign, which an "
                            "edition may print on purpose)", default="", positional=True,
              optional_positional=True),
        DRY_RUN, MESSAGE,
    ), author=True,
        tool_summary="Repair what `check` reports: all that can be repaired, or the kinds in codes. Each repair names the problem and "
                     "the change; with dry_run nothing is changed."),
    Operation("render", "draw bars as SVG or PNG with Verovio (the [render] extra), where note heads keep their ids in SVG, or with MuseScore",
              ops.render, (
        Param("output", file=True, help="output file ending in .svg or .png; several pages become NAME-1.svg, NAME-2.svg...",
              required=True, positional=True),
        Param("bars", help="a range, e.g. b1-b8 (at most 64 bars; default all)", default=""),
        PARTS, AT, ENGINE, STAFF_SIZE,
    ), tool_summary="Draw bars as SVG or PNG, to look at what was written."),
    Operation("proof", "the whole score as A4 pages: one PDF, or one PNG or SVG a page, with Verovio (the [render] extra) or MuseScore", ops.proof, (
        Param("output", file=True, help="output file ending in .pdf, .png or .svg; PNG and SVG pages become NAME-1.png, NAME-2.png...",
              required=True, positional=True),
        PARTS, AT,
        ENGINE, STAFF_SIZE,
    ), tool_summary="Draw the whole score as A4 pages: PDF, PNG or SVG."),
    Operation("export", "export the score or some of its parts; formats: musicxml, mxl, midi, kern, cleft, mei "
              "(by extension or --format)", ops.export, (
        Param("output", file=True, help="output path, e.g. score.musicxml", required=True, positional=True),
        Param("format", help="the format, when the extension does not name it", default="",
              values=("musicxml", "mxl", "midi", "kern", "cleft", "mei")),
        Param("parts", help="part ids separated by commas: export only these parts (default all)", default=""),
        Param("each", "bool", "one file a part (the named ones, or all), named OUTPUT-PARTID.EXT", False),
        Param("unfold", "bool", "write the repeats, voltas and jumps out as they are played (MIDI does by default)",
              False),
        Param("as_written", "bool", "MIDI: the music once, as written, without playing the repeats", False),
        Param("without_ornaments", "bool", "MIDI: leave out grace notes and play ornament signs as plain notes", False),
        Param("without_fermatas", "bool", "MIDI: do not slow the tempo down under fermatas", False),
        Param("bars", help="a bar range like 5-8: export only those bars, which keep their numbers (default the whole score)",
              default=""),
        Param("ties", "bool", "with --bars: keep ties across the excerpt's edges open instead of cutting them",
              False),
    )),
    Operation("log", "list versions, newest first", ops.log, (
        Param("limit", "int", "how many versions; 0 lists all", 20),
    )),
    Operation("diff", "bars and marks that differ between versions a and b (default: current)", ops.diff, (
        Param("a", "int", "the earlier version", required=True, positional=True),
        Param("b", "int", "the later version (default: the current one)", positional=True, optional_positional=True),
        replace(COMPARED, default="all"),
    ), extra={"exit_code": True}),
    Operation("restore", "make an earlier version current (as a new version)", ops.restore, (
        Param("version", "version", "a version number or a tag", required=True, positional=True),
    ), author=True),
    Operation("undo", "go back one step (as a new version); repeat to go further back", ops.undo, author=True),
    Operation("redo", "go forward again after undo", ops.redo, author=True),
    Operation("merge", "merge two descendants of one score bar by bar, reporting conflicts", ops.merge, (
        Param("base", file=True, help="the common ancestor project (.clef)", required=True, positional=True),
        Param("a", file=True, help="the first descendant (.clef)", required=True, positional=True),
        Param("b", file=True, help="the second descendant (.clef)", required=True, positional=True),
        Param("output", file=True, help="write the merged score to a new project (.clef)", default=""),
        DRY_RUN,
        Param("strict", "bool", "refuse to write when any bar conflicts", False),
        KEEP_SIGNS, MESSAGE,
    ), project=False, author=True,
        tool_summary="Merge two descendants of one score bar by bar. A bar that both changed differently is a conflict and stays as in the base."),
    Operation("revert", "undo every change made after a version, here or in another project",
              ops.revert, (
        Param("version", "int", help="the version to go back to; the changes after it are undone", required=True, positional=True),
        Param("output", file=True, help="write the reverted score to a fresh project (.clef) instead of this one",
              default=""),
        DRY_RUN, MESSAGE,
    ), author=True, tool_summary="Undo a batch from the scores alone: apply the inverse of the changes since "
                                 "a version, as a new version or to a fresh project."),
    Operation("join", "join independent scores end to end, each following the one before", ops.join, (
        Param("a", file=True, help="the first score (.clef)", required=True, positional=True),
        Param("b", file=True, help="the second score (.clef), following the first", required=True, positional=True),
        Param("more", "paths", file=True, help="more scores (.clef), in their order", positional=True, optional_positional=True),
        Param("output", file=True, help="write the joined score to a new project (.clef)", default=""),
        DRY_RUN, KEEP_SIGNS, MESSAGE,
    ), project=False, author=True,
        tool_summary="Join two scores or more end to end, as one piece, in one call. Reports how the parts were matched and where key, meter and tempo "
                     "change, and writes only when the join is valid."),
    Operation("overlay", "overlay two independent scores as separate parts on one shared timeline", ops.overlay, (
        Param("a", file=True, help="the first score (.clef)", required=True, positional=True),
        Param("b", file=True, help="the second score (.clef), played together with the first", required=True,
              positional=True),
        Param("output", file=True, help="write the ensemble to a new project (.clef)", default=""),
        Param("align", help="line up the first downbeats, or the first bars", default="downbeat",
              values=("downbeat", "bar")),
        DRY_RUN, MESSAGE,
    ), project=False, author=True,
        tool_summary="Put two scores together to be played at the same time, each with its own parts. Reports tempos, meters and "
                     "repeats that disagree, and writes only when the overlay is valid."),
    Operation("find", 'find any element: every kind by its name, such as slur, dyn or key, or notes by a pattern such as '
              '"C5 1/4; D5 1/4" (a pitch without octave matches every octave), pitch, mark, lyrics, range violations, '
              "text, BPM or tempo labels", ops.find, (
                  Param("pattern", help='notes in order, e.g. "C5 1/4; D5 1/4"; octaves may be left out',
                        default="", positional=True, optional_positional=True),
                  Param("kind", help="kinds of element separated by commas, e.g. slur,dyn, or all; the names that "
                                     "`remove` takes, which `guide remove` lists", default=""),
                  Param("value", help="with kind: only those that say this, e.g. p for a dynamic or D for a key", default=""),
                  Param("pitch", help="a pitch with or without its octave, e.g. F#5 or F#", default=""),
                  Param("mark", help="a mark on a note, e.g. stacc or trill; `guide mark` lists them", default=""),
                  Param("lyrics", help="sung words or part of them", default=""),
                  Param("out_of_range", "bool", "notes outside the instrument's range", False),
                  Param("text", help="words, textual dynamics, rehearsal marks or tempo labels", default=""),
                  Param("bpm", help="exact written metronome value, e.g. 96 or 72.5", default=""),
                  Param("tempo", help="words in a tempo label, e.g. Allegro con brio", default=""),
                  Param("range", help="a range, e.g. violin/b1-b8", default="", cli="--in"),
              )),
    Operation("summary", "range, note counts, empty bars and dynamics per part", ops.summary, (
        Param("part", help="one part id (default all)", default="", positional=True, optional_positional=True),
    )),
    Operation("tag", "name a version (default: the current one)", ops.tag, (
        Param("name", help="the name, usable wherever a version is", required=True, positional=True),
        Param("version", "int", "the version to name (default: the current one)", positional=True,
              optional_positional=True),
    )),
    Operation("blame", "the last version that changed each bar", ops.blame, (
        Param("bars", help="e.g. b5 or b5-b8 (default all)", default="", positional=True, optional_positional=True),
    )),
    Operation("compact", "merge old versions; keeps version 0, tagged versions and the last N", ops.compact, (
        Param("keep_last", "int", "how many recent versions to keep", 20),
    )),
    Operation("upgrade", "rewrite the history of an older project in clefcore/2, keeping every version", ops.upgrade,
              tool=None),
    Operation("flatten", "write a new project with the current score as version 0, without the history",
              ops.flatten, (Param("output", file=True, help="the project to create (.clef)", required=True, positional=True),),
              author=True, tool=None),
    Operation("instruments", "list instrument names for --parts and `add instrument`", ops.instruments,
              project=False, tool_summary="Instrument names for parts."),
)

# a complete command line or two for each operation
EXAMPLES: dict[str, tuple[str, ...]] = {
    "new": ('clefcore new song.clef --parts violin,cello --meter 3/4 --key G --bars 8 --title "Waltz"',),
    "import": ('clefcore import score.musicxml song.clef', 'clefcore import take.mid song.clef --quantize 1/16',),
    "info": ('clefcore info song.clef',),
    "show": ('clefcore show song.clef b5-b8 --marks', 'clefcore show song.clef --part violin --at 3',),
    "describe": ('clefcore describe song.clef b1-b4',),
    "view": ('clefcore view song.clef playback b1-b4', 'clefcore view song.clef notation,graphics b5 --part violin',),
    "write": ("clefcore write song.clef 'R1 b1: C5/4 D5/2' --fill",),
    "append": ("clefcore append song.clef R1 'E5/4 D5' --from b5.1",),
    "edit": ("clefcore edit song.clef 'dyn b1.1 p' 'key b1 D' --dry-run", 'clefcore edit song.clef --file commands.txt',),
    "unfold": ('clefcore unfold song.clef --dry-run',),
    "performance": ('clefcore performance song.clef take.mid',),
    "align": ('clefcore align song.clef take.mid --unfold',),
    "fit": ('clefcore fit song.clef take.mid',),
    "reference": ('clefcore reference song.clef original.musicxml',),
    "compare": ('clefcore compare song.clef original.musicxml', 'clefcore compare corrected.musicxml original.musicxml'),
    "apply-structure": ('clefcore apply-structure song.clef original.musicxml --dry-run',),
    "check": ('clefcore check song.clef',),
    "repair": ('clefcore repair song.clef open-tie,overlap --dry-run',),
    "render": ('clefcore render song.clef bars.png --bars b1-b8',),
    "proof": ('clefcore proof song.clef proof.pdf', 'clefcore proof song.clef proof.pdf --staff-size 5.5'),
    "export": ('clefcore export song.clef song.musicxml', 'clefcore export song.clef song.mid --parts violin --as-written',),
    "log": ('clefcore log song.clef --limit 5',),
    "diff": ('clefcore diff song.clef 3 5', 'clefcore diff song.clef 3 --kind notes'),
    "restore": ('clefcore restore song.clef 3',),
    "undo": ('clefcore undo song.clef',),
    "redo": ('clefcore redo song.clef',),
    "merge": ('clefcore merge base.clef mine.clef yours.clef --output merged.clef',),
    "revert": ('clefcore revert song.clef 3 --dry-run',),
    "join": ('clefcore join first.clef second.clef --output both.clef',
             'clefcore join page-1.clef page-2.clef page-3.clef --output piece.clef'),
    "overlay": ('clefcore overlay violin.clef piano.clef --output duo.clef --align bar',),
    "find": ('clefcore find song.clef "C5 1/4; D5 1/4" --in b1-b8', 'clefcore find song.clef --mark stacc',
             'clefcore find song.clef --kind dyn --value p',),
    "summary": ('clefcore summary song.clef violin',),
    "tag": ('clefcore tag song.clef draft',),
    "blame": ('clefcore blame song.clef b1-b4',),
    "compact": ('clefcore compact song.clef --keep-last 20',),
    "upgrade": ('clefcore upgrade song.clef',),
    "flatten": ('clefcore flatten song.clef clean.clef',),
    "instruments": ('clefcore instruments',),
}

# what an operation does to files, for the hints MCP clients use when they ask for permission
READS = {"guide", "open", "info", "show", "describe", "view", "fit", "compare", "compare-files", "check", "log", "diff", "find", "summary",
         "blame", "instruments"}
REPLACES = {"performance", "reference", "align", "render", "proof", "export", "tag", "compact", "upgrade"}
OPERATIONS = tuple(replace(op, examples=op.examples or EXAMPLES.get(op.name, ()),
                           effect="reads" if op.name in READS else "replaces" if op.name in REPLACES else "adds")
                   for op in OPERATIONS)
# the names of the MCP tools for people, as a client shows them when it asks for permission
TITLES = {"guide": "Look up how to do something", "new": "Create a score", "open": "Open a score", "import": "Import a score", "info": "Read the outline of the score",
          "show": "Read bars", "describe": "Read the score in sentences", "view": "Read the data of the score", "write": "Write bars", "append": "Continue a voice",
          "edit": "Edit the score", "unfold": "Write out the repeats", "performance": "Store or show a performance", "align": "Align a performance",
          "fit": "Rate the rhythm against a performance", "reference": "Store or show a reference", "compare": "Compare with another score",
          "compare_files": "Compare two files", "apply_structure": "Copy the structure of a reference", "check": "Check the score", "repair": "Repair the score",
          "render": "Draw bars", "proof": "Draw all pages", "export": "Export the score", "log": "Read the versions", "diff": "Read what changed between versions",
          "restore": "Go back to a version", "undo": "Undo", "redo": "Redo", "merge": "Merge two scores", "revert": "Undo what came after a version",
          "join": "Join scores end to end", "overlay": "Put two scores together", "find": "Find in the score", "summary": "Read range and note counts",
          "tag": "Name a version", "blame": "Read who changed each bar", "compact": "Merge old versions", "instruments": "Read the names of instruments"}
# the tools that an agent reads at once; `guide` finds the others, and `run_read` or `run_write` calls them
LISTED = ("guide", "new", "open", "import", "info", "show", "find", "write", "append", "edit", "check", "render", "export", "undo")
BY_NAME = {op.name: op for op in OPERATIONS}
BY_TOOL = {op.tool_name: op for op in OPERATIONS if op.tool_name}


def call(op: Operation, path: str | None, values: dict, author: str) -> dict:
    """Run an operation with values keyed by Param.arg (missing ones take their defaults)."""
    kwargs = {p.arg: values.get(p.arg, p.default) for p in op.params}
    if op.author:
        kwargs["author"] = author
    with paused():
        return op.fn(path, **kwargs) if op.project else op.fn(**kwargs)
