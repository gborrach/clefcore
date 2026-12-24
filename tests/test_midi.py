"""MIDI of the notes as written, there and back."""
import pytest

from helpers import piece, score_of


def test_midi_round_trip_keeps_pitches_rhythms_and_parts(tmp_path):
    from clefcore.formats.midi import read_midi, to_midi
    from clefcore.editing.cleftext import show
    s = piece()
    path = tmp_path / "x.mid"
    path.write_bytes(to_midi(s))
    again, report = read_midi(path)
    assert [p.instrument for p in again.parts] == ["piano", "clarinet-bb"]
    clarinet = show(again, part=again.parts[1].id)
    assert "1 E5 1" in clarinet and "1 F#5 1/2" in clarinet       # written pitch comes back
    piano = show(again, 1, 2, part="piano")
    assert "D5" in piano and "1/12" in piano                      # triplets survive exactly
    assert again.tempos[0].bpm == 96 and again.keys[0][1].fifths == 1


def test_midi_files_read_by_music21():
    music21 = pytest.importorskip("music21")
    from clefcore.formats.midi import to_midi
    sc = music21.converter.parseData(to_midi(piece()), format="midi") if hasattr(music21.converter, "parseData") \
        else music21.midi.translate.midiStringToStream(to_midi(piece()))
    pitches = [n.pitch.midi for n in sc.recurse().notes if n.isNote]
    assert 74 in pitches                                           # D5 of the first bar


def test_midi_pitch_spelling_selects_sharps_or_flats_by_key_signature():
    from clefcore.formats.midi import spell
    from clefcore.score.pitch import Key
    assert spell(66, Key(1)).name == "F#4" and spell(70, Key(-1)).name == "Bb4"
    assert spell(61, Key(-3)).name == "Db4" and spell(61, Key(2)).name == "C#4"


def test_midi_import_splits_the_hands_note_by_note(tmp_path):
    from clefcore.editing.cleftext import show
    from clefcore.formats.midi import read_midi, to_midi
    s = score_of("write b1 | R1: 1 F#5 1 | L1: 1 B2 1", bars=1, parts=("piano",))
    (tmp_path / "m.mid").write_bytes(to_midi(s))
    assert show(read_midi(tmp_path / "m.mid")[0]) == "b1 | R1: 1 F#5 1 | L1: 1 B2 1"
