"""Three-way merge of two descendants of one score, and the reversible per-bar diff (#12)."""
import pytest

from clefcore.interface import ops
from clefcore.editing.edit import apply_batch, bar_contents
from clefcore.editing.merge import MergeError, apply_patch, diff, three_way
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter


def _base(bars=8):
    return new_score(parse_meter("4/4"), parse_key("C"), bars, ("flute",), meta={"title": "T"})


def _edited(score, *commands):
    return apply_batch(score, list(commands)).score


# ---- three-way merge ---------------------------------------------------------------------------

def test_a_bar_one_side_changed_takes_that_side():
    base = _base()
    a = _edited(base, "dyn b2 p")
    b = _edited(base, "dyn b4 f")
    r = three_way(base, a, b)
    assert r.clean and r.conflicts == ()
    merged = bar_contents(r.score)
    assert merged[2] == bar_contents(a)[2] and merged[4] == bar_contents(b)[4]
    assert merged[1] == bar_contents(base)[1]


def test_a_bar_both_changed_the_same_way_is_not_a_conflict():
    base = _base()
    a = _edited(base, "dyn b2 p")
    b = _edited(base, "dyn b2 p")
    r = three_way(base, a, b)
    assert r.clean
    assert bar_contents(r.score)[2] == bar_contents(a)[2]


def test_a_bar_both_changed_differently_is_a_conflict_left_at_the_base():
    base = _base()
    a = _edited(base, "dyn b2 p")
    b = _edited(base, "dyn b2 f")
    r = three_way(base, a, b)
    assert not r.clean
    assert [(c.bar, c.parts) for c in r.conflicts] == [(2, ("flute",))]
    assert bar_contents(r.score)[2] == bar_contents(base)[2]     # the unresolved edit is not applied


def test_independent_bars_merge_and_a_shared_bar_conflicts_together():
    base = _base()
    a = _edited(base, "dyn b2 p", "dyn b6 mp")
    b = _edited(base, "dyn b4 f", "dyn b6 mf")
    r = three_way(base, a, b)
    assert [c.bar for c in r.conflicts] == [6]
    merged = bar_contents(r.score)
    assert merged[2] == bar_contents(a)[2] and merged[4] == bar_contents(b)[4]
    assert merged[6] == bar_contents(base)[6]


def test_merge_needs_the_same_bars():
    base = _base(8)
    other = _base(10)
    with pytest.raises(MergeError, match="different bars"):
        three_way(base, _edited(base, "dyn b2 p"), other)


def test_merge_needs_the_same_parts():
    base = _base()
    other = new_score(parse_meter("4/4"), parse_key("C"), 8, ("violin",))
    with pytest.raises(MergeError, match="different parts"):
        three_way(base, base, other)


# ---- the reversible per-bar diff ----------------------------------------------------------------

def test_diff_applies_forward_and_back():
    base = _base()
    a = _edited(base, "dyn b2 p")
    patch = diff(base, a)
    assert apply_patch(base, patch).bars == a.bars
    assert bar_contents(apply_patch(base, patch))[2] == bar_contents(a)[2]
    assert bar_contents(apply_patch(a, patch, reverse=True))[2] == bar_contents(base)[2]


def test_a_patch_leaves_the_bars_it_does_not_touch():
    base = _base()
    a = _edited(base, "dyn b2 p")
    patch = diff(base, a)
    forward = bar_contents(apply_patch(base, patch))
    assert all(forward[n] == bar_contents(base)[n] for n in (1, 3, 4, 5, 6, 7, 8))


def test_a_patch_fits_any_copy_of_the_score():
    base = _base()
    a = _edited(base, "dyn b2 p")
    patch = diff(base, a)
    twin = _edited(base, "dyn b8 f")            # a different copy, same bars
    assert bar_contents(apply_patch(twin, patch))[2] == bar_contents(a)[2]


def test_a_patch_refuses_a_score_with_other_bars():
    patch = diff(_base(8), _edited(_base(8), "dyn b2 p"))
    with pytest.raises(MergeError, match="does not fit"):
        apply_patch(_base(10), patch)


# ---- the merge operation ------------------------------------------------------------------------

def _three(tmp_path, *edits):
    """base, a, b as project files; edits is (a's commands, b's commands)."""
    base, a, b = (str(tmp_path / f"{n}.clef") for n in ("base", "a", "b"))
    ops.new(base, bars=8, parts="flute", title="T")
    ops.new(a, bars=8, parts="flute", title="T")
    ops.new(b, bars=8, parts="flute", title="T")
    ops.edit(a, list(edits[0]))
    ops.edit(b, list(edits[1]))
    return base, a, b


def test_merge_writes_a_project_with_both_sides(tmp_path):
    base, a, b = _three(tmp_path, ("dyn b2 p",), ("dyn b4 f",))
    out = str(tmp_path / "merged.clef")
    r = ops.merge(base, a, b, output=out)
    assert r["clean"] and r["conflicts"] == [] and r["bars"] == [2, 4]
    merged = bar_contents(ops._open(out).score)
    assert merged[2] == bar_contents(ops._open(a).score)[2]
    assert merged[4] == bar_contents(ops._open(b).score)[4]


def test_merge_dry_run_writes_nothing(tmp_path):
    base, a, b = _three(tmp_path, ("dyn b2 p",), ("dyn b4 f",))
    r = ops.merge(base, a, b, dry_run=True)
    assert r["dry_run"] and r["clean"] and r["bars"] == [2, 4]
    assert not (tmp_path / "merged.clef").exists()


def test_merge_reports_a_conflict_and_leaves_it_at_the_base(tmp_path):
    base, a, b = _three(tmp_path, ("dyn b2 p",), ("dyn b2 f",))
    r = ops.merge(base, a, b, dry_run=True)
    assert not r["clean"] and [c["bar"] for c in r["conflicts"]] == [2]
    assert r["conflicts"][0]["parts"] == ["flute"]


def test_merge_strict_refuses_a_conflict(tmp_path):
    base, a, b = _three(tmp_path, ("dyn b2 p",), ("dyn b2 f",))
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.merge(base, a, b, output=str(tmp_path / "m.clef"), strict=True)
    assert exc.value.code == 5


def test_merge_strict_allows_a_clean_merge(tmp_path):
    base, a, b = _three(tmp_path, ("dyn b2 p",), ("dyn b4 f",))
    r = ops.merge(base, a, b, output=str(tmp_path / "m.clef"), strict=True)
    assert r["clean"]


def test_merge_needs_an_output_to_write(tmp_path):
    base, a, b = _three(tmp_path, ("dyn b2 p",), ("dyn b4 f",))
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.merge(base, a, b)
    assert exc.value.code == 2


def test_merge_refuses_scores_with_different_bars(tmp_path):
    base, a, b = _three(tmp_path, ("dyn b2 p",), ("dyn b4 f",))
    other = str(tmp_path / "c.clef")
    ops.new(other, bars=10, parts="flute")
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.merge(base, a, other, dry_run=True)
    assert exc.value.code == 2


def test_editing_the_same_note_on_both_sides_is_a_conflict(tmp_path):
    base, a, b = (str(tmp_path / f"{n}.clef") for n in ("base", "a", "b"))
    for p in (base, a, b):
        ops.new(p, bars=4, parts="flute")
        ops.write(p, "b1 | 11: 1 C5 1\nb2 | 11: 1 C5 1\nb3 | 11: 1 C5 1\nb4 | 11: 1 C5 1")
    ops.edit(a, ["pitch b2.1:C5 G4"])
    ops.edit(b, ["pitch b2.1:C5 E4"])
    r = ops.merge(base, a, b, dry_run=True)
    assert not r["clean"] and [c["bar"] for c in r["conflicts"]] == [2]
    assert r["conflicts"][0]["parts"] == ["flute"]


def test_independent_note_edits_in_two_bars_merge(tmp_path):
    base, a, b = (str(tmp_path / f"{n}.clef") for n in ("base", "a", "b"))
    for p in (base, a, b):
        ops.new(p, bars=4, parts="flute")
        ops.write(p, "b1 | 11: 1 C5 1\nb2 | 11: 1 C5 1\nb3 | 11: 1 C5 1\nb4 | 11: 1 C5 1")
    ops.edit(a, ["pitch b2.1:C5 G4"])
    ops.edit(b, ["pitch b4.1:C5 E4"])
    out = str(tmp_path / "m.clef")
    r = ops.merge(base, a, b, output=out)
    assert r["clean"] and r["bars"] == [2, 4]
    merged = bar_contents(ops._open(out).score)
    assert merged[2] == bar_contents(ops._open(a).score)[2]
    assert merged[4] == bar_contents(ops._open(b).score)[4]


# ---- the invert operation -----------------------------------------------------------------------

def test_invert_reverts_a_batch_in_place(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=8, parts="flute", title="T")
    ops.edit(path, ["dyn b2 p"])
    base = bar_contents(ops._open(path).score)
    ops.edit(path, ["dyn b2 f"])
    assert bar_contents(ops._open(path).score)[2] != base[2]
    r = ops.invert(path, 1)
    assert r["state_of"] == 1 and r["bars"] == [2]
    assert bar_contents(ops._open(path).score)[2] == base[2]


def test_invert_dry_run_changes_nothing(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=8, parts="flute", title="T")
    ops.edit(path, ["dyn b2 p"])
    before = bar_contents(ops._open(path).score)
    r = ops.invert(path, 0, dry_run=True)
    assert r["dry_run"] and r["bars"] == [2]
    assert bar_contents(ops._open(path).score) == before


def test_invert_writes_a_fresh_copy_and_keeps_the_original(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=8, parts="flute", title="T")
    ops.edit(path, ["dyn b2 p"])
    edited = bar_contents(ops._open(path).score)
    fresh = str(tmp_path / "fresh.clef")
    r = ops.invert(path, 0, output=fresh)
    assert r["file"] == fresh and r["state_of"] == 0
    assert bar_contents(ops._open(fresh).score)[2] != edited[2]      # the fresh copy is reverted
    assert bar_contents(ops._open(path).score) == edited             # the original is untouched


def test_invert_refuses_a_version_that_changed_the_bars(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=8, parts="flute", title="T")
    ops.edit(path, ["insert bars 2 after b8"])
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.invert(path, 0, dry_run=True)
    assert exc.value.code == 2

def test_merge_keeps_two_parts_in_one_bar_and_allocates_unique_ids():
    base = new_score(parse_meter("4/4"), parse_key("C"), 3, ("violin", "cello"))
    result = three_way(base, _edited(base, "dyn violin/b1 p"), _edited(base, "dyn cello/b1 f"))
    marks = [p.directions[0] for p in result.score.parts]
    assert result.clean and [m.value for m in marks] == ["p", "f"]
    assert len({m.id for m in marks}) == 2 and max(m.id for m in marks) < result.score.next_id


def test_patch_moves_a_mark_and_reverts_tempo():
    a = _edited(_base(), "dyn b1 p")
    b = _edited(_base(), "dyn b1.3 p", "tempo b2 86")
    patch = diff(a, b)
    result = apply_patch(a, patch)
    assert result.tempos == b.tempos and bar_contents(result) == bar_contents(b)
    assert apply_patch(result, patch, reverse=True).tempos == a.tempos
    with pytest.raises(MergeError, match="conflicts"):
        apply_patch(_edited(_base(), "dyn b1 f"), patch)


def test_tempo_change_is_reported_in_preview(tmp_path):
    base, a, b = _three(tmp_path, ("tempo b2 88",), ("dyn b5 p",))
    assert ops.merge(base, a, b, dry_run=True)["bars"] == [2, 5]


def test_merge_keeps_changes_in_last_bar_with_a_warm_index():
    base = _base()
    base.bar_events("flute")
    a = _edited(base, "tempo b8 90", "dyn b8 f")
    b = _edited(base, "dyn b1 p")
    s = three_way(base, a, b).score
    assert s.tempos == a.tempos
    assert [d.value for d in s.parts[0].directions] == ["p", "f"]
    assert apply_patch(s, diff(base, s), reverse=True).parts == base.parts
