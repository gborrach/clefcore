"""Quarter tones: written, stored, exported and heard (docs/Model.md)."""
from __future__ import annotations

import pytest

from clefcore.editing.edit import EditError, apply_batch
from clefcore.formats.kern import to_kern
from clefcore.formats.midi import parse_smf, read_midi, spell, to_midi
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.formats.textformat import from_document, to_document
from clefcore.performance.perform import align, read_performance, written_notes
from clefcore.review.describe import describe
from clefcore.review.views import views
from clefcore.score.model import from_dict, new_score, to_dict
from clefcore.score.pitch import MusicError, Pitch, parse_key, parse_meter, parse_pitch
from clefcore.score.validate import errors, validate

BAR = "write b1 | 11: 1 Gqs4 1/4; 2 Gqf4 1/4; 3 Gtqs4 1/4; 4 Gtqf4 1/4"


def run(score, *commands):
    result = apply_batch(score, list(commands)).score
    assert not errors(validate(result))
    return result


def solo(*commands, bars=2, parts=("violin",), key="C"):
    return run(new_score(parse_meter("4/4"), parse_key(key), bars, parts), *commands)


def names(score, part=0):
    return ["+".join(h.pitch.name for h in e.heads) for e in score.parts[part].events if e.heads]


def notes(data):
    """(pitch, channel) of the notes, for each track that has some."""
    return [[(n[2], n[3]) for n in t.notes] for t in parse_smf(data)[1] if t.notes]


@pytest.mark.parametrize("text, midi", [("Gqs4", 67.5), ("Gqf4", 66.5), ("Gtqs4", 68.5), ("Gtqf4", 65.5), ("Bqf-1", 10.5)])
def test_names(text, midi):
    pitch = parse_pitch(text)
    assert (pitch.midi, pitch.name, pitch.quarter_tone) == (midi, text, True)


def test_whole_semitones_stay_integers():
    raised = parse_pitch("Gqs4").transpose(1, 2).transpose(0, 0)
    assert raised == Pitch("A", 0.5, 4)
    assert type(Pitch("G", 1.0, 4).alter) is int and type(Pitch("G", 1.0, 4).midi) is int
    assert Pitch("G", 1.0, 4).name == "G#4" and not Pitch("G", 1.0, 4).quarter_tone
    with pytest.raises(MusicError, match=r"alteration of \+2.5"):
        parse_pitch("Gtqs4").transpose(0, 1)


def test_edits_and_files_keep_them():
    s = solo(BAR)
    assert names(s) == ["Gqs4", "Gqf4", "Gtqs4", "Gtqf4"]
    assert from_dict(to_dict(s)) == s and from_document(to_document(s)) == s
    assert names(run(s, "transpose b1 up M2")) == ["Aqs4", "Aqf4", "Atqs4", "Atqf4"]
    assert names(run(s, "octave up b1"))[0] == "Gqs5"
    assert names(run(s, "enharmonic b1.1"))[0] == "Atqf4"
    assert names(run(s, "replace Gqs Gqf"))[:2] == ["Gqf4", "Gqf4"]
    assert names(run(s, "pitch b1.1:Gqs4 Aqf4", "add note b1.1 G4"))[0] == "G4+Aqf4"
    assert names(run(s, "pitch b1.2:Gqf4 Gqs4", "tie b1.1"))[1] == "Gqs4"
    with pytest.raises(EditError, match="bad pitch"):
        apply_batch(s, ["add note b1.1 Gsq4"])


def test_musicxml_keeps_the_pitch_and_the_sign(tmp_path):
    s = solo(BAR, "write b2 | 11: 1 G4+Gqs4 1/2; 3 Gqs4 1/4; 4 G#4 1/4")
    xml = to_musicxml(s)
    assert "<step>G</step><alter>0.5</alter><octave>4</octave>" in xml
    signs = [line.split("</accidental>")[0] for line in xml.split("<accidental>")[1:]]
    # G and G a quarter tone higher on one line at one moment both take a sign, and so does the next note there
    assert signs == ["quarter-sharp", "quarter-flat", "three-quarters-sharp", "three-quarters-flat", "natural", "quarter-sharp", "quarter-sharp", "sharp"]
    path = tmp_path / "a.musicxml"
    path.write_text(xml, encoding="utf-8")
    back, report = read_musicxml(path)
    assert report.lossless and names(back) == names(s)


@pytest.mark.parametrize("alter, sign, name, reported", [
    ("0.5", "quarter-sharp", "Gqs4", {}),
    ("1", "sharp", "G#4", {}),
    ("0.33", "", "Gqs4", {"microtone": [1]}),                       # read as the nearest quarter tone
    ("0.2", "", "G4", {"microtone": [1]}),
    ("0.5", "slash-quarter-sharp", "Gqs4", {"accidental slash-quarter-sharp": [1]}),
])
def test_other_microtones_are_reported(tmp_path, alter, sign, name, reported):
    xml = to_musicxml(solo("write b1 | 11: 1 Gqs4 1")).replace("<alter>0.5</alter>", f"<alter>{alter}</alter>")
    path = tmp_path / "a.musicxml"
    path.write_text(xml.replace("quarter-sharp</acc", f"{sign}</acc"), encoding="utf-8")
    score, report = read_musicxml(path)
    assert names(score) == [name] and report.not_represented == reported


def test_midi_plays_them_on_a_channel_of_their_own():
    s = solo(BAR.replace("11:", "violin.11:"), "write b2 | violin.11: 1 G4+Gqs4 1", parts=("violin", "cello"))
    data = to_midi(s)
    assert notes(data) == [[(67.5, 2), (66.5, 2), (68.5, 2), (65.5, 2), (67, 0), (67.5, 2)]]
    assert data.count(bytes([0xE2, 0, 80])) == 1                     # one bend, 50 cents of a range of 2 semitones
    assert bytes([0xC2, 40]) in data                                 # the same sound
    assert not any(bytes([0xE0 | c]) + bytes([0, 80]) in to_midi(solo(parts=("violin", "cello"))) for c in range(16))


def test_midi_shares_channels_in_a_large_score():
    s = solo("write b1 | violin.11: 1 Gqs4 1 | viola.11: 1 Gqs4 1", parts=("violin", "viola", *["flute"] * 14))
    tracks = notes(to_midi(s))
    assert tracks == [[(67.5, 15)], [(67.5, 15)]]
    assert bytes([0xCF, 40, 0, 0x9F]) in to_midi(s) and bytes([0xCF, 41, 0, 0x9F]) in to_midi(s)      # each its own sound


def test_midi_is_read_back(tmp_path):
    path = tmp_path / "a.mid"
    path.write_bytes(to_midi(solo(BAR)))
    assert names(read_midi(path)[0]) == ["Gqs4", "Gqf4", "Aqf4", "Fqs4"]
    assert [spell(66.5, parse_key(k)).name for k in ("D", "Eb")] == ["Gqf4", "Gqf4"]
    assert [spell(64.5, parse_key(k)).name for k in ("D", "Eb")] == ["Eqs4", "Fqf4"]


@pytest.mark.parametrize("bends, pitch", [
    ([(0, 10240)], 67.5), ([(0, 6144)], 66.5), ([(0, 8192)], 67), ([(0, 8800)], 67),
    ([(0, 10240), (95, 8192)], 67.5),                                 # let go just before the end
    ([(0, 10240), (40, 8192)], 67), ([(k * 10, 8192 + 400 * k) for k in range(10)], 67),              # a slide
])
def test_a_held_bend_of_a_quarter_tone_is_read(bends, pitch):
    events = sorted([(0, 1, bytes([0x90, 67, 80])), (100, 3, bytes([0x80, 67, 0]))]
                    + [(at, 0, bytes([0xE0, v & 0x7F, v >> 7])) for at, v in bends])
    track, last = b"", 0
    for at, _, message in events:
        track += bytes([at - last]) + message
        last = at
    track += b"\x00\xff\x2f\x00"
    data = b"MThd\x00\x00\x00\x06\x00\x01\x00\x01\x00\x60MTrk" + len(track).to_bytes(4, "big") + track
    assert notes(data) == [[(pitch, 0)]]


def test_ornaments_and_performances(tmp_path):
    s = solo(BAR, "mark b1.1 trill")
    path = tmp_path / "a.mid"
    path.write_bytes(to_midi(s))
    assert {67.5, 69} <= {p for p, _ in notes(path.read_bytes())[0]}          # a trill to the A above
    pytest.importorskip("numpy")
    path.write_bytes(to_midi(solo(BAR)))
    result = align(written_notes(solo(BAR)), read_performance(path))
    assert result.recall == result.precision == 1


def test_views_and_words():
    v = views(solo(BAR), ("notation", "graphics", "playback"))
    first = [v[k]["parts"][0]["notes"][0] for k in ("notation", "graphics", "playback")]
    assert [x["pitch"] for x in first] == ["Gqs4", "Gqs4", 67.5] and first[1]["accidental"] == "quarter-sharp"
    assert "G quarter sharp 4" in describe(solo(BAR)) and "G three-quarter flat 4" in describe(solo(BAR))


def test_humdrum_refuses_them():
    with pytest.raises(MusicError, match="Humdrum has no quarter tones, and violin has one in b1"):
        to_kern(solo(BAR))
