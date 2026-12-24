"""Meters, keys, tempos, clefs and instrument changes: removing them, and those that say what is in force already."""
import re
from dataclasses import replace

import pytest

from clefcore import Project
from clefcore.interface import ops
from clefcore.score.pitch import parse_meter
from clefcore.score.signs import repeated


def new(path, bars=4, *commands, parts="violin", meter="3/4", key="D", tempo="120"):
    score = Project.new(str(path), parts=parts, bars=bars, meter=meter, key=key, tempo=tempo)
    if commands:
        score.edit(list(commands))
    return score


def music(score):
    return ops._open(score.path).score


def signs(score):
    info = score.info()
    return info["meters"], info["keys"], info["tempos"]


def test_join_leaves_out_what_is_in_force(tmp_path):
    a, b = new(tmp_path / "a.clef", 2), new(tmp_path / "b.clef", 2)
    said = Project.join(a, b, output=tmp_path / "ab.clef")
    assert said["left_out"] == ["meter b3 3/4", "key b3 D", "tempo b3 120", "clef violin/b3 treble"]
    joined = Project.open(str(tmp_path / "ab.clef"))
    assert signs(joined) == (["b1 3/4"], ["b1 D"], ["b1.1 120 per 1/4"])
    joined.export(str(tmp_path / "ab.musicxml"))
    text = (tmp_path / "ab.musicxml").read_text(encoding="utf-8")
    assert [len(re.findall(f"<{tag}[ >]", text)) for tag in ("time", "key", "metronome", "clef")] == [1, 1, 1, 1]


def test_join_keeps_signs_on_request_and_those_that_change_something(tmp_path):
    a, b = new(tmp_path / "a.clef", 2), new(tmp_path / "b.clef", 2, key="G")
    said = Project.join(a, b, output=tmp_path / "ab.clef")
    assert "key b3 G" not in " ".join(said["left_out"]) and signs(Project.open(str(tmp_path / "ab.clef")))[1] == ["b1 D", "b3 G"]
    said = Project.join(a, a, output=tmp_path / "aa.clef", keep_signs=True)
    assert said["left_out"] == [] and signs(Project.open(str(tmp_path / "aa.clef")))[0] == ["b1 3/4", "b3 3/4"]


def test_join_keeps_the_signs_of_a_new_movement(tmp_path):
    a, b = new(tmp_path / "a.clef", 2), new(tmp_path / "b.clef", 2, 'movement b1 "Adagio"')
    assert Project.join(a, b, output=tmp_path / "ab.clef")["left_out"] == []


def test_a_tempo_after_a_slowing_down_is_no_repetition(tmp_path):
    a, b = new(tmp_path / "a.clef", 2, 'text b2.1 "poco rit."'), new(tmp_path / "b.clef", 2)
    assert "tempo b3 120" not in Project.join(a, b, output=tmp_path / "ab.clef")["left_out"]


def test_a_tempo_that_a_repeat_comes_back_to_is_no_repetition(tmp_path):
    score = new(tmp_path / "s.clef", 4, "tempo b2 120", "tempo b3 90", "repeat b2-b3")
    assert repeated(music(score)) == ()


def test_merge_leaves_out_what_the_two_sides_repeat(tmp_path):
    base = new(tmp_path / "base.clef", 6)
    ops.flatten(base.path, str(tmp_path / "a.clef"))
    ops.flatten(base.path, str(tmp_path / "b.clef"))
    a, b = (Project.open(str(tmp_path / f"{n}.clef")) for n in "ab")
    a.edit(["key b3 G", "tempo b3 90", "clef b3 bass"])
    b.edit(["key b1 G", "tempo b1 90", "clef b1 bass"])
    said = Project.merge(base, a, b, output=tmp_path / "ab.clef")
    assert said["left_out"] == ["key b3 G", "tempo b3 90", "clef violin/b3 bass"]
    assert signs(Project.open(str(tmp_path / "ab.clef")))[1:] == (["b1 G"], ["b1.1 90 per 1/4"])
    assert Project.merge(base, a, b, output=tmp_path / "all.clef", keep_signs=True)["left_out"] == []


@pytest.mark.parametrize("there, back", [
    ("key b3 G", "key b3 D"), ("clef b3 bass", "clef b3 treble"), ("clef b3.2 bass", "clef b3.2 treble"),
    ("meter b3 2/4", "meter b3 3/4"), ("change instrument violin/b3 flute", "change instrument violin/b3 violin"),
    ("key b3 G", "remove key b3"), ("clef b3.2 bass", "remove clef b3.2"), ("tempo b3 90", "remove tempo b3"),
    ("change instrument violin/b3 clarinet-bb", "remove instrument violin/b3"), ("key violin/b3 F", "remove key violin/b3"),
    ("meter b3 2/4 --keep-bars", "remove meter b3 --keep-bars"),
])
def test_a_change_can_be_taken_back(tmp_path, there, back):
    if "--keep-bars" in there:
        there = there.replace("2/4", "4/4")
    score = new(tmp_path / "s.clef", 4, "append 11: D5 1/2.; E5 1/2.; F#5 1/2.; G5 1/2.")
    before = music(score)
    score.edit([there])
    assert music(score) != before
    score.edit([back])
    from clefcore.editing.edit import same_music
    if there.startswith("meter b3 2/4"):                      # the last bar was filled up, so a bar of rests can be left
        assert signs(score)[0] == ["b1 3/4"]
    else:
        assert same_music(music(score), before)


def test_removing_a_meter_lays_the_bars_out_again(tmp_path):
    score = new(tmp_path / "s.clef", 2, "append 11: D5 1/2.; E5 1/2.; F#5 1/4; G5 1/4; A5 1/4; B5 1/4", "meter b3 4/4")
    score.edit(["remove meter b3"])
    assert signs(score)[0] == ["b1 3/4"]
    assert score.show("b3-b4", long=True)["text"].splitlines()[0] == "b3 | 11: 1 F#5 1/4; 2 G5 1/4; 3 A5 1/4"
    assert score.check()["valid"]


def test_the_next_sign_goes_when_an_edit_makes_it_repeat(tmp_path):
    score = new(tmp_path / "s.clef", 6, "key b3 G", "clef b3 bass")
    score.edit(["key b1 G", "clef b1 bass"])
    assert signs(score)[1] == ["b1 G"] and music(score).parts[0].clefs == ((0, 1, "bass"),)
    score = new(tmp_path / "t.clef", 6, "key b3 G", "meter b3 4/4", "tempo b3 90", "key b5 D", "meter b5 3/4", "tempo b5 120")
    score.edit(["delete bars b3-b4"])
    assert signs(score) == (["b1 3/4"], ["b1 D"], ["b1.1 120 per 1/4"])


def test_signs_repeated_before_stay_until_repair_is_asked_for(tmp_path):
    a = new(tmp_path / "a.clef", 2)
    Project.join(a, a, output=tmp_path / "aa.clef", keep_signs=True)
    score = Project.open(str(tmp_path / "aa.clef"))
    score.edit(["key b2 G", "insert bars 1 after b1", "delete bars b1"])
    assert "b3 3/4" in signs(score)[0]
    said = score.repair()
    assert said["changed"] is False and "repeated-sign" in said["reason"]
    assert {r["code"] for r in score.repair("repeated-sign", dry_run=True)["repairs"]} == {"repeated-sign"}
    score.repair("repeated-sign")
    assert repeated(music(score)) == () and score.check()["valid"]
    assert "repeated-sign" not in score.repair()["reason"]


@pytest.mark.parametrize("command, words", [
    ("remove meter b2", "no meter starts at b2; 3/4 is in force there"),
    ("remove meter b1", "a score has a meter at its start"),
    ("remove key b2", "no key starts at b2; D is in force there"),
    ("remove key b1", "a score has a key at its start"),
    ("remove key violin/b2", "violin has no key of its own that starts at b2"),
    ("remove clef b1", "a score has a clef at its start"),
    ("remove clef b2.2", "no clef starts at b2.2; treble is in force there"),
    ("remove tempo b2", "no tempo mark at b2"),
    ("remove instrument violin/b2", "no instrument change at violin/b2; violin plays there"),
])
def test_what_cannot_be_removed_is_said(tmp_path, command, words):
    score = new(tmp_path / "s.clef", 4)
    with pytest.raises(Exception, match=re.escape(words)):
        score.edit([command])


def test_merge_says_where_the_meters_differ(tmp_path):
    base = new(tmp_path / "base.clef", 4)
    ops.flatten(base.path, str(tmp_path / "a.clef"))
    Project.open(str(tmp_path / "a.clef")).edit(["meter b3 2/4"])
    ops.flatten(base.path, str(tmp_path / "b.clef"))
    Project.open(str(tmp_path / "b.clef")).edit(["insert bars 1 at end"])
    with pytest.raises(Exception, match="different bars"):
        Project.merge(base, tmp_path / "a.clef", base, output=tmp_path / "x.clef")
    with pytest.raises(Exception, match="different bars: 4 and 5"):
        Project.merge(base, base, tmp_path / "b.clef", output=tmp_path / "x.clef")


def test_merge_names_the_meter_that_differs(tmp_path):
    base = new(tmp_path / "base.clef", 4, "append 11: D5 1/2.; E5 1/2.; F#5 1/2.; G5 1/2.")
    ops.flatten(base.path, str(tmp_path / "a.clef"))
    Project.open(str(tmp_path / "a.clef")).edit(["meter b3 4/4 --pad-bars"])
    with pytest.raises(Exception, match="from b3: 3/4 and 4/4. Make the same change"):
        Project.merge(base, tmp_path / "a.clef", base, output=tmp_path / "x.clef")


def in_force(score):
    """What holds at each bar: a sign that is left out must not change it."""
    return [(score.meter_at(i), score.key_at(i), [(p.instrument_at(b.start), p.transposition_at(b.start), p.own_key(i),
             [p.clef_at(s, b.start) for s in range(1, p.staves + 1)]) for p in score.parts],
             next((t.bpm for t in reversed(score.tempos) if t.at <= b.start), None)) for i, b in enumerate(score.bars)]


@pytest.mark.parametrize("commands, keys", [
    (["key b5 D", "key b3 G"], ["b1 D", "b3 G", "b5 D"]),
    (["key b5 G", "key b1 G", "key b3 D"], ["b1 G", "b3 D", "b5 G"]),
    (["key b5 D", "insert bars 1 before b2", "key b3 G"], ["b1 D", "b3 G", "b6 D"]),
    (["key b5 D", "delete bars b2", "key b3 G"], ["b1 D", "b3 G", "b4 D"]),
])
def test_the_order_of_the_commands_does_not_matter(tmp_path, commands, keys):
    score = new(tmp_path / "s.clef", 8)
    score.edit(commands)
    assert signs(score)[1] == keys


def test_a_batch_says_what_it_left_out(tmp_path, capsys):
    score = new(tmp_path / "s.clef", 4, "key b3 G")
    said = score.edit(["tempo b3 120", "key b1 G"])
    assert said["left_out"] == ["key b3 G", "tempo b3 120"]
    from clefcore.interface.cli import main
    assert main(["edit", score.path, "tempo b2 120"]) == 0
    assert "left out tempo b2 120: already in force" in capsys.readouterr().out


def test_random_batches_keep_what_is_in_force(tmp_path, monkeypatch):
    import random
    from clefcore.editing.edit import EditError, apply_batch
    from clefcore.score.signs import Tidy
    pick = random.Random(7)
    base = music(new(tmp_path / "s.clef", 8, "append 11: D5 1/2.; E5 1/2.; F#5 1/4; G5 1/2; A5 1/2.; B5 1/2."))
    bar = lambda: f"b{pick.randint(1, 7)}"  # noqa: E731
    makes = (lambda: f"key {bar()} {pick.choice('DG')}", lambda: f"meter {bar()} {pick.choice(['3/4', '4/4'])}",
             lambda: f"clef {bar()} {pick.choice(['treble', 'bass'])}", lambda: f"tempo {bar()} {pick.choice([90, 120])}",
             lambda: f"change instrument violin/{bar()} {pick.choice(['violin', 'clarinet-bb'])}",
             lambda: f"insert bars 1 before {bar()}", lambda: f"delete bars {bar()}", lambda: f"remove key {bar()}")
    done = 0
    for _ in range(400):
        commands = [pick.choice(makes)() for _ in range(5)]
        try:
            tidy = apply_batch(base, commands).score
        except EditError:
            continue
        with monkeypatch.context() as m:
            m.setattr(Tidy, "finish", lambda self, score: (score, ()))
            plain = apply_batch(base, commands).score
        assert in_force(tidy) == in_force(plain), commands
        assert not repeated(tidy), commands
        done += 1
    assert done > 100


def test_join_does_not_report_a_tempo_that_it_left_out(tmp_path):
    a = new(tmp_path / "a.clef", 2, 'tempo b1 96 1/4. "Andante"')
    said = Project.join(a, a, output=tmp_path / "aa.clef")
    assert 'tempo b3 96 1/4. "Andante"' in said["left_out"] and not [x for x in said["changes"] if x["kind"] == "tempo"]


# ---- signs that are in force and not printed ---------------------------------------------------

@pytest.mark.parametrize("first, second, left", [
    ("", "meter b1 3/4 --hidden", ["meter b3 3/4", "key b3 D"]),
    ("", "key b1 D --hidden", ["meter b3 3/4", "key b3 D"]),
    ("meter b1 3/4 --hidden", "meter b1 3/4 --hidden", ["meter b3 3/4", "key b3 D"]),
    ("meter b1 3/4 --hidden", "", ["key b3 D"]),                          # b3 prints it for the first time
    ("", "meter b1 6/8 --hidden", ["key b3 D"]),                          # as long as 3/4, with other beats
    ("", "key b1 Bm --hidden", ["meter b3 3/4"]),
])
def test_join_leaves_out_a_sign_in_force_that_is_not_printed(tmp_path, first, second, left):
    a = new(tmp_path / "a.clef", 2, *filter(None, [first]))
    b = new(tmp_path / "b.clef", 2, *filter(None, [second]))
    said = Project.join(a, b, output=tmp_path / "ab.clef")
    assert [x for x in said["left_out"] if x.startswith(("meter", "key"))] == left
    changed = [x["kind"] for x in said["changes"] if x["kind"] != "tempo"]
    assert changed == {"meter b1 6/8 --hidden": ["meter"], "key b1 Bm --hidden": ["key"]}.get(second, ["meter"] if first and not second else [])


def test_an_unprinted_4_4_says_what_common_time_says():
    from clefcore.score.signs import in_force as says
    c, plain, hidden = parse_meter("C"), parse_meter("4/4"), replace(parse_meter("4/4"), hidden=True)
    assert says(hidden, c) and says(hidden, plain) and says(plain, plain)
    assert not says(c, hidden) and not says(plain, c) and not says(hidden, parse_meter("free"))
    assert not says(replace(parse_meter("8/8"), hidden=True), parse_meter("3+3+2/8"))
