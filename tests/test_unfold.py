"""Repeats, voltas and jumps played out: the playing order, the unfolded score, the command, and
export, align and fit with --unfold."""
from __future__ import annotations

import pytest

from clefcore.editing.cleftext import show
from clefcore.editing.edit import EditError, apply_batch
from clefcore.score.unfold import playing_order, unfold
from clefcore.formats.midi import parse_smf, to_midi
from clefcore.interface import ops
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate


def _score(bars: int, structure: list[str]):
    """One whole note a bar in the right hand, C4 D4 E4..., then the structure commands."""
    s = new_score(parse_meter("4/4"), parse_key("C"), bars=bars, instruments=("piano",))
    names = "CDEFGAB"
    notes = [f"write b{n} | R1: 1 {names[(n - 1) % 7]}{4 + (n - 1) // 7} 1" for n in range(1, bars + 1)]
    return apply_batch(s, notes + structure).score


def _played(s):
    return [s.bars[i].number for i in playing_order(s)]


@pytest.mark.parametrize("bars, structure, expected", [
    (6, ["repeat b1-b4"], [1, 2, 3, 4, 1, 2, 3, 4, 5, 6]),
    (4, ["repeat b2-b3 3"], [1, 2, 3, 2, 3, 2, 3, 4]),
    (6, ["repeat b1-b4", "volta b4 1", "volta b5 2"], [1, 2, 3, 4, 1, 2, 3, 5, 6]),
    (6, ["repeat b1-b3", "volta b3 1,2", "volta b4 3"], [1, 2, 3, 1, 2, 3, 1, 2, 4, 5, 6]),
    (4, ["jump b2 fine", "jump b4 dc-al-fine"], [1, 2, 3, 4, 1, 2]),
    (7, ["jump b2 segno", "jump b3 tocoda", "jump b5 ds-al-coda", "jump b6 coda"], [1, 2, 3, 4, 5, 2, 3, 6, 7]),
    (5, ["repeat b1-b2", "jump b4 dc"], [1, 2, 1, 2, 3, 4, 1, 2, 3, 4, 5]),
    (6, ["repeat b1-b4", "volta b4 1", "volta b5 2", "jump b6 dc"], [1, 2, 3, 4, 1, 2, 3, 5, 6, 1, 2, 3, 5, 6]),
])
def test_the_playing_order(bars, structure, expected):
    assert _played(_score(bars, structure)) == expected


def test_an_end_repeat_alone_goes_back_to_the_previous_one():
    s = _score(5, ["repeat b1-b2"])
    s = apply_batch(s, ["repeat b3-b4"]).score
    from dataclasses import replace
    bars = list(s.bars)
    bars[2] = replace(bars[2], repeat_start=False)                # a file that leaves the start out
    s = replace(s, bars=tuple(bars))
    assert _played(s) == [1, 2, 1, 2, 3, 4, 3, 4, 5]


def test_the_unfolded_score_is_valid_and_plays_the_order():
    s = _score(6, ["repeat b1-b4", "volta b4 1", "volta b5 2", "dyn R/b1.1 p", "slur R/b2.1 b3.1"])
    u, order = unfold(s)
    assert not errors(validate(u)) and not u.voltas and not u.jumps
    assert not any(b.repeat_start or b.repeat_end for b in u.bars) and u.bars[-1].barline == "final"
    assert [b.number for b in u.bars] == list(range(1, 10)) and order == [0, 1, 2, 3, 0, 1, 2, 4, 5]
    lines = show(u).splitlines()
    assert "R1: 1 C4 1 |" in lines[4] and "R1: 1 G4 1 |" in lines[7]     # bar 5 is bar 1 again; bar 8 is bar 5
    assert len([d for d in u.parts[0].directions if d.value == "p"]) == 2
    assert len([x for x in u.parts[0].spans if x.kind == "slur"]) == 2
    ids = [e.id for e in u.parts[0].events] + [h.id for e in u.parts[0].events for h in e.heads]
    assert len(ids) == len(set(ids)) and min(ids) >= s.next_id


def test_a_tie_into_the_repeat_is_kept_only_where_the_next_bar_follows():
    s = _score(3, ["repeat b1-b2", "write b2 | R1: 1 D4 1/2; 3 D4~ 1/2", "write b3 | R1: 1 D4 1"])
    u, _ = unfold(s)
    assert not errors(validate(u))
    tied = [(u.bar_of(e.onset), any(h.tie for h in e.heads)) for e in u.parts[0].events if e.heads]
    assert (1, True) not in tied            # first pass: bar 2 goes back to bar 1, where no D4 waits
    assert (3, True) in tied                # second pass: bar 2 goes on to bar 3


def test_a_score_without_repeats_is_returned_as_it_is():
    s = _score(3, [])
    assert unfold(s)[0] is s


def _verse_score(structure: list[str], verses: dict[int, str]):
    """Two bars of quarter notes, then `structure`, then one lyric per verse on the first note of
    bar 1. `verses` maps a 1-based verse number to its space-separated syllables."""
    s = new_score(parse_meter("4/4"), parse_key("C"), bars=2, instruments=("violin",))
    cmds = ["write b1 | 11: 1 C4 1/4; 2 D4 1/4; 3 E4 1/4; 4 F4 1/4",
            "write b2 | 11: 1 G4 1/4; 2 A4 1/4; 3 B4 1/4; 4 C5 1/4"] + structure
    for verse, text in verses.items():
        cmds.append(f'lyrics 11/b1.1 "{text}"' + ("" if verse == 1 else f" --verse {verse}"))
    return apply_batch(s, cmds).score


def _first_note_lyrics(u):
    """The lyrics of the first note of each bar of an unfolded score, one entry per bar."""
    out = []
    for b in u.bars:
        ev = next((e for e in u.parts[0].events if e.heads and b.start <= e.onset < b.end), None)
        out.append([(x.verse, x.text) for x in ev.lyrics] if ev else [])
    return out


def test_each_pass_sings_its_own_verse():
    s = _verse_score(["repeat b1-b2"], {1: "wa ter", 2: "pan cakes"})
    u, _ = unfold(s)
    assert _first_note_lyrics(u) == [[(1, "wa")], [], [(2, "pan")], []]


def test_a_missing_verse_falls_back_to_the_last_one_written():
    s = _verse_score(["repeat b1-b2"], {1: "wa ter"})            # one verse, two passes
    u, _ = unfold(s)
    assert _first_note_lyrics(u) == [[(1, "wa")], [], [(1, "wa")], []]


def test_a_pass_beyond_the_last_verse_repeats_it():
    s = _verse_score(["repeat b1-b2 3"], {1: "one", 2: "two"})   # three passes, two verses
    u, _ = unfold(s)
    assert [x[0][0] if x else None for x in _first_note_lyrics(u)] == [1, None, 2, None, 2, None]


def test_a_note_with_only_a_later_verse_is_silent_on_the_first_pass():
    s = _verse_score(["repeat b1-b2"], {2: "pan cakes"})         # verse 2 only
    u, _ = unfold(s)
    assert _first_note_lyrics(u) == [[], [], [(2, "pan")], []]   # pass 1 has no verse at or before it


def test_a_melisma_stays_with_the_verse_that_has_it():
    s = _verse_score(["repeat b1-b2"], {1: "Sun _ light", 2: "one two three four"})
    u, _ = unfold(s)

    def bar_notes(idx):
        b = u.bars[idx]
        return [e for e in u.parts[0].events if e.heads and b.start <= e.onset < b.end]

    pass1 = [(x.text, x.extend) for e in bar_notes(0) for x in e.lyrics]
    pass2 = [(x.text, x.extend) for e in bar_notes(2) for x in e.lyrics]
    assert pass1 == [("Sun", True), ("light", False)]            # verse 1's melisma: extend, a gap, the end
    assert pass2 == [("one", False), ("two", False), ("three", False), ("four", False)]


def test_a_first_ending_is_sung_only_on_the_passes_it_covers():
    s = new_score(parse_meter("4/4"), parse_key("C"), bars=2, instruments=("violin",))
    s = apply_batch(s, [
        "write b1 | 11: 1 C4 1/2; 3 D4 1/2",
        "write b2 | 11: 1 E4 1/2; 3 F4 1/2",
        "repeat b1-b2", "volta b1 1",
        'lyrics 11/b1.1 "wa"', 'lyrics 11/b1.1 "pan" --verse 2',
        'lyrics 11/b2.1 "ter"', 'lyrics 11/b2.1 "cakes" --verse 2',
    ]).score
    u, order = unfold(s)
    assert order == [0, 1, 1]                                    # bar 1 (the first ending) only on pass 1
    assert _first_note_lyrics(u) == [[(1, "wa")], [(1, "ter")], [(2, "cakes")]]


def test_the_unfold_command():
    s = _score(4, ["repeat b1-b2"])
    u = apply_batch(s, ["unfold"]).score
    assert len(u.bars) == 6 and not any(b.repeat_end for b in u.bars)
    with pytest.raises(EditError):
        apply_batch(s, ["unfold b1"])


def test_export_and_align_with_unfold(tmp_path):
    path = str(tmp_path / "r.clef")
    ops.new(path, bars=3, parts="piano")
    ops.edit(path, ["write b1 | R1: 1 C4 1", "write b2 | R1: 1 D4 1", "write b3 | R1: 1 E4 1", "repeat b1-b2"])
    plain, unfolded, default = (str(tmp_path / f"{x}.mid") for x in "abc")
    ops.export(path, plain, as_written=True)
    ops.export(path, unfolded, unfold=True)
    ops.export(path, default)                                  # MIDI plays the repeats by default
    notes = lambda f: sum(len(t.notes) for t in parse_smf(open(f, "rb").read())[1])  # noqa: E731
    assert (notes(plain), notes(unfolded), notes(default)) == (3, 5, 5)
    assert to_midi(_score(3, ["repeat b1-b2"]), unfold=False) != to_midi(_score(3, ["repeat b1-b2"]))
    from clefcore.history.project import Project
    assert len(Project.open(path).score.bars) == 3            # export --unfold leaves the project as it is
    pytest.importorskip("numpy")
    out = ops.align(path, unfolded, unfold=True)
    assert [(b["bar"], b["written_bar"]) for b in out["bars"]] == [(1, 1), (2, 2), (3, 1), (4, 2), (5, 3)]
    assert out["paired"] == 5 and out["extra_count"] == 0
    assert ops.align(path, unfolded)["extra_count"] == 2          # without unfold the second pass is extra


def test_repeated_pitch_is_not_a_tie_destination_across_a_jump():
    s = _score(3, ["repeat b1-b2", "write b2 | R1: 1 C4~ 1", "write b3 | R1: 1 C4 1"])
    u, order = unfold(s)
    assert order == [0, 1, 0, 1, 2]
    assert [h.tie for e in u.parts[0].events for h in e.heads] == [False, False, False, True, False]
    assert not errors(validate(u))


def test_fine_cuts_note_span_but_keeps_hairpin_to_boundary():
    s = _score(3, ["jump b1 fine", "jump b3 dc-al-fine", "slur R1/b1.1 b2.1", "dim R/b1.1 b2.1"])
    u, order = unfold(s)
    assert order == [0, 1, 2, 0]
    assert sorted(x.kind for x in u.parts[0].spans) == ["dim", "dim", "slur"]
    assert not errors(validate(u))


def _repeat_project(tmp_path, name="u.clef"):
    path = str(tmp_path / name)
    ops.new(path, bars=3, parts="piano")
    ops.edit(path, ["write b1 | R1: 1 C4 1", "write b2 | R1: 1 D4 1", "write b3 | R1: 1 E4 1", "repeat b1-b2"])
    return path


def test_the_unfold_operation_writes_the_score_out_as_a_new_version(tmp_path):
    from clefcore.history.project import Project
    path = _repeat_project(tmp_path)
    before = Project.open(path).version
    out = ops.unfold(path)
    assert out["changed"] and out["version"] == before + 1 and out["bar_count"] == 5
    score = Project.open(path).score
    assert len(score.bars) == 5 and not any(b.repeat_start or b.repeat_end for b in score.bars)
    assert not errors(validate(score))


def test_the_unfold_operation_leaves_a_plain_score_alone(tmp_path):
    from clefcore.history.project import Project
    path = str(tmp_path / "p.clef")
    ops.new(path, bars=3, parts="piano")
    ops.edit(path, ["write b1 | R1: 1 C4 1", "write b2 | R1: 1 D4 1", "write b3 | R1: 1 E4 1"])
    before = Project.open(path).version
    out = ops.unfold(path)
    assert not out["changed"] and out["version"] == before          # no new version for a score with no repeats


def test_the_unfold_operation_dry_run_changes_nothing(tmp_path):
    from clefcore.history.project import Project
    path = _repeat_project(tmp_path, "d.clef")
    before = Project.open(path).version
    out = ops.unfold(path, dry_run=True)
    assert out["dry_run"] and out["changed"] and out["bar_count"] == 5 and "preview" in out
    assert Project.open(path).version == before and len(Project.open(path).score.bars) == 3


def test_the_unfold_operation_is_reachable_from_the_python_api(tmp_path):
    path = _repeat_project(tmp_path, "api.clef")
    from clefcore import Project
    out = Project.open(path).unfold()
    assert out["changed"] and out["bar_count"] == 5
    assert Project.open(path).info()["bar_count"] == 5


def test_nested_repeats_replay_inner_section_on_each_outer_pass():
    from dataclasses import replace

    score = _score(5, [])
    bars = list(score.bars)
    bars[0] = replace(bars[0], repeat_start=True)
    bars[1] = replace(bars[1], repeat_start=True)
    bars[2] = replace(bars[2], repeat_end=2)
    bars[3] = replace(bars[3], repeat_end=2)
    score = replace(score, bars=tuple(bars))
    assert _played(score) == [1, 2, 3, 2, 3, 4, 1, 2, 3, 2, 3, 4, 5]
    assert not errors(validate(unfold(score)[0]))


def test_repeat_after_alternate_endings_is_a_separate_section():
    score = _score(7, ["repeat b1-b3", "volta b3 1", "volta b4 2", "repeat b5-b6"])
    assert _played(score) == [1, 2, 3, 1, 2, 4, 5, 6, 5, 6, 7]


def test_import_unnumbered_ending_stop_closes_the_only_open_ending(tmp_path):
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.formats.musicxml_reader import read_musicxml

    score = _score(7, ["repeat b1-b4", "volta b3-b4 1", "volta b5 2"])
    xml = to_musicxml(score).replace('<ending number="1" type="stop"/>', '<ending number="" type="stop"/>')
    assert '<ending number=""' in xml
    path = tmp_path / "ending.musicxml"
    path.write_text(xml, encoding="utf-8")
    restored, report = read_musicxml(path)
    assert _played(restored) == _played(score)
    assert any("unnumbered ending stop" in note for note in report.notes)
