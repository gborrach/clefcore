"""Read immutable projects produced by the published versions."""
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

from clefcore.history.project import Project, ProjectError, is_later
from clefcore.interface import ops
from clefcore.score.model import canonical

FIXTURES = Path(__file__).parent / "fixtures" / "compatibility"
sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))

from make_compatibility_fixtures import events  # noqa: E402

PROJECTS = sorted(p.name for p in FIXTURES.glob("*.clef"))
EXPECTED = {name: notes for path in FIXTURES.glob("*-events.json")
            for name, notes in json.loads(path.read_text(encoding="utf-8")).items()}


def test_every_published_version_has_fixtures():
    assert sorted(EXPECTED) == PROJECTS
    assert {name.split("-")[0] for name in PROJECTS} == {"0.1.0a1", "0.1.0a2", "0.1.0a3", "0.2.0a1", "0.3.0a1", "0.4.0b1"}


@pytest.mark.parametrize("name", PROJECTS)
def test_notes_and_ids_of_every_version_are_unchanged(name):
    assert events(Project.open(FIXTURES / name)) == EXPECTED[name]


@pytest.mark.parametrize("name", PROJECTS)
def test_open_and_extend_a_published_project(tmp_path, name):
    path = tmp_path / "score.clef"
    shutil.copyfile(FIXTURES / name, path)
    original = path.read_bytes()
    project = Project.open(path)
    kept = [record["n"] for record in project.index]
    states = [canonical(project.state(i)) for i in kept]
    tags = project.tags.copy()
    assert project.upgrade() == 0
    assert path.read_bytes() == original
    ops.edit(str(path), [f"dyn {project.score.parts[0].id}/b1 ff"])
    current = Project.open(path)
    assert current.version == project.version + 1
    assert current.tags == tags
    assert [canonical(current.state(i)) for i in kept] == states


def test_future_project_format_is_refused_without_writing(tmp_path):
    path = tmp_path / "future.clef"
    with zipfile.ZipFile(FIXTURES / "0.1.0a1-simple.clef") as source, zipfile.ZipFile(path, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "manifest.json":
                manifest = json.loads(data)
                manifest["format"] = "clefcore-project/999"
                data = json.dumps(manifest)
            target.writestr(name, data)
    original = path.read_bytes()
    with pytest.raises(ProjectError, match="clefcore-project/999"):
        Project.open(path)
    assert path.read_bytes() == original


def _from(tmp_path, writer, change=None, extra=None, **manifest):
    """A project as another version of clefcore would write it."""
    path = tmp_path / "other.clef"
    ops.new(str(tmp_path / "own.clef"), bars=1, parts="violin")
    with zipfile.ZipFile(tmp_path / "own.clef") as source, zipfile.ZipFile(path, "w") as target:
        files = {name: json.loads(source.read(name)) for name in source.namelist()}
        files["manifest.json"].update(clefcore=writer, **manifest)
        if change:
            change(files["score.json"])
        text = json.dumps(files["score.json"], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        files["history/index.json"][-1]["hash"] = hashlib.sha256(text.encode()).hexdigest()
        for name, data in {**files, **(extra or {})}.items():
            target.writestr(name, text if name == "score.json" else json.dumps(data))
    return path


@pytest.mark.parametrize("change, extra, manifest", [
    (lambda score: score.update(slashes=[1]), None, {}),
    (lambda score: score["parts"][0]["events"][0].update(slashes=True), None, {}),
    (lambda score: score["parts"][0]["spans"].append({"id": "s000900", "kind": "bend", "staff": 1, "voice": 1, "start": "0", "end": "1"}), None, {}),
    (lambda score: score["parts"][0].update(clefs=None), None, {}),
    (None, {"tablature.json": {}}, {}),
    (None, None, {"needs": "99.2"}),
])
def test_a_later_version_wrote_what_this_one_does_not_know(tmp_path, change, extra, manifest):
    path = _from(tmp_path, "99.3", change, extra, **manifest)
    original = path.read_bytes()
    with pytest.raises(ops.ClefcoreError, match=f"clefcore {manifest.get('needs', '99.3')}.*is intact") as error:
        ops.edit(str(path), ["dyn b1.1 p"])
    assert error.value.code == 6 and path.read_bytes() == original


def test_a_later_version_wrote_only_what_this_one_knows(tmp_path):
    path = _from(tmp_path, "99.3", needs="0.1")
    ops.edit(str(path), ["dyn b1.1 p"])
    with zipfile.ZipFile(path) as z:
        assert json.loads(z.read("manifest.json"))["needs"] == "0.1"         # kept for whoever opens it next


def test_the_order_of_versions(monkeypatch):
    names = ["0.3.0a1", "0.3.0a2", "0.3.0b1", "0.3.0rc1", "0.3", "0.3.1", "0.10", "1.0.0b2", "1.0"]
    for k, own in enumerate(names):
        monkeypatch.setattr("clefcore.history.project.__version__", own)
        assert [is_later(x) for x in names] == [j > k for j in range(len(names))]
    monkeypatch.setattr("clefcore.history.project.__version__", "1.0.0")
    assert not any(map(is_later, ("1.0", "1.0.0", "", "unknown", None)))


@pytest.mark.parametrize("version", ["0.1.0a2", "0.1.0a3", "0.2.0a1", "0.3.0a1", "0.4.0b1"])
def test_optional_entries(tmp_path, version):
    path = tmp_path / "score.clef"
    shutil.copyfile(FIXTURES / f"{version}-history.clef", path)
    assert ops.reference(str(path))["reference"]["name"] == "reference.mid"
    assert ops.performance(str(path))["performance"]["name"] == "reference.mid"
    assert ops.compare(str(path))["reference_name"] == "reference.mid"
    ops.edit(str(path), ["paste b3"])                      # the stored clipboard
    assert Project.open(path).state(3).parts[0].events[-1].heads
    marks = str(ops.show_text(str(path), marks=True, long=True)["marks"])
    for mark in ("dyn R/b1.1 p", "slur R1/b2.1 b2.3", "lyrics", "repeat b1-b2"):
        assert mark in marks


@pytest.mark.parametrize("version", ["0.1.0a2", "0.1.0a3", "0.2.0a1", "0.3.0a1", "0.4.0b1"])
def test_undo_and_redo_in_a_compacted_project(tmp_path, version):
    path = tmp_path / "score.clef"
    shutil.copyfile(FIXTURES / f"{version}-compacted.clef", path)
    pitches = lambda: ops.show_text(str(path), long=True)["text"]  # noqa: E731
    for note in ("G5", "D5"):
        ops.undo(str(path))
        assert note in pitches()
    ops.redo(str(path))
    assert "G5" in pitches()


@pytest.mark.parametrize("version", ["0.1.0a2", "0.1.0a3", "0.2.0a1", "0.3.0a1", "0.4.0b1"])
def test_excerpt_ties(tmp_path, version):
    from_text = tmp_path / "text.clef"
    ops.import_file(str(FIXTURES / f"{version}-excerpt.cleft"), str(from_text))
    scores = [Project.open(p).score for p in (from_text, FIXTURES / f"{version}-excerpt.clef")]
    assert canonical(scores[0]) == canonical(scores[1])
    head = scores[0].parts[0].events[0].heads[0]
    assert head.tie_stop and head.tie_open


@pytest.mark.parametrize("name", PROJECTS)
def test_upgrade_can_be_repeated(tmp_path, name):
    path = tmp_path / "score.clef"
    shutil.copyfile(FIXTURES / name, path)
    ops.upgrade(str(path))
    once = path.read_bytes()
    ops.upgrade(str(path))
    assert path.read_bytes() == once
    assert events(Project.open(path)) == EXPECTED[name]


def test_notation_since_0_2():
    score = Project.open(FIXTURES / "0.2.0a1-notation.clef").score
    trumpet, violin = score.parts
    assert [trumpet.transposition_at(b.start) for b in score.bars] == [(2, 3)] * 2 + [(3, 5)] * 2
    assert [score.key_of(violin, i).name for i in range(4)] == ["D", "G", "G", "D"]
    assert [m for e in violin.events for m in e.marks] == ["fermata-short", "fermata-long"]
    assert [c[2] for c in violin.clefs] == ["treble", "french"]


def test_notation_since_0_3():
    path = str(FIXTURES / "0.3.0a1-kept.clef")
    shown = str(ops.show_text(path, marks=True, long=True)["marks"]) + str(ops.view(path, "graphics,playback"))
    for part in ("dyn b1.1 p=40", "caesura", "dashed", "#C00000", "up-bow"):
        assert part in shown, part
    sound = ops.view(path, "playback")["playback"]["parts"][0]
    assert (sound["program"], sound["volume"], sound["pan"]) == (49, 80, -30)


def test_notation_since_0_4():
    path = str(FIXTURES / "0.4.0b1-beta.clef")
    shown = ops.show_text(path, marks=True)
    text = shown["text"] + str(shown["marks"]) + str(ops.view(path, "graphics,notation"))
    for part in ("C5!/4(upbow)", "G5/2(harm)", "A5/none", "s/2 G4", "arp-across", "kick+open-hihat", "slide violin.11/b1.3 b1.4", "C(b5)", "mi7",
                 "poco cresc.", "espress.", "trill flat", "figured-bass piano.L/b1.1 6 #", "First time only", "c. 100"):
        assert part in text, part
    info = str(ops.info(path))
    assert "free" in info and "2026" in info
    score = Project.open(path).score
    looks = [choice for part in score.parts for e in part.events for choice in e.look]
    assert looks.count(("size", "small")) == 6 and looks.count(("cross-staff", "yes")) == 2
    assert [(m.hidden, k.hidden, k.forced) for m, k in ((score.meter_at(i), score.key_at(i)) for i in (0, 4, 5))] == [
        (False, False, False), (True, True, False), (True, False, True)]
