"""Syllables, verses, and dynamics in signs and in words."""
import pytest

from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.editing.cleftext import show_marks
from clefcore.interface import ops
from clefcore.editing.edit import EditError, apply_batch

from helpers import edited, empty, melody, song


def test_retrograde_moves_a_syllable_to_the_first_note_of_the_reversed_tie():
    from clefcore.editing.edit import lyric_notes
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = edited(s, "write b1 | 11: 1 C5~ 1/4; 2 C5 1/4; 3 D5 1/4; 4 E5 1/4", 'lyrics b1.1 "la li lo"')
    t = edited(s, "retrograde b1")
    words = {e.onset: [x.text for x in e.lyrics] for e in t.part("violin").events if e.lyrics}
    assert words == {0: ["lo"], 1: ["li"], 2: ["la"]}           # the tied C5 pair now starts on beat 3
    assert [e.onset for e in lyric_notes(t.part("violin"), 1, 1)] == [0, 1, 2]
    assert all(not e.lyrics for e in t.part("violin").events if e.onset == 3)


def test_lyrics_in_show_marks_read_back_to_the_same_score():
    from clefcore.editing.cleftext import show_marks
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",))
    s = edited(s, "write b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4", "write b2 | 11: 1 G5 1/4; 2 A5 1/4; 3 B5 1/4; 4 C6 1/4")
    cases = {"Sun- * light on": "Sun- * light on", "Sun- _ light on": "Sun- _ light on", "a- b * c": "a- b * c",
             "la _ _": "la _", "la * *": "la", "do _ * re": "do _ _ re"}
    for typed, shown in cases.items():
        t = edited(s, f'lyrics b1.1 "{typed}"')
        line = next(x for x in show_marks(t).splitlines() if x.startswith("lyrics"))
        assert line == f'lyrics 11/b1.1 "{shown}"'
        again = edited(edited(s, line), f'lyrics b1.1 "{typed}"')
        assert edited(s, line).part("violin").events == t.part("violin").events == again.part("violin").events


def test_remove_one_syllable_and_a_rehearsal_mark(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=2, parts="voice")
    ops.write(path, "b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4")
    ops.edit(path, ['lyrics b1.1 "In the spring time"', "rehearsal b2 A"])
    ops.edit(path, ["remove lyric b1.2", 'lyrics b1.2 "a"', "remove rehearsal b2"])
    marks = ops.show_text(path, marks=True, long=True)["marks"]
    assert "In a spring time" in marks and "rehearsal" not in marks, marks


def test_remove_lyric_preserves_other_verses():
    s = edited(melody(), 'lyrics b1.1 "one two"', 'lyrics b1.1 "three four" --verse 2',
               "remove lyric b1.1 --verse 2")
    first, second = s.parts[0].events[:2]
    assert [x.text for x in first.lyrics] == ["one"]
    assert [x.text for x in second.lyrics] == ["two", "four"]
    for command in ("remove lyric b1.1 --verse 2", "remove lyric b1.1:F5", "remove rehearsal b2"):
        with pytest.raises(EditError):
            apply_batch(s, [command])


def test_textual_dynamics_are_independent_and_replayable():
    base = melody()
    score = edited(base, 'dyn b1.1 --text "sempre "', 'dyn b1.1 p',
                   r'dyn b1.1 --text "con \"dolcezza\""', 'text b1.1 "arco"')
    def marks(s):
        return [(d.kind, d.value) for d in s.parts[0].directions]
    assert marks(edited(base, *show_marks(score).splitlines())) == marks(score)
    assert marks(edited(score, "remove dyn b1.1 --text")) == [("dynamic", "p"), ("text", "arco")]
    assert marks(edited(score, "remove dyn b1.1")) == [("text", "arco")]
    for invalid in ("dyn b1.1 --text", 'dyn b1.1 --text "  "', "remove dyn b1.1 --typo"):
        with pytest.raises(EditError):
            edited(score, invalid)


def test_lyrics_skip_tied_notes_and_extend_melismas():
    s = song()
    notes = [e for e in s.part("soprano").events if e.heads]
    words = [(x.text, x.syllabic, x.extend) for e in notes for x in e.lyrics if x.verse == 1]
    assert words == [("Hap", "begin", False), ("py", "end", False), ("birth", "begin", False), ("day", "end", True),
                     ("to", "single", False), ("you,", "single", False)]
    assert not notes[4].lyrics                                   # the tied C5 takes no syllable
    assert [x.text for e in notes for x in e.lyrics if x.verse == 2] == ["La", "la"]
