"""Segno and coda with names, jumps without a printed sign, texts of endings, and ties into a second ending."""
from __future__ import annotations

import pytest

from clefcore.editing.cleftext import show_marks
from clefcore.editing.edit import EditError, apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.review.describe import describe
from clefcore.review.views import views
from clefcore.score.model import from_dict, new_score, to_dict
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.unfold import playing_order, unfold
from clefcore.score.validate import errors, validate


def sign(kind, name="", words=False):
    """A segno or a coda with the name that its <sound> gives, as a sign or as words."""
    body = f"<words>{kind}</words>" if words else f"<{kind}/>"
    return f"<direction><direction-type>{body}</direction-type><sound {kind}='{name or kind}'/></direction>"


def jump(words, sound):
    return f"<direction><direction-type><words>{words}</words></direction-type><sound {sound}/></direction>"


def line(content, location="left"):
    return f"<barline location='{location}'>{content}</barline>"


def note(step="C", tie=""):
    ties = "".join(f'<tie type="{t}"/>' for t in tie.split())
    return f"<note><pitch><step>{step}</step><octave>5</octave></pitch><duration>4</duration>{ties}<voice>1</voice><type>whole</type></note>"


def read(tmp_path, *bars):
    first = "<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
    body = "".join(f'<measure number="{i + 1}">{first if not i else ""}{b}</measure>' for i, b in enumerate(bars))
    path = tmp_path / "a.musicxml"
    path.write_text("<score-partwise><part-list><score-part id='P1'><part-name>Flute</part-name></score-part></part-list>"
                    f"<part id='P1'>{body}</part></score-partwise>", encoding="utf-8")
    score, report = read_musicxml(path)
    assert not errors(validate(score))
    path.write_text(to_musicxml(score), encoding="utf-8")
    again = read_musicxml(path)[0]
    assert (again.jumps, again.voltas) == (score.jumps, score.voltas) and from_dict(to_dict(score)) == score
    return score, report


def order(score):
    return [i + 1 for i in playing_order(score)]


def jumps(score):
    return [(j.bar + 1, j.kind, j.name) for j in sorted(score.jumps, key=lambda j: (j.bar, j.kind))]


def blank(bars, *commands):
    return apply_batch(new_score(parse_meter("4/4"), parse_key("C"), bars, ("flute",)), list(commands)).score


def test_a_dal_segno_goes_to_the_sign_of_its_name(tmp_path):
    score, _ = read(tmp_path, sign("segno", "a") + note(), sign("segno", "b") + note(), note() + jump("D.S.", "dalsegno='a'"))
    assert order(score) == [1, 2, 3, 1, 2, 3] and jumps(score) == [(1, "segno", "a"), (2, "segno", "b"), (3, "ds", "a")]
    score, _ = read(tmp_path, note(), sign("segno", "x") + note(), note() + jump("D.S.", "dalsegno='y'"))
    assert order(score) == [1, 2, 3, 2, 3] and jumps(score) == [(2, "segno", ""), (3, "ds", "")]


def test_without_names_the_nearest_sign_is_meant():
    score = blank(6, "jump b1 segno", "jump b2 ds", "jump b4 segno", "jump b6 ds")
    assert order(score) == [1, 2, 1, 2, 3, 4, 5, 6, 4, 5, 6]


def test_two_codas():
    score = blank(6, "jump b1 tocoda A", "jump b2 dc-al-coda", "jump b3 coda B", "jump b5 coda A")
    assert order(score) == [1, 2, 1, 5, 6]


def test_the_words_do_not_need_to_say_coda(tmp_path):
    score, _ = read(tmp_path, note() + jump("To Coda", "tocoda='coda'"), note() + jump("D.C.", "dacapo='yes'"), sign("coda") + note())
    assert order(score) == [1, 2, 1, 3] and [k for _, k, _ in jumps(score)] == ["tocoda", "dc", "coda"]


def test_what_follows_the_jump_has_its_repeats():
    assert order(blank(5, "jump b2 dc", "repeat b3-b4")) == [1, 2, 1, 2, 3, 4, 3, 4, 5]
    assert order(blank(4, "repeat b1-b2", "jump b3 dc")) == [1, 2, 1, 2, 3, 1, 2, 3, 4]


@pytest.mark.parametrize("bar", [
    line("<segno/>") + note(), "<barline location='left' segno='s'/>" + note(), sign("segno", "s", words=True) + note(),
    "<sound segno='s'/>" + note(), jump("$", "segno='s'") + note()])
def test_a_segno_that_is_not_a_sign_over_the_staff(tmp_path, bar):
    score, report = read(tmp_path, note(), bar, note() + jump("D.S.", "dalsegno='s'"))
    assert order(score) == [1, 2, 3, 2, 3] and not score.parts[0].directions and report.lossless and not report.kept


def test_a_segno_at_the_end_of_a_bar_line_stands_at_the_next_bar(tmp_path):
    score, _ = read(tmp_path, note() + line("<segno/>", "right"), note() + jump("D.S.", "dalsegno='segno'"))
    assert jumps(score) == [(2, "ds", ""), (2, "segno", "")]


def test_the_sign_in_the_text_of_a_jump_is_no_place(tmp_path):
    to = ("<direction><direction-type><words>To </words></direction-type><direction-type><coda/></direction-type>"
          "<sound tocoda='coda'/></direction>")
    score, _ = read(tmp_path, note() + to, note() + jump("D.C. al Coda", "dacapo='yes'"), sign("coda") + note())
    assert order(score) == [1, 2, 1, 3]


def test_a_jump_that_the_file_only_plays(tmp_path):
    score, report = read(tmp_path, note(), note() + "<sound dacapo='yes'/>")
    assert order(score) == [1, 2, 1, 2] and any("read as D.C." in x for x in report.notes)


def test_a_repeat_that_the_file_only_plays_is_reported(tmp_path):
    report = read(tmp_path, note(), "<sound forward-repeat='yes'/>" + note())[1]
    assert report.not_represented == {"sound forward-repeat without a sign": [2]}


def test_an_ending_keeps_its_text(tmp_path):
    def ending(number, text):
        return line(f"<ending number='{number}' type='start'>{text}</ending>")

    def close(number):
        return line(f"<ending number='{number}' type='stop'/><repeat direction='backward'/>", "right")
    score, _ = read(tmp_path, note(), ending("1", "First time only") + note() + close("1"), ending("2", "2.") + note() + close("2"))
    assert [(v.numbers, v.text) for v in score.voltas] == [((1,), "First time only"), ((2,), "")]
    assert "Ending 1 begins, First time only" in describe(score)
    assert 'volta b2 1 --text "First time only"' in show_marks(score)
    assert read(tmp_path, note(), ending("1,2,3", "1.-3.") + note() + close("1,2,3"))[0].voltas[0].text == "1.-3."


def ending_tie(second):
    first = "<ending number='1' type='start'/>"
    stop = "<bar-style>light-heavy</bar-style><ending number='1' type='stop'/><repeat direction='backward'/>"
    return (note(tie="start"), line(first) + note(tie="stop") + line(stop, "right"),
            line("<ending number='2' type='start'/>") + second + line("<ending number='2' type='stop'/>", "right"))


def test_a_tie_into_a_second_ending(tmp_path):
    score, report = read(tmp_path, *ending_tie(note(tie="stop")))
    head = lambda s: [e for e in s.parts[0].events if e.heads][-1].heads[0]  # noqa: E731
    assert head(score).tie_stop and report.lossless
    path = tmp_path / "a.musicxml"
    assert path.read_text(encoding="utf-8").count('<tie type="stop"/>') == 2 and head(read_musicxml(path)[0]).tie_stop
    played, _ = unfold(score)
    assert [h.tie for e in played.parts[0].events for h in e.heads] == [True, False, True, False]
    assert not any(h.tie_stop for e in played.parts[0].events for h in e.heads)
    assert len(views(score, ("playback",))["playback"]["parts"][0]["notes"]) == 2
    assert "tie 11/b3.1:C5 from-before" in show_marks(score)
    plain, _ = read(tmp_path, *ending_tie(note()))
    assert [h.tie for e in unfold(plain)[0].parts[0].events for h in e.heads] == [True, False, False, False]
    assert apply_batch(plain, ["tie b3.1:C5 from-before"]).score.parts[0].events[-1].heads[0].tie_stop
    assert not head(apply_batch(score, ["untie b3.1"]).score).tie_stop


@pytest.mark.parametrize("command, words", [("jump b1 fine A", "take one word"), ("jump b1 segno 'a b'", "take one word"),
                                            ("volta b1 1 --text", "NUMBERS"), ("tie b1.3 from-before", "start of a bar")])
def test_refusals(command, words):
    with pytest.raises(EditError, match=words):
        apply_batch(blank(2, "write b1 | R1: 1 C5 1/2; 3 D5 1/2".replace("R1", "11")), [command])
