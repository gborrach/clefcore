"""Percussion and notes with a pitch in one part, strokes read from MIDI, and what `align` compares."""
import pytest

from clefcore.editing.edit import apply_batch
from clefcore.formats.midi import parse_smf, read_midi, to_midi
from clefcore.interface import ops
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter


def score(*commands, bars=2, parts=("violin",)):
    return apply_batch(new_score(parse_meter("4/4"), parse_key("C"), bars, parts), list(commands)).score


def played(s):
    return sorted((start, pitch, channel) for t in parse_smf(to_midi(s))[1] for start, _, pitch, channel, _ in t.notes)


def programs(data: bytes) -> set[tuple[int, int]]:
    return {(data[i] & 15, data[i + 1]) for i in range(len(data) - 1) if data[i] >> 4 == 0xC and data[i - 1] < 0x80 and data[i + 1] < 0x80}


def test_a_player_who_changes_between_percussion_and_violin():
    s = score("write b1 | percussion.11: 1 snare 1", "change instrument percussion/b2 violin", "write b2 | percussion.11: 1 C5 1", parts=("percussion",))
    assert [x[1:] for x in played(s)] == [(38, 9), (72, 0)] and (0, 40) in programs(to_midi(s))
    s = score("write b1 | violin.11: 1 C5 1", "change instrument violin/b2 percussion", "write b2 | violin.11: 1 snare 1")
    assert [x[1:] for x in played(s)] == [(72, 0), (38, 9)] and (0, 40) in programs(to_midi(s)) and not any(c == 9 and p == 40 for c, p in programs(to_midi(s)))


def test_a_part_of_strokes_only_uses_no_other_channel():
    assert {c for *_, c in played(score("write b1 | drums.11: 1 snare 1/2; 3 kick 1/2", parts=("drums",)))} == {9}


@pytest.mark.parametrize("line, onsets", [
    ("1 snare 1/12; 1+1/12 snare 1/12; 1+1/6 snare 1/12; 2 r 3/4", [0, 1 / 3, 2 / 3]),
    ("1 snare 1/8; 1+1/8 snare 1/8; 2 r 1/4; 3 snare 1/2", [0, .5, 2]), ("1 r 1/4; 2 kick 1/12; 2+1/12 r 1/6; 3 r 1/2", [1]),
    ("1 kick 1/16; 1+1/16 r 3/16; 2+0 r 1/4; 3 kick 1/4; 4 kick 1/4", [0, 2, 3])])
def test_strokes_before_a_rest(tmp_path, line, onsets):
    (tmp_path / "a.mid").write_bytes(to_midi(score(f"write b1 | drums.11: {line}", parts=("drums",), bars=1)))
    s, report = read_midi(tmp_path / "a.mid")
    assert [float(s.quarters(e.onset)) for e in s.parts[0].events if e.heads] == pytest.approx(onsets)
    assert not any("rounded" in x for x in report.notes)


def test_a_glissando_into_another_transposition():
    s = score("write b1 | 11: 1 C5 1", "write b2 | 11: 1 E5 1", "change instrument clarinet/b2 clarinet-a", "gliss 11/b1.1 b2.1", parts=("clarinet-bb",))
    assert [p for _, p, _ in played(s)] == [70, 71, 72, 73]


def test_align_leaves_strokes_out_and_hears_harmonics(tmp_path):
    path, midi = str(tmp_path / "a.clef"), str(tmp_path / "a.mid")
    pytest.importorskip("numpy")
    ops.new(path, parts="violin,drums", bars=1)
    ops.edit(path, ["write b1 | violin.11: 1 A4+D5 1/2; 3 C5 1/2 | drums.11: 1 snare 1/2; 3 kick 1/2", "notehead violin.11/b1.1:D5 diamond"])
    ops.export(path, midi)
    found = ops.align(path, midi)
    assert (found["written_notes"], found["paired"], found["missing_count"], found["extra_count"]) == (2, 2, 0, 0)
