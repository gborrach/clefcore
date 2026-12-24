"""Meters and keys printed where they are in force already, and a meter change in the middle of a score."""
import pytest

from clefcore import Project
from clefcore.interface import ops
from clefcore.interface.ops import ClefcoreError
from clefcore.score.signs import repeated


def new(tmp_path, notes=True, name="s", **options):
    p = Project.new(str(tmp_path / f"{name}.clef"), bars=20, parts="violin", **options)
    if notes:
        p.write("\n".join(f"b{b} | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4" for b in range(1, 21)))
    return p


def signs(p):
    info = p.info()
    return info["meters"], info["keys"]


def score(p):
    return ops._open(p.path).score


@pytest.mark.parametrize("notes, back, bars", [(True, "b9 4/4", 19), (False, "b10 4/4", 20)])
def test_a_forced_meter_stays_when_an_earlier_one_changes(tmp_path, notes, back, bars):
    p = new(tmp_path, notes)
    said = p.edit(["meter b10 4/4"])
    assert not said["changed"] and said["left_out"] == ["meter b10 4/4"] and "--force" in said["notes"][0]
    assert p.edit(["meter b10 4/4 --force"])["changed"] and signs(p)[0] == ["b1 4/4", "b10 4/4"]
    p.edit(["meter b5 5/4"])
    assert signs(p)[0] == ["b1 4/4", "b5 5/4", back] and len(score(p).bars) == bars
    p.edit(["meter b5 4/4"])
    assert signs(p)[0] == ["b1 4/4", "b10 4/4"] and len(score(p).bars) == 20
    p.edit(["meter b5 5/4", "remove meter b5"])
    assert signs(p)[0] == ["b1 4/4", "b10 4/4"]


@pytest.mark.parametrize("where, rows", [("", lambda s: s.keys), ("violin/", lambda s: s.parts[0].keys)])
def test_a_forced_key_stays_when_an_earlier_one_changes(tmp_path, where, rows):
    p = new(tmp_path, key="D")
    p.edit([f"key {where}b2 A", f"key {where}b10 A --force"])
    for command, names in ((f"key {where}b5 G", ["A", "G", "A"]), (f"key {where}b5 A", ["A", "A"])):
        p.edit([command])
        assert [k.name for i, k in rows(score(p)) if i] == names
    assert p.edit([f"key {where}b10 A"])["changed"] and len([i for i, _ in rows(score(p)) if i]) == 1        # no longer forced


def test_a_forced_sign_is_printed_shown_and_read_again(tmp_path):
    p = new(tmp_path, key="D")
    p.edit(["meter b10 4/4 --force", "key b12 D --force"])
    out = str(tmp_path / "s.musicxml")
    p.export(out)
    xml = open(out, encoding="utf-8").read()
    assert (xml.count("<time>"), xml.count("<key>")) == (2, 2)
    assert [m["bar"] for m in p.view("notation")["notation"]["meters"]] == [1, 10] and [k["bar"] for k in p.view("notation")["notation"]["keys"]] == [1, 12]
    again = Project.import_file(out, str(tmp_path / "again.clef"))
    assert signs(again) == signs(p) and repeated(score(again)) == ()
    assert score(again).meters[1][1].forced and score(again).keys[1][1].forced
    p.edit(["repeat b9-b12"])
    p.edit(["unfold"])
    assert signs(p) == (["b1 4/4", "b10 4/4", "b14 4/4"], ["b1 D", "b12 D", "b16 D"])


def test_what_force_cannot_go_with(tmp_path):
    p = new(tmp_path)
    for command in ("meter b10 4/4 --hidden --force", "key violin/b10 off --force", "key b10 C --forced"):
        with pytest.raises(ClefcoreError):
            p.edit([command])


def test_a_meter_change_in_an_empty_score_keeps_what_stands_there(tmp_path):
    p = new(tmp_path, notes=False)
    p.edit(["tempo b1 90", "tempo b6.4 100", "tempo b12 80", 'text b6.2 "dolce"', 'text b12.3 "piu"', "clef b7 alto", "clef b12 bass",
            "meter b10 3/4", "meter b5 2/4"])
    s = score(p)
    place = lambda at: (s.bars[s.bar_of(at)].number, float(s.quarters(at - s.bars[s.bar_of(at)].start)) + 1)  # noqa: E731
    assert signs(p)[0] == ["b1 4/4", "b5 2/4", "b10 3/4"] and [place(t.at) for t in s.tempos] == [(1, 1), (6, 2), (12, 1)]
    assert [(d.value, place(d.at)) for d in s.parts[0].directions] == [("dolce", (6, 2)), ("piu", (12, 3))]
    assert [(c, place(at)) for at, _, c in s.parts[0].clefs] == [("treble", (1, 1)), ("alto", (7, 1)), ("bass", (12, 1))]
    assert p.check()["valid"]


@pytest.mark.parametrize("inside, bars, back", [(False, 20, 10), (True, 19, 9)])
def test_only_the_bars_that_change_say_whether_there_is_music(tmp_path, inside, bars, back):
    p = new(tmp_path, notes=False)
    p.write("b3 | 11: 1 C5 1/1\nb12 | 11: 1 E5+G5 1/2 ferm; 3 A5 1/2" + ("\nb6 | 11: 1 D5 1/1" if inside else ""))
    p.edit(["slur b3.1 b12.3", 'text b12.3 "dolce"', "meter b10 4/4 --force", "meter b5 5/4"])
    s = score(p)
    assert signs(p)[0] == ["b1 4/4", "b5 5/4", f"b{back} 4/4"] and len(s.bars) == bars and p.check()["valid"]
    notes = [e for e in s.parts[0].events if e.heads and e.onset >= s.bars[back - 1].start]
    assert [s.bars[s.bar_of(e.onset)].number for e in notes] == [back + 2] * 2 and "fermata" in notes[0].marks
    assert s.parts[0].spans[0].end == notes[1].onset == s.parts[0].directions[0].at
