"""MIDI that is not exactly notated: performances, which are quantised, and notated MIDI whose
exporter left note ends a few ticks off."""
from __future__ import annotations

import random
import struct
from fractions import Fraction as Q

import pytest

from clefcore.interface import ops
from clefcore.editing.cleftext import show_marks
from clefcore.editing.edit import apply_batch
from clefcore.formats.midi import read_midi, to_midi, _track
from clefcore.score.model import new_score
from clefcore.score.pitch import Meter, MusicError, parse_key, parse_meter
from clefcore.formats.quantize import looks_performed, quantise
from clefcore.score.validate import errors, validate

from helpers import empty

TPQ = 480


def smf(notes, tpq=TPQ, pedal=(), program=0):
    """A one-track file: notes (start tick, end tick, pitch, velocity); pedal (tick, down)."""
    conductor = _track([(0, 1, b"\xff\x58\x04" + bytes([4, 2, 24, 8])), (0, 3, b"\xff\x51\x03" + (500000).to_bytes(3, "big"))])
    ev = [(0, 0, bytes([0xC0, program]))]
    for a, b, p, v in notes:
        ev += [(a, 4, bytes([0x90, p, v])), (b, 3, bytes([0x80, p, 0]))]
    ev += [(t, 2, bytes([0xB0, 64, 127 if down else 0])) for t, down in pedal]
    return b"MThd" + struct.pack(">IHHH", 6, 1, 2, tpq) + conductor + _track(ev)


def play(score_lines, rng, sigma=20, meter="4/4"):
    """A notated melody (cleftext lines for a flute) played with human timing at 480 ticks."""
    s = empty(meter=meter, bars=len(score_lines), parts=("flute",))
    s = apply_batch(s, [f"write {x}" for x in score_lines]).score
    from clefcore.formats.midi import parse_smf
    tpq, tracks, _ = parse_smf(to_midi(s))
    out = []
    for a, b, p, _, v in next(t for t in tracks if t.notes).notes:
        a2 = max(0, round(Q(a * TPQ, tpq)) + round(rng.gauss(0, sigma)))
        b2 = max(a2 + 10, a2 + round(Q((b - a) * TPQ, tpq) * Q(rng.uniform(0.75, 1.08))))
        out.append((a2, b2, p, max(1, min(127, v + round(rng.gauss(0, 8))))))
    return s, out


def read(tmp_path, data, **kw):
    path = tmp_path / "a.mid"
    path.write_bytes(data)
    s, report = read_midi(path, **kw)
    assert not errors(validate(s)), errors(validate(s))
    return s, report


def notes_of(s):
    """(onset, length) in quarters and the names of the notes."""
    return [(s.quarters(e.onset), s.quarters(e.duration), tuple(h.pitch.name for h in e.heads))
            for p in s.parts for e in p.events if e.heads]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_performance_is_quantised_back_to_its_score(tmp_path, seed):
    lines = ["b1 11: 1 C5 1/4; 2 D5 1/8; 2+1/8 E5 1/8; 3 F5 1/4.; 4+1/8 G5 1/8",
             "b2 11: 1 A5 1/16; 1+1/16 G5 1/16; 1+1/8 F5 1/8; 2 E5 1/2; 4 D5 1/4",
             "b3 11: 1 C5 1/12; 1+1/12 D5 1/12; 1+1/6 E5 1/12; 2 F5 1/4; 3 G5 1/2"]
    score, played = play(lines, random.Random(seed))
    s, report = read(tmp_path, smf(played))
    assert notes_of(s) == notes_of(score)
    assert any("read as a performance" in n for n in report.notes)


def test_dynamics_come_from_velocities_and_the_pedal_from_controller_64(tmp_path):
    soft = [(i * 480 + 7, i * 480 + 470, 60 + i, 45) for i in range(4)]
    loud = [(1920 + i * 480 - 9, 1920 + i * 480 + 460, 64 + i, 100) for i in range(4)]
    s, _ = read(tmp_path, smf(soft + loud, pedal=[(10, True), (950, False), (970, True), (3830, False)]))
    marks = show_marks(s)
    assert "dyn R/b1.1 p" in marks and "dyn R/b2.1 f" in marks
    assert marks.count("pedal") == 2


def test_notated_midi_is_read_as_it_is(tmp_path):
    notes = [(0, 480, 60, 80), (480, 720, 62, 80), (720, 960, 64, 80), (960, 1920, 65, 80)]
    s, report = read(tmp_path, smf(notes))
    assert report.lossless and not any(d.kind == "dynamic" for p in s.parts for d in p.directions)
    assert [d for _, d, _ in notes_of(s)] == [1, Q(1, 2), Q(1, 2), 2]


def test_note_ends_a_few_ticks_short_are_moved_to_the_written_length(tmp_path):
    notes = [(0, 479, 60, 80), (480, 719, 62, 80), (720, 950, 64, 80), (960, 1910, 65, 80)]
    s, report = read(tmp_path, smf(notes))
    assert [d for _, d, _ in notes_of(s)] == [1, Q(1, 2), Q(1, 2), 2]
    assert not report.lossless


def test_triplets_rounded_to_whole_ticks_are_exact_again(tmp_path):
    # at 1024 ticks a quarter a triplet eighth is 341.33 ticks; exporters write 341 or 342
    starts = [0, 341, 683, 1024]
    notes = [(a, b, 60 + k, 80) for k, (a, b) in enumerate(zip(starts, starts[1:] + [2048]))]
    s, _ = read(tmp_path, smf(notes, tpq=1024))
    assert [x for x, _, _ in notes_of(s)][:3] == [0, Q(1, 3), Q(2, 3)]


def test_staccato_triplets_keep_their_triplets(tmp_path):
    # Haydn in music21's MIDI tests: triplet eighths sounding for 13/48 of a quarter
    notes = [(k * 160, k * 160 + 130, 72 - k, 80) for k in range(6)] + [(960, 1920, 60, 80)]
    s, report = read(tmp_path, smf(notes))
    assert [d for _, d, _ in notes_of(s)][:6] == [Q(1, 3)] * 6
    assert not any("rounded" in n for n in report.notes)


def test_doubled_notes_are_reported(tmp_path):
    notes = [(0, 480, 60, 80), (0, 480, 60, 70), (480, 960, 62, 80)]
    _, report = read(tmp_path, smf(notes))
    assert any("kept once" in n for n in report.notes)


def test_quantize_off_and_explicit_grids(tmp_path):
    notes = [(0, 470, 60, 80), (487, 940, 62, 80), (961, 1900, 64, 80)]
    s, _ = read(tmp_path, smf(notes), quantize="1/8")
    assert [x for x, _, _ in notes_of(s)] == [0, 1, 2]
    with pytest.raises(MusicError):
        read_midi(tmp_path / "a.mid", quantize="1/5")
    path = tmp_path / "b.mid"
    path.write_bytes(smf(notes))
    _, report = read_midi(path, quantize="off")
    assert not any("performance" in n for n in report.notes)


def test_the_pedal_is_written_and_read_back(tmp_path):
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano",))
    s = apply_batch(s, ["write b1 R1: 1 C4 1 | L1: 1 C3 1", "write b2 R1: 1 D4 1 | L1: 1 D3 1",
                        "pedal b1.1 b2.1"]).score
    path = tmp_path / "p.mid"
    path.write_bytes(to_midi(s))
    again, _ = read_midi(path)
    assert "pedal" in show_marks(again)


def test_detection_and_the_quantiser_on_their_own():
    assert looks_performed([0, 480, 960, 1440], 480) == (False, 0.0)
    assert looks_performed([0, 96, 192, 288], 480)[0] is False      # quintuplet 16ths are notated
    assert looks_performed([3, 487, 951, 1450], 480)[0] is True
    q = quantise([(Q(0), Q(23, 24), 60, 80), (Q(49, 48), Q(2), 62, 80)])
    assert [(a, b) for a, b, _, _ in q] == [(0, 1), (1, 2)]


def test_import_takes_the_quantize_option(tmp_path):
    path = tmp_path / "a.mid"
    path.write_bytes(smf([(0, 470, 60, 80), (487, 940, 62, 80), (961, 1900, 64, 80)]))
    out = ops.import_file(str(path), str(tmp_path / "a.clef"), quantize="1/16")
    assert out["ok"] and "performance" in " ".join(out["report"]["notes"])


def test_notated_ties_across_bar_lines_keep_their_length(tmp_path):
    # review of 634a9a2: a 4.5-quarter note (a whole tied to an eighth) lost its tail
    s, report = read(tmp_path, smf([(0, 2160, 60, 64), (2160, 3840, 62, 64)]))
    assert [(x, d) for x, d, _ in notes_of(s)] == [(0, 4), (4, Q(1, 2)), (Q(9, 2), Q(7, 2))]
    assert report.lossless or not any("moved" in n for n in report.notes)


def test_lyrics_follow_their_quantised_notes(tmp_path):
    rng = random.Random(5)
    notes = [(max(0, k * 480 + round(rng.gauss(0, 25))), k * 480 + 420, 60 + k, 80) for k in range(8)]
    path = tmp_path / "l.mid"
    # a lyric meta event with each note
    ev = [(0, 0, bytes([0xC0, 0]))]
    for k, (a, b, p, v) in enumerate(notes):
        ev += [(a, 1, b"\xff\x05" + bytes([2]) + f"l{k}".encode()), (a, 4, bytes([0x90, p, v])),
               (b, 3, bytes([0x80, p, 0]))]
    conductor = _track([(0, 1, b"\xff\x58\x04" + bytes([4, 2, 24, 8]))])
    path.write_bytes(b"MThd" + struct.pack(">IHHH", 6, 1, 2, TPQ) + conductor + _track(ev))
    s, _ = read_midi(path, quantize="1/16")
    assert sum(1 for p in s.parts for e in p.events for _ in e.lyrics) == 8


def test_a_meter_of_nothing_does_not_hang(tmp_path):
    conductor = _track([(0, 1, b"\xff\x58\x04" + bytes([0, 2, 24, 8]))])
    ev = [(0, 0, bytes([0xC0, 0]))] + [x for k in range(4) for x in
                                        ((k * 480 + 7, 4, bytes([0x90, 60, 80])), (k * 480 + 400, 3, bytes([0x80, 60, 0])))]
    path = tmp_path / "z.mid"
    path.write_bytes(b"MThd" + struct.pack(">IHHH", 6, 1, 2, TPQ) + conductor + _track(ev))
    try:
        read_midi(path, quantize="1/16")
    except MusicError:
        pass


def test_negative_times_are_refused_not_looped_on():
    from clefcore.formats.midi import _var
    with pytest.raises(ValueError):
        _var(-1)


def test_a_grid_of_quarters_has_no_triplets_longer_than_the_beat(tmp_path):
    # review of 634a9a2: with --quantize 1/4 the triplet grid was 4/3 of a quarter
    notes = [(k * 320 + 9, k * 320 + 300, 60 + k, 80) for k in range(6)] + [(1920, 3800, 72, 80)]
    s, _ = read(tmp_path, smf(notes), quantize="1/4")
    assert all((x / Q(1)).denominator == 1 and d.denominator == 1 for x, d, _ in notes_of(s))


def test_beats_follow_meter_changes_and_partial_range():
    from clefcore.formats.midi import _beats

    score = new_score(parse_meter("4/4"), parse_key("C"), 3, ("violin",))
    score = apply_batch(score, ["meter b2 6/8", "meter b3 3/4"]).score
    q = score.tpq
    assert _beats(score, 3 * q, 9 * q) == [4 * q, Q(11, 2) * q, 7 * q, 8 * q]


@pytest.mark.parametrize("tpq, score_tpq", [(480, 1), (480, 4), (480, 7), (480, 960), (3360, 28), (32640, 68)])
def test_ticks_are_rounded_like_exact_fractions(tpq, score_tpq):
    from fractions import Fraction

    from clefcore.formats.midi import _to_ticks
    tick = _to_ticks(tpq, score_tpq)
    for t in range(200):
        for d in (1, 2, 3, 4):
            exact = round(Fraction(t, d) * Fraction(tpq, score_tpq))
            assert tick(t, d) == tick(Fraction(t, d)) == exact


@pytest.mark.parametrize("beats, written", [(255, 255), (256, 128), (257, 1), (1003, 59)])
def test_a_bar_longer_than_midi_can_count_is_written_as_equal_bars(beats, written):
    data = to_midi(new_score(Meter(beats, 4), parse_key("C"), 1, ("flute",)))
    assert data[data.index(b"\xff\x58\x04") + 3] == written and beats % written == 0
