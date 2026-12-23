"""Keys that one part has of its own (docs/Model.md)."""
from __future__ import annotations

import pytest

from clefcore.editing.edit import EditError, apply_batch
from clefcore.editing.merge import apply_patch, diff, three_way
from clefcore.editing.overlay import overlay
from clefcore.formats.kern import to_kern
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.formats.textformat import from_document, to_document
from clefcore.interface import ops
from clefcore.review.compare import compare
from clefcore.review.describe import describe
from clefcore.review.views import views
from clefcore.score.join import join
from clefcore.score.model import excerpt, new_score, from_dict, to_dict
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.unfold import unfold
from clefcore.score.validate import errors, validate


def run(score, *commands):
    result = apply_batch(score, list(commands)).score
    assert not errors(validate(result))
    return result


def duo(*commands, bars=6, parts=("violin", "clarinet-bb")):
    return run(new_score(parse_meter("4/4"), parse_key("C"), bars, parts), *commands)


def keys(score, part=0):
    return [(score.bars[i].number, k.name if k else "off") for i, k in score.parts[part].keys]


def heard(score, part=0):
    return [score.key_of(score.parts[part], i).name for i in range(len(score.bars))]


def test_a_part_keeps_its_key_until_it_follows_the_others_again():
    s = duo("key violin/b2 F", "key b3 D", "key violin/b5 off")
    assert heard(s) == ["C", "F", "F", "F", "D", "D"] and heard(s, 1) == ["C", "C", "D", "D", "D", "D"]
    assert [(i, k.name) for i, k in s.keys_of(s.parts[0])] == [(0, "C"), (1, "F"), (4, "D")]
    assert keys(run(s, "key violin/b2 off")) == []                 # nothing is left to end
    assert keys(run(s, "key violin/b2 G")) == [(2, "G"), (5, "off")]
    assert run(s, "key violin/b3 F") == s                          # the key it has there already


@pytest.mark.parametrize("command, message", [
    ("key b2 off", "`off` ends the key of one part"),
    ("key flute/b2 D", "a key belongs to a whole part: name one of violin, clarinet"),
    ("key violin/b2.3 D", "a key changes at a bar line"),
    ("key violin/b2 H", "bad key"),
])
def test_what_a_key_of_one_part_needs(command, message):
    with pytest.raises(EditError, match=message):
        apply_batch(duo(), [command])


def test_files_keep_it_and_other_files_are_unchanged():
    s = duo("key violin/b2 F#m", "key violin/b5 off")
    assert from_dict(to_dict(s)) == s and from_document(to_document(s)) == s
    assert all("keys" not in p for p in to_document(duo())["parts"])


def test_musicxml_keeps_it_at_the_written_pitch_of_the_part(tmp_path):
    s = duo("key b1 D", "key clarinet/b1 F", "key violin/b3 Bb", "key b4 A", "key clarinet/b5 off",
            parts=("violin", "clarinet-bb", "viola", "cello"))
    (tmp_path / "a.musicxml").write_text(to_musicxml(s), encoding="utf-8")
    back, report = read_musicxml(tmp_path / "a.musicxml")
    assert [p.keys for p in back.parts] == [p.keys for p in s.parts] and back.keys == s.keys
    assert report.lossless
    assert to_musicxml(s).count("<fifths>1</fifths>") == 1        # F major is written G for the clarinet


def test_two_parts_that_differ_keep_what_each_one_has(tmp_path):
    s = duo("key violin/b2 F")                                     # a file does not say which part is the exception
    (tmp_path / "a.musicxml").write_text(to_musicxml(s), encoding="utf-8")
    back, _ = read_musicxml(tmp_path / "a.musicxml")
    assert [heard(back, k) for k in (0, 1)] == [heard(s, k) for k in (0, 1)]


def test_kern_writes_the_key_of_each_part():
    lines = [line for line in to_kern(duo("key violin/b2 F")).splitlines() if "*k[" in line]
    assert lines == ["*k[]\t*k[]", "*\t*k[b-]"]                    # the lowest part is written first


@pytest.mark.parametrize("command, expected", [
    ("insert bars 2 before b1", [(5, "F"), (7, "off")]),
    ("insert bars 1 after b3", [(3, "F"), (6, "off")]),
    ("delete bars b3-b4", []),
    ("delete bars b3", [(3, "F"), (4, "off")]),
    ("delete bars b5-b6", [(3, "F")]),
    ("delete bars b1-b3", [(1, "F"), (2, "off")]),
    ("add pickup 1/4", [(3, "F"), (5, "off")]),
    ("meter b1 2/4", [(5, "F"), (9, "off")]),
])
def test_it_follows_its_bars(command, expected):
    s = duo("write b1 | violin.11: 1 C5 1", "key violin/b3 F", "key violin/b5 off")
    assert keys(run(s, command)) == expected


def test_the_first_key_covers_bars_added_before_it():
    s = duo("key violin/b1 F")
    assert keys(run(s, "insert bars 1 before b1")) == [(1, "F")]
    assert keys(run(s, "add pickup 1/4")) == [(0, "F")]


def test_a_new_meter_cannot_put_it_inside_a_bar():
    with pytest.raises(EditError, match="the key change of b2 would fall inside a bar"):
        apply_batch(duo("write b1 | violin.11: 1 C5 1", "key violin/b2 F"), ["meter b1 6/4"])


def test_excerpt_unfold_join_and_overlay():
    s = duo("key violin/b2 F", "key violin/b4 off")
    assert heard(excerpt(s, 3, 5)) == ["F", "C", "C"]
    played, _ = unfold(run(s, "repeat b1-b2"))
    assert heard(played) == ["C", "F", "C", "F", "F", "C", "C", "C"]
    open_end = duo("key violin/b2 F", bars=2)
    joined = join(open_end, duo("key clarinet/b2 A", bars=2)).score
    assert heard(joined) == ["C", "F", "C", "C"] and heard(joined, 1) == ["C", "C", "C", "A"]
    both = overlay(open_end, open_end).score
    assert [keys(both, k) for k in range(4)] == [[(2, "F")], [], [(2, "F")], []]


def test_versions_and_comparison():
    base = duo()
    mine, theirs = run(base, "key violin/b2 F"), run(base, "key clarinet/b2 A")
    merged = three_way(base, mine, theirs)
    assert not merged.conflicts and keys(merged.score) == [(2, "F")] and keys(merged.score, 1) == [(2, "A")]
    patch = diff(base, mine)
    assert apply_patch(base, patch) == mine and apply_patch(mine, patch, True) == base
    assert apply_batch(base, ["key violin/b2 F"]).changed
    assert compare(mine, base)["structure"] == ["keys of violin alone differ: score b2 F; reference none"]


def test_it_decides_accidentals_and_ornaments():
    s = duo("write b2 | violin.11: 1 B4 1/2; 3 Bb4 1/2", "key violin/b2 F")
    image = views(s, ("graphics",), 2, 2)["graphics"]["parts"][0]
    assert [n["accidental"] for n in image["notes"]] == ["natural", "flat"]
    assert image["keys"][0]["bar"] == 2


def test_views_tell_the_sounding_key_from_the_written_one():
    s = views(duo("key clarinet/b1 F"), ("text", "graphics"))
    assert s["text"]["parts"][1]["keys"] == [{"bar": 1, "key": "F"}]          # at concert pitch
    assert s["graphics"]["parts"][1]["keys"] == [{"bar": 1, "sharps": 1}]        # as printed: G major


def test_it_is_told_and_listed(tmp_path):
    s = duo("key violin/b2 F", "key violin/b4 off")
    text = describe(s)
    assert "Violin, its own key F major, one flat" in text and "Violin in the key of the other parts again" in text
    assert "Clarinet in B♭, its own key at concert pitch F major, one flat" in describe(duo("key clarinet/b1 F"))
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=4, parts="violin,viola")
    ops.edit(path, ["key violin/b2 F", "key violin/b4 off"])
    parts = ops.info(path)["parts"]
    assert parts[0]["keys"] == ["b2 F", "b4 off"] and "keys" not in parts[1]
    other = str(tmp_path / "b.clef")
    ops.new(other, bars=4, parts="violin,viola")
    assert ops.apply_structure(other, path)["changed"] == ["keys"]
    assert ops.info(other)["parts"][0]["keys"] == ["b2 F", "b4 off"]
