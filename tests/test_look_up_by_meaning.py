"""A word that is not a command leads to the command: in the guide, and in the message for an unknown command."""
import pytest

from clefcore import ClefcoreError, Project
from clefcore.editing.lookup import WORDS
from clefcore.editing.reference import ENTRIES
from clefcore.interface import ops
from clefcore.interface.mcp import Server
from clefcore.interface.operations import BY_NAME
from clefcore.interface.topics import CHAPTERS
from clefcore.score.model import MARKS
from clefcore.score.text import MARK_ALIASES


def found(word):
    answer = ops.guide(word)
    return [e["name"] for e in answer["entries"]] or [m["name"] for m in answer["matches"]]


@pytest.mark.parametrize("word, name", [
    ("staccato", "mark"), ("Fermata", "mark"), ("title", "meta"), ("composer", "meta"), ("first ending", "volta"), ("da capo", "jump"),
    ("time signature", "meter"), ("dynamics", "dyn"), ("sustain pedal", "pedal"), ("crescendo", "cresc"), ("decrescendo", "dim"), ("8va", "ottava"),
    ("chord symbol", "chord"), ("ritardando", "rit"), ("colour", "color"), ("phrase", "slur"), ("verse", "lyrics"), ("acciaccatura", "grace"),
    ("staccatto", "mark"), ("picture", "render")])
def test_a_musical_word_gives_the_entry(word, name):
    assert found(word) == [name]


def test_a_word_of_several_entries_lists_them_with_the_line_that_has_it():
    answer = ops.guide("hairpin")
    assert found("hairpin")[:2] == ["cresc", "dim"] and answer["entries"] == [] and answer["topic"] == "hairpin"
    assert set(found("triplet")) == {"bar-text", "tuplet"}
    assert len(found("rest")) <= 6
    assert found("concert pitch") == ["concert-pitch"]
    many = ops.guide("written pitch")
    assert any("written pitch" in m.get("line", "") for m in many["matches"]) and "clefcore guide" in many["text"]
    assert "clefcore guide" not in Server().call("guide", {"topic": "written pitch"})["text"]


@pytest.mark.parametrize("word, among", [
    ("invisible", {"rest", "meter", "key", "bracket", "tuplet-number"}), ("hide a tempo", {"tempo"}), ("hide rests", {"rest"}), ("hide notes", {"hide"}), ("hide a key", {"key"}), ("zoom", {"size", "proof"}), ("scale", {"size", "render"}), ("staff size", {"proof", "render"})])
def test_a_word_that_asks_for_the_same_thing(word, among):
    assert among <= set(found(word))
    assert set(found("invisible")) == set(found("hidden")) and found("hide") == ["hide"] and "hide" in found("invisible")


@pytest.mark.parametrize("words, names", [
    ("pdf", {"proof"}), ("page images", {"proof"}), ("combine two scores", {"merge", "join", "overlay"}), ("who changed", {"blame"}),
    ("midi performance", {"align", "fit", "performance"}), ("instrument names", {"instruments"}), ("excerpt", {"export"}),
    ("fix problems", {"repair"}), ("statistics", {"summary"}), ("history", {"log", "compact"}), ("read aloud", {"describe"})])
def test_a_task_gives_the_tools(words, names):
    assert set(found(words)) == names


def test_every_mark_and_ornament_can_be_looked_up():
    for word in (*MARKS, *MARK_ALIASES):
        assert found(word), word
    assert found("prall") == ["ornament"]


def test_names_and_misspelled_names_are_as_before():
    assert found("slur") == ["slur"] and found("move") == ["move"]
    for word, close in (("slurr", "did you mean slur"), ("qqqq", "clefcore guide --list")):
        with pytest.raises(ClefcoreError, match=close):
            ops.guide(word)


def test_the_words_belong_to_entries():
    assert set(WORDS) <= {*ENTRIES, *CHAPTERS, *BY_NAME}


@pytest.fixture
def project(tmp_path):
    p = Project.new(str(tmp_path / "a.clef"), parts="violin,viola", bars=4)
    p = Project(str(tmp_path / "a.clef"))
    p.write("violin.11 b1: C5/4 D5 E5 F5")
    return p


@pytest.mark.parametrize("command, says", [
    ("staccato violin/b1.1", "did you mean mark"), ("stacc violin/b1.1", "did you mean mark"), ("title Waltz", 'as in `meta title "Waltz"`'),
    ("system-break b4", "as in `bar b3 system-break on`"), ("break b4", "as in `bar b3 system-break on`"), ("page-break b4", "as in `bar b5 page-break on`"),
    ("final-barline b4", "as in `barline"), ("composer Bach", 'as in `meta composer "A. Nonymous"`'), ("hairpin b1.1 b1.4", "did you mean cresc or dim"), ("zzz b1", "clefcore guide WORD"),
    ("repeat b1 b4", "usage: repeat RANGE"), ("dyn p violin/b1.1", "usage: dyn ADDRESS VALUE"),
    ("transpose violin/b1.1 down P8", "one note is changed with `pitch"), ("remove slur violin/b1-b4", "a command for each place"), ("copy violin/b1 to viola/b2", "copy violin/b1, then paste viola/b2")])
def test_a_wrong_command_is_answered_with_the_right_one(project, command, says):
    before = project.show()
    with pytest.raises(ClefcoreError) as error:
        project.edit([command])
    assert says in error.value.message and "invalid literal" not in error.value.message
    assert project.show() == before


@pytest.mark.parametrize("source, target", [("violin/b1", "b2"), ("violin/b1", "violin/b2"), ("violin.11/b1", "b2"), ("violin.11/b1", "violin.11/b2")])
def test_copy_takes_a_target_in_the_same_part(project, source, target):
    project.edit([f"copy {source} to {target}"])
    assert "C5/4 D5 E5 F5" in project.show(bars="b2")["text"]


@pytest.mark.parametrize("text, says", [
    ("G4q A4q", "with a slash"), ("C5/1 | violin.11 b2: D5/1", "starts a new line"), ("C5/1 | 11 b2: D5/1", "starts a new line"), ("(3C5/8 D5 E5) r/2", "/12"), ("3:2(C5/8 D5 E5) r/2", "/12"), ("G4/4 A4/8 B4 A4 B4/4 C5", "/12")])
def test_wrong_bar_text_says_how_it_is_written(project, text, says):
    with pytest.raises(ClefcoreError, match=says):
        project.write(f"violin.11 b1: {text}")


def test_an_unknown_argument_names_the_accepted_ones():
    answer = Server().handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "find", "arguments": {"part": "violin"}}})
    assert "unknown argument part" in str(answer) and "out_of_range" in str(answer)
