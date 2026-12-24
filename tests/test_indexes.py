"""Indexes kept on immutable objects give what a full computation gives."""
import random
from dataclasses import replace
from fractions import Fraction as Q

import pytest

from clefcore.editing.edit import apply_batch
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import validate

from helpers import empty

PIANO_BAR = ("write b{n} | piano.R1: 1 C5 1/4; 2 D5+F5 1/8; 2+1/8 E5~ 1/8; 3 E5 1/4; 4 G5 1/4 "
             "| piano.L1: 1 C3 1/2; 3 r 1/2")


def _score():
    s = empty(bars=12, parts=("piano", "violin"))
    return apply_batch(s, [PIANO_BAR.format(n=n) for n in range(1, 13)]
                       + ["write b2 | violin.11: 1 A4 1/2; 3 B4 1/2", "write b3 | piano.R2: 1 G4 1/2; 3 A4 1/2"]).score


EDITS = ["dyn piano.R/b{n}.1 p", "cresc piano.R/b{n}.1 b{n}.4", "slur piano.R1/b{n}.1 b{n}.3",
         "transpose b{n} up M2", "mark piano.R1/b{n}.1 staccato", 'text violin/b{n}.1 "dolce"',
         "velocity piano.R1/b{n}.1 90", "dyn violin/b{n}.1 f"]


def test_checks_kept_from_one_score_to_the_next_match_a_full_check():
    rng = random.Random(7)
    score = _score()
    validate(score)
    for _ in range(40):
        command = rng.choice(EDITS).format(n=rng.randrange(1, 13))
        score = apply_batch(score, [command]).score
        assert validate(score) == validate(replace(score)), command    # replace: a Score with no kept checks


def test_kept_checks_still_find_a_broken_note():
    score = _score()
    validate(score)
    part = score.part("piano")
    broken = replace(part, events=tuple(e for e in part.events if not (e.onset == score.ticks(Q(3, 2)) and (e.staff, e.voice) == (1, 1))))
    found = validate(score.with_part(broken))
    assert found == validate(replace(score.with_part(broken))) and any(i.level == "error" for i in found)


def test_lane_and_window_match_a_filter():
    rng = random.Random(3)
    score = _score()
    for part in score.parts:
        for staff in (1, 2):
            for voice in (1, 2, 3):
                lane = tuple(e for e in part.events if (e.staff, e.voice) == (staff, voice))
                assert part.lane(staff, voice) == lane
                for _ in range(30):
                    a = Q(rng.randrange(0, 200), rng.choice([1, 2, 3, 4, 8]))
                    b = a + Q(rng.randrange(0, 40), rng.choice([1, 2, 4]))
                    assert part.window(staff, voice, a, b) == tuple(e for e in lane if a <= e.onset < b)


def test_tie_index_is_built_only_for_tied_notes(monkeypatch):
    import clefcore.score.validate as validation
    score = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    score = apply_batch(score, ["write b1 | 11: 1 C5 1"]).score
    calls = []
    original = validation.main_at

    def counted(part):
        calls.append(part.id)
        return original(part)

    monkeypatch.setattr(validation, "main_at", counted)
    validate(replace(score))
    assert calls == []


def test_bar_groups_reused_when_only_part_directions_change():
    score = replace(_score())
    assert score.ready_bar_events("piano") is None
    groups = score.bar_events("piano")
    updated = apply_batch(score, ["dyn piano.R/b1.1 p"]).score
    assert updated.part("piano").events is score.part("piano").events
    assert updated.ready_bar_events("piano") is groups
    part = updated.part("piano")
    changed = updated.with_part(replace(part, events=part.events[:-1]))
    assert changed.ready_bar_events("piano") is None


def test_change_indexes_match_scan_and_follow_map_identity():
    from clefcore.score.pitch import parse_meter, parse_key
    base = _score()
    meters = ((0, parse_meter("4/4")), (2, parse_meter("3/4")), (2, parse_meter("6/8")))
    keys = ((0, parse_key("C")), (2, parse_key("G")), (2, parse_key("D")))
    score = replace(base, meters=meters, keys=keys)
    for i in range(-1, 5):
        assert score.meter_at(i) == next((v for n, v in reversed(meters) if n <= i), meters[0][1])
        assert score.key_at(i) == next((v for n, v in reversed(keys) if n <= i), keys[0][1])
    derived = score.derive(next_id=score.next_id + 1)
    assert derived._meter_positions is score._meter_positions
    assert derived._key_positions is score._key_positions
    unsorted = replace(score, meters=(meters[0], meters[2], (1, meters[1][1])),
                       keys=(keys[0], keys[2], (1, keys[1][1])))
    assert unsorted.meter_at(3) == meters[1][1]
    assert unsorted.key_at(3) == keys[1][1]


def test_events_at_matches_cold_and_warm_groups():
    from dataclasses import replace
    from clefcore.editing.edit import _events_at
    from clefcore.editing.cleftext import parse_address
    from clefcore.score.pitch import MusicError

    score = new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano",))
    score = apply_batch(score, ["write b1 | R1: 1 C5 1/2; 3 r 1/2 | R2: 1 E5 1/2; 3 r 1/2",
                                "write b2 | R1: 1 D5 1"]).score
    cold = replace(score)
    warm = replace(score)
    warm.bar_events("piano")
    for address in ("R1/b1.1", "R2/b1.1", "R1/b2.1"):
        assert _events_at(cold, parse_address(address)) == _events_at(warm, parse_address(address))
    for candidate in (cold, warm):
        with pytest.raises(MusicError, match="several events"):
            _events_at(candidate, parse_address("b1.1"))
        with pytest.raises(MusicError, match="no note"):
            _events_at(candidate, parse_address("R1/b1.3"))
