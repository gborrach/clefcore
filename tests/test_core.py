"""Core model, cleftext, edits and validation (MODEL Sections 1-8)."""
from fractions import Fraction as F

import pytest

from clefcore.editing.edit import EditError, apply_batch
from clefcore.score.model import canonical, from_dict, new_score, score_hash, to_dict
from clefcore.score.notation import notate, split
from clefcore.score.pitch import MusicError, parse_interval, parse_key, parse_meter, parse_pitch
from clefcore.editing.cleftext import show, show_marks
from clefcore.score.validate import errors, validate

from helpers import edited, empty


def score(meter="4/4", key="C", bars=2, parts=("piano",), pickup=None):
    return empty(meter=meter, key=key, bars=bars, parts=parts, pickup=pickup)


# ---- primitives ------------------------------------------------------------------------------

def test_pitch_spelling_midi_and_transposition():
    assert parse_pitch("C4").midi == 60 and parse_pitch("B#3").midi == 60 and parse_pitch("Cb4").midi == 59
    assert parse_pitch("E##4").name == "E##4"
    assert parse_pitch("F#4").transpose(*parse_interval("M2")).name == "G#4"
    assert parse_pitch("Bb3").transpose(*parse_interval("m3")).name == "Db4"
    assert parse_pitch("C4").transpose(*map(lambda x: -x, parse_interval("P8"))).name == "C3"
    for bad in ("H4", "C", "c4", "C#"):
        with pytest.raises(MusicError):
            parse_pitch(bad)


def test_keys_meters_intervals():
    assert parse_key("D").fifths == 2 and parse_key("Bbm").fifths == -5 and parse_key("-3").fifths == -3
    assert parse_key("F#m").name == "F#m"
    assert parse_meter("6/8").beat == F(1, 2) and parse_meter("C").symbol == "common"
    assert parse_interval("P5") == (4, 7) and parse_interval("M9") == (8, 14) and parse_interval("A4") == (3, 6)
    with pytest.raises(MusicError):
        parse_interval("M5")


def test_notated_values_and_tuplets():
    assert notate(F(3, 2)).dots == 1 and notate(F(1, 3)).actual == 3 and notate(F(1, 3)).type == "eighth"
    assert notate(F(1, 5)).actual == 5 and notate(F(1, 5)).normal == 4
    assert notate(F(5, 4)) is None
    assert split(F(5, 4)) == [F(1), F(1, 4)]


# ---- cleftext round trip -----------------------------------------------------------------------

LINES = [
    "b1 | R1: 1 D5 1/4 stacc; 2 B4+D5 1/8; 2+1/8 C5~ 1/8; 3 C5 1/4 acc ten; 4 r 1/4 | L1: 1 G2 1/2.; 4 r 1/4",
    "b2 | R1: 1 A4 1/12; 1+1/12 B4 1/12; 1+1/6 C5 1/12; 2 gC5 1/8; 2 Bb4 1/2.",
    "b2 | R2: 1 F4 1/2; 3 E4 1/2",
    "b2 | L1: 1 R 1",
]


def test_show_round_trips_through_write():
    s = edited(score(key="G"), *("write " + line for line in LINES))
    text = show(s)
    again = edited(score(key="G"), *("write " + line for line in text.splitlines()))
    assert show(again) == text
    assert "b2 | R1: 1 A4 1/12; 1+1/12 B4 1/12; 1+1/6 C5 1/12; 2 gC5 1/8; 2 Bb4 1/2. | R2: 1 F4 1/2; 3 E4 1/2" in text


def test_json_is_canonical_and_round_trips():
    s = edited(score(), "write " + LINES[0], "dyn b1.1 p", "slur R1/b1.1 b1.3", "tempo b1 96 1/4 \"Allegro\"")
    assert from_dict(to_dict(s)) == s
    assert canonical(from_dict(to_dict(s))) == canonical(s)
    assert score_hash(s) == score_hash(edited(score(), "write " + LINES[0], "dyn b1.1 p", "slur R1/b1.1 b1.3",
                                            "tempo b1 96 1/4 \"Allegro\""))


def test_pickup_beats_are_counted_as_printed():
    s = score(meter="3/4", bars=2, parts=("flute",), pickup=F(1))
    s = edited(s, "write b0 | 11: 3 G4 1/4", "write b1 | 11: 1 C5 1/2.", "write b2 | 11: 1 B4 1/2.")
    assert show(s).splitlines()[0] == "b0 | 11: 3 G4 1/4"
    assert not errors(validate(s))


# ---- validation and atomic batches -----------------------------------------------------------

@pytest.mark.parametrize("line, message", [
    ("write b1 | R1: 1 C5 1/4", "does not fill the bar"),
    ("write b1 | R1: 1 C5 1/2; 2 D5 1/2; 3 E5 1/2", "overlaps"),
    ("write b1 | R1: 1 C5~ 1/2; 3 D5 1/2", "tie"),
    ("write b1 | R1: 1 C5 1/12; 1+1/12 D5 1/12; 1+1/6 E5 1/4; 2+1/6 F5 1/12; 3 G5 1/2", "tuplet"),
    ("write b1 | R1: 1 C5 5/16; 2+1/16 D5 3/16; 3 E5 1/2", "cannot be written as one note"),
])
def test_invalid_batches_are_rejected_whole(line, message):
    s = score()
    with pytest.raises(EditError) as exc:
        apply_batch(s, ["dyn b1.1 p", line])
    assert message in str(exc.value)


def test_error_names_the_command():
    with pytest.raises(EditError) as exc:
        apply_batch(score(), ["dyn b1.1 p", "dyn b1.1 loud"])
    assert exc.value.index == 2 and exc.value.command == "dyn b1.1 loud"


def test_fill_completes_a_bar_with_rests():
    s = edited(score(), "write --fill b1 | R1: 2 C5 1/8")
    assert show(s, 1, 1).startswith("b1 | R1: 1 r 1/4; 2 C5 1/8; 2+1/8 r 1/8; 3 r 1/2")


def test_range_warning_is_not_an_error_and_names_the_range():
    s = edited(score(parts=("flute",)), "write b1 | 11: 1 C3 1")
    issues = validate(s)
    assert not errors(issues)
    msg = next(i.message for i in issues if "practical range" in i.message)
    assert msg == "C3 is outside the practical range of Flute (C4-C7)"   # the instrument's actual range


def test_range_warning_uses_the_in_effect_transposition():
    # a B-flat clarinet sounds a whole step down: written D#3 sounds as 49, below its range of 50
    s = edited(score(parts=("clarinet-bb",)), "write b1 | 11: 1 D#3 1")
    assert [i.message for i in validate(s) if "practical range" in i.message] == \
        ["D#3 is outside the practical range of Clarinet in B♭ (D3-G6)"]


def test_a_catch_all_instrument_never_warns_about_range():
    s = edited(score(parts=("staff",)), "write b1 | 11: 1 C1 1")
    assert not [i for i in validate(s) if "practical range" in i.message]


# ---- append ----------------------------------------------------------------------------------

def test_append_ties_across_bars_and_adds_bars():
    s = edited(score(meter="3/4", bars=1, parts=("violin",)), "append 11: C5 1/2; D5 1/2; E5 1; F5 1/8")
    lines = show(s).splitlines()
    assert lines[0] == "b1 | 11: 1 C5 1/2; 3 D5~ 1/4"
    assert lines[1] == "b2 | 11: 1 D5 1/4; 2 E5~ 1/2"
    assert lines[2].startswith("b3 | 11: 1 E5 1/2; 3 F5 1/8")
    assert not errors(validate(s))


def test_append_from_an_address_over_rests_only():
    s = edited(score(parts=("violin",)), "append 11 from b1.3: G4 1/4; A4 1/4")
    assert show(s, 1, 1) == "b1 | 11: 1 r 1/2; 3 G4 1/4; 4 A4 1/4"
    with pytest.raises(EditError):
        apply_batch(s, ["append 11 from b1.2: C5 1/2"])


# ---- marks and other edits -------------------------------------------------------------------

def test_marks_round_trip_as_commands():
    s = edited(score(), "write " + LINES[0], "dyn b1.1 p", "text b1.2 \"dolce\"", "slur R1/b1.1 b1.3",
               "cresc b1.1 b2.end", "pedal L/b1.1 b1.4", "mark b1.3:C5 ferm")
    marks = show_marks(s).splitlines()
    assert marks == ["dyn R/b1.1 p", 'text R/b1.2 "dolce"', "cresc R/b1.1 b2.end", "slur R1/b1.1 b1.3",
                     "pedal L/b1.1 b1.4"]
    again = edited(score(), "write " + LINES[0], "mark b1.3:C5 ferm", *marks)
    assert show_marks(again) == show_marks(s)


def test_pitch_delete_tie_and_transpose():
    s = edited(score(), "write " + LINES[0])
    s = edited(s, "pitch b1.1:D5 Eb5")
    assert "1 Eb5 1/4 stacc" in show(s, 1, 1)
    s2 = edited(s, "pitch b1.3:C5 D5")  # the tie into the changed note is cleared
    assert "C5~" not in show(s2, 1, 1)
    s3 = edited(s, "delete b1.2:B4")
    assert "2 D5 1/8" in show(s3, 1, 1)
    s4 = edited(s, "transpose b1 up M2")
    assert show(s4, 1, 1).startswith("b1 | R1: 1 F5 1/4 stacc; 2 C#5+E5 1/8; 2+1/8 D5~ 1/8")


def test_bars_insert_delete_copy_and_meter():
    s = edited(score(parts=("violin",), bars=2), "write b1 | 11: 1 C5 1", "write b2 | 11: 1 D5 1", "rehearsal b2 A")
    s1 = edited(s, "insert bars 1 after b1")
    assert [line.split(" | ")[1] for line in show(s1).splitlines()] == ["11: 1 C5 1", "11: 1 R 1", "11: 1 D5 1"]
    assert s1.rehearsal == ((2, "A"),)
    s2 = edited(s1, "delete bars b2")
    assert show(s2) == show(s)
    s3 = edited(s, "copy b1 to b4")
    assert show(s3).splitlines()[3] == "b4 | 11: 1 C5 1"
    s4 = edited(s, "insert bars 1 after b2", "meter b3 3/4", "write b3 | 11: 1 E5 1/2.")
    assert s4.bars[2].length == 3 and not errors(validate(s4))
    with pytest.raises(EditError):
        apply_batch(s, ["meter b1 3/4"])


def test_parts_and_transposing_instruments():
    s = edited(score(parts=("piano",)), "add instrument clarinet-bb --id cl", "write b1 | cl.11: 1 D5 1")
    assert [p.id for p in s.parts] == ["piano", "cl"]
    assert "cl.11: 1 D5 1" in show(s, 1, 1)
    with pytest.raises(EditError):
        apply_batch(s, ["write b1 | R1: 1 C4 1"])  # ambiguous: two parts, no prefix


def test_changing_nothing_is_reported():
    s = edited(score(), "write " + LINES[0])
    r = apply_batch(s, ["write " + LINES[0]])
    assert not r.changed and r.bars == [] and r.score is s


# ---- regressions -----------------------------------------------------------------------------

def test_rests_complete_an_offbeat_tuplet():
    s = edited(score(), "append R1: C5 1/2; E5 1/8; G5 1/12")
    assert show(s, 1, 1).startswith("b1 | R1: 1 C5 1/2; 3 E5 1/8; 3+1/8 G5 1/12; 3+5/24 r 1/24; 4 r 1/4")
    assert not errors(validate(s))


def test_a_tuplet_must_add_up_to_a_plain_value():
    from clefcore.score.notation import tuplet_groups
    assert tuplet_groups([F(1, 3), F(7, 6)])[1]           # 3:2 over a dotted quarter: rejected
    assert tuplet_groups([F(1, 3)] * 3)[1] is None
    assert tuplet_groups([F(2, 3), F(1, 3)])[1] is None


def test_slurs_never_end_on_rests():
    s = edited(score(bars=3), "append R1: C5 1/4; D5 1/4; E5 1/4; F5 1/4; G5 1; A5 1", "slur b1.1:C5 b3.1:A5")
    copied = edited(s, "insert bars 2 after b3", "copy b1-b2 to b4")
    assert show_marks(copied).count("slur") == 1          # the slur reaches b3, outside the copied bars
    deleted = edited(s, "delete b3.1:A5")
    assert "slur" not in show_marks(deleted)


# ---- lyrics, part groups, repeats, voltas and jumps ------------------------------------------

MELODY = "append soprano.11: C5 1/4; C5 1/4; D5 1/4; C5~ 1/4; C5 1/4; F5 1/4; E5 1/2.; C5 1/4; C5 1/4; D5 1/4"
STRUCTURE = ['lyrics soprano/b1.1 "Hap- py birth- day _ to you,"', 'lyrics soprano/b1.1 "La * la" --verse 2',
             'group soprano piano bracket "Choir"', "repeat b1-b2 3", "volta b2 1", "volta b3 2 --open",
             "jump b1 segno", "jump b2 fine", "jump b4 dc-al-fine"]


def song():
    return edited(score(meter="3/4", key="F", bars=4, parts=("soprano", "piano")), MELODY, *STRUCTURE)


def test_lyrics_skip_tied_notes_and_extend_melismas():
    s = song()
    notes = [e for e in s.part("soprano").events if e.heads]
    words = [(x.text, x.syllabic, x.extend) for e in notes for x in e.lyrics if x.verse == 1]
    assert words == [("Hap", "begin", False), ("py", "end", False), ("birth", "begin", False), ("day", "end", True),
                     ("to", "single", False), ("you,", "single", False)]
    assert not notes[4].lyrics                                   # the tied C5 takes no syllable
    assert [x.text for e in notes for x in e.lyrics if x.verse == 2] == ["La", "la"]


def test_structure_round_trips_as_commands():
    s = song()
    marks = show_marks(s).splitlines()
    assert marks[:6] == ['group soprano piano bracket "Choir"', "repeat b1-b2 3", "volta b2 1", "volta b3 2 --open",
                         "jump b1 segno", "jump b2 fine"]
    again = edited(score(meter="3/4", key="F", bars=4, parts=("soprano", "piano")), MELODY, *marks)
    assert show_marks(again) == show_marks(s) and from_dict(to_dict(again)) == again


def test_structure_follows_inserted_and_deleted_bars():
    s = edited(song(), "insert bars 1 after b1")
    assert "repeat b1-b3 3" in show_marks(s) and "volta b3 1" in show_marks(s) and "jump b5 dc-al-fine" in show_marks(s)
    s2 = edited(s, "delete bars b2")
    assert show_marks(s2) == show_marks(song())


def test_bad_structure_is_rejected():
    for cmd in ("lyrics soprano/b1.1 " + " ".join(["la"] * 20), "group piano soprano", "jump b1 dalsegno",
                "repeat b1-b2 1", "volta b9 1"):
        with pytest.raises(EditError):
            apply_batch(song(), [cmd])


# ---- explicit tuplets -------------------------------------------------------------------------

def test_explicit_duplet_in_six_eight():
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.editing.cleftext import show_marks
    s = new_score(parse_meter("6/8"), parse_key("C"), 2, ("flute",))
    r = apply_batch(s, ["write b1 | 11: 1 C5 3/16; 2+1/16 D5 3/16; 4 E5 3/8",
                        "tuplet 2:3 b1.1 b1.2+1/16"])
    assert not errors(validate(r.score))
    marks = show_marks(r.score)
    assert "tuplet 2:3 11/b1.1 b1.2+1/16" in marks or "tuplet 2:3 b1.1 b1.2+1/16" in marks
    xml = to_musicxml(r.score)
    assert "<actual-notes>2</actual-notes><normal-notes>3</normal-notes>" in xml.replace("\n", "").replace(" ", "")
    assert xml.count("<type>eighth</type>") >= 2 and "<dot/>" not in xml.split("<measure")[2].split("D")[0][-400:]
    # rewriting the bar drops the tuplet; a wrong length is refused
    again = apply_batch(r.score, ["write b1 | 11: 1 C5 3/8; 4 E5 3/8"]).score
    assert again.parts[0].tuplets == ()
    with pytest.raises(EditError):
        apply_batch(s, ["write b1 | 11: 1 C5 1/8; 2 D5 1/8; 3 E5 1/8; 4 F5 3/8", "tuplet 5:4 b1.1 b1.2"])
