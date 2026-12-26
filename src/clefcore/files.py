"""Files are written whole: under another name in the same folder, then put in the place of the old one. What is read and written can also be
in memory (InMemory), and then no file is made."""
from __future__ import annotations

import errno
import io
import os
import secrets
import stat
import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import IO



class InMemory(str):
    """A place in memory that stands for a file: what it holds, None while there is nothing. As text it is a name, which tells the kind of the
    file and appears in messages. Two places are never the same, whatever their names."""
    __slots__ = ("data", "state", "lock")

    def __new__(cls, name: str = "in-memory.clef", data: bytes | None = None) -> InMemory:
        place = super().__new__(cls, name)
        place.data, place.state, place.lock = data, 0, threading.Lock()
        return place

    def __eq__(self, other: object) -> bool:
        return self is other

    def __ne__(self, other: object) -> bool:
        return self is not other

    __hash__ = object.__hash__

    def __reduce__(self) -> tuple:
        """A copy is another place, with the same content."""
        return InMemory, (str(self), self.data)

    def put(self, data: bytes) -> None:
        self.data, self.state = data, self.state + 1


def exists(path: str | Path) -> bool:
    return path.data is not None if isinstance(path, InMemory) else Path(path).exists()


def is_file(path: str | Path) -> bool:
    return path.data is not None if isinstance(path, InMemory) else Path(path).is_file()


def size(path: str | Path) -> int:
    return len(path.data or b"") if isinstance(path, InMemory) else Path(path).stat().st_size


def opened(path: str | Path) -> IO[bytes]:
    """A file open to read its bytes."""
    if isinstance(path, InMemory):
        if path.data is None:
            raise FileNotFoundError(errno.ENOENT, "nothing is there yet", str(path))
        return io.BytesIO(path.data)
    return open(path, "rb")


def read_bytes(path: str | Path) -> bytes:
    with opened(path) as f:
        return f.read()


def text_of(path: str | Path) -> str:
    with io.TextIOWrapper(opened(path), encoding="utf-8") as f:
        return f.read()


def put_text(path: str | Path, text: str) -> None:
    if isinstance(path, InMemory):
        path.put(text.encode("utf-8"))
    else:
        Path(path).write_text(text, encoding="utf-8")


@contextmanager
def writing(path: str | Path) -> Iterator[IO[bytes]]:
    """A file open to write its bytes, which takes the place of `path` at the end (see `replacing`)."""
    if isinstance(path, InMemory):
        new = io.BytesIO()
        yield new
        path.put(new.getvalue())
        return
    with replacing(path) as name, open(name, "wb") as f:
        yield f

@contextmanager
def replacing(path: str | Path) -> Iterator[str]:
    """The name of an empty file to fill, which takes the place of `path` at the end. It has the permissions of the old file, and a
    file that may not be written is refused. After an error nothing is left and `path` is as it was."""
    path = Path(path)
    old = path.stat().st_mode if path.exists() else None
    if old is not None and path.is_file() and not os.access(path, os.W_OK):
        raise PermissionError(errno.EACCES, "it is read-only", str(path))
    new = str(path.parent / f".clefcore-{secrets.token_hex(6)}.tmp")
    os.close(os.open(new, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666))
    try:
        yield new
        if old is not None:
            os.chmod(new, stat.S_IMODE(old))
        os.replace(new, path)
    except BaseException:
        if os.path.exists(new):
            os.unlink(new)
        raise


@contextmanager
def alone(path: str | Path) -> Iterator[None]:
    """Hold back the other processes that ask for a file of the same folder here, where the system can do it (not on Windows).
    The folder is locked and not the file: macOS makes the first opening of a file that was just written wait."""
    try:
        import fcntl
        held = os.open(Path(path).parent, os.O_RDONLY)
    except (ImportError, OSError):
        yield
        return
    try:
        with suppress(OSError):                                # a file system without locks
            fcntl.flock(held, fcntl.LOCK_EX)
        yield
    finally:
        os.close(held)
