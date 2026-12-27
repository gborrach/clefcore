"""Hidden notes: played, checked and counted, and not printed."""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET

import pytest

from clefcore.editing.cleftext import show
from clefcore.editing.compact import show_compact
from clefcore.editing.edit import EditError, apply_batch
from clefcore.formats.kern import to_kern
from clefcore.formats.midi import to_midi
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.interface import ops
from clefcore.review.changes import changes
from clefcore.review.compare import compare
from clefcore.review.describe import describe
from clefcore.review.views import views
from clefcore.score.look import unseen
from clefcore.score.model import from_dict, to_dict
from clefcore.score.unfold import unfold
from clefcore.score.validate import errors, validate

from helpers import empty

NOTES = ["write violin.11 b1: C5+E5/4 D5/8 F#5 G5/12 A5 B5 F#5/4 | C6/1(tr)", "write violin.12 b2: " + " ".join(["B4/16", "C5"] * 8)]


def make(*commands):
    return apply_batch(empty(bars=3, parts=("violin", "piano")), [*NOTES, *commands]).score


def hidden(score):
    return [(e.voice, score.quarters(e.onset), h.pitch.name) for p in score.parts for e in p.events for h in e.heads if unseen(h)]


@pytest.mark.parametrize("command, names", [
    ("hide violin/b1.1", ["C5", "E5"]), ("hide violin/b1.1:E5", ["E5"]), ("hide violin.11/b1.2-b1.3", ["D5", "F#5", "G5"]), ("hide violin.11/b1", ["C5", "E5", "D5", "F#5", "G5", "A5", "B5", "F#5"]),
    ("hide violin/b1-b2:F#5", ["F#5"] * 2), ("hide violin.12/b2", ["B4", "C5"] * 8)])
def test_a_note_or_a_passage_is_hidden_and_printed_again(command, names):
    score = make(command)
    assert sorted(n for _, _, n in hidden(score)) == sorted(names) and not errors(validate(score))
    assert to_dict(apply_batch(score, [command + " off"]).score)["parts"] == to_dict(make())["parts"]
    address = command.split()[1]
    if ":" not in address and "-" not in address and "." in address.split("/")[1]:
        assert not hidden(apply_batch(score, [f"remove hidden {address}"]).score)


def test_rests_of_a_passage_are_hidden_too():
    score = apply_batch(empty(bars=2, parts=("violin",)), ["write 11 b1: C5/4 r D5/2", "hide b1-b2"]).score
    assert show_compact(score, 1, 2) == "11 b1: C5_/4 s D5_/2 | S"
    assert show_compact(apply_batch(score, ["hide b1-b2 off"]).score, 1, 2) == "11 b1: C5/4 r D5/2 | R"


def test_the_bar_text_says_it_and_is_read_again():
    score = make("hide violin/b1.1:E5", "hide violin.12/b2")
    text = show_compact(score, 1, 2, "violin")
    assert "C5+E5_/4" in text and "B4_/16 C5_" in text
    again = apply_batch(make(), ["write " + line for line in text.splitlines() if line.strip()]).score
    assert hidden(again) == hidden(score)
    assert hidden(apply_batch(make(), ["write " + line for line in show(score).splitlines()]).score) == hidden(score)
    held = apply_batch(empty(bars=2, parts=("violin",)), ["write 11 b1: C5=90_~/1 | C5_/1"]).score
    assert [h.velocity for e in held.parts[0].events for h in e.heads] == [90, 0] and len(hidden(held)) == 2 and held.parts[0].events[0].heads[0].tie
    long = apply_batch(empty(bars=2, parts=("violin",)), ["append 11: C5_/1."]).score
    assert len(hidden(long)) == 2                         # every piece of a note that is split


def test_it_is_played_checked_and_counted():
    score = make("hide violin/b1-b2")
    assert to_midi(score) == to_midi(make()) and from_dict(to_dict(score)) == score
    with pytest.raises(EditError, match="the bar is full"):
        apply_batch(score, ["write violin.11 b1: C5_/1 D5_/4"])


def test_it_follows_its_note():
    score = make("hide violin/b1.1:E5", "pitch violin/b1.1:E5 F5", "copy violin/b1 to b3", "transpose violin/b3 up M2")
    assert [n for _, _, n in hidden(score)] == ["F5", "G5"]
    assert [n for _, _, n in hidden(make("hide violin.11/b1.2", "augment violin/b1 to b2"))] == ["D5", "D5"]
    assert len(hidden(unfold(make("hide violin/b1.2", "repeat b1-b2"))[0])) == 2


def test_files_keep_it(tmp_path):
    score = make("hide violin/b1.1:C5", "hide violin.12/b2", 'lyrics violin.11/b1.1 "la"')
    path = tmp_path / "a.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    notes = [n for n in ET.parse(path).iter("note") if n.find("pitch") is not None]
    assert sum(n.get("print-object") == "no" for n in notes) == 17
    first = notes[0]                                      # the printed note of the chord comes first, with what belongs to the chord
    assert (first.findtext("pitch/step"), first.get("print-object"), first.findtext("lyric/text")) == ("E", None, "la")
    again, report = read_musicxml(path)
    assert report.lossless and hidden(again) == hidden(score) and show(again) == show(score)
    assert to_kern(score).count("yy") == to_kern(make()).count("yy") + 17


def test_accidentals_of_hidden_notes_do_not_count():
    """The reader of the page does not see them: the next note on that line has its own."""
    def signs(score):
        return [(n.findtext("pitch/step"), n.findtext("accidental")) for n in ET.fromstring(to_musicxml(score)).iter("note") if n.findtext("pitch/step") == "F"]
    assert signs(make()) == [("F", "sharp"), ("F", None)]
    assert signs(make("hide violin/b1.2+1/8")) == [("F", None), ("F", "sharp")]


def test_the_views_and_the_description_tell_them_apart():
    score = make("hide violin/b1.1:E5", "hide violin.12/b2")
    seen = views(score, ("notation", "graphics"))
    assert sum(bool(n.get("hidden")) for n in seen["notation"]["parts"][0]["notes"]) == 17
    drawn = seen["graphics"]["parts"][0]["notes"]
    assert len(drawn) == 8 and "hidden" not in json.dumps(drawn)
    assert "chord of C 5 and E 5 (not printed)" in describe(score)


def test_find_diff_and_compare_name_it(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=1, parts="violin")
    ops.write(path, "11 b1: C5/2 D5")
    assert ops.edit(path, ["hide b1.1"], diff=True)["diff"]["bars"][0]["after"] == "11 b1: C5_/2 D5"
    assert [x["address"] for x in ops.find(path, kind="hidden")["found"]] == ["11/b1.1:C5"]
    a, b = make("hide violin/b1.1"), make()
    assert not changes(a, b)["same"] and compare(a, b, kinds=("notes", "graphics"))["same"] is False and compare(a, b)["same"]


def test_the_drawing_leaves_out_beams_ties_and_tuplet_numbers():
    pytest.importorskip("verovio")
    from clefcore.review.render import _to_draw, render_svg, to_mei
    score = make("hide violin.11/b1.3-b1.4", "hide violin.12/b2")
    drawn = "".join(render_svg(score, 1, 2, ["violin"]))
    assert 'class="tupletNum"' not in drawn and not errors(validate(_to_draw(score)))
    assert drawn.count('class="beam"') == 1 and 'class="tupletNum"' in "".join(render_svg(make(), 1, 2, ["violin"]))
    assert 'pname="b"' in to_mei(score)                    # the file still has them


def test_a_glissando_into_a_hidden_note_is_drawn():
    pytest.importorskip("verovio")
    from clefcore.review.render import _to_draw
    score = _to_draw(make("glissando violin.11/b1.1 b1.2", "hide violin/b1.2"))
    assert [s.kind for s in score.parts[0].spans] == ["gliss"] and not errors(validate(score))
    both = _to_draw(make("slur violin.11/b1.1 b1.2", "hide violin/b1.1-b1.2"))
    assert not both.parts[0].spans


@pytest.mark.parametrize("command", ["hide", "hide b1.1 on", "hide b1.1 off now", "hide violin/b3.2:C5", "hide oboe/b1", "hide violin/b1.1:G4"])
def test_refusals(command):
    with pytest.raises(EditError):
        make(command)


def test_grace_notes_are_hidden():
    score = make("write violin.11 b3: gA5_ C5/1")
    assert [n for _, _, n in hidden(score)] == ["A5"]


def test_a_passage_takes_its_grace_notes_too():
    """A grace note alone on the page, before a note that is not there, says nothing."""
    score = make("write violin.11 b3: gA5 C5/2 aB5 D5", "hide violin.11/b3")
    assert sorted(n for _, _, n in hidden(score)) == ["A5", "B5", "C5", "D5"]
    assert not hidden(apply_batch(score, ["hide violin/b3 off"]).score)
    assert [n for _, _, n in hidden(make("write violin.11 b3: gA5 C5/1", "hide violin.11/b3.1:C5"))] == ["C5"]
