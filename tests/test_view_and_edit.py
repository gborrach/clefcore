"""What an agent does after an import or an edit: look at what the project holds, change one thing, look again."""
import json
from dataclasses import fields, replace
from fractions import Fraction

import pytest

from clefcore import ClefcoreError, Project
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.history.project import Project as Stored
from clefcore.review.views import KINDS, views
from clefcore.score import model
from clefcore.score.pitch import Key, Pitch, parse_meter

SETUP = ["dyn R/b1.1 p", "slur R1/b1.1 b1.3", 'lyrics R1/b1.1 "La la"', "grace R1/b1.3 G5", "ottava R/b2.1 b2.2 8va",
         "tuplet 3:2 R1/b3.1 b3.1+1/6", "beam R1/b2.1 b2.1+1/8", "clef L/b2 treble", "tempo b1 60", "rehearsal b2 A",
         "repeat b1-b2", "volta b2 1", "volta b3 2 --open", "jump b4 fine", 'movement b1 "Air"', 'meta title "Song"',
         "group piano flute bracket"]


@pytest.fixture
def song(tmp_path):
    song = Project.new(tmp_path / "song.clef", bars=4, parts="piano,flute")
    song.write("b1 | piano.R1: 1 F#5 1/2; 3 G5 1/2 | piano.L1: 1 C3+G3 1\n"
               "b2 | piano.R1: 1 A5 1/8; 1+1/8 B5 1/8; 2 C5 1/4; 3 r 1/2 | flute.11: 1 C5 1\n"
               "b3 | piano.R1: 1 C5 1/12; 1+1/12 D5 1/12; 1+1/6 E5 1/12; 2 r 1/4; 3 r 1/2")
    song.edit([c.replace("R1/", "piano.R1/").replace("R/", "piano.R/").replace("L/", "piano.L/") for c in SETUP])
    return song


def note(song, pitch, bar, grace=False):
    return next(n for p in song.view("notation")["notation"]["parts"] for n in p["notes"]
                if n["pitch"] == pitch and n["bar"] == bar and bool(n.get("grace")) == grace)


def rows(song):
    """{kind: {note id: its rows}}"""
    out = {}
    for kind in KINDS:
        out[kind] = {}
        for part in song.view(kind)[kind]["parts"]:
            for n in part["notes"]:
                out[kind].setdefault(n["id"], []).append(n)
    return out


@pytest.mark.parametrize("command, changed, field, value", [
    ("pitch {} A5", {"notation", "graphics", "playback"}, ("notation", "pitch"), "A5"),
    ("mark {} stacc", {"notation", "graphics", "playback"}, ("notation", "marks"), ["staccato"]),
    ("notehead {} diamond", {"graphics"}, ("graphics", "notehead"), "diamond"),
    ("fingering {} 3", {"graphics"}, ("graphics", "fingering"), "3"),
    ("courtesy {}", {"graphics"}, ("graphics", "courtesy"), "cautionary"),
    ("stem {} up", {"graphics"}, ("graphics", "stem"), "up"),
    ("color {} #C00000", {"graphics"}, ("graphics", "color"), "#C00000"),
    ("velocity {} 101", {"playback"}, ("playback", "velocity"), 101),
])
def test_an_id_from_a_view_changes_that_note_only(song, command, changed, field, value):
    target = note(song, "G5", 1)["id"]
    before = rows(song)
    song.edit([command.format(target)])
    after = rows(song)
    kind, name = field
    assert after[kind][target][0][name] == value
    for kind in KINDS:
        different = {i for i in after[kind] if after[kind][i] != before[kind].get(i)}
        assert different == ({target} if kind in changed else set()), kind


@pytest.mark.parametrize("command, field, value", [("pitch {} A5", "pitch", "A5"), ("mark {} acc", "marks", ["accent"])])
def test_a_grace_note_on_the_pitch_of_its_main_note(song, command, field, value):
    """Both are G5 at beat 3: only the id tells them apart."""
    grace, main = note(song, "G5", 1, grace=True), note(song, "G5", 1)
    song.edit([command.format(grace["id"])])
    after = rows(song)["notation"]
    assert after[grace["id"]][0][field] == value
    assert after[main["id"]][0] == main


def test_the_written_value_of_a_grace_note_changes_how_long_it_sounds(song):
    grace, main = note(song, "G5", 1, grace=True)["id"], note(song, "G5", 1)["id"]
    song.edit([f"remove grace piano.R1/b1.3", "grace piano.R1/b1.3 A5 1/8 appoggiatura"])
    grace = note(song, "A5", 1, grace=True)["id"]
    for value, length in (("1/8", "1/2"), ("1/16", "1/4"), ("1/64", "1/16")):
        song.edit([f"set length {grace} {value}"])
        after = rows(song)
        assert after["notation"][grace][0]["value"] == value and after["playback"][grace][0]["length"] == length
        assert note(song, "G5", 1)["value"] == "1/2" and main in after["playback"]


def test_a_grace_note_is_deleted_alone_with_its_slur(song):
    song.edit(["slur piano.R1/b1.3 piano.R1/b2.1 from-grace"])
    grace = note(song, "G5", 1, grace=True)["id"]
    song.edit([f"delete {grace}"])
    assert grace not in rows(song)["notation"] and note(song, "G5", 1)
    assert not [s for s in song.view("notation")["notation"]["parts"][0]["spans"] if s.get("from_grace")]


def test_marks_lines_and_tuplets_are_removed_by_id(song):
    found = song.view("notation,graphics")
    part = found["notation"]["parts"][0]
    ids = [part["directions"][0]["id"], part["spans"][0]["id"], part["tuplets"][0]["id"],
           found["graphics"]["parts"][0]["octave_lines"][0]["id"], found["graphics"]["parts"][0]["set_beams"][0]["id"]]
    song.edit([f"remove {i}" for i in ids])
    left = json.dumps(song.view("notation,graphics"))
    assert not [i for i in ids if i in left]


def test_rests_chords_and_ranges_by_id(song):
    rest = next(r for r in song.view("notation")["notation"]["parts"][0]["rests"] if r["bar"] == 2)
    song.edit([f"add note {rest['id']} E5", f"slur {note(song, 'A5', 2)['id']} {note(song, 'C5', 2)['id']}"])
    assert note(song, "E5", 2)["value"] == "1/2"
    chord = note(song, "C3", 1)["event"]
    song.edit([f"mark {chord} ten"])
    assert note(song, "C3", 1)["marks"] == note(song, "G3", 1)["marks"] == ["tenuto"]


def test_addresses_in_a_view_are_the_ones_commands_take(song):
    part = song.view("notation")["notation"]["parts"][0]
    at, slur = part["directions"][0]["address"], part["spans"][0]
    song.edit([f"dyn {at} ff", f"remove slur {slur['from']}", f"slur {slur['from']} {slur['to']}"])
    part = song.view("notation")["notation"]["parts"][0]
    assert [d["value"] for d in part["directions"]] == ["ff"]
    assert (part["spans"][0]["from"], part["spans"][0]["to"]) == (slur["from"], slur["to"])


@pytest.mark.parametrize("command, message", [
    ("pitch n999999 C5", "no note n999999; `clefcore view FILE notation`"),
    ("remove s999999", "no mark s999999"),
    ("set voice {grace} 2", "is a grace note, which `set` does not take; grace notes take pitch, mark"),
    ("set length {grace} 5/16", "a grace note cannot be written as 5/16"),
    ("slur {grace} {main}", "is a grace note, which `slur` does not take"),
    ("notehead piano.R1/b1.3+1/4:A5 x", "no note with A5"),
])
def test_an_id_that_cannot_be_used_is_explained(song, command, message):
    ids = {"grace": note(song, "G5", 1, grace=True)["id"], "main": note(song, "G5", 1)["id"]}
    with pytest.raises(ClefcoreError) as error:
        song.edit([command.format(**ids)])
    assert message in str(error.value) and error.value.code == 2


def test_an_address_that_finds_only_a_grace_note_points_to_ids(song):
    song.edit([f"pitch {note(song, 'G5', 1, grace=True)['id']} D5"])
    with pytest.raises(ClefcoreError, match="D5 at that position is a grace note; name it by its id"):
        song.edit(["notehead piano.R1/b1.3:D5 x"])


def test_every_command_of_the_guide_table_works(song):
    import re

    from clefcore.interface import ops
    table = ops.guide()["text"].partition("| To change |")[2].partition("\n\n")[0]
    commands = [c for c in re.findall(r"`([^`]+)`", table)]
    assert len(commands) >= 16
    part, image = song.view("notation")["notation"]["parts"][0], song.view("graphics")["graphics"]["parts"][0]
    song.edit(["write b4 | piano.R1: 1 C5 1/2; 3 C5 1/4; 4 r 1/4", 'text piano.R/b4.1 "dolce"'])
    ids = {"d000024": part["directions"][0]["id"], "s000025": part["spans"][0]["id"], "t000026": part["tuplets"][0]["id"]}
    assert image["set_beams"]
    for command in commands:
        beam = command.startswith("beam")
        ids["n000012"] = note(song, *(("A5", 2) if beam else ("C5", 4)))["id"]
        if command.startswith(("bracket", "tuplet-number")) or " tuplet " in command:
            ids["n000012"] = part["tuplets"][0]["from"]
        ids["n000016"] = note(song, "B5", 2)["id"]
        ids["ADDRESS"] = "piano.R/b4.1" if " text " in command else part["directions"][0]["address"]
        song.edit([re.sub("|".join(ids), lambda m: ids[m[0]], command)], dry_run=not command.startswith(("tie", "mark")))


def test_words_that_look_like_ids_stay_words(song):
    song.edit(['text piano.R/b2.1 "n000012"'])
    assert "n000012" in [d["value"] for d in song.view("notation")["notation"]["parts"][0]["directions"]]


def test_an_import_is_seen_and_corrected_without_leaving_the_views(song, tmp_path):
    song.export(str(tmp_path / "song.musicxml"))
    copy = Project.import_file(tmp_path / "song.musicxml", tmp_path / "copy.clef")
    drop = {"id", "event", "tied"}
    strip = lambda kind: [{k: v for k, v in n.items() if k not in drop}  # noqa: E731
                          for p in copy.view(kind)[kind]["parts"] for n in p["notes"]]
    original = lambda kind: [{k: v for k, v in n.items() if k not in drop}  # noqa: E731
                             for p in song.view(kind)[kind]["parts"] for n in p["notes"]]
    assert all(strip(kind) == original(kind) for kind in KINDS)
    copy.edit([f"pitch {note(copy, 'F#5', 1)['id']} F5"])
    assert note(copy, "F5", 1)["pitch"] == "F5" and copy.check()["ok"]


# ---- everything the model holds can be seen --------------------------------------------------------

# a different value for every field; None: not information of its own (an id, or derived)
OTHER = {
    model.Head: dict(id=None, pitch=Pitch("B", -1, 4), tie=True, tie_staff=2, tie_voice=2, courtesy="editorial",
                     notehead="x", fingering="4", velocity=99, tie_stop=True, tie_open=True, look=(("color", "#C00000"),),
                     kept=("notations/technical|<up-bow/>",)),
    model.Event: dict(id=None, staff=2, voice=3, onset=1, duration=1, heads=(), marks=("tenuto",), grace="after",
                      display=2, whole_bar=True, hidden=True, lyrics=(model.Lyric(2, "new"),), look=(("stem", "up"),), end=None,
                      kept=("|<listen/>",)),
    model.Lyric: dict(verse=3, text="other", syllabic="begin", extend=True),
    model.Span: dict(id=None, kind="cresc", staff=2, voice=2, start=1, end=9, end_staff=2, end_voice=2, from_grace=True,
                     to_grace=True, text="words", look=(("line", "dashed"),)),
    model.Direction: dict(id=None, kind="text", staff=2, at=5, value="mf", velocity=33, look=(("placement", "above"),),
                          kept=("|<inversion>1</inversion>",)),
    model.Tuplet: dict(id=None, staff=None, voice=None, start=None, end=None, actual=5, normal=4),      # a lane with notes
    model.Bar: dict(number=None, start=None, length=None, barline="double", repeat_start=True, repeat_end=3,
                    counted=False, system_break=True, page_break=True, end=None),
    model.Group: dict(first="flute", last="piano", symbol="brace", name="Duo", barline=False, short="D."),
    model.Volta: dict(first=0, last=2, numbers=(3,), open_end=True, text="Last"),
    model.Jump: dict(bar=1, kind="dc", name="B"),
    model.Movement: dict(title="Aria", first=1),
    model.Tempo: dict(at=3, bpm=Fraction(77), unit=Fraction(1, 2), text="Largo", playback_only=True, shown="c. 77", old_unit=Fraction(3, 2), own=True),
    model.Part: dict(id=None, name="Other", abbreviation="Oth.", instrument="organ", staves=None, clefs=((0, 1, "alto"), (0, 2, "bass")),
                     events=None, spans=None, directions=None, tuplets=None, changes=((0, "violin"),), repeats=((1, 1),), keys=((0, Key(3)),),
                     transpositions=((0, (2, 3)),),
                     sounds=((0, model.Sound(49)),), kit=None, lines=1, written_keys=None, _lanes=None),
    model.Score: dict(meta=(("title", "Other"),), parts=None, bars=None, meters=((0, parse_meter("2/2")),),
                      keys=((0, Key(3)),), tempos=None, rehearsal=((0, "Z"),), next_id=None, groups=None, voltas=None,
                      jumps=None, tpq=None, movements=None, concert=True),
}


@pytest.fixture
def score(song):
    return Stored.open(song.path).score


def _change(score, cls, field, value):
    """The score with one field of the first object of a class changed."""
    p = score.parts[0]
    event = next(e for e in p.events if e.heads and e.lyrics)
    grace = next(e for e in p.events if e.grace)
    put = lambda old, new: score.with_part(replace(p, events=tuple(new if e is old else e for e in p.events)))  # noqa: E731
    first = lambda items: (replace(items[0], **{field: value}), *items[1:])  # noqa: E731
    if cls is model.Head:
        tie = {"tie": True} if field.startswith("tie_") and field != "tie_stop" else {}
        return put(event, replace(event, heads=(replace(event.heads[0], **{**tie, field: value}),)))
    if cls is model.Lyric:
        return put(event, replace(event, lyrics=first(event.lyrics)))
    if cls is model.Event:
        old = grace if field == "display" else next(e for e in p.events if e.is_rest) if field in ("hidden", "whole_bar") else event
        written = {"display": old.duration} if field == "grace" else {}
        return put(old, replace(old, **written, **{field: value}))
    if cls is model.Span:
        slur = next(s for s in p.spans if s.kind == "slur")
        return score.with_part(replace(p, spans=tuple(replace(s, **{field: value}) if s is slur else s for s in p.spans)))
    for name, owner in (("directions", model.Direction), ("tuplets", model.Tuplet)):
        if cls is owner:
            return score.with_part(replace(p, **{name: first(getattr(p, name))}))
    if cls is model.Part:
        return score.with_part(replace(p, **{field: value}))
    if cls is model.Score:
        return score.derive(**{field: value})
    name = {model.Bar: "bars", model.Group: "groups", model.Volta: "voltas", model.Jump: "jumps",
            model.Movement: "movements", model.Tempo: "tempos"}[cls]
    items = getattr(score, name)
    if cls is model.Bar and field == "repeat_start":
        return score.derive(bars=(items[0], replace(items[1], repeat_start=True), *items[2:]))
    return score.derive(**{name: first(items)})


def test_every_field_of_the_model_is_considered():
    assert {c: {f.name for f in fields(c)} for c in OTHER} == {c: set(v) for c, v in OTHER.items()}


@pytest.mark.parametrize("cls, field", [(c, f) for c, v in OTHER.items() for f, x in v.items() if x is not None],
                         ids=lambda x: x if isinstance(x, str) else x.__name__)
def test_every_field_of_the_model_shows_in_a_view(score, cls, field):
    seen = views(score, ("notation", "graphics"))
    changed = views(_change(score, cls, field, OTHER[cls][field]), ("notation", "graphics"))
    if field in ("velocity", "sounds"):
        value = 99 if cls is model.Head else OTHER[cls][field]
        seen, changed = (views(s, ("playback",)) for s in (score, _change(score, cls, field, value)))
    assert changed != seen


def test_the_views_of_a_file_read_again_are_the_same(score, tmp_path):
    path = tmp_path / "a.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    again, _ = read_musicxml(path)
    count = lambda s: [len(p["notes"]) for p in views(s, ("graphics",))["graphics"]["parts"]]  # noqa: E731
    assert count(again) == count(score)
