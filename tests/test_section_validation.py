"""Section reuse must agree with the detailed validator, even after moving bars."""
from dataclasses import replace
from importlib import import_module

import pytest

from clefcore.editing.edit import apply_batch
from clefcore.editing.join import join
from clefcore.editing.overlay import overlay
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter, parse_pitch

validation = import_module("clefcore.score.validate")


def passage():
    score = new_score(parse_meter("4/4"), parse_key("C"), 4, ("violin",))
    return apply_batch(score, [f"write b{n} | 11: 1 C5 1/2; 3 D5 1/2"
                               for n in range(1, 5)]).score


def detailed(score, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(validation, "_plain_lane_valid", lambda *args: False)
        return validation.validate(replace(score))


def test_join_overlay_and_edits_reuse_relative_sections(monkeypatch):
    score = passage()
    validation._plain_bar_valid.cache_clear()
    assert validation.validate(replace(score)) == detailed(score, monkeypatch) == []
    before = validation._plain_bar_valid.cache_info()
    joined = join(score, score)
    overlaid = overlay(score, score)
    assert joined.valid and overlaid.valid
    after = validation._plain_bar_valid.cache_info()
    assert after.hits > before.hits
    assert after.misses == before.misses
    edited = apply_batch(score, ["transpose b2 up M2"]).score
    for result in (joined.score, overlaid.score, edited):
        assert validation.validate(replace(result)) == detailed(result, monkeypatch)


@pytest.mark.parametrize("change", ["gap", "overlap", "crossing", "duplicate-id", "tie",
                                    "range", "mark", "missing", "instrument", "resolution"])
def test_section_reuse_preserves_errors_and_warnings(change, monkeypatch):
    score = passage()
    validation.validate(score)
    part = score.parts[0]
    events = list(part.events)
    first = events[0]
    if change == "gap":
        events[0] = replace(first, duration=first.duration - 1)
    elif change == "overlap":
        events[0] = replace(first, duration=first.duration + 1)
    elif change == "crossing":
        events[1] = replace(events[1], duration=events[1].duration + 1)
    elif change == "duplicate-id":
        events[1] = replace(events[1], id=first.id)
    elif change == "tie":
        events[0] = replace(first, heads=(replace(first.heads[0], tie=True),))
    elif change == "range":
        events[0] = replace(first, heads=(replace(first.heads[0], pitch=parse_pitch("C2")),))
    elif change == "mark":
        events[0] = replace(first, marks=("invalid-mark",))
    elif change == "missing":
        events = events[2:]
    elif change == "instrument":
        part = replace(part, changes=((score.bars[1].start, "piccolo"),))
    else:
        score = score.derive(tpq=score.tpq * 2)
    changed = score.derive(parts=(replace(part, events=tuple(events)),))
    assert validation.validate(changed) == detailed(changed, monkeypatch)


def test_resolution_change_invalidates_whole_part_cache(monkeypatch):
    score = passage()
    validation.validate(score)
    changed = score.derive(tpq=score.tpq * 3)
    assert changed.parts is score.parts
    assert changed.bars is score.bars
    assert not changed.part_checks_
    assert validation.validate(changed) == detailed(changed, monkeypatch)
