"""Percussion: strokes written by name, through the project file, MusicXML, MIDI, the commands and the views."""
import re

import pytest

from clefcore.editing.edit import EditError, apply_batch, same_music
from clefcore.editing.merge import diff, apply_patch, three_way
from clefcore.editing.query import summary
from clefcore.formats.kern import to_kern
from clefcore.formats.midi import parse_smf, read_midi, to_midi
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.review.describe import describe
from clefcore.review.views import views
from clefcore.score.drums import DRUMS, drum_name
from clefcore.score.join import join
from clefcore.score.model import from_dict, new_score, to_dict
from clefcore.score.pitch import MusicError, parse_key, parse_meter, parse_pitch
from clefcore.score.validate import validate

from helpers import empty

BEAT = "write b1 | drums.11: 1 kick+hihat 1/4; 2 snare+hihat 1/4; 3 kick 1/4; 4 snare 1/8; 4+1/8 snare 1/8"


def drums(*commands, parts=("drums",), bars=2):
    score = empty(key="D", bars=bars, parts=parts)
    return apply_batch(score, [BEAT, *commands]).score


def names(score, part="drums"):
    return [[h.pitch.name for h in e.heads] for e in score.part(part).events if e.heads]


def reread(score, tmp_path):
    path = tmp_path / "a.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    return read_musicxml(path)


def test_every_sound_has_a_name_that_is_read_back():
    for key in range(128):
        assert parse_pitch(drum_name(key)).midi == key
    assert len({row[0] for row in DRUMS.values()}) == len(DRUMS)
    with pytest.raises(MusicError):
        parse_pitch("drum128")


def test_the_project_file_and_musicxml_give_the_same_music(tmp_path):
    score = drums("kit drums hihat A5 diamond", "position drums/b1.2:snare E5", "notehead drums/b1.3 slash", "staff-lines drums 3")
    assert same_music(from_dict(to_dict(score)), score)
    back, report = reread(score, tmp_path)
    assert report.lossless and same_music(back, score)
    part = back.part("drums")
    assert part.kit == ((parse_pitch("hihat").midi, "A5", "diamond"),) and part.lines == 3 and part.clefs == ((0, 1, "percussion"),)


def test_the_file_names_each_sound_on_channel_ten():
    text = to_musicxml(drums())
    assert text.count("<midi-channel>10</midi-channel>") == 3 and "<midi-unpitched>39</midi-unpitched>" in text
    assert "<pitch>" not in text and "<accidental>" not in text and "<sign>percussion</sign></clef>" in text


@pytest.mark.parametrize("instrument", ["snare-drum", "bass-drum", "cymbals", "triangle", "tambourine", "percussion"])
def test_a_part_of_one_line(instrument, tmp_path):
    score = new_score(parse_meter("4/4"), parse_key("C"), 1, (instrument,))
    score = apply_batch(score, [f"write b1 | {score.parts[0].id}.11: 1 triangle 1"]).score
    back, report = reread(score, tmp_path)
    assert report.lossless and same_music(back, score) and back.parts[0].instrument == instrument
    assert "<staff-lines>1</staff-lines>" in to_musicxml(score)


def test_a_note_without_a_sound_is_read_by_its_place(tmp_path):
    path = tmp_path / "a.musicxml"
    path.write_text(re.sub(r'<instrument id="[^"]*"/>', "", to_musicxml(drums())), encoding="utf-8")
    back, report = read_musicxml(path)
    assert names(back)[2] == ["kick"] and any("without a sound" in x for x in report.altered)


@pytest.mark.parametrize("octave", ["1434", "", "x"])
def test_an_impossible_place_gives_way_to_the_usual_one(octave, tmp_path):
    path = tmp_path / "a.musicxml"
    text = to_musicxml(drums())
    path.write_text(re.sub("<display-octave>5</display-octave>", f"<display-octave>{octave}</display-octave>", text), encoding="utf-8")
    back, _ = read_musicxml(path)
    assert names(back) == names(drums()) and not back.part("drums").kit


def test_playback_is_on_channel_ten_and_midi_reads_it(tmp_path):
    score = drums("write b2 | piano.R1: 1 C4 1", parts=("drums", "piano"))
    data = to_midi(score)
    _, tracks, _ = parse_smf(data)
    played = {n[3] for tr in tracks for n in tr.notes if tr.percussion}
    assert played == {9}
    path = tmp_path / "a.mid"
    path.write_bytes(data)
    back, report = read_midi(path)
    part = next(p for p in back.parts if p.instrument == "drums")
    assert [sorted(x) for x in names(back, part.id)] == [sorted(x) for x in names(score)]


def test_transposing_leaves_strokes_alone():
    score = drums("write b1 | piano.R1: 1 C4 1", parts=("drums", "piano"))
    up = apply_batch(score, ["transpose b1-b2 up M2"]).score
    assert names(up) == names(score) and names(up, "piano") == [["D4"]]


@pytest.mark.parametrize("command, words", [
    ("transpose b1-b2 up M2", "only percussion sounds"), ("invert drums.11/b1", "no pitch to invert"), ("enharmonic drums/b1.1:kick", "no other spelling"),
    ("change instrument drums violin", "plays pitches"), ("kit drums C4 E5", "is a pitch"), ("kit drums snare H5", "usage: kit"),
    ("kit drums snare E5 wobble", "the head is one of"), ("staff-lines drums 12", "staff-lines PART N"),
    ("position drums/b1.1 H5", "position ADDRESS"), ("position drums/b1.1:snare E5", "no note with snare"),
])
def test_what_does_not_suit_percussion_is_refused(command, words):
    with pytest.raises((EditError, MusicError), match=words):
        apply_batch(drums(), [command])


def test_pitches_and_strokes_in_the_wrong_part_are_pointed_out():
    score = drums("write b2 | drums.11: 1 C4 1", "write b2 | violin.11: 1 snare 1", parts=("drums", "violin"))
    said = " ".join(i.message for i in validate(score) if i.level == "warning")
    assert "plays percussion sounds" in said and "is a percussion sound, and Violin" in said


def test_replacing_a_sound():
    assert names(apply_batch(drums(), ["replace snare clap in b1"]).score)[-1] == ["clap"]


def test_views_words_and_counts():
    score = drums()
    shown = views(score, ("graphics", "playback"))
    first = shown["graphics"]["parts"][0]["notes"]
    assert {n["staff_position"] for n in first[:2]} == {1, 9}
    assert "chord of snare and hihat" in describe(score)
    assert {n["sound"] for n in shown["playback"]["parts"][0]["notes"]} == {"kick", "snare", "hihat"}
    row, = summary(score)
    assert row["sounds"] == {"hihat": 2, "kick": 2, "snare": 3} and row["lowest"] is None and row["out_of_range"] == 0


def test_merge_patch_and_join_keep_the_kit():
    base = drums()
    kit, lines = apply_batch(base, ["kit drums snare E5 x"]).score, apply_batch(base, ["staff-lines drums 1"]).score
    merged = three_way(base, kit, lines).score.part("drums")
    assert merged.kit and merged.lines == 1
    assert apply_patch(base, diff(base, kit)).part("drums").kit == merged.kit
    joined = join(base, apply_batch(base, ["replace snare clap in b1", "kit drums clap E5 x"]).score)
    joined = getattr(joined, "score", joined)
    assert joined.part("drums").kit == ((parse_pitch("clap").midi, "E5", "x"),)


def test_humdrum_refuses_percussion():
    with pytest.raises(MusicError, match="does not write percussion as Humdrum"):
        to_kern(drums())


def test_grace_notes_ties_and_rolls():
    score = drums("write b2 | drums.11: 1 gsnare 1/16; 1 snare~ 1/4; 2 snare 1/4; 3 low-tom 1/2 trill")
    keys = [n["pitch"] for n in views(score, ("playback",))["playback"]["parts"][0]["notes"] if n.get("ornament") == "trill"]
    assert len(keys) > 4 and set(keys) == {parse_pitch("low-tom").midi}
