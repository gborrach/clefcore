"""Python facade: the same operations as the `clefcore` command and the MCP server,
returning the same JSON-ready dicts (schema clefcore-answer/1, whose fields are in clefcore.answers). Failures raise ops.ClefcoreError.

    from clefcore import Project
    song = Project.new("song.clef", meter="3/4", key="G", bars=8, parts="piano")
    song.write("R1 b1: G4/4 B4 D5\nL1 b1: G2/2.")
    song.edit(["dyn b1.1 p"])
    print(song.show()["text"])
    song.export("song.musicxml")

Without a path the project is in memory, and no file is made:

    song = Project.from_bytes(data)              # MusicXML, MXL, MIDI, .cleft or .clef
    song.edit(["dyn b1.1 p"])
    data = song.to_bytes("musicxml")
"""
from __future__ import annotations

import os
from typing import Union

from . import ops
from .. import answers

File = Union[str, "os.PathLike[str]"]
Score = Union["Project", File, bytes]   # a project, or a file by its path or its content
Place = Union["Project", File]          # where a new project goes: a path, or an empty Project() in memory


def _path(score: Score | None) -> str:
    """A project or a file as the operations take it: its path, or the place in memory that holds it."""
    return score.path if isinstance(score, Project) else ops.place(score)


class Project:
    """A project, in a file or in memory: `Project()` is an empty place in memory. What a method works on can be given by position, every option by its name."""

    def __init__(self, path: File | None = None, author: str = "user") -> None:
        self.path: str = ops.place(path, content_too=False)
        self.author: str = author
        self.imported: answers.ImportAnswer | None = None        # what import said, for a project that `import_file` or `from_bytes` made

    @classmethod
    def new(cls, path: File | None = None, *, meter: str = "4/4", key: str = "C", bars: int = 4, parts: str = "piano", pickup: str = "",
            tempo: str = "", title: str = "", subtitle: str = "", composer: str = "", arranger: str = "", lyricist: str = "",
            poet: str = "", translator: str = "", copyright: str = "", author: str = "user") -> "Project":
        song = cls(path, author)
        ops.new(song.path, meter=meter, key=key, bars=bars, parts=parts, pickup=pickup, tempo=tempo, title=title, subtitle=subtitle,
                composer=composer, arranger=arranger, lyricist=lyricist, poet=poet, translator=translator, copyright=copyright,
                author=author)
        return song

    @classmethod
    def open(cls, path: File, *, author: str = "user") -> "Project":
        ops.info(path)
        return cls(path, author)

    @classmethod
    def import_file(cls, source: File, path: File | None = None, *, strict: bool = False, quantize: str = "auto", author: str = "user") -> "Project":
        song = cls(path, author)
        song.imported = ops.import_file(source, song.path, strict=strict, quantize=quantize, author=author)
        return song

    @classmethod
    def from_bytes(cls, data: bytes, *, strict: bool = False, quantize: str = "auto", author: str = "user") -> "Project":
        """A project in memory from the content of a file: MusicXML, MXL, MIDI, .cleft, or .clef with its history."""
        song = cls(author=author)
        song.path, song.imported = ops.from_bytes(data, strict=strict, quantize=quantize, author=author)
        return song

    def to_bytes(self, format: str = "clef", *, parts: str = "", unfold: bool = False, as_written: bool = False, without_ornaments: bool = False,
                 without_fermatas: bool = False, bars: str = "", ties: bool = False) -> bytes:
        """The content of the file that `export` would write; with `clef`, of the project with its history."""
        return ops.to_bytes(self.path, format, parts=parts, unfold=unfold, as_written=as_written, without_ornaments=without_ornaments,
                            without_fermatas=without_fermatas, bars=bars, ties=ties)

    def save(self, path: File) -> "Project":
        """Write the project with its history to a new file, and return the project in that file. This one stays where it is."""
        ops.save(self.path, path)
        return type(self)(path, self.author)

    @staticmethod
    def merge(base: Score, a: Score, b: Score, *, output: Place = "", dry_run: bool = False, strict: bool = False, keep_signs: bool = False,
              message: str = "", author: str = "user") -> answers.MergeAnswer:
        return ops.merge(_path(base), _path(a), _path(b), output=_path(output), dry_run=dry_run, strict=strict, keep_signs=keep_signs,
                         message=message, author=author)

    @staticmethod
    def compare_files(score: Score, reference: Score, *, kind: str = "notation") -> answers.CompareFilesAnswer:
        return ops.compare_files(_path(score), _path(reference), kind=kind)

    @staticmethod
    def join(a: Score, b: Score, more: list[Score] | None = None, *, output: Place = "", dry_run: bool = False, keep_signs: bool = False, message: str = "",
             author: str = "user") -> answers.JoinAnswer:
        return ops.join(_path(a), _path(b), None if more is None else [_path(x) for x in more], output=_path(output), dry_run=dry_run, keep_signs=keep_signs, message=message, author=author)

    @staticmethod
    def overlay(a: Score, b: Score, *, output: Place = "", align: str = "downbeat", dry_run: bool = False, message: str = "",
                author: str = "user") -> answers.OverlayAnswer:
        return ops.overlay(_path(a), _path(b), output=_path(output), align=align, dry_run=dry_run, message=message, author=author)

    @staticmethod
    def guide(topic: str = "", *, list: bool = False) -> answers.GuideAnswer:
        return ops.guide(topic, list=list)

    @staticmethod
    def instruments() -> answers.InstrumentsAnswer:
        return ops.instruments()

    def info(self) -> answers.InfoAnswer:
        return ops.info(self.path)

    def show(self, bars: str = "", *, part: str = "", ids: bool = False, marks: bool = False, version: int | None = None,
             concert: bool = False, long: bool = False) -> answers.ShowAnswer:
        return ops.show_text(self.path, bars, part=part, ids=ids, marks=marks, version=version, concert=concert, long=long)

    def summary(self, part: str = "") -> answers.SummaryAnswer:
        return ops.summary(self.path, part)

    def find(self, pattern: str = "", *, kind: str = "", value: str = "", pitch: str = "", mark: str = "", lyrics: str = "",
             out_of_range: bool = False, text: str = "", bpm: str | int | float = "", tempo: str = "", range: str = "") -> answers.FindAnswer:
        return ops.find(self.path, pattern, kind=kind, value=value, pitch=pitch, mark=mark, lyrics=lyrics, out_of_range=out_of_range,
                        text=text, bpm=bpm, tempo=tempo, range=range)

    def describe(self, bars: str = "", *, part: str = "", version: int | None = None, concert: bool = False) -> answers.DescribeAnswer:
        return ops.describe(self.path, bars, part=part, version=version, concert=concert)

    def view(self, kind: str, bars: str = "", *, part: str = "", version: int | None = None, as_written: bool = False,
             without_ornaments: bool = False, without_fermatas: bool = False, written_pitch: bool = False) -> answers.ViewAnswer:
        return ops.view(self.path, kind, bars, part=part, version=version, as_written=as_written, without_ornaments=without_ornaments,
                        without_fermatas=without_fermatas, written_pitch=written_pitch)

    def write(self, text: str, *, fill: bool = False, dry_run: bool = False, message: str = "", diff: bool = False,
              only_bars: str = "", only_parts: str = "") -> answers.WriteAnswer:
        return ops.write(self.path, text, fill=fill, dry_run=dry_run, message=message, author=self.author, diff=diff,
                         only_bars=only_bars, only_parts=only_parts)

    def append(self, lane: str, text: str, *, start: str = "", bar: str = "", dry_run: bool = False, message: str = "", diff: bool = False,
               only_bars: str = "", only_parts: str = "") -> answers.AppendAnswer:
        return ops.append(self.path, lane, text, start=start, bar=bar, dry_run=dry_run, message=message, author=self.author, diff=diff,
                          only_bars=only_bars, only_parts=only_parts)

    def edit(self, commands: list[str], *, dry_run: bool = False, message: str = "", diff: bool = False,
             only_bars: str = "", only_parts: str = "") -> answers.EditAnswer:
        return ops.edit(self.path, commands, dry_run=dry_run, message=message, author=self.author, diff=diff,
                        only_bars=only_bars, only_parts=only_parts)

    def unfold(self, *, dry_run: bool = False, message: str = "") -> answers.UnfoldAnswer:
        return ops.unfold(self.path, dry_run=dry_run, message=message, author=self.author)

    def check(self) -> answers.CheckAnswer:
        return ops.check(self.path)

    def repair(self, codes: str = "", *, dry_run: bool = False, message: str = "") -> answers.RepairAnswer:
        return ops.repair(self.path, codes, dry_run=dry_run, message=message, author=self.author)

    def align(self, performance: File | bytes = "", *, parts: str = "", version: int | None = None, match: File = "",
              unfold: bool = False) -> answers.AlignAnswer:
        return ops.align(self.path, _path(performance), parts=parts, version=version, match=match, unfold=unfold)

    def fit(self, performance: File | bytes = "", *, parts: str = "", version: int | None = None, unfold: bool = False) -> answers.FitAnswer:
        return ops.fit(self.path, _path(performance), parts=parts, version=version, unfold=unfold)

    def performance(self, source: File | bytes = "", *, clear: bool = False) -> answers.PerformanceAnswer:
        return ops.performance(self.path, _path(source), clear=clear)

    def reference(self, source: Score = "", *, clear: bool = False) -> answers.ReferenceAnswer:
        return ops.reference(self.path, _path(source), clear=clear)

    def compare(self, reference: Score = "", *, version: int | None = None, kind: str = "notation") -> answers.CompareAnswer:
        return ops.compare(self.path, _path(reference), version=version, kind=kind)

    def apply_structure(self, reference: Score = "", *, dry_run: bool = False) -> answers.ApplyStructureAnswer:
        return ops.apply_structure(self.path, _path(reference), dry_run=dry_run, author=self.author)

    def export(self, output: File, *, format: str = "", parts: str = "", each: bool = False, unfold: bool = False,
               as_written: bool = False, without_ornaments: bool = False, without_fermatas: bool = False, bars: str = "",
               ties: bool = False) -> answers.ExportAnswer:
        return ops.export(self.path, output, format=format, parts=parts, each=each, unfold=unfold, as_written=as_written,
                          without_ornaments=without_ornaments, without_fermatas=without_fermatas, bars=bars, ties=ties)

    def render(self, output: File, *, bars: str = "", parts: str = "", version: int | None = None, engine: str = "verovio",
               staff_size: float | None = None) -> answers.RenderAnswer:
        return ops.render(self.path, output, bars=bars, parts=parts, version=version, engine=engine, staff_size=staff_size)

    def proof(self, output: File, *, parts: str = "", version: int | None = None, engine: str = "verovio", staff_size: float | None = None) -> answers.ProofAnswer:
        return ops.proof(self.path, output, parts=parts, version=version, engine=engine, staff_size=staff_size)

    def log(self, *, limit: int = 20) -> answers.LogAnswer:
        return ops.log(self.path, limit=limit)

    def diff(self, a: int, b: int | None = None, *, kind: str = "all") -> answers.DiffAnswer:
        return ops.diff(self.path, a, b, kind=kind)

    def restore(self, version: int | str) -> answers.RestoreAnswer:
        return ops.restore(self.path, version, author=self.author)

    def undo(self) -> answers.UndoAnswer:
        return ops.undo(self.path, author=self.author)

    def redo(self) -> answers.RedoAnswer:
        return ops.redo(self.path, author=self.author)

    def revert(self, version: int, *, output: Place = "", dry_run: bool = False, message: str = "") -> answers.RevertAnswer:
        return ops.revert(self.path, version, output=_path(output), dry_run=dry_run, message=message, author=self.author)

    def tag(self, name: str, version: int | None = None) -> answers.TagAnswer:
        return ops.tag(self.path, name, version)

    def blame(self, bars: str = "") -> answers.BlameAnswer:
        return ops.blame(self.path, bars)

    def compact(self, *, keep_last: int = 20) -> answers.CompactAnswer:
        return ops.compact(self.path, keep_last=keep_last)

    def upgrade(self) -> answers.UpgradeAnswer:
        return ops.upgrade(self.path)

    def flatten(self, output: Place) -> answers.FlattenAnswer:
        return ops.flatten(self.path, _path(output), author=self.author)
