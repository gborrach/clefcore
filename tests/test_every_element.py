"""Every kind of element of the model: listed, found under one name, and taken away by that name."""
from dataclasses import fields, replace

import pytest

from clefcore.editing.edit import EditError, apply_batch, same_music
from clefcore.editing.elements import KINDS, MARK_KINDS, elements
from clefcore.editing.query import find
from clefcore.score import model
from clefcore.score.model import new_score
from clefcore.score.pitch import MusicError, parse_key, parse_meter

MUSIC = ["write b1 | R1: 1 C5 1/4; 2 D5+F5 1/4; 3 E5 1/4; 4 E5 1/4 | L1: 1 C3 1",
         "write b2 | R1: 1 E5 1/2; 3 G5 1/2 | L1: 1 G3 1"]

# kind: what adds one to the music above
ADDS = {
    "note": "add note R1/b1.1 G5", "grace": "grace R1/b1.1 B4 1/8", "voice": "write b2 | R2: 1 C4 1",
    "tie": "tie R1/b1.4:E5", "fingering": "fingering R1/b1.2:F5 3", "notehead": "notehead R1/b1.1 diamond",
    "velocity": "velocity R1/b1.1 90", "courtesy": "courtesy R1/b1.1 editorial", "lyric": 'lyrics R1/b1.1 "la"',
    **{m: f"mark R1/b1.2 {'tremolo3' if m == 'tremolo' else m}" for m in MARK_KINDS},
    "dyn": "dyn R/b1.1 p", "text": 'text R/b1.1 "dolce"', "chord": "chord symbol b1.1 Dm7", "figured-bass": "figured-bass b1.1 6",
    **{k: f"{k} R1/b1.1 b1.4" for k in ("slur", "cresc", "dim", "pedal", "gliss", "slide", "beam", "rit", "accel", "rall")},
    "dashes": 'dashes R1/b1.1 b1.4 "espress."',
    **{k: f"ottava R/b1.1 b1.4 {k}" for k in ("8va", "8vb", "15ma", "15mb")},
    "tuplet": "write b2 | L1: 1 C3 1/12; 1+1/12 C3 1/12; 1+1/6 C3 1/12; 2 r 1/4; 3 r 1/2",
    "color": "color R1/b1.1 #C00000", "stem": "stem R1/b1.1 up", "place": "", "line": "", **dict.fromkeys(("bracket", "tuplet-number", "tuplet-note", "font", "frame", "point", "size", "cross-staff", "ornament-accidental", "spelling"), ""),
    "bar": "insert bars 1 at end", "meter": "meter b2 C|", "key": "key b2 D", "clef": "clef L/b1.3 treble", "tempo": "tempo b2.2 90",
    "barline": "barline b1 double", "repeat": "repeat b1-b2", "volta": "volta b2 2", "jump": "jump b2 fine",
    "rehearsal": "rehearsal b2 A", "movement": 'movement b2 "Trio"', "system-break": "bar b2 system-break on",
    "page-break": "bar b2 page-break on", "uncounted": "bar b2 count off", "instrument": "change instrument piano/b2 harpsichord",
    "transposition": "transposition piano/b2 D", "sound": "sound piano/b2 program 7", "group": "",
    "staff-lines": "staff-lines piano 3", "written-key": "written-key piano Db", "kit": "", "position": "",
    **{k: f'meta {k} "Anon"' for k in model.META_FIELDS},
}
DRUMS = ["add instrument drums", "write b1 | drums.11: 1 snare+hihat 1"]
# those that need something more than one command on a piano
MORE = {
    "place": (["mark R1/b1.1 stacc"], "place R1/b1.1 stacc below"), "line": (["slur R1/b1.1 b1.4"], "line slur R1/b1.1 dashed"),
    "bracket": (["write b2 | L1: 1 C3 1/12; 1+1/12 C3 1/12; 1+1/6 C3 1/12; 2 r 1/4; 3 r 1/2"], "bracket L1/b2.1 no"),
    "tuplet-number": (["write b2 | L1: 1 C3 1/12; 1+1/12 C3 1/12; 1+1/6 C3 1/12; 2 r 1/4; 3 r 1/2"], "tuplet-number L1/b2.1 none"), "tuplet-note": (["write b2 | L1: 1 C3 1/12; 1+1/12 C3 1/12; 1+1/6 C3 1/12; 2 r 1/4; 3 r 1/2"], "tuplet-note L1/b2.1 actual"),
    "font": (['text R/b1.1 "dolce"'], "font text R/b1.1 italic"), "frame": (['text R/b1.1 "dolce"'], "frame text R/b1.1 circle"),
    "spelling": (["chord symbol R/b1.1 Dm7"], "spelling chord R/b1.1 mi7"),
    "ornament-accidental": (["ornament R1/b1.1 trill"], "ornament R1/b1.1 trill flat"),
    "point": (["mark R1/b1.1 marc"], "point R1/b1.1 down"), "size": ([], "size R1/b1.1 small"), "cross-staff": ([], "cross-staff R1/b1.1 yes"),
    "kit": (DRUMS, "kit drums snare E5 x"), "position": (DRUMS, "position drums/b1.1:snare E5"),
    "group": (["add instrument violin"], "group piano violin bracket"), "tuplet": ([], "tuplet"),
}


def piece(*commands):
    return apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 2, ("piano",)), [*MUSIC, *commands]).score


def with_kind(kind):
    """(the score before, the score with one more element of the kind)."""
    before = piece()
    if kind in ("expression", "kept", "measure-repeat"):               # these come from files only
        part = before.parts[0]
        if kind == "measure-repeat":
            new = replace(part, repeats=((1, 1),))
        else:
            value = "<dashes type='stop'/>" if kind == "kept" else "con brio"
            new = replace(part, directions=(model.Direction(before.next_id, kind, 1, 0, value),))
        return before, replace(before.with_part(new), next_id=before.next_id + 1)
    if kind == "tuplet":
        before = piece("write b2 | R1: 1 C5 1/8; 1+1/8 D5 1/8; 2 E5 1/4; 3 G5 1/2")
        part = before.parts[0]
        return before, replace(before.with_part(replace(part, tuplets=(model.Tuplet(before.next_id, 1, 1, 0, 960, 3, 2),))), next_id=before.next_id + 1)
    setup, add = MORE.get(kind, ([], ADDS.get(kind)))
    before = piece(*setup)
    return before, apply_batch(before, [add]).score


def key(x):
    return x.kind, x.address, x.value


def test_every_kind_has_a_case():
    assert set(KINDS) - set(ADDS) == {"rest", "expression", "kept", "measure-repeat"}


@pytest.mark.parametrize("kind", [k for k in KINDS if k != "rest"])
@pytest.mark.parametrize("by", ["address", "id"])
def test_every_kind_can_be_taken_away(kind, by):
    before, score = with_kind(kind)
    old = {key(x) for x in elements(before)}
    new = [x for x in elements(score) if x.kind == kind and key(x) not in old]
    assert new, f"{kind} is not listed"
    x = new[0]
    command = f"remove {kind} {by == 'id' and x.id or x.address}".strip()       # what belongs to a bar has no id
    after = apply_batch(score, [command]).score
    if kind == "grace" or kind == "voice":
        assert key(x) not in {key(y) for y in elements(after)}
    else:
        assert same_music(after, before), command


@pytest.mark.parametrize("kind", [k for k in KINDS])
def test_every_kind_can_be_found(kind):
    before, score = with_kind(kind) if kind != "rest" else (piece(), piece("delete R1/b1.1"))
    old = {(x["address"], x["event"]) for x in find(before, kind=kind)}
    new = [x for x in find(score, kind=kind) if (x["address"], x["event"]) not in old]
    assert new and all(x["kind"] == kind for x in new)
    first = str(new[0]["event"]).split()[0]
    assert new[0] in find(score, kind=kind, value=first) and not find(score, kind=kind, value="nothing says this")
    assert new[0] in find(score, kind="all")


def test_find_by_kind_keeps_to_a_range_and_a_part():
    score = piece("add instrument violin", "dyn piano.R/b1.1 p", "dyn piano.L/b2.1 p=40", "dyn violin/b2.1 f", "key b2 D", 'meta title "Etude"')
    places = lambda **q: [x["address"] for x in find(score, **q)]  # noqa: E731
    assert places(kind="dyn", value="p") == ["piano.R/b1.1", "piano.L/b2.1"]
    assert places(kind="dyn", where="piano.L/b1-b2") == ["piano.L/b2.1"] and places(kind="key", where="b2") == ["b2"]
    assert places(kind="title") == [""] and places(kind="title", where="b1") == []
    assert [x["kind"] for x in find(score, kind="dyn, key", where="violin/b2")] == ["key", "dyn"]


def test_find_says_what_a_name_means():
    score = piece("mark R1/b1.1 stacc fermata-short", "mark R1/b1.3 fermata")
    assert [x["address"] for x in find(score, kind="stacc")] == ["R1/b1.1"]
    assert len(find(score, kind="fermata")) == 2 and len(find(score, kind="fermata-short")) == 1
    with pytest.raises(MusicError, match="unknown kind 'wobble'"):
        find(score, kind="wobble")
    with pytest.raises(MusicError, match="--value says which"):
        find(score, value="p")


def test_notes_have_ids_that_commands_take():
    score = piece()
    hit, = find(score, "D5+F5 1/4")
    assert hit["id"].startswith("e") and len(hit["notes"]) == 2 and hit["kind"] == "note"
    assert find(apply_batch(score, [f"remove {hit['notes'][1]}"]).score, "D5 1/4")


def test_every_field_of_the_model_is_a_kind_or_part_of_one():
    known = {
        model.Head: "id pitch tie tie_staff tie_voice courtesy notehead fingering velocity tie_stop tie_open look kept",
        model.Event: "id staff voice onset duration heads marks grace display whole_bar hidden lyrics look kept end",
        model.Span: "id kind staff voice start end end_staff end_voice from_grace to_grace text look",
        model.Direction: "id kind staff at value velocity look kept",
        model.Bar: "number start length barline repeat_start repeat_end counted system_break page_break end",
        model.Part: "id name abbreviation instrument staves clefs events spans directions tuplets changes repeats keys transpositions sounds kit lines written_keys _lanes",
        model.Score: "meta parts bars meters keys tempos rehearsal next_id groups voltas jumps tpq movements",
    }
    for cls, names in known.items():
        assert {f.name for f in fields(cls)} == set(names.split()), f"add the new field of {cls.__name__} to editing/elements.py"
    assert set(model.SPAN_KINDS) | set(MARK_KINDS) | set(model.META_FIELDS) <= set(KINDS)


@pytest.mark.parametrize("command, words", [
    ("remove rest R1/b1.1", "a rest fills the time of its voice"),
    ("remove staccato R1/b1.1", "no staccato at R1/b1.1; `clefcore find FILE --kind staccato` lists them"),
    ("remove fingering R1/b1.1", "no fingering at R1/b1.1"), ("remove tie R1/b1.1", "no tie at"),
    ("remove barline b1", "no barline at b1"), ("remove title", "the score has no title"), ("remove title b1", "usage: remove title"),
    ("remove voice R1/b1", "the first voice is always there"), ("remove voice R2/b1", "no voice 2 in R2/b1"),
    ("remove slur b1.1", "no slur starts at b1.1"), ("remove wobble b1.1", "unknown kind 'wobble'"),
    ("remove repeat b1-b2", "no repeat at b1-b2"), ("remove sound piano/b2", "no sound at piano/b2"),
    ("remove staccato R1/b1.1 b1.2", "usage: remove staccato ADDRESS"),
])
def test_a_refusal_says_the_truth(command, words):
    with pytest.raises(EditError) as found:
        apply_batch(piece(), [command])
    assert words in str(found.value)


def test_an_id_of_another_kind_is_refused():
    score = piece("slur R1/b1.1 b1.4")
    name = next(x.id for x in elements(score) if x.kind == "slur")
    with pytest.raises(EditError, match=f"{name} is of the kind slur, not cresc"):
        apply_batch(score, [f"remove cresc {name}"])


def test_a_note_goes_by_its_id_alone():
    score = piece()
    x = next(x for x in elements(score) if x.kind == "note" and x.value.startswith("F5"))
    assert not [y for y in elements(apply_batch(score, [f"remove {x.id}"]).score) if y.value.startswith("F5")]


def test_a_rest_by_its_id_says_why_it_stays():
    score = piece("delete R1/b1.1")
    name = next(x.id for x in elements(score) if x.kind == "rest")
    with pytest.raises(EditError, match="a rest fills the time"):
        apply_batch(score, [f"remove {name}"])


def test_a_shape_takes_its_plain_name():
    score = piece("mark R1/b1.1 fermata-short", "mark R1/b2.1 stacc")
    assert apply_batch(score, ["remove fermata R1/b1.1", "remove stacc R1/b2.1"]).score.parts[0].events
    with pytest.raises(EditError, match="no fermata-long at"):
        apply_batch(score, ["remove fermata-long R1/b1.1"])
