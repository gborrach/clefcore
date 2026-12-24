"""How a part is played: its program, volume and pan, and dynamics with a loudness of their own."""
import pytest

from clefcore.formats.midi import parse_smf, read_midi, to_midi
from clefcore.formats.musicxml import write_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.formats.textformat import dumps, loads, to_document
from clefcore.history.project import Project
from clefcore.interface import ops
from clefcore.score.join import join
from clefcore.score.model import AUTOMATIC, Sound, excerpt, from_dict, to_dict
from clefcore.score.unfold import unfold
from clefcore.score.validate import errors, validate


def _project(tmp_path, *commands, parts="violin,cello", bars=4):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=bars, parts=parts)
    first = parts.split(",")[0]
    ops.write(path, "\n".join(f"b{i} | {first}.11: 1 C5 1" for i in range(1, bars + 1)))
    if commands:
        ops.edit(path, list(commands))
    return path


def _score(path):
    return Project.open(path).score


def _controls(score):
    """(tick, kind, values) of the program, volume and pan messages of the first part."""
    data = to_midi(score)
    track = data.split(b"MTrk")[2]
    return [m for m in (bytes([0xC0, 48]), bytes([0xC0, 40]), bytes([0xC0, 45]), bytes([0xB0, 7, 102]), bytes([0xB0, 10, 42]))
            if m in track]


def _xml(tmp_path, body, sound="", more=""):
    path = tmp_path / "in.musicxml"
    path.write_text(f"""<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Violin</part-name>
<score-instrument id="I1"><instrument-name>Violin</instrument-name></score-instrument>{more}{sound}</score-part></part-list>
<part id="P1"><measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>
<clef><sign>G</sign><line>2</line></clef></attributes>{body}</measure></part></score-partwise>""", encoding="utf-8")
    return read_musicxml(path)


NOTE = "<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><type>whole</type></note>"


def test_the_command_sets_changes_and_clears_a_sound(tmp_path):
    path = _project(tmp_path, "sound violin program 49 volume 80 pan -30")
    assert _score(path).part("violin").sounds == ((0, Sound(49, 80, -30)),)
    ops.edit(path, ["sound violin volume auto", "sound violin/b3 program 46"])
    violin = _score(path).part("violin")
    start = _score(path).bars[2].start
    assert violin.sounds == ((0, Sound(49, None, -30)), (start, Sound(46, None, -30)))
    ops.edit(path, ["sound violin/b3 auto", "sound violin auto"])
    assert _score(path).part("violin").sounds == ()


def test_the_usual_sound_is_not_stored(tmp_path):
    path = _project(tmp_path)
    ops.edit(path, ["sound violin program 41 pan 0"])
    assert _score(path).part("violin").sounds == ()


@pytest.mark.parametrize("bad", ["sound violin program 0", "sound violin program 129", "sound violin program 4.5",
                                 "sound violin volume 101", "sound violin pan 181", "sound violin loud 3",
                                 "sound violin volume", "sound violin/b1.2 volume 3", "sound flute volume 3",
                                 "dyn violin/b1.1 p=0", "dyn violin/b1.1 p=128", "dyn violin/b1.1 q=50",
                                 "dyn violin/b1.1 --text soft --velocity loud"])
def test_what_cannot_be_played_is_refused(tmp_path, bad):
    path = _project(tmp_path)
    with pytest.raises(ops.ClefcoreError):
        ops.edit(path, [bad])


def test_sounds_survive_every_format(tmp_path):
    path = _project(tmp_path, "sound violin program 49 volume 80.5 pan -30", "sound violin/b3 program 46 volume auto",
                    "dyn violin/b1.1 p=40", "dyn violin/b2.1 sfz=100", 'dyn violin/b3.1 --text "sotto voce" --velocity 30')
    score = _score(path)
    assert from_dict(to_dict(score)) == score
    assert loads(dumps(to_document(score))) == score
    out = tmp_path / "out.musicxml"
    write_musicxml(score, out)
    back, _ = read_musicxml(out)
    ours, theirs = score.part("violin"), back.parts[0]
    quarters = lambda s, rows: [(s.quarters(at), *rest) for at, *rest in rows]  # noqa: E731
    assert quarters(back, theirs.sounds) == quarters(score, ours.sounds)
    assert [(d.kind, d.value, d.velocity) for d in theirs.directions] == \
        [(d.kind, d.value, d.velocity) for d in ours.directions] == \
        [("dynamic", "p", 40), ("dynamic", "sfz", 100), ("other-dynamics", "sotto voce", 30)]


def test_the_marks_listing_gives_the_loudness_back(tmp_path):
    path = _project(tmp_path, "dyn violin/b1.1 p=40", 'dyn violin/b3.1 --text "x=5" --velocity 30')
    marks = ops.show_text(path, marks=True, long=True)["marks"].splitlines()
    other = str(tmp_path / "o.clef")
    ops.new(other, bars=4, parts="violin,cello")
    ops.edit(other, [m for m in marks if m.startswith("dyn")])
    assert [(d.value, d.velocity) for d in _score(other).part("violin").directions] == [("p", 40), ("x=5", 30)]


def test_midi_plays_the_sound_and_reads_it_back(tmp_path):
    path = _project(tmp_path, "sound violin program 49 volume 80 pan -30", "sound violin/b3 program 46")
    score = _score(path)
    assert len(_controls(score)) == 4
    out = tmp_path / "out.mid"
    out.write_bytes(to_midi(score))
    back, report = read_midi(out)
    sound = back.parts[0].sound_at(0)
    assert sound.program == 49 and abs(sound.volume - 80) < 0.5 and abs(sound.pan + 30) < 1
    assert any("program 49 has no instrument here" in n for n in report.notes)


def test_midi_without_own_sounds_has_no_controls(tmp_path):
    data = to_midi(_score(_project(tmp_path)))
    assert bytes([0xB0, 7]) not in data and bytes([0xB0, 10]) not in data


def test_a_dynamic_with_its_own_loudness_is_played_so(tmp_path):
    score = _score(_project(tmp_path, "dyn violin/b1.1 p=40", "dyn violin/b2.1 sfz=100", "dyn violin/b3.1 fp=90",
                            'dyn violin/b4.1 --text "full" --velocity 111'))
    _, tracks, _ = parse_smf(to_midi(score))
    assert [v for *_, v in sorted(tracks[1].notes)] == [40, 100, 90, 111]


def test_musicxml_import_keeps_what_differs_from_the_usual(tmp_path):
    usual = '<midi-instrument id="I1"><midi-program>41</midi-program><volume>78.7402</volume><pan>0</pan></midi-instrument>'
    score, _ = _xml(tmp_path, NOTE, usual)
    assert score.parts[0].sounds == ()
    score, _ = _xml(tmp_path, NOTE, usual.replace("41", "49").replace("78.7402", "60").replace(">0<", ">-45<"))
    assert score.parts[0].sounds == ((0, Sound(49, 60, -45)),)


def test_musicxml_import_reads_a_change_inside_the_part(tmp_path):
    half = NOTE.replace("<duration>4", "<duration>2").replace("whole", "half")
    change = '<sound><midi-instrument id="I1"><midi-program>46</midi-program></midi-instrument></sound>'
    score, _ = _xml(tmp_path, half + change + half)
    part = score.parts[0]
    assert part.sound_at(0) == AUTOMATIC and part.sounds == ((score.tpq * 2, Sound(46)),)


@pytest.mark.parametrize("value", ["", "loud", "nan", "inf", "-5", "900"])
def test_musicxml_import_ignores_a_sound_that_is_not_one(tmp_path, value):
    score, _ = _xml(tmp_path, NOTE, f'<midi-instrument id="I1"><midi-program>{value}</midi-program>'
                                    f"<volume>{value}</volume><pan>{'900' if value == '-5' else value}</pan></midi-instrument>")
    assert score.parts[0].sounds == ()


def _dynamic(sign, attribute):
    return (f"<direction><direction-type>{sign}</direction-type><sound {attribute}/></direction>" + NOTE)


def test_musicxml_import_keeps_the_loudness_of_a_dynamic(tmp_path):
    score, _ = _xml(tmp_path, _dynamic("<dynamics><p/></dynamics>", 'dynamics="54.44"'))
    assert score.parts[0].directions[0].velocity == 0           # p as clefcore plays it
    score, _ = _xml(tmp_path, _dynamic("<dynamics><p/></dynamics>", 'dynamics="40"'))
    assert score.parts[0].directions[0].velocity == 36


def test_musicxml_import_reports_what_it_cannot_keep(tmp_path):
    _, report = _xml(tmp_path, '<sound dynamics="40"/>' + _dynamic("<words>dolce</words>", 'dynamics="40"'))
    assert report.not_represented == {"sound dynamics without a sign": [1]}
    _, report = _xml(tmp_path, _dynamic("<dynamics><other-dynamics/></dynamics>", 'dynamics="63"'))
    assert report.not_represented == {"sound dynamics without a sign": [1]} and report.kept == {"other-dynamics": [1]}
    _, report = _xml(tmp_path, NOTE.replace("<note>", '<note time-only="1">'))
    assert report.not_represented == {"note time-only": [1]}


def test_the_audio_view_counts_programs_from_one(tmp_path):
    path = _project(tmp_path, "sound cello volume 50 pan 20", "change instrument violin/b3 clarinet-bb")
    violin, cello = ops.view(path, "playback")["playback"]["parts"]
    assert violin["program"] == 41 and violin["programs"][0]["program"] == 72 and "volume" not in violin
    assert (cello["program"], cello["volume"], cello["pan"]) == (43, 50, 20)


def test_changing_the_instrument_keeps_volume_and_pan(tmp_path):
    path = _project(tmp_path, "sound violin program 49 volume 80 pan -30", "change instrument violin viola")
    assert _score(path).part("violin").sounds == ((0, Sound(0, 80, -30)),)


def test_a_change_of_instrument_inside_the_part_ends_the_sound(tmp_path):
    path = _project(tmp_path, "sound violin program 49", "change instrument violin/b3 clarinet-bb")
    score = _score(path)
    assert score.part("violin").sound_at(score.bars[2].start) == AUTOMATIC


def test_sounds_follow_the_bars(tmp_path):
    path = _project(tmp_path, "sound violin/b3 program 46")
    ops.edit(path, ["insert bars 1 before b2"])
    score = _score(path)
    assert score.part("violin").sounds == ((score.bars[3].start, Sound(46)),)
    ops.edit(path, ["delete bars b4"])                         # the music after it is still played so
    score = _score(path)
    assert score.part("violin").sounds == ((score.bars[3].start, Sound(46)),) and not errors(validate(score))


def test_excerpt_join_and_unfold_keep_the_sound(tmp_path):
    score = _score(_project(tmp_path, "sound violin/b2 program 46", "repeat b1-b2"))
    part = excerpt(score, 2, 3).part("violin")
    assert part.sounds == ((0, Sound(46)),)
    played, _ = unfold(score)
    at = played.part("violin").sound_at
    assert [at(b.start).program for b in played.bars] == [0, 46, 0, 46, 46, 46]
    joined = join(score, score).score
    assert [joined.part("violin").sound_at(b.start).program for b in joined.bars] == [0, 46, 46, 46] * 2


def test_info_tells_the_sound(tmp_path):
    path = _project(tmp_path, "sound violin program 49 pan -30")
    assert ops.info(path)["parts"][0]["sound"] == [{"bar": 1, "program": 49, "pan": -30}]
