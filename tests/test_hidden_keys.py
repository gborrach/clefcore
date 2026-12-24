"""Keys that are in force and not printed."""
import xml.etree.ElementTree as ET

from clefcore.editing.cleftext import show_settings
from clefcore.editing.edit import apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.review.describe import describe
from clefcore.review.views import views
from clefcore.score.model import from_dict, to_dict
from clefcore.score.validate import errors, validate

from helpers import empty


def make(*commands, parts=("violin",)):
    return apply_batch(empty(parts=parts), commands).score


def load(tmp_path, text):
    path = tmp_path / "a.musicxml"
    path.write_text(text, encoding="utf-8")
    score, report = read_musicxml(path)
    assert not errors(validate(score))
    return score, report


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


def file(direction, key=""):
    return ("<score-partwise><part-list><score-part id='P1'><part-name>Violin</part-name></score-part></part-list><part id='P1'><measure number='1'>"
            f"<attributes><divisions>1</divisions>{key}<time><beats>4</beats><beat-type>4</beat-type></time></attributes>{direction}"
            "<note><rest/><duration>4</duration></note></measure></part></score-partwise>")


def test_a_hidden_c_major_at_the_start_is_nothing(tmp_path):
    score, _ = load(tmp_path, file("", "<key print-object='no'><fifths>0</fifths></key>"))
    assert not score.keys[0][1].hidden
