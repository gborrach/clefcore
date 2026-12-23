"""A line that is written again on the same notes takes the place of the first one."""
import pytest

from clefcore import Project
from clefcore.interface import ops


@pytest.fixture
def tune(tmp_path):
    p = Project.new(str(tmp_path / "a.clef"), bars=2, parts="violin")
    p.edit(["write b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4"])
    return p


def lines(p):
    return [(s.kind, s.text) for s in ops._open(p.path).score.parts[0].spans]


@pytest.mark.parametrize("first, second, left", [
    ("slur b1.1 b1.3", "slur b1.1 b1.3", [("slur", "")]),
    ("slide b1.1 b1.2", 'slide b1.1 b1.2 "gliss."', [("slide", "gliss.")]),
    ("gliss b1.1 b1.2", "slide b1.1 b1.2", [("slide", "")]),
    ("cresc b1.1 b1.4", 'cresc b1.1 b1.4 "poco cresc."', [("cresc", "poco cresc.")]),
    ('rit b1.1 b1.4 "poco rit."', "rit b1.1 b1.4", [("rit", "")]),
    ("slur b1.1 b1.3", "slur b1.1 b1.2", [("slur", ""), ("slur", "")]),
])
def test_the_second_replaces_the_first(tune, first, second, left):
    tune.edit([first])
    tune.edit([second, "mark b1.1 stacc"])
    assert lines(tune) == left
