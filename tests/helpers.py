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


def melody(bars: int = 4, parts: tuple[str, ...] = ("violin",), key: str = "C") -> Score:
    """Three notes in the first bar of the first part."""
    return score_of(f"write b1 | {parts[0] + '.' if len(parts) > 1 else ''}11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2", key=key, bars=bars, parts=parts)


PIECE = [
    "write b1 | R1: 1 D5 1/4 stacc; 2 B4+D5 1/8; 2+1/8 C5~ 1/8; 3 C5 1/4; 4 F5 1/4 | L1: 1 G2 1/2.; 4 r 1/4",
    "write b2 | R1: 1 A4 1/12; 1+1/12 B4 1/12; 1+1/6 C5 1/12; 2 gC5 1/8; 2 B4 1/2. | R2: 1 F4 1/2; 3 E4 1/2"
    " | L1: 1 R 1",
    "dyn b1.1 p", "slur R1/b1.1 b1.3", "cresc b1.1 b2.1", "pedal L/b1.1 b1.4", 'tempo b1 96 "Andante"',
    'text b2.1 "dolce"', "rehearsal b2 A", "barline b2 final", "add instrument clarinet-bb --id cl",
    "write b1 | cl.11: 1 E5 1", "write b2 | cl.11: 1 F#5 1/2; 3 r 1/2",
]


def piece() -> Score:
    """Two bars for a piano and a clarinet with a little of everything: marks, lines, a tuplet, a grace note, two voices."""
    return edited(new_score(parse_meter("4/4"), parse_key("G"), 2, ("piano",), meta={"title": "Test", "composer": "Nobody"}), *PIECE)


MELODY = "append soprano.11: C5 1/4; C5 1/4; D5 1/4; C5~ 1/4; C5 1/4; F5 1/4; E5 1/2.; C5 1/4; C5 1/4; D5 1/4"
SONG_SIGNS = ['lyrics soprano/b1.1 "Hap- py birth- day _ to you,"', 'lyrics soprano/b1.1 "La * la" --verse 2',
             'group soprano piano bracket "Choir"', "repeat b1-b2 3", "volta b2 1", "volta b3 2 --open",
             "jump b1 segno", "jump b2 fine", "jump b4 dc-al-fine"]


def song() -> Score:
    """Four bars for a voice and a piano, with lyrics, a group, repeats, endings and jumps."""
    return score_of(MELODY, *SONG_SIGNS, meter="3/4", key="F", parts=("soprano", "piano"))
