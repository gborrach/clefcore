"""Ties into another voice or staff."""
from __future__ import annotations

from fractions import Fraction as Q

from clefcore.editing.cleftext import show
from clefcore.review.compare import sounding_notes
from clefcore.editing.edit import apply_batch
from clefcore.formats.kern import to_kern
from clefcore.formats.midi import parse_smf, to_midi
from clefcore.score.model import from_dict, new_score, to_dict
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate


def piece():
    # voice 1's C5 at beat 4 ties into voice 2 of the next bar
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano",))
    return apply_batch(s, ["write b1 R1: 1 E5 1/2.; 4 C5~R2 1/4 | L1: 1 C3 1",
                           "write b2 R1: 1 G5 1/2; 3 A5 1/2 | R2: 1 C5 1/2; 3 r 1/2 | L1: 1 C3 1"]).score


def test_written_shown_and_saved():
    s = piece()
    assert not errors(validate(s))
    assert "4 C5~R2 1/4" in show(s, 1, 1)
    assert from_dict(to_dict(s)) == s
    assert apply_batch(s, [f"write {show(s, 1, 1)}"]).score.parts[0].events == s.parts[0].events


def test_a_tie_that_reaches_nothing_in_the_named_voice_is_refused():
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano",))
    s = apply_batch(s, ["write b1 R1: 1 C5 1", "write b2 R1: 1 C5 1 | R2: 1 D5 1"]).score
    try:
        apply_batch(s, ["tie R/b1.1:C5 to R2"])
    except Exception as exc:
        assert "voice it names" in str(exc)
    else:
        raise AssertionError("the tie should be refused")
    assert apply_batch(s, ["tie R/b1.1:C5"]).score       # into its own voice it lands


def test_sounding_length_follows_the_tie_into_the_other_voice(tmp_path):
    s = piece()
    notes = [x for x in sounding_notes(s, 0) if x[1] == 72]
    assert notes == [(3, 72, Q(3), "C5")]                  # one quarter + a half
    _, tracks, _ = parse_smf(to_midi(s))
    tpq = parse_smf(to_midi(s))[0]
    c5 = [(Q(a, tpq), Q(b, tpq)) for tr in tracks for a, b, p, *_ in tr.notes if p == 72]
    assert c5 == [(3, 6)]


def test_musicxml_and_kern_keep_it(tmp_path):
    s = piece()
    path = tmp_path / "t.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    again, report = read_musicxml(path)
    assert not errors(validate(again)) and "C5~R2" in show(again, 1, 1)
    assert not any("tie" in n for n in report.notes)
    kern = to_kern(s)
    assert "[4cc" in kern and "2cc]" in kern


def test_slurs_from_grace_notes():
    from clefcore.editing.cleftext import show_marks
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = apply_batch(s, ["write b1 11: 1 gD5 1/8; 1 C5 1/4; 2 E5 1/4; 3 G5 1/2",
                        "slur 11/b1.1 b1.1 from-grace", "slur 11/b1.2 b1.3"]).score
    assert not errors(validate(s))
    marks = show_marks(s)
    assert "slur 11/b1.1 b1.1 from-grace" in marks
    rebuilt = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",)),
                          ["write b1 11: 1 gD5 1/8; 1 C5 1/4; 2 E5 1/4; 3 G5 1/2"] + marks.splitlines()).score
    assert show_marks(rebuilt) == marks
    xml = to_musicxml(s)
    grace_note = xml[xml.index("<grace"):xml.index("</note>", xml.index("<grace"))]
    assert '<slur type="start" number="1"/>' in grace_note
    import tempfile, pathlib
    with tempfile.TemporaryDirectory() as d:
        path = pathlib.Path(d) / "g.musicxml"
        path.write_text(xml, encoding="utf-8")
        again, report = read_musicxml(path)
    assert "slur 11/b1.1 b1.1 from-grace" in show_marks(again)
    assert "(8ddq" in to_kern(s)


def test_slurs_to_grace_notes():
    from clefcore.editing.cleftext import show_marks
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = apply_batch(s, ["write b1 11: 1 C5 1/4; 2 gE5 1/8; 2 D5 1/4; 3 G5 1/2", "slur 11/b1.1 b1.2 to-grace"]).score
    assert not errors(validate(s)) and "slur 11/b1.1 b1.2 to-grace" in show_marks(s)
    import tempfile, pathlib
    with tempfile.TemporaryDirectory() as d:
        path = pathlib.Path(d) / "g.musicxml"
        path.write_text(to_musicxml(s), encoding="utf-8")
        again, report = read_musicxml(path)
    assert show_marks(again) == show_marks(s) and report.lossless
    assert "8eeq)" in to_kern(s)


def test_two_voices_tied_into_one_note_both_sound(tmp_path):
    from clefcore import Project
    from clefcore.history.project import Project as Stored
    song = Project.new(tmp_path / "a.clef", bars=2, parts="piano")
    song.write("b1 | R1: 1 r 1/2; 3 C5~ 1/2 | R2: 1 r 1/2.; 4 C5~R1 1/4\nb2 | R1: 1 C5 1", fill=True)
    c5 = [(n["start"], n["length"], [n["id"], *n["tied"]]) for n in song.view("playback")["playback"]["parts"][0]["notes"]]
    assert [(a, b) for a, b, _ in c5] == [("2", "6"), ("3", "5")]
    assert len({i for *_, ids in c5 for i in ids}) == 3                     # the last note belongs to both
    s = Stored.open(song.path).score
    for options in ({}, {"ornaments": False}):
        tpq, tracks, _ = parse_smf(to_midi(s, **options))
        played = sorted((Q(a, tpq), Q(b, tpq)) for tr in tracks for a, b, p, *_ in tr.notes if p == 72)
        assert played == [(2, 8), (3, 8)]
    assert [(x[0], x[2]) for x in sounding_notes(s, 0)] == [(2, 6), (3, 5)]
    song.export(tmp_path / "a.mid")
    assert song.compare(str(tmp_path / "a.mid"))["note_f1"] == 1


def test_explicit_tie_stop_in_other_voice_wins_over_same_pitch(tmp_path):
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano",))
    s = apply_batch(s, ["write b1 | R1: 1 C5~R2 1 | L1: 1 C3 1",
                        "write b2 | R1: 1 C5 1 | R2: 1 C5 1 | L1: 1 C3 1"]).score
    path = tmp_path / "tie.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    imported, _ = read_musicxml(path)
    assert "C5~R2" in show(imported, 1, 1)
    # Deleting the receiving pitch must also clear the cross-voice tie.
    edited = apply_batch(imported, ["pitch R2/b2.1:C5 D5"]).score
    assert "C5~" not in show(edited, 1, 1) and not errors(validate(edited))


def test_overlapping_slurs_do_not_reuse_active_musicxml_numbers(tmp_path):
    s = new_score(parse_meter("4/4"), parse_key("C"), 4, ("violin",))
    writes = [f"write b{i} | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4" for i in range(1, 5)]
    slurs = [f"slur b1.{beat} b3.{beat}" for beat in range(1, 5)] + [f"slur b2.{beat} b4.{beat}" for beat in range(1, 5)]
    s = apply_batch(s, writes + slurs).score
    path = tmp_path / "slurs.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    again, report = read_musicxml(path)
    assert report.lossless and len(again.parts[0].spans) == 8
    assert {(x.start, x.end) for x in again.parts[0].spans} == {(x.start, x.end) for x in s.parts[0].spans}


def test_slur_numbers_are_distinct_when_staff_order_crosses_time_order(tmp_path):
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano",))
    s = apply_batch(s, ["write b1 | R1: 1 C5 1 | L1: 1 C3 1",
                        "write b2 | R1: 1 D5 1/2; 3 E5 1/4; 4 F5 1/4 | L1: 1 D3 1/4; 2 E3 1/4; 3 F3 1/2",
                        "slur L1/b1.1 L1/b2.2", "slur R1/b2.3 R1/b2.4"]).score
    path = tmp_path / "lane-order.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    again, report = read_musicxml(path)
    assert report.lossless
    assert {(x.staff, x.start, x.end) for x in again.parts[0].spans} == {(x.staff, x.start, x.end) for x in s.parts[0].spans}


def test_untie_chain_from_middle_preserves_disconnected_ties():
    score = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    score = apply_batch(score, ["write b1 | 11: 1 C5~+E5~ 1/4; 2 C5~+E5~ 1/4; 3 C5+E5 1/4; 4 r 1/4"]).score
    updated = apply_batch(score, ["untie b1.2:C5 --chain"]).score
    heads = [h for e in updated.parts[0].events for h in e.heads]
    assert all(not h.tie for h in heads if h.pitch.name == "C5")
    assert sum(h.tie for h in heads if h.pitch.name == "E5") == 2


def test_enharmonic_tie_needs_an_explicit_stop_on_import(tmp_path):
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano",))
    s = apply_batch(s, ["write b1 | R1: 1 A#3~L1 1",
                        "write b2 | L1: 1 Bb3~ 1/2; 3 Bb3 1/2"]).score
    path = tmp_path / "spelling.musicxml"
    xml = to_musicxml(s)
    path.write_text(xml, encoding="utf-8")
    again, report = read_musicxml(path)
    assert report.lossless and "A#3~L1" in show(again, 1, 1)
    assert "Bb3" in show(again, 2, 2)
    assert len(sounding_notes(again, 0)) == 1
    from clefcore.editing.edit import lyric_notes
    assert not lyric_notes(again.parts[0], 2, 1)
    assert to_midi(s) == to_midi(again)
    for command in ["untie L1/b2.1:Bb3 --chain", "delete L1/b2.1"]:
        edited = apply_batch(again, [command]).score
        assert "A#3~" not in show(edited, 1, 1)
    path.write_text(xml.replace('<tie type="stop"/>', '', 1).replace('<tied type="stop"/>', '', 1), encoding="utf-8")
    missing, report = read_musicxml(path)
    assert "A#3~" not in show(missing, 1, 1) and report.altered


# ---- keeping a tie when a note moves between staves or voices ------------------------------------

def tied_pair():
    # a tied C5 pair on R1: the note at b1.2 ties into the note at b1.3
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("piano",))
    return apply_batch(s, ["write b1 | R1: 1 C5 1/4; 2 C5~ 1/4; 3 C5 1/2 | L1: 1 r 1"]).score


def _tied_head(score, staff):
    ev = next(e for e in score.part("piano").events if e.staff == staff and any(h.tie for h in e.heads))
    return next(h for h in ev.heads if h.tie), ev


def test_a_tie_survives_moving_its_note_to_another_staff():
    s = apply_batch(tied_pair(), ["set staff R1/b1.2 L"]).score
    assert not errors(validate(s))
    assert "2 C5~R1 1/4" in show(s)                    # the moved note ties back into R1, where the target stayed
    head, ev = _tied_head(s, 2)
    assert head.tie_lane(ev) == (1, 1)                 # ...and it names R1's voice 1 as its target


def test_a_tie_follows_its_note_when_the_target_moves():
    s = apply_batch(tied_pair(), ["set staff R1/b1.3 L"]).score
    assert not errors(validate(s))
    assert "2 C5~L1 1/4" in show(s)                    # the source now ties into L1, where the target moved
    head, ev = _tied_head(s, 1)
    assert head.tie_lane(ev) == (2, 1)


def test_a_tie_survives_moving_to_another_voice():
    s = apply_batch(tied_pair(), ["set voice R1/b1.2 2"]).score
    assert not errors(validate(s))
    assert "2 C5~R1 1/4" in show(s)
    head, ev = _tied_head(s, 1)
    assert ev.voice == 2 and head.tie_lane(ev) == (1, 1)


def test_a_moved_cross_staff_tie_round_trips(tmp_path):
    s = apply_batch(tied_pair(), ["set staff R1/b1.2 L"]).score
    assert from_dict(to_dict(s)) == s
    path = tmp_path / "move.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    again, report = read_musicxml(path)
    assert not errors(validate(again)) and report.lossless
    assert "2 C5~R1 1/4" in show(again)


def test_a_tie_survives_moving_a_whole_chord():
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("piano",))
    s = apply_batch(s, ["write b1 | R1: 1 C5+E5~ 1/4; 2 C5+E5 1/4; 3 r 1/4; 4 r 1/4 | L1: 1 r 1"]).score
    s = apply_batch(s, ["set voice R1/b1.1 2"]).score
    assert not errors(validate(s))
    assert "1 C5+E5~R1 1/4" in show(s)                 # only the tied head carries the tie, re-pointed at R1


def test_moving_an_untied_note_is_unaffected():
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("piano",))
    s = apply_batch(s, ["write b1 | R1: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2 | L1: 1 r 1"]).score
    s = apply_batch(s, ["set staff R1/b1.1 L"]).score
    assert not errors(validate(s))
    assert "1 C5 1/4" in show(s) and "~" not in show(s)
