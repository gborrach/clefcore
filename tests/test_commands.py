"""The commands of docs/Commands.md."""
from __future__ import annotations

from fractions import Fraction as Q

import pytest

from clefcore.interface import ops
from clefcore.editing.edit import EditError, apply_batch
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.editing.cleftext import show, show_marks
from clefcore.score.validate import errors, validate

from helpers import edited, empty


def melody(bars=4, parts=("violin",), key="C"):
    s = empty(key=key, bars=bars, parts=parts)
    return edited(s, "write b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2" if len(parts) == 1 else
                  f"write b1 | {parts[0]}.11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2")


# ---- clipboard ---------------------------------------------------------------------------------

def test_copy_paste_cut_and_delete_range(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=4, parts="violin,clarinet-bb")
    ops.write(path, "b1 | violin.11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2")
    r = ops.edit(path, ["copy violin/b1"])
    assert r["reason"] == "copied to the clipboard"
    ops.edit(path, ["paste clarinet/b2 --octave down"])          # the clipboard survives between calls
    text = ops.show_text(path, "b2", "clarinet", long=True)["text"]
    assert text == "b2 | clarinet.11: 1 D4 1/4; 2 E4 1/4; 3 F#4 1/2"   # written a tone higher, an octave down
    ops.edit(path, ["cut violin/b1", "paste violin/b3"])
    assert ops.show_text(path, "b1", "violin", long=True)["text"] == "b1 | violin.11: 1 R 1"
    assert "1 C5 1/4" in ops.show_text(path, "b3", "violin", long=True)["text"]
    ops.edit(path, ["delete b3"])
    assert ops.show_text(path, "b3", long=True)["text"] == "b3 | violin.11: 1 R 1 | clarinet.11: 1 R 1"
    with pytest.raises(ops.ClefcoreError):
        ops.edit(str(tmp_path / "a.clef"), ["paste b1 --octave sideways"])


def test_paste_needs_a_clipboard_and_equal_bars():
    s = melody()
    with pytest.raises(EditError, match="clipboard is empty"):
        apply_batch(s, ["paste b2"])
    s2 = edited(s, "meter b3 3/4")
    with pytest.raises(EditError, match="differ in length"):
        apply_batch(s2, ["copy b1", "paste b3"])


# ---- notes and chords --------------------------------------------------------------------------

def test_add_note_set_length_voice_staff():
    s = melody()
    s = edited(s, "add note b1.1 E5 G5", "set length b1.2 1/2")
    assert show(s, 1, 1) == "b1 | 11: 1 C5+E5+G5 1/4; 2 D5 1/2; 4 r 1/4"
    s = edited(s, "set length b1.2 1/8")
    assert show(s, 1, 1) == "b1 | 11: 1 C5+E5+G5 1/4; 2 D5 1/8; 2+1/8 r 1/8; 3 r 1/2"
    p = edited(new_score(parse_meter("4/4"), parse_key("C"), 1, ("piano",)), "write b1 | R1: 1 C5 1/2; 3 D5 1/2 | L1: 1 C3 1/2; 3 r 1/2")
    p = edited(p, "set staff R1/b1.3 L")
    assert show(p) == "b1 | R1: 1 C5 1/2; 3 r 1/2 | L1: 1 C3 1/2; 3 D5 1/2"
    with pytest.raises(EditError, match="has notes there"):
        apply_batch(p, ["set staff R1/b1.1 L"])
    p = edited(p, "set voice R1/b1.1 2")
    assert "R2: 1 C5 1/2" in show(p)


def test_split_swap_join():
    s = edited(melody(), "add note b1.1 E5", "split chord b1.1")
    assert show(s, 1, 1).startswith("b1 | 11: 1 E5 1/4") and "12: 1 C5 1/4" in show(s, 1, 1)
    s = edited(s, "swap voices 11 12 in b1")
    assert show(s, 1, 1).startswith("b1 | 11: 1 C5 1/4")
    t = edited(new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",)),
               "write b1 | 11: 1 E5 1/2; 3 F5 1/2 | 12: 1 C5 1/2; 3 D5 1/2")
    t = edited(t, "join voices 11 12")
    assert show(t) == "b1 | 11: 1 C5+E5 1/2; 3 D5+F5 1/2"
    u = edited(new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",)), "write b1 | 11: 1 E5 1 | 12: 1 C5 1/2; 3 D5 1/2")
    with pytest.raises(EditError, match="same rhythm"):
        apply_batch(u, ["join voices 11 12"])


def test_enharmonic_octave_replace():
    s = edited(new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",)),
               "write b1 | 11: 1 F#4~ 1/2; 3 F#4 1/4; 4 C#5 1/4", "write b2 | 11: 1 Bb4 1")
    s = edited(s, "enharmonic b1.1")
    assert show(s, 1, 1) == "b1 | 11: 1 Gb4~ 1/2; 3 Gb4 1/4; 4 C#5 1/4"    # the tied note follows
    s = edited(s, "enharmonic b1-b2 sharps")
    assert show(s) == "b1 | 11: 1 F#4~ 1/2; 3 F#4 1/4; 4 C#5 1/4\nb2 | 11: 1 A#4 1"
    s = edited(s, "octave up b2", "replace F#4 G4 in b1")
    assert show(s) == "b1 | 11: 1 G4~ 1/2; 3 G4 1/4; 4 C#5 1/4\nb2 | 11: 1 A#5 1"
    s = edited(s, "replace A# Bb")
    assert "Bb5" in show(s)


# ---- instruments and pickup --------------------------------------------------------------------

def test_instrument_commands():
    s = melody(parts=("violin", "flute"))
    s = edited(s, "change instrument violin clarinet-bb")
    assert show(s, 1, 1, part="violin") == "b1 | violin.11: 1 D5 1/4; 2 E5 1/4; 3 F#5 1/2"   # sounds the same
    s = edited(s, "move instrument flute before violin", 'duplicate instrument flute --name "Flute 2"',
               'rename instrument violin "Clarinet in Bb"', "add instrument cello", "remove instrument cello")
    assert [p.id for p in s.parts][0] == "flute" and len(s.parts) == 3 and s.parts[1].name == "Flute 2"


def test_add_pickup():
    s = edited(melody(), "tempo b1 100", "add pickup 1/4")
    assert s.bars[0].number == 0 and s.bars[0].length == 1 and s.bars[1].number == 1
    assert show(s, 0, 1).splitlines() == ["b0 | 11: 4 R 1/4", "b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2"]
    assert s.tempos[0].at == 0
    with pytest.raises(EditError):
        apply_batch(s, ["add pickup 1/4"])


# ---- composition aids --------------------------------------------------------------------------

def test_augment_diminish_invert_retrograde():
    s = melody()
    a = edited(s, "augment b1 to b2")
    assert show(a, 2, 3) == "b2 | 11: 1 C5 1/2; 3 D5 1/2\nb3 | 11: 1 E5 1"
    d = edited(s, "diminish b1")
    assert show(d, 1, 1) == "b1 | 11: 1 C5 1/8; 1+1/8 D5 1/8; 2 E5 1/4; 3 r 1/2"
    i = edited(s, "invert b1 around D5")
    assert show(i, 1, 1) == "b1 | 11: 1 E5 1/4; 2 D5 1/4; 3 C5 1/2"
    r = edited(s, "retrograde b1")
    assert show(r, 1, 1) == "b1 | 11: 1 E5 1/2; 3 D5 1/4; 4 C5 1/4"
    t = edited(new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",)), "write b1 | 11: 1 C5~ 1/2; 3 C5 1/4; 4 D5 1/4")
    t = edited(t, "retrograde b1")
    assert show(t) == "b1 | 11: 1 D5 1/4; 2 C5~ 1/4; 3 C5 1/2"


# ---- queries and history -----------------------------------------------------------------------

def test_find_summary_undo_redo(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=3, parts="violin")
    ops.write(path, "b1 | 11: 1 C5 1/4 stacc; 2 D5 1/4; 3 E5 1/2\nb2 | 11: 1 C6 1/4; 2 D6 1/4; 3 G3 1/2")
    assert [h["address"] for h in ops.find(path, "C5 1/4; D5 1/4")["found"]] == ["11/b1.1"]
    assert [h["address"] for h in ops.find(path, "C; D")["found"]] == ["11/b1.1", "11/b2.1"]
    assert ops.find(path, mark="stacc")["count"] == 1 and ops.find(path, pitch="E5")["count"] == 1
    assert ops.find(path, out_of_range=True)["count"] == 0
    assert ops.find(path, pitch="C", range="b2")["found"][0]["address"] == "11/b2.1"
    s = ops.summary(path)["parts"][0]
    assert (s["note_count"], s["lowest"], s["highest"], s["empty_bars"]) == (6, "G3", "D6", [3])
    with pytest.raises(ops.ClefcoreError):
        ops.find(path)
    ops.edit(path, ["dyn b1.1 p"])
    v = ops.info(path)["version"]
    ops.undo(path)
    ops.undo(path)
    assert ops.show_text(path, long=True)["text"] == "b1 | 11: 1 R 1\nb2 | 11: 1 R 1\nb3 | 11: 1 R 1"
    ops.redo(path)
    assert "C5" in ops.show_text(path, long=True)["text"] and "dyn" not in ops.show_text(path, marks=True, long=True)["marks"]
    ops.redo(path)
    assert "dyn b1.1 p" in ops.show_text(path, marks=True, long=True)["marks"]
    with pytest.raises(ops.ClefcoreError, match="nothing to redo"):
        ops.redo(path)
    assert ops.info(path)["version"] == v + 4
    ops.edit(path, ["dyn b2.1 f"])
    with pytest.raises(ops.ClefcoreError):
        ops.redo(path)


# ---- regressions ---------------------------------------------------------------------------------

def test_review_three_pitch_range_and_ties():
    s = edited(new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",)), "write b1 | 11: 1 C9 1/2; 3 G8 1/2")
    with pytest.raises(EditError, match="MIDI"):
        apply_batch(s, ["octave up b1"])
    t = edited(new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",)),
               "write b1 | 11: 1 C5 1/2; 3 F#5~ 1/2", "write b2 | 11: 1 F#5 1/2; 3 A5 1/2")
    for command in ("octave up b1", "transpose b1 up M2", "replace F#5 G5 in b1", "invert b1 around C5",
                    "diminish b1", "enharmonic b1 flats"):
        edited(t, command)                                  # the tie across the edge is dropped, not refused
    e = edited(t, "enharmonic b2.1")
    assert show(e) == "b1 | 11: 1 C5 1/2; 3 Gb5~ 1/2\nb2 | 11: 1 Gb5 1/2; 3 A5 1/2"   # the chain follows backwards
    with pytest.raises(EditError, match="double accidental"):
        apply_batch(t, ["enharmonic b2.3"])


def test_review_three_augment_keeps_marks_and_lyrics():
    s = edited(new_score(parse_meter("4/4"), parse_key("C"), 3, ("violin",)),
               "write b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4", 'lyrics b1.1 "a b c d"',
               "slur b1.1 b1.4", "cresc b1.1 b1.3", "dyn b1.3 f")
    a = edited(s, "augment b1")
    marks = show_marks(a)
    assert 'lyrics 11/b1.1 "a b c d"' in marks and "slur 11/b1.1 b2.3" in marks
    assert "dyn b2.1 f" in marks and "cresc b1.1 b2.1" in marks


def test_review_three_moves_inside_tuplets_and_long_notes():
    s = edited(new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",)),
               "write b1 | 11: 1 D5 1/12; 1+1/12 E5+G5 1/12; 1+1/6 F5 1/12; 2 G5 1/4; 3 A5 1/2")
    edited(s, "set voice b1.1+1/12 2")
    edited(s, "split chord b1.1+1/12")
    d = edited(new_score(parse_meter("6/8"), parse_key("C"), 1, ("violin",)),
               "write b1 | 11: 1 C5 3/16; 2+1/16 D5 3/16; 4 E5 3/8", "tuplet 2:3 b1.1 b1.2+1/16")
    d = edited(d, "set voice b1.2+1/16 2")
    assert {(t.voice, t.actual) for t in d.parts[0].tuplets} == {(1, 2), (2, 2)}
    q = edited(new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",)),
               "write b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4", "write b2 | 11: 1 G5 1",
               "slur b1.1 b1.3", "slur b1.2 b2.1")
    q = edited(q, "set length b1.1 1/2")
    assert show(q, 1, 1) == "b1 | 11: 1 C5 1/2; 3 E5 1/4; 4 F5 1/4"


def test_review_three_groups_pickup_join_invert():
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("flute", "violin", "cello", "piano"))
    s = edited(s, 'group violin cello bracket "S"')
    m = edited(s, "move instrument cello before violin")
    assert (m.groups[0].first, m.groups[0].last) == ("cello", "violin")
    with pytest.raises(EditError, match="group"):
        apply_batch(s, ["move instrument flute after violin"])
    r = edited(s, "remove instrument violin")
    assert (r.groups[0].first, r.groups[0].last) == ("cello", "cello")
    p = edited(new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",)), "add pickup 1/4", "delete bars b0")
    assert p.bars[0].number == 1
    edited(p, "add pickup 1/4")
    j = edited(new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",)),
               "write b1 | 11: 1 E5 1/2; 3 F5 1/2 | 12: 1 C5 1/2 stacc; 3 D5 1/2")
    j = edited(j, "join voices 11 12")
    assert show(j) == "b1 | 11: 1 C5+E5 1/2 stacc; 3 D5+F5 1/2"
    i = edited(new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",)), "write b1 | 11: 1 D4+Eb4 1")
    i = edited(i, "invert b1 around E4")
    assert len(i.parts[0].events[0].heads) == 2
    w = edited(new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",)), "add note b1.1 C5")
    assert show(w) == "b1 | 11: 1 C5 1"
    with pytest.raises(EditError):
        apply_batch(w, ["copy b1 to"])
    with pytest.raises(EditError):
        apply_batch(w, ['rename instrument violin ""'])


def test_range_with_an_unknown_part_is_refused():
    s = melody()
    for command in ("transpose flute/b1 up M2", "octave up flute/b1", "replace C5 D5 in flute/b1"):
        with pytest.raises(EditError, match="no part 'flute'"):
            apply_batch(s, [command])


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


def test_transpose_moves_chord_symbols_with_their_staff():
    from clefcore.editing.edit import apply_batch
    from clefcore.score.harmony import transpose_symbol
    from clefcore.score.model import new_score
    from clefcore.score.pitch import parse_key, parse_meter
    assert transpose_symbol("Cmaj7/E", 1, 2) == "Dmaj7/F#"
    assert transpose_symbol("D#", 2, 4) == "G"            # F## is written G
    assert transpose_symbol("N.C.", 1, 2) == "N.C."
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",))
    s = apply_batch(s, ["write b1 11: 1 C5 1", "write b2 11: 1 C5 1", "chord symbol b1.1 C", "chord symbol b2.1 G7"]).score
    r = apply_batch(s, ["transpose b1 up M2"]).score
    assert [d.value for d in r.parts[0].directions if d.kind == "chord"] == ["D", "G7"]
    r = apply_batch(s, ["transpose violin.11/b1-b2 up M2"]).score    # one voice: symbols stay
    assert [d.value for d in r.parts[0].directions if d.kind == "chord"] == ["C", "G7"]


def test_short_bars_anywhere():
    from clefcore.editing.edit import EditError, apply_batch
    from clefcore.score.model import new_score
    from clefcore.score.pitch import parse_key, parse_meter
    from clefcore.score.validate import errors, validate
    s = new_score(parse_meter("4/4"), parse_key("C"), 3, ("violin",))
    s = apply_batch(s, ["write b2 11: 1 C5 1/2; 3 D5 1/4", "write b3 11: 1 E5 1", "bar b2 length 3/4"]).score
    assert not errors(validate(s)) and [b.length for b in s.bars] == [4, 3, 4]
    assert s.parts[0].events[-1].onset == 7                      # bar 3 moved back a quarter
    try:
        apply_batch(s, ["bar b2 length 1/4"])
    except EditError as exc:
        assert "holds notes" in str(exc)
    else:
        raise AssertionError("cutting a note should be refused")
    back = apply_batch(s, ["bar b2 length full"]).score
    assert [b.length for b in back.bars] == [4, 4, 4] and not errors(validate(back))


def test_meter_change_rebars_written_bars():
    base = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 3, ("piano",)),
                       ["write b1 R1: 1 C5 1/2; 3 D5 1/2", "write b2 R1: 1 E5 1", "write b3 L1: 1 C3 1",
                        'lyrics R1/b1.1 "one two three"']).score
    s3 = apply_batch(base, ["meter b1 3/4"]).score
    assert not errors(validate(s3))
    assert [b.length for b in s3.bars] == [3, 3, 3, 3]                 # 12 quarters, no pad
    text = show(s3)
    assert "b1 | R1: 1 C5 1/2; 3 D5~ 1/4" in text and "b2 | R1: 1 D5 1/4; 2 E5~ 1/2" in text, text
    assert [x.text for e in s3.parts[0].events for x in e.lyrics] == ["one", "two", "three"]
    # back to 4/4: the notes keep their times (the ties stay)
    s4 = apply_batch(s3, ["meter b1 4/4"]).score
    assert not errors(validate(s4)) and [b.length for b in s4.bars] == [4, 4, 4]
    # a pad: 12 quarters in 5/4 make three bars, the last filled with rests
    s5 = apply_batch(base, ["meter b1 5/4"]).score
    assert not errors(validate(s5)) and [b.length for b in s5.bars] == [5, 5, 5]
    # what is attached to a bar moves with its time; in 3/4 quarter 8 is no bar line
    marked = apply_batch(base, ["key b3 G", "barline b2 double"]).score
    assert "of b2" in _refusal(marked, "meter b1 3/4")
    s2 = apply_batch(marked, ["meter b1 2/4"]).score
    assert not errors(validate(s2)) and len(s2.bars) == 6
    assert dict(s2.keys)[4] == parse_key("G") and s2.bars[3].barline == "double"


def test_meter_change_refuses_what_would_fall_inside_a_bar():
    from clefcore.editing.edit import EditError, apply_batch
    from clefcore.score.model import new_score
    from clefcore.score.pitch import parse_key, parse_meter
    s = new_score(parse_meter("4/4"), parse_key("C"), 3, ("violin",))
    s = apply_batch(s, ["write b1 11: 1 C5 1", "repeat b2-b3"]).score
    assert "start repeat of b2" in _refusal(s, "meter b1 3/4")
    t = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",)),
                    ["write b1 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/12; 4+1/12 G5 1/12; 4+1/6 A5 1/12"]).score
    assert "tuplet in b1" in _refusal(t, "meter b1 7/8")


def _refusal(score, command):
    try:
        apply_batch(score, [command])
    except EditError as exc:
        return str(exc)
    raise AssertionError(f"{command} should be refused")


def test_remove_one_syllable_and_a_rehearsal_mark(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=2, parts="voice")
    ops.write(path, "b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4")
    ops.edit(path, ['lyrics b1.1 "In the spring time"', "rehearsal b2 A"])
    ops.edit(path, ["remove lyric b1.2", 'lyrics b1.2 "a"', "remove rehearsal b2"])
    marks = ops.show_text(path, marks=True, long=True)["marks"]
    assert "In a spring time" in marks and "rehearsal" not in marks, marks


def test_grace_notes_are_added_and_removed_one_by_one(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=1, parts="flute")
    ops.write(path, "b1 | 11: 1 C5 1/4; 2 gA5 1/8; 2 B5 1/4; 3 D5 1/2")
    ops.edit(path, ["grace b1.2 G5 1/16 appoggiatura", "grace b1.3 E5 after", "grace b1.1 D5 1/32"])
    assert ops.show_text(path, long=True)["text"] == \
        "b1 | 11: 1 gD5 1/32; 1 C5 1/4; 2 gA5 1/8; 2 GG5 1/16; 2 B5 1/4; 3 D5 1/2; 3 aE5 1/8"
    ops.edit(path, ["remove grace b1.2:A5", "remove grace b1.3 after", "remove grace b1.1"])
    assert ops.show_text(path, long=True)["text"] == "b1 | 11: 1 C5 1/4; 2 GG5 1/16; 2 B5 1/4; 3 D5 1/2"


def test_grace_slurs_follow_the_preceding_group_and_end_lane():
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("piano",))
    s = edited(s, "write b1 | R1: 1 C5 1 | L1: 1 C3 1/2; 3 gD3+F3 1/8; 3 E3 1/2",
               "grace L1/b1.3 D3 after", "slur R1/b1.1 L1/b1.3 to-grace",
               "slur L1/b1.3 L1/b1.3 from-grace")
    s = edited(s, "remove grace L1/b1.3:D3 after", "remove grace L1/b1.3:D3")
    assert len(s.parts[0].spans) == 2
    assert "3 gF3 1/8" in show(s) and "aD3" not in show(s)
    assert not edited(s, "remove grace L1/b1.3").parts[0].spans


@pytest.mark.parametrize("command", [
    "grace b1.1 D5 after appoggiatura", "grace b1.1 D5 1/12", "grace b2.1 D5",
    "remove grace b1.1 typo", "remove grace b1.1 after", "remove grace b1.1:F5",
])
def test_grace_refusals(command):
    s = edited(melody(), "grace b1.1 D5")
    with pytest.raises(EditError):
        apply_batch(s, [command])


def test_remove_lyric_preserves_other_verses():
    s = edited(melody(), 'lyrics b1.1 "one two"', 'lyrics b1.1 "three four" --verse 2',
               "remove lyric b1.1 --verse 2")
    first, second = s.parts[0].events[:2]
    assert [x.text for x in first.lyrics] == ["one"]
    assert [x.text for x in second.lyrics] == ["two", "four"]
    for command in ("remove lyric b1.1 --verse 2", "remove lyric b1.1:F5", "remove rehearsal b2"):
        with pytest.raises(EditError):
            apply_batch(s, [command])


def test_untie_chain_clears_incoming_and_outgoing_ties():
    s = edited(melody(), "write b1 | 11: 1 C5~ 1/4; 2 C5~ 1/4; 3 C5 1/2",
               "untie b1.2:C5 --chain")
    assert "~" not in show(s, 1, 1)


def test_delete_principal_removes_graces_and_cross_staff_slur():
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("piano",))
    s = edited(s, "write b1 | R1: 1 C5 1 | L1: 1 C3 1/2; 3 gD3 1/8; 3 E3 1/2",
               "slur R1/b1.1 L1/b1.3 to-grace", "delete L1/b1.3")
    assert not s.parts[0].spans and "gD3" not in show(s)


def test_events_at_matches_cold_and_warm_groups():
    from dataclasses import replace
    from clefcore.editing.edit import _events_at
    from clefcore.editing.cleftext import parse_address
    from clefcore.score.pitch import MusicError

    score = new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano",))
    score = apply_batch(score, ["write b1 | R1: 1 C5 1/2; 3 r 1/2 | R2: 1 E5 1/2; 3 r 1/2",
                                "write b2 | R1: 1 D5 1"]).score
    cold = replace(score)
    warm = replace(score)
    warm.bar_events("piano")
    for address in ("R1/b1.1", "R2/b1.1", "R1/b2.1"):
        assert _events_at(cold, parse_address(address)) == _events_at(warm, parse_address(address))
    for candidate in (cold, warm):
        with pytest.raises(MusicError, match="several events"):
            _events_at(candidate, parse_address("b1.1"))
        with pytest.raises(MusicError, match="no note"):
            _events_at(candidate, parse_address("R1/b1.3"))


def test_concert_pitch_keeps_instrument_and_playback(tmp_path):
    from clefcore.formats.midi import to_midi
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.formats.musicxml_reader import read_musicxml

    s = edited(melody(), "change instrument violin clarinet-bb", "chord symbol b1.1 D")
    concert = edited(s, "change instrument violin concert")
    assert "C5" in show(concert, 1, 1)
    assert concert.parts[0].directions[0].value == "C"
    assert to_midi(s) == to_midi(concert)
    assert edited(concert, "change instrument violin concert") == concert
    path = tmp_path / "concert.musicxml"
    path.write_text(to_musicxml(concert), encoding="utf-8")
    assert "<transpose>" not in path.read_text(encoding="utf-8")
    restored, _ = read_musicxml(path)
    assert restored.parts[0].instrument == "clarinet-bb-concert"
    assert edited(concert, "change instrument violin clarinet-bb").parts == s.parts
    with pytest.raises(EditError):
        edited(s, "change instrument violin concert extra")


def test_meter_keep_bars_preserves_layout_and_boundaries():
    s = edited(melody(), "bar b2 page-break on", "barline b2 double", "meter b3 5/4")
    changed = edited(s, "meter b1 6/4 --keep-bars")
    assert changed.bars == s.bars and changed.parts == s.parts
    assert [changed.meter_at(i).text for i in range(4)] == ["6/4", "6/4", "5/4", "5/4"]
    for bad in ("meter b1 3/4 --keep-bars", "meter b1 6/4 --unknown"):
        with pytest.raises(EditError):
            edited(s, bad)


def test_keep_bars_coalesces_only_the_edited_meter_boundaries(tmp_path):
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.formats.musicxml_reader import read_musicxml

    s = edited(melody(), "meter b2 3/4", "meter b4 4/4")
    for start, expected in [(2, [0]), (3, [0, 1, 2])]:
        changed = edited(s, f"meter b{start} 4/4 --keep-bars")
        assert [i for i, _ in changed.meters] == expected
        path = tmp_path / "meters.musicxml"
        path.write_text(to_musicxml(changed), encoding="utf-8")
        restored, _ = read_musicxml(path)
        assert restored.meters == changed.meters
        assert [restored.quarters(b.start) for b in restored.bars] == [s.quarters(b.start) for b in s.bars]


def test_append_preserves_adjacent_dotted_and_marked_rests():
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = edited(s, "write b1 | 11: 1 A4 1/8; 1+1/8 r 1/16.; 1+7/32 r 1/32; 2 r 1/4; 3 r 1/2 ferm")
    before = s.parts[0].events
    s = edited(s, "append 11 from b1.1+7/32: A4 1/32", "append 11 from b1.2: D4 1/8")
    assert before[1] in s.parts[0].events and before[-1] in s.parts[0].events
    assert "r 1/16." in show(s, 1, 1)
    with pytest.raises(EditError, match="overwrite"):
        edited(s, "append 11 from b1.1: r 1/4")


def test_insert_shifts_note_anchors_but_not_exclusive_ends():
    s = edited(melody(), "write b2 | 11: 1 F5 1", "cresc b1.2 b2.1", "dim b2.1 b3.1",
               "slur b1.2 b2.1")
    changed = edited(s, "insert bars 1 before b2")
    spans = {x.kind: (x.start, x.end) for x in changed.parts[0].spans}
    assert spans["cresc"][1] == changed.bars[1].start
    assert spans["slur"][1] == changed.bars[2].start
    assert spans["dim"] == (changed.bars[2].start, changed.bars[3].start)
    restored = edited(changed, "delete bars b2")
    assert restored.parts[0].spans == s.parts[0].spans
    crossing = edited(melody(), "cresc b1.1 b3.1", "insert bars 1 before b2")
    assert crossing.parts[0].spans[0].end == crossing.bars[3].start


def test_shortening_a_bar_still_moves_its_end():
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",))
    s = edited(s, "dim b1.1 b2.1", "bar b1 length 1/2")
    assert s.parts[0].spans[0].end == s.bars[1].start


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


# ---- instrument change within a part ----------------------------------------------------------------

def _two_bars(parts=("violin",)):
    s = empty(bars=2, parts=parts)
    return edited(s, "write b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2",
                  "write b2 | 11: 1 F5 1/4; 2 E5 1/4; 3 D5 1/2")


def test_change_instrument_within_a_part_keeps_the_written_notes():
    s = edited(_two_bars(), "change instrument violin/b2 clarinet-bb")
    p = s.part("violin")
    assert p.changes == ((4, "clarinet-bb"),)          # bar 2 starts at tick 4 (tpq 2)
    assert p.instrument == "violin"                    # the part's own instrument is unchanged
    assert p.instrument_at(0) == "violin"
    assert p.instrument_at(4) == "clarinet-bb"
    assert p.instrument_at(8) == "clarinet-bb"
    # the written notes are untouched: a mid-part change does not transpose them
    assert show(s, 1, 2, part="violin") == "b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2\n" \
                                           "b2 | 11: 1 F5 1/4; 2 E5 1/4; 3 D5 1/2"


def test_change_instrument_within_a_part_replaces_and_sorts():
    s = edited(_two_bars(), "change instrument violin/b2 clarinet-bb", "change instrument violin/b2 oboe")
    assert s.part("violin").changes == ((4, "oboe"),)          # a second change at the same bar replaces it
    s = edited(_two_bars(), "change instrument violin/b2 clarinet-bb", "change instrument violin/b1 flute")
    assert s.part("violin").changes == ((0, "flute"), (4, "clarinet-bb"))   # kept sorted by position


def test_change_instrument_within_a_part_refuses_bad_input():
    s = _two_bars()
    for bad in ("change instrument violin/x clarinet-bb", "change instrument violin/b9 clarinet-bb",
                "change instrument violin/b2 nosuchinst", "change instrument violin/b2.1 clarinet-bb"):
        with pytest.raises(EditError):
            edited(s, bad)


def test_change_instrument_within_a_part_changes_the_sounding_pitch():
    from clefcore.performance.perform import written_notes
    s = edited(_two_bars(), "change instrument violin/b2 clarinet-bb")
    # violin sounds as written; clarinet-bb sounds a whole step below what is written
    sounding = {w.onset: w.pitch for w in written_notes(s)}
    assert sounding[Q(0)] == 72          # C5 written, violin: sounds C5
    assert sounding[Q(4)] == 75          # F5 written, clarinet-bb: sounds D5 (75)


def test_undo_redo_skip_compacted_versions(tmp_path):
    path = str(tmp_path / "compacted.clef")
    ops.new(path, bars=1, parts="violin")
    for title in ("One", "Two", "Three", "Four"):
        ops.edit(path, [f"meta title {title}"])
    ops.tag(path, "middle", 2)
    assert ops.compact(path, keep_last=0)["kept_versions"] == [0, 2, 4]
    assert ops.undo(path)["state_of"] == 2
    assert ops.undo(path)["state_of"] == 0
    assert ops.redo(path)["state_of"] == 2
    # Compaction while undo is active retains the current target and redo endpoint.
    kept = ops.compact(path, keep_last=0)["kept_versions"]
    assert 2 in kept and 4 in kept
    assert ops.redo(path)["state_of"] == 4
    assert ops.info(path)["meta"]["title"] == "Four"
    with pytest.raises(ops.ClefcoreError, match="nothing to redo"):
        ops.redo(path)
