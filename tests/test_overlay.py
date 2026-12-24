"""Overlaying two independent scores as separate parts on one shared timeline (#38)."""
from dataclasses import replace
from fractions import Fraction

import pytest

from clefcore.interface import ops
from clefcore.editing.edit import apply_command
from clefcore.editing.overlay import OverlayError, overlay
from clefcore.history.project import Project
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter


def _score(meter="4/4", key="C", bars=4, parts=("violin",), pickup=None):
    return new_score(parse_meter(meter), parse_key(key), bars, parts, pickup=pickup)


def _project(tmp_path, name, score):
    path = str(tmp_path / f"{name}.clef")
    Project.create(path, score, "user", "test")
    return path


def _pitches(score, part_id):
    """The pitch names of the sounding notes in one part."""
    part = score.part(part_id)
    return [h.pitch.name for e in part.events for h in e.heads]


# ---- the core overlay -------------------------------------------------------------------------

def test_two_eight_bar_scores_make_one_eight_bar_ensemble():
    a = _score("4/4", bars=8, parts=("piano",))
    b = _score("4/4", bars=8, parts=("violin",))
    r = overlay(a, b)
    assert r.valid and r.conflicts == ()
    assert r.bars == 8 and len(r.score.bars) == 8
    assert [p.id for p in r.score.parts] == ["piano", "violin"]
    assert sum(p.staves for p in r.score.parts) == 3          # piano's two staves + the violin's


def test_both_instruments_enter_together():
    a = apply_command(_score(bars=4, parts=("piano",)), "write b1 | 11: 1 C5 1")
    b = apply_command(_score(bars=4, parts=("violin",)), "write b1 | 11: 1 G5 1")
    r = overlay(a, b)
    onsets_a = [e.onset for e in r.score.part("piano").events if e.heads]
    onsets_b = [e.onset for e in r.score.part("violin").events if e.heads]
    assert onsets_a and onsets_b and min(onsets_a) == min(onsets_b) == 0


def test_the_piano_retains_both_hands_and_each_part_keeps_its_content():
    a = apply_command(_score(bars=4, parts=("piano",)), "write b1 | 11: 1 C5 1")
    a = apply_command(a, "write b1 | 21: 1 E4 1")
    b = apply_command(_score(bars=4, parts=("violin",)), "write b1 | 11: 1 G5 1")
    r = overlay(a, b)
    assert _pitches(r.score, "piano") == ["C5", "E4"]         # right and left hand both survive
    assert _pitches(r.score, "violin") == ["G5"]
    assert r.score.part("piano").staves == 2


def test_identical_part_ids_stay_distinct():
    a = _score(bars=4, parts=("piano",))
    b = _score(bars=4, parts=("piano",))
    r = overlay(a, b)
    assert r.valid and [p.id for p in r.score.parts] == ["piano", "piano2"]


def test_a_part_matched_id_is_kept_and_a_new_one_renamed():
    a = _score(bars=4, parts=("piano",))
    b = apply_command(_score(bars=4, parts=("piano",)), "add instrument violin")
    r = overlay(a, b)
    assert r.valid and [p.id for p in r.score.parts] == ["piano", "piano2", "violin"]


# ---- how pickups and unequal lengths affect the alignment -------------------------------------

def test_a_pickup_is_placed_before_the_first_downbeat_and_explained():
    a = apply_command(_score("4/4", bars=8, parts=("piano",)), "write b1 | 11: 1 C5 1")
    b = _score("4/4", bars=8, parts=("violin",), pickup=Fraction(1, 2))
    r = overlay(a, b)
    assert r.valid
    assert any("pickup" in n for n in r.notes)
    assert r.score.bars[0].length < r.score.bars[1].length    # the pickup bar is shorter
    # the violin's pickup (its first event) sits before the piano's first downbeat
    violin_first = min(e.onset for e in r.score.part("violin").events)
    piano_first = min(e.onset for e in r.score.part("piano").events if e.heads)
    assert violin_first < piano_first


def test_a_part_ending_early_is_explained():
    a = _score("4/4", bars=8, parts=("piano",))
    b = _score("4/4", bars=6, parts=("violin",))
    r = overlay(a, b)
    assert r.valid and r.bars == 8
    assert any("2 full bar" in n for n in r.notes)


def test_equal_length_scores_carry_no_length_note():
    a = _score("4/4", bars=8, parts=("piano",))
    b = _score("4/4", bars=8, parts=("violin",), pickup=Fraction(1, 2))
    r = overlay(a, b)
    assert not any("length" in n for n in r.notes)            # the pickup is not a length difference


# ---- conflicting instructions at their musical address ----------------------------------------

def test_a_conflicting_tempo_is_flagged_at_its_bar():
    a = apply_command(_score(bars=8, parts=("piano",)), "tempo b5 120")
    b = apply_command(_score(bars=8, parts=("violin",)), "tempo b5 90")
    r = overlay(a, b)
    assert not r.valid and r.score is None
    assert [c.kind for c in r.conflicts] == ["tempo"]
    assert "bar 5" in r.conflicts[0].detail


def test_the_same_tempo_in_both_scores_is_not_a_conflict():
    a = apply_command(_score(bars=8, parts=("piano",)), "tempo b5 120")
    b = apply_command(_score(bars=8, parts=("violin",)), "tempo b5 120")
    assert overlay(a, b).valid


def test_a_conflicting_meter_is_flagged():
    a = _score("4/4", bars=8, parts=("piano",))
    b = _score("3/4", bars=8, parts=("violin",))
    r = overlay(a, b)
    assert not r.valid and [c.kind for c in r.conflicts] == ["meter"] * 8


def test_a_conflicting_repeat_is_flagged():
    a = _score(bars=4, parts=("piano",))
    a = replace(a, bars=(*a.bars[:-1], replace(a.bars[-1], repeat_start=True)))
    b = _score(bars=4, parts=("violin",))
    r = overlay(a, b)
    assert not r.valid and [c.kind for c in r.conflicts] == ["repeat"]


def test_overlaying_an_empty_score_is_refused():
    with pytest.raises(OverlayError):
        overlay(replace(_score(bars=1), bars=()), _score(bars=1))


def test_an_unknown_alignment_is_refused():
    with pytest.raises(OverlayError):
        overlay(_score(bars=1), _score(bars=1), align="sideways")


# ---- the overlay operation --------------------------------------------------------------------

def test_overlay_writes_a_project_and_leaves_both_inputs(tmp_path):
    a = _project(tmp_path, "piano", _score("4/4", bars=8, parts=("piano",)))
    b = _project(tmp_path, "violin", _score("4/4", bars=8, parts=("violin",)))
    before = (open(a, "rb").read(), open(b, "rb").read())
    out = str(tmp_path / "duo.clef")
    r = ops.overlay(a, b, output=out)
    assert r["valid"] and r["bar_count"] == 8
    assert ops.info(out)["bar_count"] == 8
    assert (open(a, "rb").read(), open(b, "rb").read()) == before   # both originals preserved


def test_overlay_dry_run_writes_nothing(tmp_path):
    a = _project(tmp_path, "piano", _score("4/4", bars=8, parts=("piano",)))
    b = _project(tmp_path, "violin", _score("4/4", bars=8, parts=("violin",)))
    r = ops.overlay(a, b, dry_run=True)
    assert r["dry_run"] and r["valid"] and r["bar_count"] == 8
    assert [i["part"] for i in r["instrumentation"]] == ["piano", "violin"]
    assert not (tmp_path / "duo.clef").exists()


def test_overlay_needs_an_output_to_write(tmp_path):
    a = _project(tmp_path, "piano", _score(bars=4, parts=("piano",)))
    b = _project(tmp_path, "violin", _score(bars=4, parts=("violin",)))
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.overlay(a, b)
    assert exc.value.code == 2


def test_overlay_refuses_to_write_an_invalid_overlay(tmp_path):
    a = _project(tmp_path, "piano", _score("4/4", bars=4, parts=("piano",)))
    b = _project(tmp_path, "violin", _score("3/4", bars=4, parts=("violin",)))
    out = str(tmp_path / "duo.clef")
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.overlay(a, b, output=out)
    assert exc.value.code == 5 and [c["kind"] for c in exc.value.details["conflicts"]]
    assert not (tmp_path / "duo.clef").exists()                # no partial output on failure


def test_overlay_dry_run_reports_an_invalid_overlay_without_writing(tmp_path):
    a = _project(tmp_path, "piano", _score("4/4", bars=4, parts=("piano",)))
    b = _project(tmp_path, "violin", _score("3/4", bars=4, parts=("violin",)))
    r = ops.overlay(a, b, dry_run=True)
    assert not r["valid"] and r["preview"] == "" and [c["kind"] for c in r["conflicts"]]


def test_bar_alignment_is_an_explicit_choice(tmp_path):
    a = _project(tmp_path, "piano", _score("4/4", bars=4, parts=("piano",)))
    b = _project(tmp_path, "violin", _score("4/4", bars=4, parts=("violin",), pickup=Fraction(1, 2)))
    r = ops.overlay(a, b, dry_run=True, align="bar")
    assert not r["valid"] and r["align"] == "bar"  # incompatible bar lengths
    assert any("not lined up" in n for n in r["notes"])


# ---- the ensemble survives MusicXML export ----------------------------------------------------

def test_the_ensemble_exports_to_musicxml_and_back(tmp_path):
    a_score = apply_command(_score(bars=4, parts=("piano",)), "write b1 | 11: 1 C5 1")
    a_score = apply_command(a_score, "write b1 | 21: 1 E4 1")
    a = _project(tmp_path, "piano", a_score)
    b = _project(tmp_path, "violin", apply_command(_score(bars=4, parts=("violin",)), "write b1 | 11: 1 G5 1"))
    out = str(tmp_path / "duo.clef")
    ops.overlay(a, b, output=out)
    mx = str(tmp_path / "duo.musicxml")
    ops.export(out, mx, format="musicxml")
    xml = open(mx, encoding="utf-8").read()
    assert "<step>C</step>" in xml and "<step>E</step>" in xml and "<step>G</step>" in xml
    back = str(tmp_path / "round.clef")
    ops.import_file(mx, back)
    info = ops.info(back)
    assert [(p["id"], p["staves"]) for p in info["parts"]] == [("piano", 2), ("violin", 1)]
    assert info["bar_count"] == 4

def test_overlay_validates_shorter_part_and_coalesces_tempo(tmp_path):
    from clefcore.score.validate import errors, validate
    a = apply_command(_score(bars=8, parts=("piano",)), "tempo b1 120")
    b = apply_command(_score(bars=6), "tempo b1 120")
    path = str(tmp_path / "out.clef")
    ops.overlay(_project(tmp_path, "a", a), _project(tmp_path, "b", b), output=path)
    s = Project.open(path).score
    assert not errors(validate(s)) and len(s.tempos) == 1
    assert sum(e.hidden for e in s.part("violin").events) == 2


def test_overlay_rejects_different_keys():
    assert not overlay(_score(), _score(key="G")).valid
