"""Music without a meter, meters that are not printed, and small notes that are played."""
import re
import random

import pytest

from clefcore.formats.midi import read_midi
from clefcore.formats.musicxml import write_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.interface import ops
from clefcore.interface.ops import ClefcoreError
from clefcore.score.model import from_dict, to_dict
from clefcore.score.validate import errors, validate
from clefcore.editing.compact import show_compact
from clefcore.editing.edit import apply_batch
from clefcore.editing.cleftext import show_marks

from helpers import score_in, score_of

CADENZA = "write b2 | violin.11: 1 G5 1/8; 1+1/8 A5 1/8; 2 B5 1/4; 3 C6 1/1; 7 A5 1/2 tr"


@pytest.fixture
def path(tmp_path):
    out = str(tmp_path / "c.clef")
    ops.new(out, bars=4, parts="violin,piano")
    ops.write(out, "b1 | violin.11: 1 C5 1/1\nb3 | violin.11: 1 D5 1/1")
    return out


def through_musicxml(score, tmp_path, change=lambda text: text):
    """What a MusicXML file of the score holds, and the score and the report of its import."""
    file = tmp_path / "t.musicxml"
    write_musicxml(score, file)
    file.write_text(change(file.read_text(encoding="utf-8")), encoding="utf-8")
    return file.read_text(encoding="utf-8"), *read_musicxml(file)


def lengths(score):
    return [float(score.quarters(b.length)) for b in score.bars]


def meters(score):
    return [(i, m.command) for i, m in score.meters]


def test_a_free_bar_is_as_long_as_its_notes(path):
    ops.edit(path, ["meter b2 free", CADENZA, "meter b3 4/4"])
    score = score_in(path)
    assert lengths(score) == [4, 8, 4, 4]
    assert meters(score) == [(0, "4/4"), (1, "free"), (2, "4/4")]
    assert not errors(validate(score))
    piano = [e for e in score.part("piano").events if e.onset == score.bars[1].start]
    assert piano and all(e.whole_bar and e.duration == score.bars[1].length for e in piano)
    ops.edit(path, ["write b2 | violin.11: 1 G5 1/16"])                     # and shorter again
    assert lengths(score_in(path)) == [4, 0.25, 4, 4]


def test_a_shorter_voice_does_not_cut_a_longer_one(path):
    ops.edit(path, ["meter b2 free", CADENZA])
    with pytest.raises(ClefcoreError, match="does not fill"):
        ops.edit(path, ["write b2 | piano.R1: 1 C4 1/4"])
    ops.edit(path, ["write --fill b2 | piano.R1: 1 C4 1/4"])
    assert lengths(score_in(path))[1] == 8
    ops.edit(path, ["write b2 | piano.R1: 1 C4 1/1; 5 C4 1/1; 9 C4 1/1 | violin.11: 1 G5 1/1; 5 G5 1/1; 9 G5 1/1"])
    assert lengths(score_in(path))[1] == 12


def test_bars_after_the_last_free_bar_are_added(tmp_path):
    out = str(tmp_path / "n.clef")
    ops.new(out, bars=1, parts="flute", meter="free")
    ops.write(out, "b1 | 11: 1 C5 1/8")
    ops.write(out, "b3 | 11: 1 C5 1/2")
    assert lengths(score_in(out)) == [0.5, 4, 2]
    assert not score_in(out).has_pickup


def test_append_and_pickup_say_what_to_do_instead(path):
    ops.edit(path, ["delete bars b3-b4", "meter b2 free"])
    with pytest.raises(ClefcoreError, match="run into b2, which has no meter"):
        ops.edit(path, ["set length violin/b1.1 1/2", "append violin.11 from b1.3: C5 1/1"])
    ops.edit(path, ["meter b1 free"])
    with pytest.raises(ClefcoreError, match="any length"):
        ops.edit(path, ["add pickup 1/4"])


@pytest.mark.parametrize("command", ["meter b2 free --hidden", "meter b2 X --keep-bars", "meter b2 --hidden"])
def test_flags_that_say_nothing_are_refused(path, command):
    with pytest.raises(ClefcoreError):
        ops.edit(path, [command])


def test_a_meter_lays_free_bars_out_again(path):
    ops.edit(path, ["meter b2 free", CADENZA, "meter b3 4/4", "meter b2 4/4"])
    score = score_in(path)
    assert set(lengths(score)) == {4} and len(score.bars) == 5
    assert meters(score) == [(0, "4/4")]


def test_hiding_a_meter_changes_only_the_sign(path):
    ops.edit(path, ["bar b2 length 1/2"])
    before = score_in(path)
    ops.edit(path, ["meter b1 4/4 --hidden"])
    hidden = score_in(path)
    assert meters(hidden) == [(0, "4/4 --hidden")] and hidden.bars == before.bars and hidden.parts == before.parts
    assert ops.view(path, "graphics")["graphics"]["meters"][0]["hidden"] is True
    ops.edit(path, ["meter b1 4/4"])
    assert meters(score_in(path)) == [(0, "4/4")]


@pytest.mark.parametrize("sign, xml", [("free", "<senza-misura></senza-misura>"), ("X", "<senza-misura>X</senza-misura>"),
                                       ("8/4 --hidden", '<time print-object="no"><beats>8</beats>')])
def test_musicxml_and_the_project_keep_it(path, tmp_path, sign, xml):
    ops.edit(path, [f"meter b2 {sign}", CADENZA, "size violin/b2 small", "meter b3 4/4"]
             if "hidden" not in sign else [f"meter b2 {sign}", "write --fill b2 | violin.11: 1 G5 1/1", "meter b3 4/4"])
    score = score_in(path)
    text, again, report = through_musicxml(score, tmp_path)
    assert xml in text
    assert (again.meters, lengths(again)) == (score.meters, lengths(score))
    assert from_dict(to_dict(score)).meters == score.meters


def test_small_notes_are_drawn_small_and_played(path, tmp_path):
    ops.edit(path, ["meter b2 free", CADENZA])
    heard = ops.view(path, "playback")["playback"]["parts"][0]["notes"]
    ops.edit(path, ["size violin/b2 small"])
    assert ops.view(path, "playback")["playback"]["parts"][0]["notes"] == heard
    drawn = ops.view(path, "graphics", "b2")["graphics"]["parts"][0]["notes"]
    assert drawn and all(n["small"] for n in drawn)
    _, again, _ = through_musicxml(score_in(path), tmp_path)
    marked = [e for e in again.parts[0].events if e.look]
    assert len(marked) == 5 and not any("cue" in e.marks for e in marked)
    ops.edit(path, ["size violin/b2 auto"])
    assert not any(e.look for e in score_in(path).parts[0].events)


def test_midi_holds_the_length_of_every_free_bar(path, tmp_path):
    ops.edit(path, ["meter b2 free", CADENZA, "meter b3 4/4"])
    out = tmp_path / "c.mid"
    ops.export(path, str(out))
    score = read_midi(out)[0]
    assert [m.text for _, m in score.meters] == ["4/4", "8/4", "4/4"]


def test_a_bar_longer_than_its_meter_is_imported_with_a_hidden_meter(path, tmp_path):
    ops.edit(path, ["meter b2 6/4 --hidden", "write --fill b2 | violin.11: 1 G5 1/1", "meter b3 4/4 --hidden"])
    _, score, report = through_musicxml(score_in(path), tmp_path,
                                        lambda text: re.sub(r'<time print-object="no">.*?</time>', "", text))
    assert meters(score) == [(0, "4/4"), (1, "6/4 --hidden"), (2, "4/4 --hidden")]
    assert any("irregular length" in n for n in report.notes)


def test_it_survives_the_commands_that_move_bars(path, tmp_path):
    ops.edit(path, ["meter b2 free", CADENZA, "meter b3 4/4", "insert bars 1 after b2", "delete bars b3"])
    assert lengths(score_in(path)) == [4, 8, 4, 4]
    other = str(tmp_path / "o.clef")
    ops.join(path, path, output=other)
    assert lengths(score_in(other)) == [4, 8, 4, 4] * 2
    assert not errors(validate(score_in(other)))


def test_a_bar_that_fits_no_meter_is_imported_without_one(path, tmp_path):
    ops.edit(path, ["meter b2 free", "write b2 | violin.11: 1 G5 1/1; 5 A5 1/64", "meter b3 4/4 --hidden"])
    score = score_in(path)
    assert lengths(score)[1] == 4 + 1 / 16
    _, again, report = through_musicxml(score, tmp_path, lambda text: re.sub(r"<time><senza-misura></senza-misura></time>", "", text))
    assert meters(again)[1:] == [(1, "free"), (2, "4/4 --hidden")]
    assert not errors(validate(again)) and any("without a meter" in n for n in report.notes)


def written_back(before):
    return apply_batch(before, [f"write {line}" for line in show_compact(before).splitlines() if line and not line.startswith("#")]).score


@pytest.mark.parametrize("lines", [["b1 | R1: 1 C5 1/2; 3 r 1/2 | L1: 1 R 1"], ["b1 | R1: 1 C5 1/2; 3 r 1/2 | R2: 1 E4 1/4; 2 r 3/4 | L1: 1 C3 1/4; 2 r 3/4"],
                                   ["b1 | R1: 1 C5 1/4; 2 D5 1/1; 6 r 1/4 | L1: 1 R 1", "b2 | L1: 1 C3 1/8; 1+1/8 r 1/8"]])
def test_a_bar_without_a_meter_written_back(lines):
    before = score_of(*[f"write {x}" for x in lines], parts=("piano",), meter="free")
    after = written_back(before)
    assert show_compact(after) == show_compact(before) and [b.length for b in after.bars] == [b.length for b in before.bars]


def test_random_bars_without_a_meter_written_back():
    rng = random.Random(9)
    for _ in range(60):
        lines = []
        for n in range(1, 4):
            beats = rng.randint(1, 6)                       # each voice fills the bar, some with rests only
            for lane in ("R1", "R2", "L1"):
                kind = rng.choice(("notes", "rest", "none"))
                if kind == "notes" or lane == "R1":
                    items = [rng.choice(("C5/4", "D5/4", "r/4", "E5/4(stacc)", "C5+E5/4", "D5/8 E5/8", "r/8 G5/8")) for _ in range(beats)]
                    lines.append(f"write {lane} b{n}: " + " ".join(items))
                elif kind == "rest" and lane == "L1":
                    lines.append(f"write L1 b{n}: R")
        before = score_of(*lines, parts=("piano",), meter="free")
        after = written_back(before)
        assert show_compact(after) == show_compact(before) and show_marks(after) == show_marks(before)


def test_a_new_line_still_sets_the_length_of_its_bar():
    before = score_of("write R1 b1: C5/4 D5 E5 F5 G5", parts=("piano",), meter="free")
    assert before.quarters(before.bars[0].length) == 5
    after = apply_batch(before, ["write R1 b1: C5/4 D5"]).score
    assert after.quarters(after.bars[0].length) == 2
