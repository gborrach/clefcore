"""Commands that take a passage where they take a note: whole bars, from a note to a note, or the notes of one pitch."""
import pytest

from clefcore import ClefcoreError, Project
from clefcore.interface import ops


@pytest.fixture
def song(tmp_path):
    score = Project.new(tmp_path / "a.clef", parts="violin,piano", bars=4)
    score.write("violin.11 b1: C5/4 D5 r E5 | F5/4 C5 D5 E5 | C5/1 | r/1\n"
                "piano.R1 b1: E5+C5/2 C5 | G5/1 | C5/2 r | R\npiano.R2 b1: G4/4 A4 B4 G4")
    return score


def looks(score, kind):
    """The addresses that have an element, with what it says."""
    return {x["address"]: x["event"] for x in score.find(kind=kind)["found"]}


@pytest.mark.parametrize("passage, places", [
    ("violin/b1-b2", ["b1.1", "b1.2", "b1.4", "b2.1", "b2.2", "b2.3", "b2.4"]),
    ("violin/b1.2-b2.1", ["b1.2", "b1.4", "b2.1"]),
    ("violin/b1.4-b2", ["b1.4", "b2.1", "b2.2", "b2.3", "b2.4"]),
    ("violin/b2-2.2", ["b2.1", "b2.2"]),
    ("violin/b2.4-b4.end", ["b2.4"]),                       # a whole note has no stem, and bar 4 has no note
    ("violin/b1-b4:C5", ["b1.1", "b2.2"]),
])
def test_what_a_passage_holds(song, passage, places):
    song.edit([f"stem {passage} down"])
    assert list(looks(song, "stem")) == [f"violin.11/{p}" for p in places]
    song.edit([f"remove stem {passage}"])
    assert looks(song, "stem") == {}


def test_a_passage_is_of_a_voice_a_staff_a_part_or_the_score(song):
    counts = []
    for where in ("piano.R2/", "piano.R/", "piano/", ""):
        song.edit([f"velocity {where}b1-b1 50"])
        counts.append(len(song.find(kind="velocity")["found"]))
        song.undo()
    assert counts == [4, 7, 7, 10]                          # heads: a chord of two counts twice


@pytest.mark.parametrize("command, kind", [
    ("mark {} stacc", "staccato"), ("ornament {} trill flat", "ornament-accidental"), ("color {} #C00000", "color"), ("notehead {} cross", "notehead"),
    ("fingering {} 2", "fingering"), ("velocity {} 90", "velocity"), ("courtesy {}", "courtesy"), ("size {} small", "size"), ("stem {} up", "stem"),
])
def test_a_passage_is_the_same_as_its_notes_one_by_one(tmp_path, command, kind):
    scores = [Project.new(tmp_path / f"{x}.clef", parts="violin", bars=2) for x in "ab"]
    for score in scores:
        score.write("11 b1: C5+E5/4 D5 E5 F5 | G5/2 A5")
    scores[0].edit([command.format("b1.2-b2.1")])
    scores[1].edit([command.format(f"b{x}") for x in ("1.2", "1.3", "1.4", "2.1")])
    assert scores[0].view("notation,graphics,playback") == scores[1].view("notation,graphics,playback")
    assert len(looks(scores[0], kind)) == 4
    scores[0].edit([f"remove {kind} b1-b2"])
    assert looks(scores[0], kind) == {}


def test_only_notes_that_have_the_sign_change(song):
    song.edit(["mark violin/b1.2 stacc", "mark violin/b2.1 marc stacc"])
    song.edit(["place violin/b1-b4 stacc below", "point violin/b1-b4 down", "unmark violin/b1-b1 stacc acc"])
    assert list(looks(song, "point")) == list(looks(song, "staccato")) == ["violin.11/b2.1"]


def test_rests_move_together_and_notes_stay(song):
    song.edit(["position piano.R1/b1-b4 +4"])
    assert list(looks(song, "position")) == ["piano.R1/b3.3", "piano.R1/b4.1"]


def test_cross_staff_from_a_note_to_a_note(song):
    song.edit(["cross-staff piano.R2/b1.2-b1.3 yes"])
    assert list(looks(song, "cross-staff")) == ["piano.R2/b1.2", "piano.R2/b1.3"]


@pytest.mark.parametrize("command, says", [
    ("stem violin/b3-b4 up", "a whole note has no stem"),
    ("stem violin/b4-b4 up", "no note in violin/b4-b4"),
    ("color violin/b1-b2:B5 #C00000", "no note with B5 in violin/b1-b2"),
    ("mark violin/b1-b2 arp", "an arpeggio needs a chord"),
    ("point violin/b1-b2 down", "no marcato there"),
    ("stem violin/b2.3-b2.1 up", "the end comes before the start"),
    ("stem violin/b2-b9 up", "bar 9"),
    ("stem violin/b1-b2 sideways", "stem ADDRESS|PASSAGE"),
    ("tie violin/b1-b2", "a range is not accepted here"),
    ("cross-staff b1-b2 yes", "name the staff"),
    ("cross-staff violin.1/b1-b2 yes", "one staff"),
])
def test_what_is_refused(song, command, says):
    with pytest.raises(ClefcoreError, match=says.replace("|", r"\|")):
        song.edit([command])


def test_a_bar_alone_is_its_first_beat(song):
    song.edit(["mark violin/b2 acc", "size violin/b1 small"])
    assert list(looks(song, "accent")) == ["violin.11/b2.1"]
    assert len(looks(song, "size")) == 4                    # `size` and `cross-staff` take the whole bar


def test_a_long_passage_is_one_pass(tmp_path):
    from clefcore.editing import edit
    score = ops._open(Project.new(tmp_path / "a.clef", parts="violin", bars=2).path).score
    score = edit.apply_command(score, "write 11 b1: C5/8 D5 E5 F5 G5 A5 B5 C6 | C5/8 D5 E5 F5 G5 A5 B5 C6")
    calls, change = [], edit.change_events
    edit.change_events = lambda *a, **k: calls.append(a) or change(*a, **k)
    try:
        edit.apply_command(score, "stem 11/b1-b2 up")
    finally:
        edit.change_events = change
    assert len(calls) == 1
