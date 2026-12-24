"""The key that a part is written in, where two keys sound alike."""
import re

import pytest

from clefcore import Project
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.interface import ops
from clefcore.interface.ops import ClefcoreError

from helpers import score_in


def fifths(xml):
    return [[int(x) for x in re.findall("<fifths>(.*?)</fifths>", part)] for part in re.findall("<part id=.*?</part>", xml, re.S)]


@pytest.fixture
def duo(tmp_path):
    return Project.new(str(tmp_path / "d.clef"), bars=4, parts="flute,clarinet-bb", key="B")


@pytest.mark.parametrize("key, choice, written", [
    ("B", "Db", -5), ("B", "flats", -5), ("B", "C#", 7), ("B", "auto", 7), ("E", "Gb", -6), ("E", "flats", -6), ("E", "Db", 6),
    ("G#m", "Bbm", -5), ("A", "flats", 5), ("A", "Cb", -7), ("D", "flats", 4)])
def test_a_choice_is_written_and_read_again(duo, tmp_path, key, choice, written):
    duo.edit([f"key b1 {key}", f"written-key clarinet {choice}"])
    xml = to_musicxml(score_in(duo))
    assert fifths(xml)[1] == [written] and fifths(xml)[0] == [score_in(duo).keys[0][1].fifths]
    (tmp_path / "d.musicxml").write_text(xml, encoding="utf-8")
    again, report = read_musicxml(tmp_path / "d.musicxml")
    assert to_musicxml(again).count(f"<fifths>{written}</fifths>") == xml.count(f"<fifths>{written}</fifths>")
    assert again.keys == score_in(duo).keys and not again.parts[1].keys and report.lossless


def test_the_choice_follows_the_keys_of_the_score(duo):
    duo.edit(["written-key clarinet Db", "written-key clarinet Gb", "key b2 D", "key b3 E", "key b4 B"])
    assert fifths(to_musicxml(score_in(duo)))[1] == [-5, 4, -6, -5]
    assert score_in(duo).parts[1].written_keys == (-6, -5)
    duo.edit(["written-key clarinet C#"])
    assert fifths(to_musicxml(score_in(duo)))[1] == [7, 4, -6, 7]
    duo.edit(["remove written-key clarinet"])
    assert fifths(to_musicxml(score_in(duo)))[1] == [7, 4, 6, 7]


def test_a_part_at_concert_pitch_can_choose_too(duo):
    duo.edit(["written-key flute Cb"])
    assert fifths(to_musicxml(score_in(duo))) == [[-7], [7]]


def test_accidentals_follow_the_written_key(duo):
    duo.edit(["write b1 | clarinet.11: 1 Db5 1", "written-key clarinet Db"])
    assert "<accidental>" not in to_musicxml(score_in(duo))
    duo.edit(["written-key clarinet C#"])
    assert "<accidental>flat</accidental>" in to_musicxml(score_in(duo))


def test_it_is_shown(duo):
    duo.edit(["written-key clarinet Db"])
    assert duo.view("graphics")["graphics"]["parts"][1]["keys"][0]["flats"] == 5
    assert [p.get("written_keys") for p in ops.info(duo.path)["parts"]] == [None, ["Db"]]


@pytest.mark.parametrize("bad", ["written-key clarinet D", "written-key clarinet", "written-key oboe Db", "written-key clarinet H"])
def test_what_is_refused(duo, bad):
    with pytest.raises(ClefcoreError):
        duo.edit([bad])


def test_a_file_that_writes_one_key_in_two_ways(duo, tmp_path):
    duo.edit(["key b2 D", "key b3 B", "key b4 D"])
    head, tail = to_musicxml(score_in(duo)).rsplit("<fifths>7</fifths>", 1)
    (tmp_path / "d.musicxml").write_text(f"{head}<fifths>-5</fifths>{tail}", encoding="utf-8")
    _, report = read_musicxml(tmp_path / "d.musicxml")
    assert any("two ways" in str(x) for x in vars(report).values())


def test_two_keys_that_the_score_tells_apart_stay_apart(duo, tmp_path):
    duo.edit(["key b2 D", "key b3 Cb"])
    xml = to_musicxml(score_in(duo))
    assert fifths(xml) == [[5, 2, -7], [7, 4, -5]]
    (tmp_path / "d.musicxml").write_text(xml, encoding="utf-8")
    again, report = read_musicxml(tmp_path / "d.musicxml")
    assert fifths(to_musicxml(again)) == fifths(xml) and not any(p.written_keys for p in again.parts) and report.lossless
