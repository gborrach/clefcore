"""End repeats with no start sign: where they go back to, the warning and the repair."""
from dataclasses import replace

import pytest

from clefcore import Project
from clefcore.editing.edit import apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.model import Movement, new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.repair import apply, find
from clefcore.score.unfold import playing_order
from clefcore.score.validate import validate


def score(ends, starts=(), voltas=(), bars=6):
    s = new_score(parse_meter("4/4"), parse_key("C"), bars, ("violin",))
    if voltas:
        s = apply_batch(s, [f"volta b{bar} {numbers}" for bar, numbers in voltas]).score
    return replace(s, bars=tuple(replace(b, repeat_end=2 if k in ends else 0, repeat_start=k in starts)
                                 for k, b in enumerate(s.bars, 1)))


def order(s):
    return "".join(str(i + 1) for i in playing_order(s))


@pytest.mark.parametrize("ends, starts, voltas, played", [
    ([2, 4], [], [], "1212343456"),
    ([2, 4], [3], [], "1212343456"),
    ([3, 6], [], [(3, "1"), (4, "2")], "1231245656"),                 # after first and second endings
    ([3, 4, 6], [], [(3, "1"), (4, "2")], "1231245656"),              # the second ending has a sign too
    ([3, 6], [], [(3, "1")], "12312456456"),                          # a first ending alone
    ([3, 6], [1, 2], [(3, "1"), (4, "2")], "12324561232456"),         # inside another repeat
])
def test_where_a_repeat_goes_back_to(ends, starts, voltas, played):
    assert order(score(ends, starts, voltas)) == played


def test_a_missing_start_is_reported_and_repaired():
    s = score([2, 4])
    (issue,) = validate(s)
    assert (issue.level, issue.where) == ("warning", "b4") and "goes back to b3" in issue.message
    assert [(r.code, r.where, r.fix) for r in find(s)] == [("repeat-start", "b4", "add a start sign at b3")]
    fixed = apply(s, ("repeat-start",))
    assert [b.number for b in fixed.bars if b.repeat_start] == [3]
    assert order(fixed) == order(s) and not validate(fixed) and not find(fixed)


@pytest.mark.parametrize("s", [score([2]), score([2, 4], [3]), score([6], [4]), score([])])
def test_other_repeats_give_no_warning(s):
    assert not validate(s) and not find(s)


def test_a_repeat_stays_in_its_movement():
    s = replace(score([5]), movements=(Movement("One", 0), Movement("Two", 3)))
    assert order(s) == "12345456" and not validate(s)


def test_import_warns_and_repair_writes_a_new_version(tmp_path):
    path = tmp_path / "a.musicxml"
    path.write_text(to_musicxml(score([2, 4])), encoding="utf-8")
    assert not any(b.repeat_start for b in read_musicxml(path)[0].bars)      # import adds nothing
    song = Project.import_file(path, tmp_path / "a.clef")
    assert "b4" in song.check()["warnings"][0]
    assert song.repair("repeat-start", dry_run=True)["repairs"][0]["fix"] == "add a start sign at b3"
    assert song.repair("repeat-start")["changed"] and not song.check()["warnings"]
    song.export(tmp_path / "b.musicxml")
    assert (tmp_path / "b.musicxml").read_text(encoding="utf-8").count('<repeat direction="forward"/>') == 1
