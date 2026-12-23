"""Optical music recognition through an installed Audiveris (the [omr] adapter).

A PDF or an image of printed music becomes a score: Audiveris runs as a separate local program
(`-batch -export`), writes MusicXML, and clefcore reads it like any MusicXML file. The import
report says that the score was recognised, how many pages and parts were found, and Audiveris's
warnings, so that an agent knows to check the result (`compare`, `proof`).

Audiveris is found through $CLEFCORE_AUDIVERIS, then `audiveris` or `Audiveris` on PATH, then the
usual install places. It needs no network; without OCR language data it reads no words (titles,
lyrics), only the music.
"""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

from .extras import MissingComponent
from ..score.pitch import MusicError

SCANS = (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")
AUDIVERIS_NAMES = ("audiveris", "Audiveris")
AUDIVERIS_APPS = ("/Applications/Audiveris.app/Contents/MacOS/Audiveris",
                  str(Path.home() / "Applications/Audiveris.app/Contents/MacOS/Audiveris"),
                  "/opt/audiveris/bin/Audiveris",
                  r"C:\Program Files\Audiveris\Audiveris.exe")


def is_scan(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SCANS


def find_audiveris() -> str:
    given = os.environ.get("CLEFCORE_AUDIVERIS")
    if given:
        if not Path(given).is_file():
            raise MissingComponent(f"CLEFCORE_AUDIVERIS names {given}, which is not a file")
        return given
    for name in AUDIVERIS_NAMES:
        found = shutil.which(name)
        if found:
            return found
    for place in AUDIVERIS_APPS:
        if Path(place).is_file():
            return place
    raise MissingComponent("reading a PDF or an image needs Audiveris 5.4 or later "
                           "(https://github.com/Audiveris/audiveris/releases), on PATH as audiveris or named by "
                           "CLEFCORE_AUDIVERIS")


def recognise(path: str | Path, timeout: int = 1800) -> tuple[bytes, dict]:
    """The MusicXML (MXL bytes) Audiveris makes of a PDF or image, and what it said: pages,
    movements, warnings and errors."""
    source = Path(path)
    if "://" in str(path):
        raise MusicError("a scan is a local file, not an address")
    if source.is_dir():
        raise IsADirectoryError(21, "is a folder", str(path))
    if not source.is_file():
        raise FileNotFoundError(2, "no such file", str(path))
    if not is_scan(source):
        raise MusicError(f"Audiveris reads {', '.join(SCANS)}")
    program = find_audiveris()
    env = dict(os.environ)
    # headless Java: no window, no Dock or taskbar icon while it reads (on every system)
    env["JAVA_TOOL_OPTIONS"] = (env.get("JAVA_TOOL_OPTIONS", "") + " -Djava.awt.headless=true").strip()
    with tempfile.TemporaryDirectory(prefix="clefcore-omr-") as tmp:
        work = Path(tmp)
        copy = work / ("scan" + source.suffix.lower())         # a plain name: Audiveris names its output after it
        shutil.copyfile(source, copy)
        out = work / "out"
        out.mkdir()
        try:
            code, log = _run([program, "-batch", "-export", "-output", str(out), str(copy)], env, timeout)
        except subprocess.TimeoutExpired:
            raise MusicError(f"Audiveris did not finish in {timeout} s") from None
        books = sorted(out.rglob("*.mxl")) or sorted(out.rglob("*.xml"))
        if code != 0 or not books:
            tail = [x for x in log.strip().splitlines() if "ERROR" in x or "WARN" in x][-3:] or log.strip().splitlines()[-3:]
            raise MusicError("Audiveris recognised no music in " + source.name
                             + (": " + " / ".join(t.strip()[:160] for t in tail) if tail else ""))
        data = books[0].read_bytes()
    counted = re.search(r"\b(\d+) sheets?(?:\(s\))? in\b", log)             # sheets have numbers only when there are several
    sheets = {int(m) for m in re.findall(r"Sheet#(\d+)", log)}
    said = {
        "pages": int(counted[1]) if counted else len(sheets) or None,
        "movements": len(books),
        "warnings": _said(log, "WARN"),
        "errors": _said(log, "ERROR"),
    }
    return data, said


def _run(command: list[str], env: dict, timeout: int) -> tuple[int, str]:
    """(exit code, what it said) of a program. When it does not finish in time, or the user stops clefcore, it is stopped with
    every program that it started: the one on PATH may be a script that starts another."""
    posix = os.name == "posix"
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                          text=True, encoding="utf-8", errors="replace", start_new_session=posix) as program:
        try:
            said, _ = program.communicate(timeout=timeout)
        except BaseException:
            if posix:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(program.pid, signal.SIGKILL)
            else:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(program.pid)], capture_output=True)
            program.kill()
            raise
    return program.returncode, said or ""


MOST_LINES = 20


def _said(log: str, level: str) -> list[str]:
    """The different lines of a level, in the order of the log; of many, the first ones and how many more there are."""
    lines = list(dict.fromkeys(_clean(x) for x in log.splitlines() if f" {level} " in f" {x} "))
    more = len(lines) - MOST_LINES
    return lines if more <= 0 else [*lines[:MOST_LINES], f"{more} more {'warnings' if level == 'WARN' else 'errors'}"]


def _clean(line: str) -> str:
    """A log line without its level and source columns."""
    return re.sub(r"^\s*(WARN|ERROR|INFO)\s+\[[^\]]*\]\s+\S+\s+\d+\s+\|\s*", "", line).strip()[:200]


def read_scan(path: str | Path):
    """(Score, ImportReport) of a PDF or image, through Audiveris."""
    from ..formats.musicxml_reader import read_musicxml
    data, said = recognise(path)
    with tempfile.TemporaryDirectory(prefix="clefcore-omr-") as tmp:
        mxl = Path(tmp) / "recognised.mxl"
        mxl.write_bytes(data)
        score, report = read_musicxml(mxl)
    pages = f"{said['pages']} page(s), " if said["pages"] else ""
    report.notes.insert(0, f"recognised by Audiveris from {Path(path).name}: {pages}{len(score.parts)} part(s), "
                           f"{len(score.bars)} bar(s); check it (compare with the source, proof)")
    if said["movements"] > 1:
        report.notes.insert(1, f"Audiveris found {said['movements']} movements; this is the first")
    report.notes += [f"Audiveris: {w}" for w in said["errors"] + said["warnings"]]
    return score, report
