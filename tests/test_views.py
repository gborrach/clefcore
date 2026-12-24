"""The score's information by kind: notation, graphics and playback, joined by note ids."""
import json
import re

import pytest

from clefcore import ClefcoreError, Project
from clefcore.formats.midi import parse_smf
from clefcore.history.project import Project as Stored
from clefcore.interface.cli import main
from clefcore.review.views import KINDS


@pytest.fixture
def song(tmp_path):
    song = Project.new(tmp_path / "song.clef", meter="3/4", key="G", bars=3, parts="piano", tempo="60")
    song.write("b1 | R1: 1 F#5 1/4 stacc; 2 A5~ 1/2 | L1: 1 G2 1/2.\n"
               "b2 | R1: 1 A5 1/8; 1+1/8 F5?/diamond^2 1/8; 2 G5 1/6; 2+1/6 F#5 1/12; 3 r 1/4 | L1: 1 G2 1/2.")
    song.edit(["dyn b1 p", "repeat b1-b2", 'lyrics R1/b1.1 "La la"', "ottava R/b2.1 b2.2 8va", "pedal b1.1 b1.3",
               "tempo b3 120"])
    return song


def notes(view, part=0):
    return {n["id"]: n for n in view["parts"][part]["notes"]}


def test_the_same_ids_in_every_kind(song):
    found = song.view("notation,graphics,playback")
    text, graphics, audio = (found[k] for k in KINDS)
    assert set(notes(text)) == set(notes(graphics))
    heard = {i for n in audio["parts"][0]["notes"] for i in (n["id"], *n.get("tied", ()))}
    assert heard == set(notes(text))


def test_text_holds_the_notation_only(song):
    text = song.view("notation", "b1")["notation"]
    first = text["parts"][0]["notes"][0]
    assert first == {"id": first["id"], "event": first["event"], "bar": 1, "beat": "1", "staff": 1, "voice": 1,
                     "start": "0", "value": "1/4", "pitch": "F#5", "marks": ["staccato"],
                     "lyrics": [{"verse": 1, "text": "La", "syllabic": "single"}]}
    assert text["keys"] == [{"bar": 1, "key": "G"}]
    assert text["parts"][0]["directions"][0]["value"] == "p"


def test_graphics_holds_what_is_drawn(song):
    part = song.view("graphics")["graphics"]["parts"][0]
    drawn = next(n for n in part["notes"] if n.get("notehead"))
    assert (drawn["type"], drawn["accidental"], drawn["courtesy"], drawn["fingering"], drawn["beam"]) \
        == ("eighth", "natural", "cautionary", "2", "end")
    assert [n["tuplet"] for n in part["notes"] if "tuplet" in n] == ["3:2", "3:2"]
    assert [c["clef"] for c in part["clefs"]] == ["treble", "bass"]
    assert part["octave_lines"][0]["kind"] == "8va"
    assert (drawn["pitch"], drawn["staff_position"]) == ("F5", 1)            # an octave below its sound, under 8va


def test_graphics_shows_what_is_seen_and_text_what_is_hidden(tmp_path):
    song = Project.new(tmp_path / "seen.clef", bars=2, parts="clarinet-bb", key="Eb", tempo="72")
    song.write("b1 | 11: 1 gA4 1/8; 1 G4 1/2 tr; 3 E4 1/4 stacc; 4 F4 1/4")
    song.edit(['tempo b1 72 1/4 "Adagio"', "dyn b1.1 p", "slur 11/b1.1 b1.4", "cresc b1.1 b1.4", 'text b1.3 "dolce"',
               'lyrics 11/b1.1 "O- ra"', "rehearsal b1 A", "repeat b1-b2", "volta b2 1", 'meta title "Aria"'])
    image = song.view("graphics", "b1")["graphics"]
    part = image["parts"][0]
    assert image["heading"] == {"title": "Aria"} and image["tempos"][0]["text"] == "Adagio"
    assert image["above"] == [{"bar": 1, "rehearsal": "A"}] and image["bars"][0]["repeat_start"]
    assert part["keys"] == [{"bar": 1, "flats": 1}]                          # as printed for a B flat clarinet
    grace, trill = part["notes"][:2]
    assert (grace["small"], grace["slash"], grace["type"]) == (True, True, "eighth")
    assert (trill["pitch"], trill["staff_position"], trill["signs"], trill["lyrics"][0]["text"]) == ("G4", 2, ["trill"], "O-")
    assert {x["value"] for x in part["words_and_signs"]} == {"p", "dolce"}
    assert {x["kind"] for x in part["lines"]} == {"slur", "cresc"}
    assert song.view("graphics", "b2")["graphics"]["voltas"][0]["text"] == "1."


@pytest.mark.parametrize("clef, pitch, place", [("treble", "E4", 0), ("treble", "F5", 8), ("treble", "C4", -2), ("bass", "G2", 0),
                                                ("alto", "C4", 4), ("tenor", "C4", 6), ("treble8vb", "E3", 0)])
def test_the_place_of_a_note_on_the_staff(tmp_path, clef, pitch, place):
    song = Project.new(tmp_path / "a.clef", bars=1, parts="viola")
    song.edit([f"clef b1 {clef}", f"write b1 | 11: 1 {pitch} 1"])
    assert song.view("graphics")["graphics"]["parts"][0]["notes"][0]["staff_position"] == place

def test_audio_plays_repeats_ties_articulations_and_tempo(song):
    audio = song.view("playback")["playback"]
    rows = audio["parts"][0]["notes"]
    first = next(n for n in rows if n["pitch"] == 78)
    assert (first["start"], first["length"], first["duration"], first["velocity"]) == ("0", "1/2", 0.5, 49)
    assert [n["seconds"] for n in rows if n["id"] == first["id"]] == [0.0, 6.0]
    tied = next(n for n in rows if "tied" in n)
    assert (tied["length"], len(tied["tied"])) == ("5/2", 1)
    assert [t["seconds"] for t in audio["tempos"]][-1] == 12.0
    assert [p["duration"] for p in audio["parts"][0]["pedal"]] == [2.0, 2.0]
    once = song.view("playback", as_written=True)["playback"]
    assert len(once["parts"][0]["notes"]) * 2 == len(rows)


@pytest.mark.parametrize("as_written", [False, True])
def test_audio_agrees_with_midi_export(song, tmp_path, as_written):
    from clefcore.interface import ops
    out = tmp_path / "song.mid"
    ops.export(song.path, str(out), as_written=as_written)
    tpq, tracks, _ = parse_smf(out.read_bytes())
    midi = sorted((a / tpq, b / tpq, pitch, velocity) for a, b, pitch, _, velocity in tracks[1].notes)
    from fractions import Fraction as F
    rows = song.view("playback", as_written=as_written)["playback"]["parts"][0]["notes"]
    assert midi == sorted((float(F(n["start"])), float(F(n["start"]) + F(n["length"])), n["pitch"], n["velocity"])
                          for n in rows)


def test_a_range_a_part_and_an_earlier_version(tmp_path):
    duo = Project.new(tmp_path / "duo.clef", bars=4, parts="violin,clarinet-bb", tempo="90")
    duo.write("b1 | violin.11: 1 C5 1 | clarinet.11: 1 D5 1\nb3 | violin.11: 1 E5 1 | clarinet.11: 1 F5 1")
    version = duo.info()["version"]
    duo.edit(["delete violin/b3"])
    found = duo.view("notation,playback", "b3", part="clarinet")
    assert [p["id"] for p in found["notation"]["parts"]] == ["clarinet"]
    assert [n["pitch"] for n in found["notation"]["parts"][0]["notes"]] == ["Eb5"]                 # sounding, as in playback
    assert [n["pitch"] for n in found["playback"]["parts"][0]["notes"]] == [75]                   # sounding E flat
    assert found["notation"]["tempos"][0]["bpm"] == 90 and found["playback"]["tempos"][0]["quarters_per_minute"] == 90
    assert duo.view("notation", "b3", part="violin")["notation"]["parts"][0]["notes"] == []
    assert duo.view("notation", "b3", part="violin", version=version)["notation"]["parts"][0]["notes"][0]["pitch"] == "E5"


def test_text_sounds_like_audio_and_graphics_shows_what_is_read(tmp_path):
    trio = Project.new(tmp_path / "trio.clef", bars=2, parts="trumpet-d,horn,piano", key="D")
    trio.write("b1 | trumpet.11: 1 C5 1 | horn.11: 1 A4 1 | piano.R1: 1 D5 1")
    trio.edit(["chord symbol horn/b1.1 A7", "key horn/b2 F"])
    found = trio.view("notation,graphics,playback")
    first = lambda kind, view=found: [p["notes"][0]["pitch"] for p in view[kind]["parts"]]  # noqa: E731
    assert first("notation") == ["D5", "D4", "D5"] and first("playback") == [74, 62, 74] and first("graphics") == ["C5", "A4", "D5"]
    assert found["notation"]["pitch"] == "sounding" and found["notation"]["keys"] == [{"bar": 1, "key": "D"}]
    assert found["notation"]["parts"][1]["keys"] == [{"bar": 1, "key": "D"}, {"bar": 2, "key": "F"}]
    assert found["notation"]["parts"][1]["directions"][0]["value"] == "D7"
    assert [p["keys"][0] for p in found["graphics"]["parts"]] == [{"bar": 1, "sharps": n} for n in (0, 3, 2)]

    read = trio.view("notation", written_pitch=True)
    assert read["notation"]["pitch"] == "written" and "keys" not in read["notation"] and first("notation", read) == ["C5", "A4", "D5"]
    assert [p["keys"][0]["key"] for p in read["notation"]["parts"]] == ["C", "A", "D"]
    assert read["notation"]["parts"][1]["keys"][1] == {"bar": 2, "key": "C"}
    assert read["notation"]["parts"][1]["directions"][0]["value"] == "A7"


def test_a_change_of_instrument_changes_the_pitch_and_the_key_read(tmp_path):
    solo = Project.new(tmp_path / "solo.clef", bars=2, parts="clarinet-bb", key="C")
    solo.write("b1 | 11: 1 D5 1\nb2 | 11: 1 Eb5 1")
    solo.edit(["change instrument clarinet/b2 clarinet-a"])
    found = solo.view("notation,graphics,playback")
    part = {kind: found[kind]["parts"][0] for kind in ("notation", "graphics", "playback")}
    assert [n["pitch"] for n in part["notation"]["notes"]] == ["C5", "C5"] and [n["pitch"] for n in part["playback"]["notes"]] == [72, 72]
    assert part["graphics"]["keys"] == [{"bar": 1, "sharps": 2}, {"bar": 2, "flats": 3}]


def test_a_view_changes_nothing_and_is_json(song, capsys):
    before = Stored.open(song.path).version
    assert main(["view", song.path, "notation,graphics", "b1", "--json"]) == 0
    assert set(json.loads(capsys.readouterr().out)) == {"schema", "ok", "version", "notation", "graphics"}
    assert main(["view", song.path, "playback", "b1"]) == 0
    assert json.loads(capsys.readouterr().out)["playback"]["played"] is True
    assert Stored.open(song.path).version == before


@pytest.mark.parametrize("arguments, message", [(("sound",), "notation, graphics, playback"), (("",), "notation, graphics, playback"),
                                                (("notation", "b9"), "no bar 9"), (("notation", "x"), "bad bar range")])
def test_what_cannot_be_viewed_is_explained(song, arguments, message):
    with pytest.raises(ClefcoreError, match=message) as error:
        song.view(*arguments)
    assert error.value.code == 2


@pytest.mark.parametrize("old, new", [("text", "notation"), ("image", "graphics"), ("audio", "playback")])
def test_an_old_name_of_a_view_is_refused_with_the_new_one(song, old, new):
    with pytest.raises(ClefcoreError, match=f"'{old}' is now called '{new}'") as error:
        song.view(f"graphics,{old}")
    assert error.value.code == 2


@pytest.mark.parametrize("parts, kinds", [("piano", "notation"), ("piano", "notation,graphics,playback"),
                                          (",".join(["violin"] * 12), "playback")])
def test_a_long_view_is_cut_over_mcp_and_says_how_to_ask_for_less(tmp_path, parts, kinds):
    from clefcore.interface.mcp_text import LIMIT, dump, lean, shorten
    from clefcore.interface.operations import BY_NAME
    song = Project.new(tmp_path / "long.clef", bars=200, parts=parts)
    lanes = ["R1"] if parts == "piano" else [f"{p['id']}.11" for p in song.info()["parts"]]
    beats = "; ".join(f"{b}{o} C5 1/16" for b in range(1, 5) for o in ("", "+1/16", "+1/8", "+3/16"))
    song.write("\n".join(f"b{n} | " + " | ".join(f"{lane}: {beats}" for lane in lanes) for n in range(1, 201)))
    whole = song.view(kinds)
    short = shorten(lean(whole, BY_NAME["view"]), BY_NAME["view"])
    assert len(json.dumps(whole)) > LIMIT >= len(dump(short))
    assert "`bars`" in short["truncated"]["hint"]
    assert short["truncated"]["fields"][0]["kept"] < short["truncated"]["fields"][0]["of"]
    assert set(kinds.split(",")) <= set(short)


def test_messages_and_guide_name_views_that_exist():
    from pathlib import Path

    from clefcore.review import views
    root = Path(views.__file__).parents[1]
    named = [kind for f in (*root.rglob("*.py"), *root.rglob("*.md"))
             for kinds in re.findall(r"view (?:FILE|song\.clef) ([a-z,|]+)", f.read_text(encoding="utf-8")) for kind in re.split("[,|]", kinds)]
    assert len(named) > 8 and set(named) == set(KINDS)
