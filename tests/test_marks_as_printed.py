"""Tempo marks that print something else than the tempo played, and keys that are in force and not printed."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction as Q

import pytest

from clefcore.editing.cleftext import show_settings
from clefcore.editing.edit import EditError, apply_batch
from clefcore.formats.midi import to_midi
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.review.describe import describe
from clefcore.review.views import views
from clefcore.score.model import from_dict, new_score, to_dict
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate


def make(*commands, parts=("violin",)):
    return apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 4, parts), commands).score


def load(tmp_path, text):
    path = tmp_path / "a.musicxml"
    path.write_text(text, encoding="utf-8")
    score, report = read_musicxml(path)
    assert not errors(validate(score))
    return score, report


def marks(score):
    return [(t.bpm, t.unit, t.text, t.shown, t.playback_only) for t in score.tempos]


@pytest.mark.parametrize("command, mark, printed", [
    ('tempo b1 96 "Andante" --shown "c. 96"', (96, 1, "Andante", "c. 96", False), ("c. 96", None)),
    ("tempo b1 112 --shown 92", (112, 1, "", "92", False), ("92", None)),
    ('tempo b1 60 1/4. --shown "(60)"', (60, Q(3, 2), "", "(60)", False), ("60", "yes")),
    ('tempo b1 66 1/8 "Lento" --shown "(60-72)"', (66, Q(1, 2), "Lento", "(60-72)", False), ("60-72", "yes")),
    ("tempo b1 96 --shown 96", (96, 1, "", "", False), ("96", None))])
def test_a_mark_prints_what_it_is_told(tmp_path, command, mark, printed):
    score = make(command)
    assert marks(score) == [mark] and from_dict(to_dict(score)) == score
    metronome = next(ET.fromstring(to_musicxml(score)).iter("metronome"))
    assert (metronome.findtext("per-minute"), metronome.get("parentheses")) == printed
    again, report = load(tmp_path, to_musicxml(score))
    assert marks(again) == [mark] and report.lossless
    settings = [x for x in show_settings(score).split("\n") if x.startswith("tempo")]
    assert marks(make(*settings)) == [mark]
    assert to_midi(score) == to_midi(make(command.split(" --shown")[0]))


def test_words_of_a_mark_change_alone():
    score = make('tempo b1 96 --shown "c. 96"')
    assert marks(apply_batch(score, ['tempo b1 96 "Andante"']).score) == [(96, 1, "Andante", "c. 96", False)]
    assert marks(apply_batch(score, ["tempo b1 100"]).score) == [(100, 1, "", "", False)]
    assert marks(apply_batch(score, ["tempo b1 96 --shown auto"]).score) == [(96, 1, "", "", False)]


def test_a_tempo_that_is_played_and_not_printed():
    score = make('tempo b1 96 "Andante" --hidden')
    assert marks(score) == [(96, 1, "Andante", "", True)] and "<metronome" not in to_musicxml(score)
    assert "--hidden" in show_settings(score) and marks(apply_batch(score, ["tempo b1 96 --shown auto"]).score)[0][4] is False


def test_views_say_both():
    score = make("tempo b1 112 --shown 92")
    assert "equals 92, played at 112" in describe(score)
    assert views(score, ("graphics",))["graphics"]["tempos"][0]["shown"] == "92"
    assert "played at" not in describe(make('tempo b1 92 --shown "c. 92"'))


@pytest.mark.parametrize("command", ["tempo b1 96 --shown", "tempo b1 96 --shown slow", "tempo b1 96 --shown 90 --hidden",
                                     "key b1 D --hidden --force", "key violin/b1 off --hidden"])
def test_refusals(command):
    with pytest.raises(EditError):
        make(command)


# ---- hidden keys ---------------------------------------------------------------------------------

def test_a_hidden_key_is_in_force(tmp_path):
    score = make("write b1 | 11: 1 F#4 1", "key b1 D --hidden", "key b3 D")
    assert [(i, k.name, k.hidden) for i, k in score.keys] == [(0, "D", True), (2, "D", False)]
    root = ET.fromstring(to_musicxml(score))
    assert [k.get("print-object") for k in root.iter("key")] == ["no", None] and root.find(".//accidental") is None
    again, report = load(tmp_path, to_musicxml(score))
    assert again.keys == score.keys and report.lossless and from_dict(to_dict(score)) == score
    assert "key b1 D --hidden" in show_settings(score)
    assert describe(score).count("not printed") == 1
    assert views(score, ("graphics",))["graphics"]["parts"][0]["keys"][0]["hidden"] is True


def test_a_transposing_part_hides_it_too():
    score = make("key b1 D --hidden", parts=("clarinet-bb",))
    key = next(ET.fromstring(to_musicxml(score)).iter("key"))
    assert (key.findtext("fifths"), key.get("print-object")) == ("4", "no")


def test_a_key_hidden_in_one_part(tmp_path):
    score = make("key b2 D", "key cello/b2 D --hidden", parts=("violin", "cello"))
    again, report = load(tmp_path, to_musicxml(score))
    assert again.keys == score.keys and report.lossless
    assert [[(i, k and k.hidden) for i, k in p.keys] for p in again.parts] == [[], [(1, True)]]


# ---- files ---------------------------------------------------------------------------------------

def file(direction, key=""):
    return ("<score-partwise><part-list><score-part id='P1'><part-name>Violin</part-name></score-part></part-list><part id='P1'><measure number='1'>"
            f"<attributes><divisions>1</divisions>{key}<time><beats>4</beats><beat-type>4</beat-type></time></attributes>{direction}"
            "<note><rest/><duration>4</duration></note></measure></part></score-partwise>")


def mark(number, before="", after="", tempo="", unit="eighth", attributes=""):
    words = lambda x: f"<direction-type><words>{x}</words></direction-type>" if x else ""  # noqa: E731
    return (f"<direction>{words(before)}<direction-type><metronome{attributes}><beat-unit>{unit}</beat-unit><per-minute>{number}</per-minute>"
            f"</metronome></direction-type>{words(after)}" + (f"<sound tempo='{tempo}'/>" if tempo else "") + "</direction>")


@pytest.mark.parametrize("direction, expected", [
    (mark("", "Andante (", "about 96)", "48"), (96, Q(1, 2), "Andante", "(about 96)", False)),
    (mark("", "ruhig", "= ca 72", "36"), (72, Q(1, 2), "ruhig", "ca 72", False)),
    (mark("ca 72", "Ruhig", tempo="72", unit="quarter", attributes=" parentheses='yes'"), (72, 1, "Ruhig", "(ca 72)", False)),
    (mark("c. 108", unit="quarter"), (108, 1, "", "c. 108", False)),
    (mark("92", "Moderato.", tempo="112", unit="quarter"), (112, 1, "Moderato.", "92", False)),
    (mark("72", "Vivace (", "-76)", "36"), (72, Q(1, 2), "Vivace", "(72-76)", False)),
    (mark("66", "Vivace (", "– 72)", "33"), (66, Q(1, 2), "Vivace", "(66 – 72)", False)),
    (mark("63", "Adagio (", ")", "31.5"), (63, Q(1, 2), "Adagio", "(63)", False)),
    (mark("66.67", tempo="66.7", unit="quarter"), (Q("66.67"), 1, "", "", False)),
    (mark("60", "Largo", tempo="30", attributes=" print-object='no'"), (30, 1, "Largo", "", True))])
def test_marks_of_files(tmp_path, direction, expected):
    score, report = load(tmp_path, file(direction))
    assert marks(score) == [expected] and report.lossless
    assert marks(load(tmp_path, to_musicxml(score))[0]) == [expected]


def test_a_mark_without_a_number_is_reported(tmp_path):
    score, report = load(tmp_path, file(mark("", "Largo", tempo="30")))
    assert marks(score) == [(30, 1, "Largo", "", True)] and "metronome without a number" in report.not_represented


def test_a_hidden_c_major_at_the_start_is_nothing(tmp_path):
    score, _ = load(tmp_path, file("", "<key print-object='no'><fifths>0</fifths></key>"))
    assert not score.keys[0][1].hidden
