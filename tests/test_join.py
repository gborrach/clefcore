"""Joining two independent scores end to end, the second following the first (#37)."""
from dataclasses import replace

import pytest

from clefcore import Project as Project_
from clefcore.interface import ops
from clefcore.editing.edit import apply_command
from clefcore.score.join import JoinError, join
from clefcore.history.project import Project
from clefcore.score.model import Head, new_score
from clefcore.score.pitch import parse_key, parse_meter, parse_pitch


def test_unshifted_part_is_reused():
    from clefcore.score.join import _shift_part
    part = _score().parts[0]
    assert _shift_part(part, 0, 0, 0) is part
    assert _shift_part(part, 0, 0, 1) != part


def _score(meter="4/4", key="C", bars=4, parts=("violin",)):
    return new_score(parse_meter(meter), parse_key(key), bars, parts)


def _project(tmp_path, name, score):
    path = str(tmp_path / f"{name}.clef")
    Project.create(path, score, "user", "test")
    return path


def _notes(score, bar_number):
    """The (offset, pitches) of the sounding notes in one bar of the first part."""
    bar = next(b for b in score.bars if b.number == bar_number)
    out = []
    for part in score.parts:
        for e in part.events:
            if bar.start <= e.onset < bar.end and e.heads:
                out.append((e.onset - bar.start, tuple(h.pitch.name for h in e.heads)))
    return out


# ---- the core join ----------------------------------------------------------------------------

def test_the_second_score_follows_the_first():
    a = apply_command(_score("4/4", bars=8), "write b1 | 11: 1 C5 1/2; 3 r 1/2")
    b = apply_command(_score("3/4", bars=16), "write b1 | 11: 1 D5 1/2; 3 r 1/4")
    r = join(a, b)
    assert r.valid and r.conflicts == ()
    assert len(r.score.bars) == 24 and r.score.bars[-1].number == 24
    assert r.join_bar == 9
    assert _notes(r.score, 1) == [(0, ("C5",))]          # the intro keeps its note
    assert _notes(r.score, 9) == [(0, ("D5",))]          # the theme's first note lands at bar 9


def test_a_meter_change_at_the_join_is_reported():
    r = join(_score("4/4", bars=8), _score("3/4", bars=16))
    assert {"kind": "meter", "bar": 9, "from": "4/4", "to": "3/4"} in r.changes


def test_a_key_change_at_the_join_is_reported():
    r = join(_score("4/4", "C", bars=4), _score("4/4", "G", bars=4))
    assert {"kind": "key", "bar": 5, "from": "C", "to": "G"} in r.changes


def test_a_tempo_at_the_start_of_the_second_is_reported():
    b = apply_command(_score(bars=4), 'tempo b1 120 "Allegro"')
    r = join(_score(bars=4), b)
    assert any(c["kind"] == "tempo" and c["bpm"] == 120.0 for c in r.changes)


def test_no_change_is_reported_when_the_second_score_matches():
    r = join(_score("4/4", "C", bars=4), _score("4/4", "C", bars=4))
    assert r.changes == ()


def test_a_part_new_in_the_second_score_is_added():
    b = apply_command(_score(bars=4), "add instrument cello")
    r = join(_score(bars=4), b)
    assert r.valid and [p.id for p in r.score.parts] == ["violin", "cello"]
    assert ("cello", None) in r.mapping


def test_a_part_only_in_the_first_score_continues():
    a = apply_command(_score(bars=4), "add instrument cello")
    r = join(a, _score(bars=4))
    assert r.valid and [p.id for p in r.score.parts] == ["violin", "cello"]


def test_a_part_matched_by_instrument_joins_the_first():
    b = _score(bars=4)
    b = replace(b, parts=(replace(b.parts[0], id="vn"),))
    r = join(_score(bars=4), b)
    assert r.valid and ("vn", "violin") in r.mapping
    assert [p.id for p in r.score.parts] == ["violin"]


# ---- what blocks the join ---------------------------------------------------------------------

def test_an_ambiguous_part_match_blocks_the_join():
    a = apply_command(_score(bars=4), "add instrument violin")          # violin, violin2
    b = _score(bars=4)
    b = replace(b, parts=(replace(b.parts[0], id="vn"),))
    r = join(a, b)
    assert not r.valid and r.score is None
    assert [c.kind for c in r.conflicts] == ["ambiguous-part"]


def test_a_staff_count_mismatch_blocks_the_join():
    b = _score(bars=4)
    b = replace(b, parts=(replace(b.parts[0], staves=2),))
    r = join(_score(bars=4), b)
    assert not r.valid and [c.kind for c in r.conflicts] == ["staves"]


def test_a_tie_running_past_the_first_score_blocks_the_join():
    a = _score(bars=4)
    last = a.bars[-1]
    part = a.parts[0]
    tied = replace(part.events[0], onset=last.start, heads=(Head(900, parse_pitch("C5"), tie=True),))
    a = replace(a, parts=(replace(part, events=(tied,)),))
    r = join(a, _score(bars=4))
    assert not r.valid and [c.kind for c in r.conflicts] == ["open-tie"]


def test_a_tie_opening_the_second_score_blocks_the_join():
    b = _score(bars=4)
    part = b.parts[0]
    tied = replace(part.events[0], onset=b.bars[0].start, heads=(Head(901, parse_pitch("D5"), tie_stop=True),))
    b = replace(b, parts=(replace(part, events=(tied,)),))
    r = join(_score(bars=4), b)
    assert not r.valid and [c.kind for c in r.conflicts] == ["open-tie"]


def test_a_repeat_at_the_boundary_blocks_the_join():
    a = _score(bars=4)
    a = replace(a, bars=(*a.bars[:-1], replace(a.bars[-1], repeat_start=True)))
    assert [c.kind for c in join(a, _score(bars=4)).conflicts] == ["repeat"]
    b = _score(bars=4)
    b = replace(b, bars=(replace(b.bars[0], repeat_end=2), *b.bars[1:]))
    assert [c.kind for c in join(_score(bars=4), b).conflicts] == ["repeat"]


def test_joining_an_empty_score_is_refused():
    empty = replace(_score(bars=1), bars=())
    with pytest.raises(JoinError):
        join(empty, _score(bars=1))


# ---- the join operation -----------------------------------------------------------------------

def test_join_writes_a_project_and_leaves_both_inputs(tmp_path):
    a = _project(tmp_path, "intro", _score("4/4", bars=8))
    b = _project(tmp_path, "theme", _score("3/4", bars=16))
    before = (open(a, "rb").read(), open(b, "rb").read())
    out = str(tmp_path / "piece.clef")
    r = ops.join(a, b, output=out)
    assert r["valid"] and r["bar_count"] == 24 and r["join_bar"] == 9
    assert ops.info(out)["bar_count"] == 24
    assert (open(a, "rb").read(), open(b, "rb").read()) == before   # both inputs unchanged


def test_join_dry_run_writes_nothing(tmp_path):
    a = _project(tmp_path, "intro", _score("4/4", bars=8))
    b = _project(tmp_path, "theme", _score("3/4", bars=16))
    r = ops.join(a, b, dry_run=True)
    assert r["dry_run"] and r["valid"] and r["join_bar"] == 9
    assert r["mapping"] == [{"part": "violin", "joins": "violin"}]
    assert not (tmp_path / "piece.clef").exists()


def test_join_needs_an_output_to_write(tmp_path):
    a = _project(tmp_path, "intro", _score(bars=4))
    b = _project(tmp_path, "theme", _score(bars=4))
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.join(a, b)
    assert exc.value.code == 2


def test_join_refuses_to_write_an_invalid_join(tmp_path):
    a = _project(tmp_path, "intro", _score(bars=4))
    b_score = replace(_score(bars=4), parts=(replace(_score(bars=4).parts[0], staves=2),))
    b = _project(tmp_path, "theme", b_score)
    out = str(tmp_path / "piece.clef")
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.join(a, b, output=out)
    assert exc.value.code == 5 and [c["kind"] for c in exc.value.details["conflicts"]] == ["staves"]
    assert not (tmp_path / "piece.clef").exists()


def test_join_dry_run_reports_an_invalid_join_without_writing(tmp_path):
    a = _project(tmp_path, "intro", _score(bars=4))
    b_score = replace(_score(bars=4), parts=(replace(_score(bars=4).parts[0], staves=2),))
    b = _project(tmp_path, "theme", b_score)
    r = ops.join(a, b, dry_run=True)
    assert not r["valid"] and r["preview"] == "" and [c["kind"] for c in r["conflicts"]] == ["staves"]

def test_join_covers_absent_staves_and_restores_instrument():
    from clefcore.score.validate import validate, errors
    a = apply_command(_score(), "change instrument violin/b2 clarinet-bb")
    b = _score(parts=("violin", "piano"))
    s = join(a, b).score
    assert not errors(validate(s))
    assert s.part("violin").instrument_at(a.end) == "violin"
    assert sum(e.hidden for e in s.part("piano").events) == 8


def test_partial_voice_cannot_be_joined():
    assert not join(_score(), apply_command(_score(), "write b1 | 11: 1 D5 1/2")).valid


# ---- more than two scores ----------------------------------------------------------------------

def _written(tmp_path, name, *commands, bars=2, parts=("violin",), meter="3/4"):
    score = _score(meter, bars=bars, parts=parts)
    for c in commands:
        score = apply_command(score, c)
    return _project(tmp_path, name, score)


def test_many_scores_in_one_call_are_the_joins_one_by_one(tmp_path):
    a = _written(tmp_path, "a", "write 11 b1: C5/4 D5 E5", "clef violin/b2 alto")
    b = _written(tmp_path, "b", "write 11 b1: F5/4 G5 A5", "slur b1.1 b1.3", "key b2 G")
    c = _written(tmp_path, "c", "write violin.11 b2: B5/2.", "write cello.11 b1: C3/2.", parts=("violin", "cello"))
    out = [str(tmp_path / f"{x}.clef") for x in ("ab", "abc", "all")]
    ops.join(a, b, output=out[0])
    ops.join(out[0], c, output=out[1])
    said = ops.join(a, b, [c], output=out[2])
    assert ops.show_text(out[2], long=True)["text"] == ops.show_text(out[1], long=True)["text"]
    assert ops.view(out[2], "graphics")["graphics"] == ops.view(out[1], "graphics")["graphics"]
    assert (said["join_bar"], said["bar_count"]) == (3, 6)
    assert said["more"] == [{"file": c, "join_bar": 5, "mapping": [{"part": "violin", "joins": "violin"}, {"part": "cello", "joins": None}]}]
    assert [x["bar"] for x in said["changes"]] == [5]                       # back from G to C


def test_the_score_that_cannot_follow_is_named(tmp_path):
    a, b = _written(tmp_path, "a"), _written(tmp_path, "b")
    bad = _project(tmp_path, "bad", replace(s := _score("3/4", bars=2), bars=(replace(s.bars[0], repeat_end=2), *s.bars[1:])))
    out = str(tmp_path / "all.clef")
    with pytest.raises(ops.ClefcoreError, match="at .*bad.clef") as said:
        ops.join(a, b, [bad, a], output=out)
    assert said.value.code == 5 and not (tmp_path / "all.clef").exists()
    dry = ops.join(a, b, [bad, a], dry_run=True)
    assert not dry["valid"] and [x["file"] for x in dry["more"]] == [bad]


def test_one_more_score_may_be_given_as_a_project(tmp_path):
    a = Project_(_written(tmp_path, "a"))
    said = Project_.join(a, a, [a, a], output=str(tmp_path / "all.clef"))
    assert said["bar_count"] == 8 and [x["join_bar"] for x in said["more"]] == [5, 7]
    with pytest.raises(ops.ClefcoreError, match="more must be a list of strings"):
        ops.join(a.path, a.path, a.path, output=str(tmp_path / "x.clef"))


def test_the_command_line_takes_the_scores_before_and_after_the_options(tmp_path, capsys):
    from clefcore.interface import cli
    a, b, c = (_written(tmp_path, x) for x in "abc")
    assert cli.main(["join", a, b, "--output", str(tmp_path / "all.clef"), c]) == 0
    said = capsys.readouterr().out
    assert "the second score starts at b3" in said and f"{c} starts at b5" in said and "6 bars" in said
