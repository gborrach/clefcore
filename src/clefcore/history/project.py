"""Project file with history: a zip with the current score, a version index
and chunks of RFC 6902 patches with a full state at the start of every chunk.

    manifest.json            format, clefcore version, and `needs` when a later version is needed
    clipboard.json           what `copy` or `cut` took last (optional)
    score.json               the current score (canonical JSON)
    history/index.json       one record per version: number, time, author, message, bars, commands, hash
    history/chunk-NNNN.json  {"format": "clefcore/2", "first": n, "state": <score at n>,
                              "patches": [patch n -> n+1, ...]}

score.json is clefcore/1 and defines the hash; history states and patches are
clefcore/2 (textformat.py), whose patches replace lines of bars. Chunks without a
format are clefcore/1, from before; `upgrade` rewrites them.
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import IO

from .. import __version__
from .jsonpatch import PatchError, apply_patches, make_patch
from ..score.model import Score, canonical_bytes, document, from_dict, in_order, score_hash, to_dict
from ..score.pitch import MusicError
from ..score.validate import errors, validate
from .. import files as disk
from ..files import InMemory, alone, replacing
from ..formats.textformat import FORMAT as FORMAT2, from_document, to_document

CHUNK = 50
MAX_VERSIONS = 10_000
MAX_BYTES = 64 * 1024 * 1024
FORMAT = "clefcore-project/1"
ENTRIES = {"manifest.json", "score.json", "history/index.json", "history/tags.json", "clipboard.json", "reference.json", "performance.json"}


class ProjectError(Exception):
    """A project file is missing, damaged or too large."""


class Changed(Exception):
    """Another process changed the project after it was read here, so saving it would lose that change. Nothing is written."""


def _too_new(path: Path, writer: str) -> ProjectError:
    return ProjectError(f"{path} was written by clefcore {writer} and holds something that this version, {__version__}, does not know. "
                        "The file is intact: install that version to open it")


def _dumps(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _order(version: str) -> tuple:
    """A version of clefcore as a key that sorts: 1.0.0a1 < 1.0.0b1 < 1.0.0rc1 < 1.0.0 = 1.0. () when it is not a version."""
    found = re.fullmatch(r"(\d+(?:\.\d+)*)(?:(a|b|rc)(\d+))?(?:\.?(?:dev|post)\d+)?(?:\+.*)?", str(version))
    if not found:
        return ()
    numbers = [int(x) for x in found[1].split(".")]
    while numbers and not numbers[-1]:
        numbers.pop()
    return numbers, found[2] or "z", int(found[3] or 0)


def is_later(version: str) -> bool:
    """Whether a version of clefcore comes after this one."""
    return _order(version) > _order(__version__) if _order(version) else False


def is_project(path: str | Path) -> bool:
    """Whether a file is a clefcore project, whatever its name."""
    try:
        with disk.opened(path) as f, zipfile.ZipFile(f) as z:
            return {"manifest.json", "score.json"} <= set(z.namelist())
    except (OSError, ValueError, zipfile.BadZipFile):
        return False


def _music_file(path: Path) -> str:
    """What a file that `import` reads is, or "" for anything else."""
    with disk.opened(path) as f:
        start = f.read(512)
    if start[:4] == b"MThd":
        return "a MIDI file"
    if start.lstrip(b"\xef\xbb\xbf \r\n\t")[:1] == b"<" or start[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "a MusicXML file"
    try:
        with disk.opened(path) as f, zipfile.ZipFile(f) as z:
            return "a compressed MusicXML file" if "META-INF/container.xml" in z.namelist() else ""
    except (zipfile.BadZipFile, ValueError):
        return ""


def _stamp(path: str | Path, file: IO[bytes] | None = None) -> tuple[int, ...]:
    """What tells one state of a file from another. Each save makes a new file, so its number on the disk changes too."""
    if isinstance(path, InMemory):
        return (path.state,)
    found = os.stat(path) if file is None else os.fstat(file.fileno())
    return found.st_dev, found.st_ino, found.st_mtime_ns, found.st_size


def _place(path: str | Path) -> Path | InMemory:
    return path if isinstance(path, InMemory) else Path(path)


def _pack(target: str | IO[bytes], files: dict[str, bytes]) -> None:
    """Write the entries of a project, always in the same way."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, files[name])
    if (os.path.getsize(target) if isinstance(target, str) else target.tell()) > MAX_BYTES:
        raise ProjectError("the project would exceed 64 MB; export a clean copy with `clefcore export`")


@dataclass
class Project:
    path: Path | InMemory
    score: Score
    index: list[dict]
    chunks: list[dict | bytes]          # bytes: read from the file, not parsed yet
    tags: dict | None = None
    clipboard: dict | None = None
    reference: dict | None = None     # {"name", "sha256", "spelled", "score"}: compare and apply-structure use it
    performance: dict | None = None   # {"name", "sha256", "notes": [[onset s, offset s, pitch, velocity]]}
    stamp: tuple[int, ...] | None = field(default=None, compare=False, repr=False)      # of the file as it was read or saved
    needs: str = ""                    # the first version of clefcore that can open it, when a later one said so

    # ---- create, open, save ----
    @classmethod
    def create(cls, path: str | Path, score: Score, author: str = "user", message: str = "new score") -> Project:
        path = _place(path)
        if disk.exists(path):
            raise ProjectError(f"{path} exists already; choose another name or remove it")
        raw = canonical_bytes(score)
        project = cls(path, score, [_record(0, author, message, [], [], hashlib.sha256(raw).hexdigest())], [_new_chunk(0, score)])
        project._save(raw)
        return project

    @classmethod
    def open(cls, path: str | Path) -> Project:
        path, writer = _place(path), ""
        if isinstance(path, InMemory) and path.data is None:
            raise ProjectError("no score is in memory here yet: make one with `Project.new()` or `Project.from_bytes(data)`")
        if not isinstance(path, InMemory) and path.is_dir():
            raise ProjectError(f"{path} is a folder, not a project file")
        if not disk.is_file(path):
            raise ProjectError(f"no project file {path}; create one with `clefcore new {path}`")
        if disk.size(path) > MAX_BYTES:
            raise ProjectError(f"{path} is larger than {MAX_BYTES // 2**20} MB")
        if other := _music_file(path):
            raise ProjectError(f"{path} is {other}, not a project; make one with `clefcore import {path} {Path(path).with_suffix('.clef')}`")
        try:
            with disk.opened(path) as f, zipfile.ZipFile(f) as z:
                stamp = _stamp(path, f)
                manifest = json.loads(z.read("manifest.json"))
                if manifest.get("format") != FORMAT:
                    raise ProjectError(f"{path} is not a clefcore project ({manifest.get('format')!r})")
                writer, needs = manifest.get("clefcore", ""), manifest.get("needs", "")
                if is_later(needs):
                    raise ProjectError(f"{path} needs clefcore {needs} or later, and this is {__version__}. The file is intact: "
                                       "install that version to open it")
                raw = z.read("score.json")
                score = in_order(from_dict(json.loads(raw)))
                index = json.loads(z.read("history/index.json"))
                names = sorted(n for n in z.namelist() if n.startswith("history/chunk-"))
                chunks = [z.read(n) for n in names]           # parsed when needed (_chunk)
                tags = json.loads(z.read("history/tags.json")) if "history/tags.json" in z.namelist() else {}
                clipboard = json.loads(z.read("clipboard.json")) if "clipboard.json" in z.namelist() else None
                reference = json.loads(z.read("reference.json")) if "reference.json" in z.namelist() else None
                performance = json.loads(z.read("performance.json")) if "performance.json" in z.namelist() else None
                if performance is not None and not all(len(x) == 4 for x in performance["notes"]):
                    raise ValueError("performance.json: a note needs onset, offset, pitch and velocity")
                if reference is not None:
                    from_dict(reference["score"])            # a damaged reference is found on open
                unknown = set(z.namelist()) - ENTRIES - set(names) if is_later(writer) else ()
        except (zipfile.BadZipFile, KeyError, TypeError, ValueError, ArithmeticError, IndexError, AttributeError) as exc:
            if is_later(writer):
                raise _too_new(path, writer) from None
            raise ProjectError(f"{path} is damaged: {exc}") from None
        # what a later version wrote and this one does not know would go with the next save
        if is_later(writer) and (unknown or raw != canonical_bytes(score) or errors(validate(score))):
            raise _too_new(path, writer)
        # the file holds the canonical document, so its bytes give the hash without building the
        # document again; a file written otherwise falls back to the document of the score read
        if not index or (hashlib.sha256(raw).hexdigest() != index[-1]["hash"]
                         and index[-1]["hash"] != score_hash(score)):
            raise ProjectError(f"{path} is damaged: the score does not match the last version")
        return cls(path, score, index, chunks, tags, clipboard, reference, performance, stamp, needs)

    def is_current(self) -> bool:
        """Whether the file is still the one that this project was read from or saved to."""
        try:
            return self.stamp == _stamp(self.path)
        except OSError:
            return False

    def save(self) -> None:
        self._save(canonical_bytes(self.score))

    def _save(self, raw: bytes) -> None:
        files = {"manifest.json": _dumps({"format": FORMAT, "clefcore": __version__, **({"needs": self.needs} if self.needs else {})}),
                 "score.json": raw,
                 "history/index.json": _dumps(self.index)}
        if self.tags:
            files["history/tags.json"] = _dumps(self.tags)
        if self.clipboard:
            files["clipboard.json"] = _dumps(self.clipboard)
        if self.reference:
            files["reference.json"] = _dumps(self.reference)
        if self.performance:
            files["performance.json"] = _dumps(self.performance)
        cache = self.__dict__.setdefault("_chunk_text", {})
        for k, chunk in enumerate(self.chunks):
            if isinstance(chunk, bytes):              # never parsed: unchanged
                files[f"history/chunk-{k:04d}.json"] = chunk
                continue
            key = (id(chunk), len(chunk["patches"]))
            found = cache.get(k)
            if found is None or found[0] != key or found[1] is not chunk:
                found = cache[k] = (key, chunk, _dumps(chunk))
            files[f"history/chunk-{k:04d}.json"] = found[2]
        if self.stamp and not self.is_current():
            raise Changed(self.path)
        if isinstance(self.path, InMemory):
            packed = io.BytesIO()
            _pack(packed, files)
            with self.path.lock:
                if self.stamp and not self.is_current():       # another thread saved it meanwhile
                    raise Changed(self.path)
                self.path.put(packed.getvalue())
                self.stamp = _stamp(self.path)
            return
        with alone(self.path), replacing(self.path) as new:
            _pack(new, files)
            if self.stamp and not self.is_current():            # another process saved it before this one had its turn
                raise Changed(self.path)
            stamp = _stamp(new)
        self.stamp = stamp

    # ---- reference ----
    def set_reference(self, score: Score | None, name: str = "", sha256: str = "", spelled: bool = True) -> None:
        """Store a reference score (None removes it). It is not a version: the history is unchanged."""
        self.reference = None if score is None else {"name": name, "sha256": sha256, "spelled": spelled,
                                                     "score": to_dict(score)}
        self.save()

    def reference_score(self) -> tuple[Score, bool] | None:
        return None if not self.reference else (from_dict(self.reference["score"]), self.reference["spelled"])

    # ---- performance ----
    def set_performance(self, notes: list | None, name: str = "", sha256: str = "") -> None:
        """Store played notes (None removes them). Not a version: the history is unchanged."""
        self.performance = None if notes is None else {"name": name, "sha256": sha256, "notes": notes}
        self.save()

    # ---- history ----
    @property
    def version(self) -> int:
        return self.index[-1]["n"]

    def commit(self, score: Score, author: str, message: str, commands: list[str], bars: list[int],
               extra: dict | None = None) -> int:
        if len(self.index) >= MAX_VERSIONS:
            raise ProjectError(f"the history holds {MAX_VERSIONS} versions; start a new project from an export")
        n = self.version + 1
        document(self.score)
        document(score, previous=self.score)        # score.json: shares the unchanged parts and events
        if len(self.index) % CHUNK == 0:     # position in the index (equal to n until a compaction)
            chunk = _new_chunk(n, score)
            self.chunks.append(chunk)
            self.__dict__["_doc2"] = (score, chunk["state"])
        else:
            chunk = self._chunk(len(self.chunks) - 1)
            if chunk.get("format") == FORMAT2:      # patches replace lines
                previous = self._last_doc2(chunk)
                new = to_document(score, self.score, previous)
                chunk["patches"].append(copy.deepcopy(make_patch(previous, new)))
                self.__dict__["_doc2"] = (score, new)
            else:                                   # a clefcore/1 chunk keeps its format until upgraded
                chunk["patches"].append(copy.deepcopy(make_patch(document(self.score), document(score))))
        raw = canonical_bytes(score)
        self.index.append({**_record(n, author, message, commands, bars, hashlib.sha256(raw).hexdigest()), **(extra or {})})
        self.score = score
        self._save(raw)
        return n

    def _last_doc2(self, chunk: dict) -> dict:
        """The clefcore/2 document of the current score: kept from the last commit, or rebuilt
        from the last chunk."""
        found = self.__dict__.get("_doc2")
        if found is not None and found[0] is self.score:
            return found[1]
        try:
            doc = apply_patches(chunk["state"], chunk["patches"])
        except PatchError as exc:
            raise ProjectError(f"{self.path} is damaged: {exc}") from None
        self.__dict__["_doc2"] = (self.score, doc)
        return doc

    def _chunk(self, k: int) -> dict:
        """History chunk k, parsed on first use: commands that only read the score never parse
        the history."""
        chunk = self.chunks[k]
        if isinstance(chunk, bytes):
            try:
                chunk = self.chunks[k] = json.loads(chunk)
            except (json.JSONDecodeError, ValueError) as exc:
                raise ProjectError(f"{self.path} is damaged: history chunk {k}: {exc}") from None
        return chunk

    def resolve(self, ref: str | int) -> int:
        """A version number from a number or a tag name."""
        if isinstance(ref, int) or str(ref).isdigit():
            return int(ref)
        if self.tags and ref in self.tags:
            return self.tags[ref]
        raise ProjectError(f"no version or tag {ref!r}; versions are 0-{self.version}, "
                           + (f"tags are {', '.join(sorted(self.tags))}" if self.tags else "and there are no tags"))

    def tag(self, name: str, n: int | None = None) -> int:
        if not name or name.isdigit() or len(name) > 64 or any(c.isspace() for c in name):
            raise ProjectError("a tag is one word of 1 to 64 characters, without spaces, and not a number")
        n = self.version if n is None else n
        self.state(n)
        self.tags = {**(self.tags or {}), name: n}
        self.save()
        return n

    def blame(self) -> dict[int, dict]:
        """The last version that touched each bar number (from the recorded bars of each version)."""
        out: dict[int, dict] = {}
        for record in self.index[1:]:
            for bar in record.get("bars", []):
                out[bar] = {k: record[k] for k in ("n", "time", "author", "message")}
        return out

    def position(self, n: int) -> int:
        """The place of version n in the index; compacted versions have none."""
        if self.index[n if n < len(self.index) else -1]["n"] == n:
            return n if n < len(self.index) else len(self.index) - 1
        for k, record in enumerate(self.index):
            if record["n"] == n:
                return k
        kept = [r["n"] for r in self.index]
        raise ProjectError(f"version {n} was merged by `clefcore compact`; kept versions: "
                           f"{', '.join(map(str, kept[:20]))}{' …' if len(kept) > 20 else ''}")

    def history_target(self, direction: str) -> tuple[int, int] | None:
        """The adjacent retained version and original redo endpoint."""
        mark = self.index[-1].get("undo")
        target, top = (mark["to"], mark["top"]) if mark else (self.version, self.version)
        if direction == "undo":
            previous = max((r["n"] for r in self.index if r["n"] < target), default=None)
            return (previous, top) if previous is not None else None
        if direction == "redo" and mark:
            following = min((r["n"] for r in self.index if target < r["n"] <= top), default=None)
            return (following, top) if following is not None else None
        return None

    def compact(self, keep_last: int = 20) -> int:
        """Merge old versions: keep version 0, tagged versions, the current one and the last
        `keep_last`. Merged versions add their bars and commands to the next kept version. Returns
        the number of versions merged."""
        if not 0 <= keep_last <= MAX_VERSIONS:
            raise ProjectError("keep-last is 0 or more")
        keep = {self.index[0]["n"], self.version, *(self.tags or {}).values(),
                *(r["n"] for r in self.index[-keep_last:] if keep_last)}
        mark = self.index[-1].get("undo")
        if mark:
            keep.update((mark["to"], mark["top"]))
        merged_records, pending = [], []
        for r in self.index:
            if r["n"] not in keep:
                pending.append(r)
                continue
            if pending:
                bars = sorted({b for x in pending + [r] for b in x.get("bars", [])})
                commands = [c for x in pending + [r] for c in x.get("commands", [])]
                r = {**r, "bars": bars, "commands": commands,
                     "message": f"{r['message']} (with versions {pending[0]['n']}-{pending[-1]['n']})"}
                pending = []
            merged_records.append(r)
        dropped = len(self.index) - len(merged_records)
        if not dropped:
            return 0
        self.index, self.chunks = merged_records, self._rebuilt([r["n"] for r in merged_records])
        self.__dict__.pop("_doc2", None)
        self.save()
        return dropped

    def upgrade(self) -> int:
        """Rewrite the history in clefcore/2, keeping every version. Returns the
        number of chunks that were in clefcore/1."""
        old = sum(1 for k in range(len(self.chunks)) if self._chunk(k).get("format") != FORMAT2)
        if old:
            self.chunks = self._rebuilt([r["n"] for r in self.index])
            self.__dict__.pop("_doc2", None)
            self.save()
        return old

    def _rebuilt(self, versions: list[int]) -> list[dict]:
        """clefcore/2 chunks for the given versions, each checked against its hash; one state is
        held at a time."""
        chunks: list[dict] = []
        previous = None
        for k, n in enumerate(versions):
            score = self.state(n)
            if k % CHUNK == 0:
                chunks.append(_new_chunk(n, score))
                doc = chunks[-1]["state"]
            else:
                doc = to_document(score, previous[0], previous[1])
                chunks[-1]["patches"].append(copy.deepcopy(make_patch(previous[1], doc)))
            previous = (score, doc)
        return chunks

    def state(self, n: int) -> Score:
        if not 0 <= n <= self.version:
            raise ProjectError(f"no version {n}; versions are 0-{self.version}")
        k = self.position(n)
        chunk = self._chunk(k // CHUNK)
        patches = chunk["patches"][: k - (k // CHUNK) * CHUNK]
        try:
            doc = apply_patches(chunk["state"], patches)
            score = from_document(doc) if chunk.get("format") == FORMAT2 else from_dict(doc)
        except (PatchError, KeyError, TypeError, ValueError, ArithmeticError, IndexError, AttributeError) as exc:
            raise ProjectError(f"version {n} cannot be rebuilt; the history is damaged ({exc})") from None
        wanted = self.index[k]["hash"]
        if score_hash(score) != wanted:                 # after `invert` or `merge` of 0.3.0a1 the events were in another order
            stored = from_document(doc, as_written=True) if chunk.get("format") == FORMAT2 else in_order(score)
            if score_hash(stored) != wanted:
                raise ProjectError(f"version {n} does not match its recorded hash; the history is damaged")
        return in_order(score)


def _new_chunk(n: int, score: Score) -> dict:
    return {"format": FORMAT2, "first": n, "state": to_document(score), "patches": []}


def _record(n: int, author: str, message: str, commands: list[str], bars: list[int], digest: str) -> dict:
    return {"n": n, "time": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "author": author,
            "message": message, "commands": commands, "bars": bars, "hash": digest}
