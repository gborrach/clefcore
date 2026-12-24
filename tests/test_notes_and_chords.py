"""Commands on notes, chords and voices, one at a time or by the bar."""
import pytest

from clefcore.interface import ops
from clefcore.editing.edit import EditError, apply_batch
from clefcore.editing.cleftext import show, show_marks
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate

from helpers import edited, empty, melody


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


def test_changes_of_pitch_meet_the_range_of_midi_and_ties():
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


def test_augment_keeps_marks_and_lyrics():
    s = edited(new_score(parse_meter("4/4"), parse_key("C"), 3, ("violin",)),
               "write b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4", 'lyrics b1.1 "a b c d"',
               "slur b1.1 b1.4", "cresc b1.1 b1.3", "dyn b1.3 f")
    a = edited(s, "augment b1")
    marks = show_marks(a)
    assert 'lyrics 11/b1.1 "a b c d"' in marks and "slur 11/b1.1 b2.3" in marks
    assert "dyn b2.1 f" in marks and "cresc b1.1 b2.1" in marks


def test_notes_move_and_grow_inside_tuplets_and_among_long_notes():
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


def test_joined_voices_keep_their_marks():
    j = edited(new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",)),
               "write b1 | 11: 1 E5 1/2; 3 F5 1/2 | 12: 1 C5 1/2 stacc; 3 D5 1/2")
    j = edited(j, "join voices 11 12")
    assert show(j) == "b1 | 11: 1 C5+E5 1/2 stacc; 3 D5+F5 1/2"


def test_an_inversion_keeps_both_notes_of_a_second():
    i = edited(new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",)), "write b1 | 11: 1 D4+Eb4 1")
    i = edited(i, "invert b1 around E4")
    assert len(i.parts[0].events[0].heads) == 2


def test_a_note_added_to_an_empty_bar_fills_it():
    w = edited(new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",)), "add note b1.1 C5")
    assert show(w) == "b1 | 11: 1 C5 1"
    with pytest.raises(EditError):
        apply_batch(w, ["copy b1 to"])


def test_untie_chain_clears_incoming_and_outgoing_ties():
    s = edited(melody(), "write b1 | 11: 1 C5~ 1/4; 2 C5~ 1/4; 3 C5 1/2",
               "untie b1.2:C5 --chain")
    assert "~" not in show(s, 1, 1)


def test_append_preserves_adjacent_dotted_and_marked_rests():
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = edited(s, "write b1 | 11: 1 A4 1/8; 1+1/8 r 1/16.; 1+7/32 r 1/32; 2 r 1/4; 3 r 1/2 ferm")
    before = s.parts[0].events
    s = edited(s, "append 11 from b1.1+7/32: A4 1/32", "append 11 from b1.2: D4 1/8")
    assert before[1] in s.parts[0].events and before[-1] in s.parts[0].events
    assert "r 1/16." in show(s, 1, 1)
    with pytest.raises(EditError, match="overwrite"):
        edited(s, "append 11 from b1.1: r 1/4")


def test_append_ties_across_bars_and_adds_bars():
    s = edited(empty(meter="3/4", bars=1), "append 11: C5 1/2; D5 1/2; E5 1; F5 1/8")
    lines = show(s).splitlines()
    assert lines[0] == "b1 | 11: 1 C5 1/2; 3 D5~ 1/4"
    assert lines[1] == "b2 | 11: 1 D5 1/4; 2 E5~ 1/2"
    assert lines[2].startswith("b3 | 11: 1 E5 1/2; 3 F5 1/8")
    assert not errors(validate(s))


def test_append_from_an_address_over_rests_only():
    s = edited(empty(bars=2), "append 11 from b1.3: G4 1/4; A4 1/4")
    assert show(s, 1, 1) == "b1 | 11: 1 r 1/2; 3 G4 1/4; 4 A4 1/4"
    with pytest.raises(EditError):
        apply_batch(s, ["append 11 from b1.2: C5 1/2"])


LINES = [
    "b1 | R1: 1 D5 1/4 stacc; 2 B4+D5 1/8; 2+1/8 C5~ 1/8; 3 C5 1/4 acc ten; 4 r 1/4 | L1: 1 G2 1/2.; 4 r 1/4",
    "b2 | R1: 1 A4 1/12; 1+1/12 B4 1/12; 1+1/6 C5 1/12; 2 gC5 1/8; 2 Bb4 1/2.",
    "b2 | R2: 1 F4 1/2; 3 E4 1/2",
    "b2 | L1: 1 R 1",
]


def test_pitch_delete_tie_and_transpose():
    s = edited(empty(bars=2, parts=("piano",)), "write " + LINES[0])
    s = edited(s, "pitch b1.1:D5 Eb5")
    assert "1 Eb5 1/4 stacc" in show(s, 1, 1)
    s2 = edited(s, "pitch b1.3:C5 D5")  # the tie into the changed note is cleared
    assert "C5~" not in show(s2, 1, 1)
    s3 = edited(s, "delete b1.2:B4")
    assert "2 D5 1/8" in show(s3, 1, 1)
    s4 = edited(s, "transpose b1 up M2")
    assert show(s4, 1, 1).startswith("b1 | R1: 1 F5 1/4 stacc; 2 C#5+E5 1/8; 2+1/8 D5~ 1/8")
