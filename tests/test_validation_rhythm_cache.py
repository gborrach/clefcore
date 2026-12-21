"""The validation rhythm cache must preserve the notation diagnostics."""
from clefcore.score.notation import tuplet_groups
from clefcore.score.validate import _implicit_group_problem


def test_cached_rhythms_match_uncached_diagnostics():
    for tpq in (12, 24, 480):
        for durations in ((tpq,), (tpq // 3,) * 3, (tpq // 3,), (tpq // 2, tpq // 2)):
            expected = tuplet_groups(list(durations), tpq)[1]
            assert _implicit_group_problem(durations, tpq) == expected
            assert _implicit_group_problem(durations, tpq) == expected
