"""Python's cyclic garbage collector, paused while the command line or the MCP server runs one operation.

An operation makes many objects that live to its end, and the collector goes through them again and again. They hold
almost no reference cycles, so memory is freed without it. The functions of ops.py do not pause it: a script that calls
them has objects of its own. The code of other libraries runs with it: the functions that load one call `resume`.
"""
from __future__ import annotations

import gc
from contextlib import contextmanager

_paused = False


@contextmanager
def paused():
    """Pause the collector, if it is on, and turn it on again at the end, also after an error."""
    global _paused
    if _paused or not gc.isenabled():
        yield
        return
    gc.disable()
    _paused = True
    try:
        yield
    finally:
        resume()


def resume() -> None:
    """Turn the collector on again before the end; nothing happens if it was not paused here."""
    global _paused
    if _paused:
        _paused = False
        gc.enable()
