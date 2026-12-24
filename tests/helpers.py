"""What many tests need: a score from commands, the score of a project, and a score read back from MusicXML.

A test file keeps a function of its own only for what is particular to it."""
from __future__ import annotations

from pathlib import Path

from clefcore.editing.edit import apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.history.project import Project
from clefcore.score.model import Score, new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate


def empty(meter: str = "4/4", key: str = "C", bars: int = 4, parts: tuple[str, ...] = ("violin",), pickup=None) -> Score:
    """A score with nothing written in it."""
    return new_score(parse_meter(meter), parse_key(key), bars, parts, pickup)


def edited(score: Score, *commands: str) -> Score:
    """The score after some commands, which must leave it valid."""
    result = apply_batch(score, list(commands)).score
    assert not errors(validate(result))
    return result


def score_of(*commands: str, **given) -> Score:
    """A new score, with the arguments of `empty`, after some commands."""
    return edited(empty(**given), *commands)


def score_in(project) -> Score:
    """The score that a project has on disk: a path, or a `Project` of the Python interface."""
    return Project.open(str(getattr(project, "path", project))).score


def read_text(folder: Path, text: str, name: str = "a.musicxml"):
    """(score, report) of a MusicXML text."""
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return read_musicxml(path)


def read_back(folder: Path, score: Score, change=lambda text: text):
    """(the MusicXML of a score, the score read from it, the report). `change` can alter the text in between."""
    text = change(to_musicxml(score))
    return text, *read_text(folder, text)


FOUR_FOUR = "<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>"


def one_part(*bars: str, first: str = FOUR_FOUR, name: str = "Violin", head: str = "") -> str:
    """The MusicXML of a part from what stands in each of its bars, with `first` at the start of the first one and `head` before
    the list of the parts."""
    measures = "".join(f'<measure number="{k}">{first if k == 1 else ""}{bar}</measure>' for k, bar in enumerate(bars, 1))
    return (f'<score-partwise version="4.0">{head}<part-list><score-part id="P1"><part-name>{name}</part-name></score-part></part-list>'
            f'<part id="P1">{measures}</part></score-partwise>')
