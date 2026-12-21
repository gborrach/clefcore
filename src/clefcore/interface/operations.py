"""The operations of clefcore, declared once.

Each operation names the function in ops.py that does the work, its parameters with their types
and help, and how they appear on the command line (`clefcore`) and as MCP tool arguments. cli.py and
mcp.py build their parsers, schemas and calls from this table, so the two interfaces cannot
drift apart.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from . import ops


@dataclass(frozen=True)
class Param:
    """One argument of an operation. `arg` is the keyword of the ops function."""
    arg: str
    kind: str = "str"                 # str | int | bool | text (CLI: words or standard input) | commands
    help: str = ""
    default: Any = None
    required: bool = False
    positional: bool = False          # a positional argument of the `clefcore` subcommand
    optional_positional: bool = False  # positional that may be left out
    cli: str = ""                     # the CLI flag or positional name, if not derived from arg
    mcp: str = ""                     # the MCP argument name, if not arg; "-" for CLI only
    short: str = ""                   # e.g. -m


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

    @property
    def tool_name(self) -> str | None:
        if self.tool is None:
            return None
        return self.tool or self.name.replace("-", "_")


MESSAGE = Param("message", help="the version's message", default="", short="-m")
DRY_RUN = Param("dry_run", "bool", "report what would change and change nothing", False)
AT = Param("version", "int", "an earlier version", cli="--at")

OPERATIONS: tuple[Operation, ...] = (
    Operation("guide", "workflow and syntax for agents", ops.guide, project=False,
              tool_summary="Workflow and syntax: cleftext bar text, addresses and edit commands. Read first."),
    Operation("new", "create a project file (.clef) with empty bars", ops.new, (
        Param("path", help="the project to create (.clef)", required=True, positional=True, cli="file"),
        Param("meter", default="4/4"),
        Param("key", help="e.g. C, G, Bb, F#m, Ebm or -3", default="C"),
        Param("bars", "int", default=4),
        Param("parts", help="comma-separated instruments; see `clefcore instruments`", default="piano"),
        Param("pickup", help="length of a pickup bar in whole notes, e.g. 1/4", default=""),
        Param("tempo", help='e.g. "96" or "96 1/4. Andante"', default=""),
        *(Param(f, default="") for f in ("title", "subtitle", "composer", "arranger", "lyricist")),
    ), project=False, author=True, opens="path",
        tool_summary="Create a project file (.clef) with empty bars and make it the session's project."),
    Operation("open", "make an existing project the session's project", ops.info, (
        Param("path", required=True, positional=True),
    ), project=False, opens="path", cli=False, tool_summary="Make an existing .clef project the session's project."),
    Operation("import", "create a project from a MusicXML, MXL or MIDI file (a performance is quantised)", ops.import_file, (
        Param("source", required=True, positional=True),
        Param("path", help="the project to create (.clef)", required=True, positional=True, cli="file"),
        Param("strict", "bool", "refuse files with elements the score cannot hold", False),
        Param("quantize", help="MIDI only: auto (quantise a performance, read notated MIDI as it is), off, "
                               "or the grid of a performance as a note value: 1/8, 1/16, 1/32", default="auto"),
    ), project=False, author=True, opens="path",
        tool_summary="Create a project from a MusicXML, MXL or MIDI file (notated, or a performance, which is "
                     "quantised) and make it the session's project; the report lists what this version does not "
                     "represent."),
    Operation("info", "parts, bars, meters, keys and tempos", ops.info),
    Operation("show", "print bars as cleftext (the format `write` reads)", ops.show_text, (
        Param("bars", help="e.g. b5 or b5-b8", default="", positional=True, optional_positional=True),
        Param("part", default=""),
        Param("ids", "bool", default=False),
        Param("marks", "bool", "also list dynamics, text, slurs, hairpins and pedal", False),
        AT,
        Param("concert", "bool", "show sounding pitch (for reading; write takes written pitch)", False),
    ), tool_summary="Bars as cleftext, one line per bar; marks lists dynamics, slurs, hairpins, pedal and text."),
    Operation("describe", "the score in full sentences, one paragraph a bar, for screen readers", ops.describe, (
        Param("bars", help="e.g. b5 or b5-b8", default="", positional=True, optional_positional=True),
        Param("part", default=""), AT,
        Param("concert", "bool", "sounding pitch instead of written pitch", False),
    ), tool_summary="The score in full sentences (notes, values, beats, dynamics, slurs, lyrics, repeats), for "
                    "screen readers and spoken review."),
    Operation("write", "replace voices in bars with cleftext lines (one bar per line)", ops.write, (
        Param("text", "text", "bar lines, or - (or nothing) to read standard input", required=True, positional=True),
        Param("fill", "bool", "fill gaps with rests", False), DRY_RUN, MESSAGE,
    ), author=True, tool_summary="Replace voices in bars with cleftext lines, one bar per line (all or nothing)."),
    Operation("append", "continue a voice; notes are split and tied across bar lines, bars are added", ops.append, (
        Param("lane", help="e.g. R1, L1, 11, violin.11", required=True, positional=True),
        Param("text", "text", "items without beats, e.g. 'C4 1/4; D4 1/8; E4 1/8'", required=True, positional=True),
        Param("start", help="start at an address, over rests, e.g. b5.3", default="", cli="--from"),
        DRY_RUN, MESSAGE,
    ), author=True, tool_summary="Continue a voice with items without beats; ties across bar lines and adds bars."),
    Operation("edit", "apply edit commands as one atomic batch", ops.edit, (
        Param("commands", "commands", "commands, or - (or nothing) to read one per line from standard input",
              required=True, positional=True),
        DRY_RUN, MESSAGE,
    ), author=True, extra={"command_file": True},
        tool_summary="Apply edit commands as one batch, all or nothing (syntax in guide)."),
    Operation("unfold", "write the repeats, voltas and jumps out in the order they are played", ops.unfold, (
        DRY_RUN, MESSAGE,
    ), author=True,
        tool_summary="Write the repeats, voltas, D.C. and D.S. out in the order they are played, as a new "
                     "version; bars are numbered from 1 as played."),
    Operation("performance", "store a performance (MIDI) in the project, show it, or remove it with --clear",
              ops.performance, (
                  Param("source", help="the MIDI or match file; leave out to show the stored one", default="",
                        positional=True, optional_positional=True, cli="performance"),
                  Param("clear", "bool", "remove the stored performance", False),
              ), tool_summary="Store a performance (MIDI) in the project for align and fit, show it (no file) or "
                              "remove it (clear)."),
    Operation("align", "align a performance (MIDI; default: the stored one) with the score: notes paired, missing "
              "and extra, bar by bar, with tempo (the [align] extra)", ops.align, (
                  Param("performance", help="a MIDI or match file; leave out to use the stored performance",
                        default="", positional=True, optional_positional=True),
                  Param("parts", help="part ids separated by commas (default all)", default=""), AT,
                  Param("match", help="also write the alignment as a match file (the [match] extra)", default=""),
                  Param("unfold", "bool", "play the repeats, voltas and jumps out first (bars numbered as played)", False),
              ), tool_summary="Align a played performance (MIDI, or the stored one) with the score: missing and "
                              "extra notes and tempo, bar by bar."),
    Operation("fit", "how well each bar's written rhythm explains the performance (default: the stored one); "
              "1.0 is exact at a steady tempo (the [align] extra)", ops.fit, (
                  Param("performance", help="a MIDI file; leave out to use the stored performance", default="",
                        positional=True, optional_positional=True),
                  Param("parts", help="part ids separated by commas (default all)", default=""), AT,
                  Param("unfold", "bool", "play the repeats, voltas and jumps out first (bars numbered as played)", False),
              ), tool_summary="Per-bar fit of the written rhythm to the performance (1.0 exact): finds bars whose "
                              "rhythm is written wrong."),
    Operation("reference", "store a reference in the project (MusicXML, MXL, notated MIDI or a .clef project), "
              "show it, or remove it with --clear", ops.reference, (
                  Param("source", help="the reference file; leave out to show the stored one", default="",
                        positional=True, optional_positional=True, cli="reference"),
                  Param("clear", "bool", "remove the stored reference", False),
              ), tool_summary="Store a reference file in the project for compare and apply_structure, show it "
                              "(no file) or remove it (clear)."),
    Operation("compare", "differences from a reference (MusicXML, MXL, notated MIDI or a .clef project; "
              "default: the stored reference)", ops.compare, (
        Param("reference", help="a file; leave out to use the reference stored in the project", default="",
              positional=True, optional_positional=True), AT,
    ), tool_summary="Differences from a reference file (MusicXML, MXL, notated MIDI or .clef), or from the stored "
                    "reference, bar by bar."),
    Operation("apply-structure", "copy keys, meters, tempo and rehearsal marks, repeats, voltas, jumps and part "
              "groups from a reference with the same bars (default: the stored reference)", ops.apply_structure, (
                  Param("reference", help="a file; leave out to use the reference stored in the project", default="",
                        positional=True, optional_positional=True), DRY_RUN,
              ), author=True),
    Operation("check", "validate the score", ops.check),
    Operation("repair", "preview or apply targeted repairs for score diagnostics", ops.repair, (
        Param("codes", help="repairs to make, separated by commas: open-tie, empty-voice, overlap, overlapping-mark "
                            "(default: every repairable diagnostic)", default="", positional=True,
              optional_positional=True),
        DRY_RUN, MESSAGE,
    ), author=True,
        tool_summary="Preview or apply targeted repairs for score diagnostics (empty voices, open ties, "
                     "overlapping events or hairpins): each repair names the problem and the proposed change, and only the "
                     "selected ones are made."),
    Operation("render", "draw bars as SVG or PNG with Verovio (the [render] extra); in SVG note heads keep their ids",
              ops.render, (
        Param("out", help="output file ending in .svg or .png; several pages become NAME-1.svg, NAME-2.svg...",
              required=True, positional=True, mcp="output"),
        Param("bars", help="a range, e.g. b1-b8 (at most 64 bars; default all)", default=""),
        Param("parts", help="part ids separated by commas (default all)", default=""), AT,
    ), tool_summary="Draw bars as SVG or PNG (Verovio) to look at what was written; in SVG note heads keep their ids."),
    Operation("proof", "the whole score as A4 pages: one PDF, or one PNG or SVG a page (the [render] extra)", ops.proof, (
        Param("out", help="output file ending in .pdf, .png or .svg; PNG and SVG pages become NAME-1.png, NAME-2.png...",
              required=True, positional=True, mcp="output"),
        Param("parts", help="part ids separated by commas (default all)", default=""), AT,
        Param("engine", help="verovio (default, the [render] extra) or musescore (an installed MuseScore 4)",
              default="verovio"),
    ), tool_summary="The whole score as A4 pages (PDF, or PNG or SVG pages), to read what was written; "
                    "engine musescore uses an installed MuseScore."),
    Operation("export", "export the score or some of its parts; formats: musicxml, mxl, midi, kern, cleft, mei "
              "(by extension or --format)", ops.export, (
        Param("out", help="output path, e.g. score.musicxml", required=True, positional=True, mcp="output"),
        Param("fmt", default="", cli="--format", mcp="format"),
        Param("parts", help="part ids separated by commas: export only these parts (default all)", default=""),
        Param("each", "bool", "one file a part (the named ones, or all), named OUT-PARTID.EXT", False),
        Param("unfold", "bool", "write the repeats, voltas and jumps out as they are played (MIDI does by default)",
              False),
        Param("as_written", "bool", "MIDI: the music once, as written, without playing the repeats", False),
        Param("bars", help="a bar range like 5-8: export only those bars as an excerpt (default the whole score)",
              default=""),
        Param("ties", "bool", "with --bars: keep ties across the excerpt's edges open instead of cutting them",
              False),
    )),
    Operation("log", "list versions, newest first", ops.log, (
        Param("limit", "int", "0 lists every version", 20),
    )),
    Operation("diff", "bars and marks that differ between versions a and b (default: current)", ops.diff, (
        Param("a", "int", required=True, positional=True),
        Param("b", "int", positional=True, optional_positional=True),
    )),
    Operation("restore", "make an earlier version current (as a new version)", ops.restore, (
        Param("n", help="a version number or a tag", required=True, positional=True, mcp="version"),
    ), author=True),
    Operation("undo", "go back one step (as a new version); repeat to go further back", ops.undo, author=True),
    Operation("redo", "go forward again after undo", ops.redo, author=True),
    Operation("merge", "merge two descendants of one score bar by bar, reporting conflicts", ops.merge, (
        Param("base", help="the common ancestor project (.clef)", required=True, positional=True),
        Param("a", help="the first descendant (.clef)", required=True, positional=True),
        Param("b", help="the second descendant (.clef)", required=True, positional=True),
        Param("output", help="write the merged score to a new project (.clef)", default="", cli="--output",
              mcp="output"),
        DRY_RUN,
        Param("strict", "bool", "refuse to write when any bar conflicts", False),
        MESSAGE,
    ), project=False, author=True,
        tool_summary="Merge two descendants of one score bar by bar: a bar one side changed "
                     "takes that side, a bar both changed differently is a conflict left at the base."),
    Operation("invert", "undo a batch from the scores: apply the inverse of the changes since a version",
              ops.invert, (
        Param("to", "int", help="the version to revert to", required=True, positional=True, mcp="version"),
        Param("output", help="write the reverted score to a fresh project (.clef) instead of this one",
              default="", cli="--output", mcp="output"),
        DRY_RUN, MESSAGE,
    ), author=True, tool_summary="Undo a batch from the scores alone: apply the inverse of the changes since "
                                 "a version, as a new version or to a fresh project."),
    Operation("join", "join two independent scores end to end, the second following the first", ops.join, (
        Param("a", help="the first score (.clef)", required=True, positional=True),
        Param("b", help="the second score (.clef), following the first", required=True, positional=True),
        Param("output", help="write the joined score to a new project (.clef)", default="", cli="--output",
              mcp="output"),
        DRY_RUN, MESSAGE,
    ), project=False, author=True,
        tool_summary="Join two independent scores end to end: the second follows the first as one piece. "
                     "Reports the part mapping, join location and key/meter/tempo changes, and writes only "
                     "when the join is valid."),
    Operation("overlay", "overlay two independent scores as separate parts on one shared timeline", ops.overlay, (
        Param("a", help="the first score (.clef)", required=True, positional=True),
        Param("b", help="the second score (.clef), played together with the first", required=True,
              positional=True),
        Param("output", help="write the ensemble to a new project (.clef)", default="", cli="--output",
              mcp="output"),
        Param("align", help="how to line the scores up: downbeat (first downbeats together) or bar "
                            "(first bars together)", default="downbeat"),
        DRY_RUN, MESSAGE,
    ), project=False, author=True,
        tool_summary="Overlay two independent scores as separate parts on one shared timeline: an ensemble. "
                     "Keeps each instrument distinct, lines the first downbeats up, flags conflicting tempo, "
                     "meter or repeat instructions, and writes only when the overlay is valid."),
    Operation("find", 'find notes: a pattern such as "C5 1/4; D5 1/4" (a pitch without octave matches every '
              "octave), pitch, mark, lyrics, range violations, text, BPM or tempo labels", ops.find, (
                  Param("pattern", default="", positional=True, optional_positional=True),
                  Param("pitch", default=""), Param("mark", default=""), Param("lyrics", default=""),
                  Param("out_of_range", "bool", default=False),
                  Param("text", help="words, textual dynamics, rehearsal marks or tempo labels", default=""),
                  Param("bpm", help="exact written metronome value, e.g. 96 or 72.5", default=""),
                  Param("tempo", help="words in a tempo label, e.g. Allegro con brio", default=""),
                  Param("where", help="a range, e.g. violin/b1-b8", default="", cli="--in", mcp="range"),
              )),
    Operation("summary", "range, note counts, empty bars and dynamics per part", ops.summary, (
        Param("part", default="", positional=True, optional_positional=True),
    )),
    Operation("tag", "name a version (default: the current one)", ops.tag, (
        Param("name", required=True, positional=True),
        Param("version", "int", positional=True, optional_positional=True, cli="n"),
    )),
    Operation("blame", "the last version that changed each bar", ops.blame, (
        Param("bars", default="", positional=True, optional_positional=True),
    )),
    Operation("compact", "merge old versions; keeps version 0, tagged versions and the last N", ops.compact, (
        Param("keep_last", "int", default=20),
    )),
    Operation("upgrade", "rewrite the history of an older project in clefcore/2, keeping every version", ops.upgrade,
              tool=None),
    Operation("flatten", "write a new project with the current score as version 0, without the history",
              ops.flatten, (Param("out", required=True, positional=True),), author=True, tool=None),
    Operation("instruments", "list instrument names for --parts and `add instrument`", ops.instruments,
              project=False, tool_summary="Instrument names for parts."),
)

BY_NAME = {op.name: op for op in OPERATIONS}
BY_TOOL = {op.tool_name: op for op in OPERATIONS if op.tool_name}


def call(op: Operation, path: str | None, values: dict, author: str) -> dict:
    """Run an operation with values keyed by Param.arg (missing ones take their defaults)."""
    kwargs = {p.arg: values.get(p.arg, p.default) for p in op.params}
    if op.author:
        kwargs["author"] = author
    if op.project:
        return op.fn(path, **kwargs)
    return op.fn(**kwargs)
