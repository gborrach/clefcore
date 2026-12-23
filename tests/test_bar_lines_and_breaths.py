"""Every kind of bar line, breath mark and caesura: commands, bar text, files, views and kern."""
from __future__ import annotations

import pytest

from clefcore.editing.cleftext import show
from clefcore.editing.edit import EditError, apply_batch
from clefcore.formats.kern import to_kern
from clefcore.formats.midi import to_midi
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.formats.textformat import dumps, loads, to_document
from clefcore.review.describe import describe
from clefcore.review.views import views
from clefcore.score.model import BARLINES, BREATHS, CAESURAS, new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.unfold import unfold

KERN = {"regular": "", "double": "||", "final": "|!", "dashed": ":", "dotted": ".", "heavy": "!", "heavy-heavy": "!!",
        "heavy-light": "!|", "short": "'", "tick": "`", "none": "-"}
XML = {"double": "light-light", "final": "light-heavy"}
SHAPES = [m for m in (*BREATHS, *CAESURAS) if "-" in m]


@pytest.fixture
def score():
    bare = new_score(parse_meter("4/4"), parse_key("C"), 3, ("violin",))
    return apply_batch(bare, ["write b1 | violin.11: 1 C5 1/2; 3 D5 1/2", "write b2 | violin.11: 1 E5 1/1"]).score


def again(score, tmp_path):
    path = tmp_path / "a.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    read, report = read_musicxml(path)
    assert report.lossless and not report.kept
    return read


@pytest.mark.parametrize("style", BARLINES)
def test_a_bar_line_of_every_kind(score, tmp_path, style):
    new = apply_batch(score, [f"barline b2 {style}"]).score
    xml = to_musicxml(new)
    assert new.bars[1].barline == style
    assert (f"<bar-style>{XML.get(style, style)}</bar-style>" in xml) == (style != "regular")
    assert [b.barline for b in again(new, tmp_path).bars] == [b.barline for b in loads(dumps(to_document(new))).bars] == ["regular", style, "regular"]
    assert views(new, ("graphics",))["graphics"]["bars"][1]["barline"] == style
    assert f"=3{KERN[style]}" in to_kern(new).splitlines()
    assert (describe(new) != describe(score)) == (style != "regular")


def test_the_last_bar_line_in_kern(score):
    lines = {style: to_kern(apply_batch(score, [f"barline b3 {style}"]).score).splitlines()[-2] for style in ("regular", "final", "dashed", "none")}
    assert lines == {"regular": "==", "final": "==", "dashed": "=:", "none": "=-"}


def test_repeats_written_out_keep_the_kind_of_a_bar_line(score):
    new = apply_batch(score, ["barline b1 dashed", "repeat b1-b2"]).score
    assert [b.barline for b in unfold(new)[0].bars] == ["dashed", "regular", "dashed", "regular", "final"]


def test_an_unknown_kind_is_refused_with_the_known_ones(score):
    with pytest.raises(EditError, match="regular, double, final, dashed"):
        apply_batch(score, ["barline b1 wavy"])
    with pytest.raises(EditError, match="comma|tick|upbow|salzedo"):
        apply_batch(score, ["breath b1.1 thick"])


@pytest.mark.parametrize("mark", SHAPES)
def test_a_shape_of_every_kind(score, tmp_path, mark):
    sign, shape = mark.split("-")
    new = apply_batch(score, [f"{sign} b1.1 {shape}"]).score
    text = show(new)
    assert apply_batch(score, ["write " + text.splitlines()[0]]).score.parts[0].events[0].marks == (mark,)
    tag = "breath-mark" if sign == "breath" else sign
    assert f"<{tag}>{shape}</{tag}>" in to_musicxml(new)
    assert again(new, tmp_path).parts[0].events[0].marks == loads(dumps(to_document(new))).parts[0].events[0].marks == (mark,)
    assert views(new, ("graphics",))["graphics"]["parts"][0]["notes"][0]["signs"] == [mark]
    assert f"then a{' ' if sign == 'breath' else ''}" in describe(new) and to_midi(new) == to_midi(score)
    assert to_kern(new) == to_kern(apply_batch(score, [f"{sign} b1.1"]).score)


def test_one_breath_mark_and_one_caesura_at_a_time(score):
    new = apply_batch(score, ["breath b1.1 tick", "caesura b1.1 thick", "breath b1.1 upbow", "caesura b1.1 normal"]).score
    assert new.parts[0].events[0].marks == ("breath-upbow", "caesura")


@pytest.mark.parametrize("given, plain", [("breath-tick", "breath"), ("caesura-curved", "caesura"), ("fermata-long", "fermata")])
def test_the_plain_name_removes_any_shape(score, given, plain):
    marked = apply_batch(score, [f"mark b1.1 {given} stacc"]).score
    assert apply_batch(marked, [f"unmark b1.1 {plain}"]).score.parts[0].events[0].marks == ("staccato",)


def test_a_rest_takes_every_shape(score):
    rest = apply_batch(score, ["breath b3.1 salzedo", "caesura b3.1 single"]).score.parts[0].events[-1]
    assert rest.is_rest and rest.marks == ("breath-salzedo", "caesura-single")
