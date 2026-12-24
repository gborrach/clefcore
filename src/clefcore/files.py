"""Files are written whole: under another name in the same folder, then put in the place of the old one."""
from __future__ import annotations

import errno
import os
import secrets
import stat
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path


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
