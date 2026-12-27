"""The answers are as src/clefcore/answers.schema.json describes them, and its types and page follow from it."""
import json
import subprocess
import sys
import typing
from dataclasses import replace
from importlib.resources import files
from importlib.util import find_spec
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import test_same_everywhere  # noqa: E402

from clefcore import ClefcoreError, Project, answers  # noqa: E402
from clefcore.interface import ops  # noqa: E402
from clefcore.history.project import Project as Stored  # noqa: E402
from clefcore.interface.operations import OPERATIONS  # noqa: E402
from clefcore.score.model import new_score  # noqa: E402
from clefcore.score.pitch import parse_key, parse_meter  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads(files("clefcore").joinpath("answers.schema.json").read_text(encoding="utf-8"))
DEFS = SCHEMA["$defs"]
TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "null": type(None), "array": list, "object": dict}


def named(operation: str) -> str:
    return "".join(w.capitalize() for w in operation.split("-")) + "Answer"


def problems(value, spec: dict, where: str, seen: set) -> list[str]:
    """Where a value is not as a schema says. A field that the schema does not know is a problem here, though not for a program that reads it."""
    if "$ref" in spec:
        name = spec["$ref"].rpartition("/")[2]
        while "$ref" in DEFS[name]:
            name = DEFS[name]["$ref"].rpartition("/")[2]
        return problems(value, {**DEFS[name], "name": name}, where, seen)
    if "anyOf" in spec:
        tried = []
        for one in spec["anyOf"]:
            here: set = set()
            tried.append(problems(value, one, where, here))
            if not tried[-1]:
                seen |= here
                return []
        return min(tried, key=len)
    if "const" in spec:
        return [] if value == spec["const"] else [f"{where} is {value!r}, not {spec['const']!r}"]
    if "type" not in spec:
        return []
    kinds = spec["type"] if isinstance(spec["type"], list) else [spec["type"]]
    if not any(isinstance(value, TYPES[k]) and (k == "boolean" or not isinstance(value, bool)) for k in kinds):
        return [f"{where} is {type(value).__name__}, not {' or '.join(kinds)}"]
    if isinstance(value, list):
        return [x for k, v in enumerate(value) for x in problems(v, spec["items"], f"{where}[{k}]", seen)]
    if not isinstance(value, dict):
        return []
    known, out = spec.get("properties", {}), [f"{where}.{f} is missing" for f in spec.get("required", ()) if f not in value]
    for f, v in value.items():
        if f in known:
            seen.add((spec["name"], f))
            out += problems(v, known[f], f"{where}.{f}", seen)
        elif "additionalProperties" in spec:
            out += problems(v, spec["additionalProperties"], f"{where}.{f}", seen)
        elif spec.get("name") not in DRAWN:
            out.append(f"{where}.{f} is not described")
    return out


DRAWN = {"LineFromTo", "SignAt"}                 # they can have more fields, for how they are drawn, and say so


def check(operation: str, answer: dict, seen: set, timeless: bool = False) -> None:
    name = named(operation) if answer["ok"] else "ErrorAnswer"
    found = problems(answer, {"$ref": f"#/$defs/{name}"}, operation, seen)
    assert [x for x in found if not (timeless and x.endswith(".time is missing"))] == []


SIGNS = """tempo b1 90 | tempo b2 1/4.=1/4 | tempo b3 1/4=1/8 144 | tempo b4 100 1/4 "Lento" | tempo b5 96 --shown "c. 96" | tempo b5.2 80 --hidden | key b1 F | key b4 Bb --hidden
key violin/b2 G | written-key clarinet C# | clef violin/b2 alto | meter b4 3/4 --hidden | repeat b1-b2 | volta b2 1 --open --text "First" | jump b3 segno A | rehearsal b2 A | movement b3 "Second"
bar b2 system-break on | bar b3 page-break on | slur violin.11/b1.1 b1.2 | slur violin.11/b2.1 b2.3 from-grace | slur violin.11/b2.3 b3.1 to-grace | cresc violin/b1.1 b1.3 "cresc." | text violin/b1.1 "dolce"
dyn violin/b1.3 f=100 | chord symbol violin/b1.1 Cm7/G | spelling chord violin/b1.1 "mi7" | pedal piano/b1.1 b1.4 | ottava piano.R/b1.1 b1.3 8va | mark violin.11/b1.1 stacc | mark violin.11/b1.2 marc | point violin.11/b1.2 down
ornament violin.11/b1.4 turn sharp | fingering violin.11/b1.1 2 | hide violin.11/b1.3 | courtesy violin.11/b1.4:F5 editorial | stem violin.11/b1.1 up | color violin.11/b1.1 #0000C0 | notehead violin.11/b1.1 x
place violin.11/b1.1 stacc below | sound violin volume 50 pan 10 program 45 | change instrument violin/b3 clarinet-bb | sound violin/b4 program 42 volume 60 pan -20 | velocity violin.11/b1.1 90 | transposition violin/b4 A
group violin piano bracket "All" --short "A." | lyrics violin.11/b1.1 "la- la _" | copy violin/b1 | tie violin.11/b2.1 | tie piano.R1/b1.4:A4 to R2 | tuplet 3:2 violin.11/b3.1 b3.1+1/6 | bracket violin.11/b3.1 no | tuplet-number violin.11/b3.1 none
tuplet-note violin.11/b3.1 actual | cross-staff piano.R1/b1.3 yes | cross-staff piano.L1/b2.2 yes | staff-lines drums 1 | position violin.11/b3.3 +4 | size violin.11/b3.3 small | tie violin.11/b4.1:C5 from-before | rest violin.11/b3.4 hidden | beam violin.11/b4.1 b4.1+1/2"""
MUSIC = """violin.11 b1: C5/4 D5 E5 F5 | gB4/8 C5/2 C5/4 D5 | gB4/8 C5/12 D5 E5 r/4(ferm) r r | C5/8 D5 E5/4 F5 | R
piano.R1 b1: C4+E4/4. F4/8 G4/4 A4 | R
piano.R2 b2: A4/1
piano.L1 b2: C3/4 r/4. r/8 C3/4
drums.11 b1: snare/4 kick r/2
clarinet.11 b1: C5/12 r D5 E5/4 r/2"""
FILE = """<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Guitar</part-name></score-part></part-list><part id="P1">
<measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes><note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration>
<type>whole</type><notations><articulations><falloff/></articulations></notations></note></measure>
<measure number="2"><attributes><measure-style><measure-repeat type="start">1</measure-repeat></measure-style></attributes><note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><type>whole</type></note></measure>
</part></score-partwise>"""
# what only a scan, or a match file read by partitura, brings
ELSEWHERE = {("CompareAnswer", "notes"), ("ReferenceAnswer", "notes"), ("ApplyStructureAnswer", "notes"), ("AlignAnswer", "agreement"),
             *(("MatchAgreement", f) for f in ("pairs_in_file", "found_again", "share"))}


def rich(folder: Path):
    """(operation, answer) about scores with signs of every kind, and scores that differ in many ways."""
    song = Project.new(folder / "full.clef", bars=5, parts="violin,clarinet-bb,piano,drums", title="All")
    song.write(MUSIC, fill=True)
    refused = []
    for command in " | ".join(SIGNS.split("\n")).split(" | "):
        try:
            song.edit([command])
        except ClefcoreError as exc:
            refused.append(f"{command}: {exc.message}")
    assert refused == []
    yield from (("info", song.info()), ("view", song.view("notation,graphics,playback")), ("summary", song.summary()), ("find", song.find(kind="all")),
                ("show", song.show(marks=True)), ("log", song.log()), ("blame", song.blame()))
    (folder / "kept.musicxml").write_text(FILE, encoding="utf-8")
    kept = Project.import_file(folder / "kept.musicxml", folder / "kept.clef")
    yield "view", kept.view("notation,graphics")
    song.edit(["concert-pitch on", "bar b1 system-break on"])
    yield from (("info", song.info()), ("view", song.view("graphics")))
    for topic in ("overlay", "bar-text", "first ending", "pan"):
        yield "guide", Project.guide(topic)

    (folder / "lost.musicxml").write_text(FILE.replace("<articulations><falloff/></articulations>", '<ornaments><tremolo type="unmeasured">0</tremolo></ornaments>'), encoding="utf-8")
    score = new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",), None, {"title": "wrong"})
    Stored.create(folder / "wrong.clef", score.with_part(replace(score.parts[0], events=score.parts[0].events[1:])), "ann")      # a bar without its rest
    yield "repair", Project(folder / "wrong.clef").repair(dry_run=True)

    tune = Project.new(folder / "tune.clef", bars=6, parts="violin")
    tune.write("11 b1: C5/4 E5 F5 D5 | D5/1 | D5/1 | D5/1 | F#5/2 G5 | A5/1")
    tune.edit(["tie b1.4", "bar b2 system-break on"])
    tune.export(folder / "open.musicxml", bars="1", ties=True)
    yield "view", Project.import_file(folder / "open.musicxml", folder / "open.clef").view("notation")
    if find_spec("verovio"):
        yield "render", tune.render(folder / "tune.svg")
    base = Project.open(folder / "tune.clef").flatten(folder / "short.clef")
    yield "flatten", base
    short = Project.open(folder / "short.clef")
    short.edit(["delete bars b3", "enharmonic b4.1", "dyn b5.1 f"])
    yield "compare", short.compare(folder / "tune.clef")
    yield "diff", short.diff(0)
    yield "unfold", short.unfold()
    yield "compare-files", Project.compare_files(tune, short)
    short.edit(["delete bars b2-b3"])
    short.write("11 b2: B4/1")
    yield "compare", short.compare(folder / "tune.clef")

    for name, pitch in (("mine", "C6"), ("yours", "A3")):
        tune.flatten(folder / f"{name}.clef")
        Project.open(folder / f"{name}.clef").write(f"11 b6: {pitch}/1")
    yield "merge", Project.merge(tune, folder / "mine.clef", folder / "yours.clef", dry_run=True)
    if find_spec("numpy"):
        Project(folder / "mine.clef").export(folder / "mine.mid")
        yield "align", tune.align(folder / "mine.mid")
    yield "overlay", Project.overlay(tune, folder / "mine.clef", output=folder / "both.clef")

    for wrong in (lambda: song.edit(["tie violin.11/b1.4", "tie violin.11/b2.4"]), lambda: Project.import_file(folder / "lost.musicxml", folder / "lost.clef", strict=True), lambda: Project(folder / "wrong.clef").check()):
        with pytest.raises(ClefcoreError) as error:
            wrong()
        yield "error", error.value.to_dict()


def test_the_answers_are_as_described(tmp_path):
    """Every answer of the session that uses each operation and argument, and those about a score with many signs. Every field that is described is met in one."""
    seen: set = set()
    folder = tmp_path / "session"
    folder.mkdir()

    def look(name: str, answer: dict) -> None:
        if name != "open":                         # over MCP only, where what is empty is left out
            check(name, answer, seen, timeless=True)                 # three.py takes the times out
    test_same_everywhere.session(folder, look)
    for name, answer in rich(tmp_path):
        check(name, answer, seen)
    if not all(map(find_spec, ("numpy", "partitura", "verovio"))):      # `align`, `fit` and the drawings answer only with their extras
        return
    never = {(name, f) for name, d in DEFS.items() for f in d.get("properties", ())} - seen - ELSEWHERE
    assert not never


def test_every_operation_has_an_answer():
    assert {named(op.name) for op in OPERATIONS} | {"ErrorAnswer"} == {name for name in DEFS if name.endswith("Answer")}
    assert [x["$ref"].rpartition("/")[2] for x in SCHEMA["anyOf"]] == [name for name in DEFS if name.endswith("Answer")]


def test_every_field_says_what_it_is():
    for name, d in DEFS.items():
        assert "$ref" in d or d["description"].endswith(".") and all(x["description"] for x in d["properties"].values()), name
        assert set(d.get("required", ())) <= set(d.get("properties", ())), name


@pytest.mark.parametrize("op", [op for op in OPERATIONS if op.name not in ("new", "open", "import")], ids=lambda op: op.name)
def test_python_says_which_answer_a_method_gives(op):
    given = typing.get_type_hints(getattr(Project, op.name.replace("-", "_")))["return"]
    assert given is getattr(answers, named(op.name))


def test_the_types_follow_from_the_schema():
    """Python knows the fields that are always there and those that are not."""
    for name, d in DEFS.items():
        cls = getattr(answers, name)
        if "$ref" not in d:
            assert set(typing.get_type_hints(cls)) == set(d["properties"]) and cls.__required_keys__ == set(d.get("required", ())), name
    assert subprocess.run([sys.executable, ROOT / "tools/generate_answers.py", "--check"], capture_output=True, encoding="utf-8").stderr == ""


def test_the_guide_names_the_fields():
    entry = ops.guide("compare")["entries"][0]
    assert next(x for x in entry["answer"] if x["name"] == "same") == {
        "name": "same", "type": "boolean", "help": "whether nothing that was asked for differs", "required": True}
    assert "answer: a, b, bars, marks_added" in ops.guide("diff")["text"] and "sometimes reason, preview, diff, dry_run" in ops.guide("edit")["text"]
