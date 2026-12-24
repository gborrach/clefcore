"""Named diagnostics and the repairs that fix them.

`find` names each repairable diagnostic with the affected note and the proposed change; `apply`
makes the selected ones and nothing else. The `repair` operation previews (dry run) or commits the
selected repairs as a new version. Scores on disk are always valid, so the invalid scores here are
built by rewriting events directly, bypassing validation.
"""
from __future__ import annotations

from dataclasses import replace

import pytest

from clefcore.editing.edit import apply_batch
from clefcore.editing.primitives import set_events
from clefcore.interface import ops
from clefcore.score.model import Event, Head, new_score
from clefcore.score.pitch import parse_key, parse_meter, parse_pitch
from clefcore.score.repair import CODES, apply, find
from clefcore.score.validate import errors, validate


def _base(bars=2, parts=("violin",)):
    return new_score(parse_meter("4/4"), parse_key("C"), bars, parts)


def _open_tie_score():
    """A tie on C4 in b1 that does not reach: b2 starts on D4."""
    s = apply_batch(_base(2), ["write b1 | 11: 1 C4 1", "write b2 | 11: 1 D4 1"]).score
    part = s.parts[0]
    e1 = next(e for e in part.events if e.onset == 0)
    e1 = replace(e1, heads=tuple(replace(h, tie=True) for h in e1.heads))
    return set_events(s, part, [e1 if e.id == e1.id else e for e in part.events])


def _gap_score():
    """b2 holds a half note, leaving the second half of the bar empty."""
    s = apply_batch(_base(2), ["write b1 | 11: 1 C4 1"]).score
    part = s.parts[0]
    b2 = s.bars[1]
    rest = next(e for e in part.events if e.onset == b2.start)
    s, (eid,) = s.new_ids()
    s, hids = s.new_ids("n", 1)
    half = Event(id=eid, staff=1, voice=1, onset=b2.start, duration=b2.length // 2,
                 heads=(Head(id=hids[0], pitch=parse_pitch("C4")),))
    return set_events(s, part, [half if e.id == rest.id else e for e in part.events])


def _overlap_score():
    """C4 in b1 runs past D4: its duration is stretched by one quarter."""
    s = apply_batch(_base(1), ["write b1 | 11: 1 C4 1/2; 3 D4 1/2"]).score
    part = s.parts[0]
    events = list(part.events)
    c4 = next(e for e in events if e.onset == 0)
    events[events.index(c4)] = replace(c4, duration=c4.duration + s.tpq)
    return set_events(s, part, events)


def _tie_and_gap_score():
    """An open tie in b1 and an empty voice in b3, so two repairs can be selected apart."""
    s = apply_batch(_base(3), ["write b1 | 11: 1 C4 1", "write b2 | 11: 1 D4 1",
                               "write b3 | 11: 1 C4 1"]).score
    part = s.parts[0]
    e1 = next(e for e in part.events if e.onset == 0)
    e1 = replace(e1, heads=tuple(replace(h, tie=True) for h in e1.heads))
    s = set_events(s, part, [e1 if e.id == e1.id else e for e in part.events])
    part = s.parts[0]
    b3 = s.bars[2]
    whole = next(e for e in part.events if e.onset == b3.start)
    s, (eid,) = s.new_ids()
    s, hids = s.new_ids("n", 1)
    half = Event(id=eid, staff=1, voice=1, onset=b3.start, duration=b3.length // 2,
                 heads=(Head(id=hids[0], pitch=parse_pitch("C4")),))
    return set_events(s, part, [half if e.id == whole.id else e for e in part.events])


def _reaching_tie_score():
    """A tie on C4 in b1 that reaches C4 in b2: valid, so not a repair."""
    return apply_batch(_base(2), ["write b1 | 11: 1 C4~ 1", "write b2 | 11: 1 C4 1"]).score


# ---- find names the diagnostics -----------------------------------------------------------------

def test_find_names_an_open_tie():
    repairs = find(_open_tie_score())
    assert [r.code for r in repairs] == ["open-tie"]
    r = repairs[0]
    assert r.where == "violin.11 b1"
    assert "C4" in r.problem and "does not reach" in r.problem
    assert r.fix == "drop the tie on C4"


def test_find_names_an_empty_voice():
    repairs = find(_gap_score())
    assert [r.code for r in repairs] == ["empty-voice"]
    r = repairs[0]
    assert r.where == "violin.11 b2"
    assert "does not fill" in r.problem
    assert r.fix == "fill the gaps with rests"


def test_find_names_an_overlap():
    repairs = find(_overlap_score())
    assert [r.code for r in repairs] == ["overlap"]
    r = repairs[0]
    assert r.where == "violin.11 b1"
    assert "runs past the next event" in r.problem
    assert "shorten" in r.fix and "where the next event begins" in r.fix


def test_find_names_nothing_in_a_valid_score():
    s = apply_batch(_base(2), ["write b1 | 11: 1 C4 1", "write b2 | 11: 1 D4 1"]).score
    assert not errors(validate(s))
    assert find(s) == []


def test_find_names_every_diagnostic_in_score_order():
    repairs = find(_tie_and_gap_score())
    assert [r.code for r in repairs] == ["open-tie", "empty-voice"]


# ---- apply makes the selected repairs ----------------------------------------------------------

def test_apply_open_tie_drops_the_tie():
    fixed = apply(_open_tie_score(), ("open-tie",))
    assert not errors(validate(fixed))
    assert find(fixed) == []
    assert not any(h.tie for e in fixed.parts[0].events for h in e.heads)


def test_apply_empty_voice_fills_the_gap():
    fixed = apply(_gap_score(), ("empty-voice",))
    assert not errors(validate(fixed))
    assert find(fixed) == []
    assert fixed.parts[0].events[-1].is_rest          # the gap is now a rest


def test_apply_overlap_trims_the_event():
    fixed = apply(_overlap_score(), ("overlap",))
    assert not errors(validate(fixed))
    assert find(fixed) == []


def test_apply_makes_only_the_selected_repairs():
    fixed = apply(_tie_and_gap_score(), ("open-tie",))
    assert [r.code for r in find(fixed)] == ["empty-voice"]     # the gap is left for a later repair
    assert not any(h.tie for e in fixed.parts[0].events for h in e.heads)


def test_apply_none_repairs_every_diagnostic():
    fixed = apply(_tie_and_gap_score(), None)
    assert not errors(validate(fixed))
    assert find(fixed) == []


def test_apply_with_no_matching_code_changes_nothing():
    s = _gap_score()
    assert apply(s, ("open-tie",)) is s


# ---- corner cases ------------------------------------------------------------------------------

def test_a_reaching_tie_is_not_an_open_tie():
    s = _reaching_tie_score()
    assert not errors(validate(s))
    assert find(s) == []


def test_an_unused_voice_is_left_alone():
    # voice 1 fills both bars and voice 2 is never written: no empty-voice repair
    s = apply_batch(_base(2), ["write b1 | 11: 1 C4 1", "write b2 | 11: 1 D4 1"]).score
    assert not errors(validate(s))
    assert [r.code for r in find(s) if r.code == "empty-voice"] == []


# ---- the repair operation ----------------------------------------------------------------------

def _invalid_project(tmp_path, name="r.clef"):
    """A project on disk whose score has an open tie, committed past validation."""
    from clefcore.history.project import Project
    path = str(tmp_path / name)
    score = apply_batch(_base(2), ["write b1 | 11: 1 C4 1", "write b2 | 11: 1 D4 1"]).score
    project = Project.create(path, score, "user")
    part = project.score.parts[0]
    e1 = next(e for e in part.events if e.onset == 0)
    e1 = replace(e1, heads=tuple(replace(h, tie=True) for h in e1.heads))
    project.commit(set_events(project.score, part, [e1 if e.id == e1.id else e for e in part.events]),
                   "user", "introduce an open tie", [], [])
    return path


def test_repair_dry_run_previews_and_changes_nothing(tmp_path):
    from clefcore.history.project import Project
    path = _invalid_project(tmp_path)
    before = Project.open(path).version
    out = ops.repair(path, dry_run=True)
    assert out["dry_run"] and out["changed"] and out["version"] == before
    assert [r["code"] for r in out["repairs"]] == ["open-tie"]
    assert Project.open(path).version == before          # nothing committed


def test_repair_applies_the_selected_repairs_and_commits(tmp_path):
    from clefcore.history.project import Project
    path = _invalid_project(tmp_path)
    before = Project.open(path).version
    out = ops.repair(path, "open-tie")
    assert out["changed"] and out["version"] == before + 1
    assert [r["code"] for r in out["repairs"]] == ["open-tie"]
    assert not errors(validate(Project.open(path).score))


def test_repair_rejects_an_unknown_code(tmp_path):
    path = _invalid_project(tmp_path, "bad.clef")
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.repair(path, "bogus")
    assert exc.value.code == 2
    assert "bogus" in exc.value.message and "open-tie" in exc.value.message


def test_repair_reports_nothing_for_a_valid_score(tmp_path):
    path = str(tmp_path / "ok.clef")
    ops.new(path, bars=2, parts="violin")
    ops.write(path, "b1 | 11: 1 C4 1\nb2 | 11: 1 D4 1")
    out = ops.repair(path)
    assert not out["changed"] and "no repairable" in out["reason"]


def test_repair_is_reachable_from_the_python_api(tmp_path):
    from clefcore import Project
    from clefcore.history.project import Project as History
    path = _invalid_project(tmp_path, "api.clef")
    out = Project.open(path).repair("open-tie")
    assert out["changed"] and [r["code"] for r in out["repairs"]] == ["open-tie"]
    assert not errors(validate(History.open(path).score))


# ---- the issue's example -----------------------------------------------------------------------

def test_the_issue_example_show_then_apply_one_repair(tmp_path):
    # check a voice with an unmatched internal tie, show the affected note and the proposed change,
    # then apply only the selected repair
    path = _invalid_project(tmp_path, "issue.clef")
    preview = ops.repair(path, dry_run=True)
    shown = preview["repairs"][0]
    assert shown["where"] == "violin.11 b1"                 # the affected note
    assert "C4" in shown["problem"] and shown["fix"]        # the proposed change
    ops.repair(path, "open-tie")                            # apply only the selected repair
    assert ops.check(path)["valid"]                         # the score is valid again
    assert not errors(validate(_open(path)))


def _open(path):
    from clefcore.history.project import Project
    return Project.open(path).score

def test_overlapping_hairpins_preview_and_selective_repair(tmp_path):
    from clefcore.history.project import Project
    from clefcore.score.model import Span
    score = _base()
    part = score.parts[0]
    score, ids = score.new_ids("s", 3)
    spans = (Span(ids[0], "cresc", 1, 1, 0, 5), Span(ids[1], "dim", 1, 1, 3, 6),
             Span(ids[2], "cresc", 1, 1, 5, 8))
    score = score.with_part(replace(part, spans=spans))
    path = str(tmp_path / "marks.clef")
    Project.create(path, score, "user")
    preview = ops.repair(path, "overlapping-mark", dry_run=True)
    assert len(preview["repairs"]) == 2
    assert Project.open(path).score.parts[0].spans == spans
    assert not ops.repair(path, "overlap")["changed"]
    ops.repair(path, "overlapping-mark")
    fixed = Project.open(path).score
    assert [s.end for s in fixed.parts[0].spans] == [3, 5, 8]
    assert not find(fixed)


@pytest.mark.parametrize("changes", [dict(start=0), dict(start=4), dict(voice=2), dict(kind="pedal")])
def test_ambiguous_adjacent_and_independent_marks_are_preserved(changes):
    from clefcore.score.model import Span
    score = _base()
    first = Span(100, "cresc", 1, 1, 0, 4)
    other = replace(Span(101, "dim", 1, 1, 2, 6), **changes)
    score = score.with_part(replace(score.parts[0], spans=(first, other)))
    assert not find(score)


def test_loose_marks_and_double_notes_are_repaired():
    from clefcore.score.model import Direction, Span
    s = apply_batch(_base(2), ["write b1 | 11: 1 C4+E4 1/2; 3 D4 1/2", "slur b1.1 b1.3", "dyn b1.1 p"]).score
    part = s.parts[0]
    half = s.bars[0].length // 2
    double = [replace(e, heads=(*e.heads, replace(e.heads[0], id=900, fingering="3"))) if e.onset == 0 and e.heads else e for e in part.events]
    s = set_events(s, part, double)
    part = s.parts[0]
    s = s.with_part(replace(part, spans=(*part.spans, Span(901, "slur", 1, 1, half, s.bars[1].start), Span(902, "cresc", 1, 0, 0, s.end + 1)),
                            directions=(*part.directions, Direction(903, "text", 2, 0, "x"))))
    assert errors(validate(s))
    assert [(r.code, r.where) for r in find(s)] == [("loose-mark", "violin s000901"), ("loose-mark", "violin s000902"),
                                                    ("loose-mark", "violin d000903"), ("double-note", "violin.11 b1")]
    fixed = apply(s)
    assert not errors(validate(fixed)) and not find(fixed)
    assert [(h.pitch.name, h.fingering) for h in fixed.parts[0].events[0].heads] == [("C4", "3"), ("E4", "")]
    assert [x.kind for x in fixed.parts[0].spans] == ["slur"] and [d.value for d in fixed.parts[0].directions] == ["p"]


def test_every_repair_is_named_wherever_repairs_are_described():
    from pathlib import Path
    from clefcore.interface.operations import BY_NAME
    root = Path(__file__).parents[1]
    texts = {"help": BY_NAME["repair"].params[0].help, "guide": ops.guide()["text"],
             "docs/Invariants.md": (root / "docs" / "Invariants.md").read_text(encoding="utf-8")}
    assert not [(where, code) for where, text in texts.items() for code in CODES if code not in text]
