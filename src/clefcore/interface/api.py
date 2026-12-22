"""Python facade: the same operations as the `clefcore` command and the MCP server,
returning the same JSON-ready dicts (schema clefcore/1). Failures raise ops.ClefcoreError.

    from clefcore import Project
    song = Project.new("song.clef", meter="3/4", key="G", bars=8, parts="piano")
    song.write("b1 | R1: 1 G4 1/4; 2 B4 1/4; 3 D5 1/4 | L1: 1 G2 1/2.")
    song.edit(["dyn b1.1 p"])
    print(song.show()["text"])
    song.export("song.musicxml")
"""
from __future__ import annotations

from . import ops


class Project:
    def __init__(self, path: str, author: str = "user"):
        self.path, self.author = str(path), author

    @classmethod
    def new(cls, path: str, author: str = "user", **options) -> "Project":
        ops.new(str(path), author=author, **options)
        return cls(path, author)

    @classmethod
    def open(cls, path: str, author: str = "user") -> "Project":
        ops.info(str(path))
        return cls(path, author)

    @classmethod
    def import_file(cls, source: str, path: str, author: str = "user", strict: bool = False) -> "Project":
        ops.import_file(str(source), str(path), strict, author)
        return cls(path, author)

    def info(self) -> dict:
        return ops.info(self.path)

    def show(self, bars: str = "", **options) -> dict:
        return ops.show_text(self.path, bars, **options)

    def find(self, pattern: str = "", **options) -> dict:
        return ops.find(self.path, pattern, **options)

    def describe(self, bars: str = "", **options) -> dict:
        return ops.describe(self.path, bars, **options)

    def view(self, kinds: str, bars: str = "", **options) -> dict:
        return ops.view(self.path, kinds, bars, **options)

    def write(self, text: str, fill: bool = False, dry_run: bool = False, message: str = "") -> dict:
        return ops.write(self.path, text, fill, dry_run, self.author, message)

    def append(self, lane: str, text: str, start: str = "", dry_run: bool = False, message: str = "") -> dict:
        return ops.append(self.path, lane, text, start, dry_run, self.author, message)

    def edit(self, commands: list[str], dry_run: bool = False, message: str = "") -> dict:
        return ops.edit(self.path, commands, dry_run, self.author, message)

    def unfold(self, dry_run: bool = False, message: str = "") -> dict:
        return ops.unfold(self.path, dry_run, self.author, message)

    def check(self) -> dict:
        return ops.check(self.path)

    def repair(self, codes: str = "", dry_run: bool = False, message: str = "") -> dict:
        return ops.repair(self.path, codes, dry_run, self.author, message)

    def align(self, performance: str = "", parts: str = "", version: int | None = None, match: str = "") -> dict:
        return ops.align(self.path, performance, parts, version, match)

    def fit(self, performance: str = "", parts: str = "", version: int | None = None) -> dict:
        return ops.fit(self.path, performance, parts, version)

    def performance(self, source: str = "", clear: bool = False) -> dict:
        return ops.performance(self.path, source, clear)

    def reference(self, source: str = "", clear: bool = False) -> dict:
        return ops.reference(self.path, source, clear)

    def compare(self, reference: str = "", version: int | None = None) -> dict:
        return ops.compare(self.path, reference, version)

    def apply_structure(self, reference: str = "", dry_run: bool = False) -> dict:
        return ops.apply_structure(self.path, reference, dry_run, self.author)

    def export(self, out: str, fmt: str = "", **options) -> dict:
        return ops.export(self.path, out, fmt, **options)

    def render(self, out: str, bars: str = "", parts: str = "", version: int | None = None) -> dict:
        return ops.render(self.path, out, bars, parts, version)

    def proof(self, out: str, parts: str = "", version: int | None = None, engine: str = "verovio") -> dict:
        return ops.proof(self.path, out, parts, version, engine)

    def log(self, limit: int = 20) -> dict:
        return ops.log(self.path, limit)

    def diff(self, a: int, b: int | None = None) -> dict:
        return ops.diff(self.path, a, b)

    def restore(self, version: int | str) -> dict:
        return ops.restore(self.path, version, self.author)

    def tag(self, name: str, version: int | None = None) -> dict:
        return ops.tag(self.path, name, version)

    def blame(self, bars: str = "") -> dict:
        return ops.blame(self.path, bars)
