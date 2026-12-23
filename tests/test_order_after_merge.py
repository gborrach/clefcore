"""`invert` and `merge` keep the events of a part voice by voice, and projects in which they did not are still read."""
from __future__ import annotations

import random

import pytest

from clefcore.editing import merge
from clefcore.history.project import Project
from clefcore.interface import ops
from clefcore.score.model import sorted_events


def in_voices(path) -> bool:
    return all(p.events == sorted_events(p.events) for p in Project.open(path).score.parts)


@pytest.fixture
def path(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, parts="piano", bars=5)
    ops.edit(path, ["write b1 | R1: 1 C5 1 | L1: 1 C3 1", "write b2 | R1: 1 D5 1 | R2: 1 E4 1 | L1: 1 D3 1", "write b4 | R1: 1 F5 1 | L1: 1 F3 1"])
    ops.edit(path, ["dyn R/b1.1 p"])
    return path


def test_an_edit_after_invert_changes_its_bar_only(path):
    before = ops.show_text(path)["text"]
    ops.invert(path, 1)
    assert in_voices(path) and ops.show_text(path)["text"] == before
    assert ops.write(path, "R1 b3: G5/1")["bars"] == [3]
    assert "R2 b2: E4/1" in ops.show_text(path)["text"]
    ops.undo(path)
    assert ops.show_text(path)["text"] == before


def test_an_edit_after_merge_changes_its_bar_only(path, tmp_path):
    a, b, out = (str(tmp_path / f"{x}.clef") for x in ("mine", "yours", "out"))
    for name, line in ((a, "R1 b3: G5/1"), (b, "L1 b5: C3/1")):
        ops.flatten(path, name)
        ops.write(name, line)
    ops.flatten(path, str(tmp_path / "base.clef"))
    ops.merge(str(tmp_path / "base.clef"), a, b, output=out)
    first = ops.show_text(out)["text"]
    assert in_voices(out) and ops.write(out, "R1 b4: A5/1")["bars"] == [4]
    ops.undo(out)
    assert ops.show_text(out)["text"] == first


def test_a_project_saved_bar_by_bar_is_read_and_goes_on(path, monkeypatch):
    before = ops.show_text(path)["text"]
    with monkeypatch.context() as old:                      # as 0.3.0a1 stored it
        old.setattr(merge, "sorted_events", tuple)
        ops.invert(path, 1)
        assert in_voices(path) and ops.show_text(path)["text"] == before
    assert ops.write(path, "R1 b3: G5/1")["bars"] == [3]
    for version in range(5):
        assert ops.show_text(path, version=version)["text"]
    ops.undo(path)
    assert ops.show_text(path)["text"] == before
    ops.compact(path, 0)
    ops.restore(path, 0)


def test_random_edits_after_invert(tmp_path):
    rng = random.Random(4)
    for n in range(25):
        path = str(tmp_path / f"{n}.clef")
        ops.new(path, parts="violin,piano", bars=6)
        for _ in range(4):
            lane = rng.choice(("violin.11", "violin.12", "piano.R1", "piano.R2", "piano.L1"))
            ops.write(path, f"{lane} b{rng.randint(1, 6)}: {rng.choice('CDEFG')}4/2 {rng.choice('CDEFG')}4")
        versions = {k: ops.show_text(path, version=k)["text"] for k in range(5)}
        ops.invert(path, 3)
        assert ops.show_text(path)["text"] == versions[3]
        bar = rng.randint(1, 6)
        assert set(ops.write(path, f"piano.R1 b{bar}: B4/1")["bars"]) <= {bar}
        ops.undo(path)
        assert ops.show_text(path)["text"] == versions[3]
