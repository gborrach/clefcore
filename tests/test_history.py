"""Versions of a project: undo, redo, restore, tags, compaction, and files that are the same from the same work."""
import zipfile

import pytest

from clefcore.interface import ops
from clefcore.editing.edit import apply_batch
from clefcore.history.project import CHUNK, Project, ProjectError
from clefcore.score.model import canonical, from_dict, new_score, score_hash, to_dict
from clefcore.score.pitch import parse_key, parse_meter

from helpers import edited, empty


def test_history_versions_diff_and_restore(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=2, parts="violin")
    ops.write(path, "b1 | 11: 1 C5 1\nb2 | 11: 1 D5 1")
    ops.edit(path, ["dyn b1.1 f"])
    r = ops.edit(path, ["pitch b2.1:D5 E5"])
    assert r["version"] == 3 and r["bars"] == [2]
    d = ops.diff(path, 1, 3)
    assert d["bars"] == [{"bar": 2, "before": "11 b2: D5/1", "after": "11 b2: E5/1"}]
    assert d["marks_added"] == ["dyn b1.1 f"]
    ops.restore(path, 1)
    assert ops.show_text(path, long=True)["text"] == ops.show_text(path, version=1, long=True)["text"]
    assert [v["version"] for v in ops.log(path)["versions"]] == [4, 3, 2, 1, 0]


def test_failed_edit_leaves_the_file_untouched(tmp_path):
    path = tmp_path / "a.clef"
    ops.new(str(path), bars=1, parts="violin")
    before = path.read_bytes()
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.edit(str(path), ["dyn b1.1 p", "write b1 | 11: 1 C5 1/4"])
    assert exc.value.code == 1 and path.read_bytes() == before


def test_many_versions_cross_chunks_and_materialise(tmp_path):
    path = tmp_path / "a.clef"
    project = Project.create(path, new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",)))
    s = project.score
    pitches = ["C5", "D5", "E5", "F5", "G5"]
    for k in range(CHUNK + 5):
        s = apply_batch(s, [f"write b1 | 11: 1 {pitches[k % 5]} 1"]).score if k % 5 or k == 0 else \
            apply_batch(s, [f"write b1 | 11: 1 {pitches[k % 5]} 1/2; 3 A4 1/2"]).score
        project.commit(s, "test", f"v{k}", [], [1])
    again = Project.open(path)
    assert len(again.chunks) == 2 and again.version == CHUNK + 5
    for n in (0, 1, CHUNK - 1, CHUNK, CHUNK + 5):
        again.state(n)


def test_damaged_project_is_refused(tmp_path):
    path = tmp_path / "a.clef"
    ops.new(str(path), bars=1)
    with zipfile.ZipFile(path) as z:
        files = {n: z.read(n) for n in z.namelist()}
    files["score.json"] = files["score.json"].replace(b'"next_id":', b'"next_id":9', 1)
    with zipfile.ZipFile(path, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)
    with pytest.raises(ProjectError):
        Project.open(path)


def test_project_files_are_deterministic_apart_from_times(tmp_path):
    a, b = tmp_path / "a.clef", tmp_path / "b.clef"
    for p in (a, b):
        ops.new(str(p), bars=2, parts="piano")
        ops.write(str(p), "b1 | R1: 1 C5 1")
    with zipfile.ZipFile(a) as za, zipfile.ZipFile(b) as zb:
        assert za.read("score.json") == zb.read("score.json")


def test_tags_blame_and_flatten(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=2, parts="violin")
    ops.write(path, "b1 | 11: 1 C5 1")
    ops.tag(path, "draft")
    ops.write(path, "b2 | 11: 1 D5 1")
    assert [b["version"] for b in ops.blame(path)["bars"]] == [1, 2]
    assert ops.restore(path, "draft")["restored"] == 1
    assert "D5" not in ops.show_text(path, long=True)["text"]
    with pytest.raises(ops.ClefcoreError):
        ops.tag(path, "12")
    ops.flatten(path, str(tmp_path / "clean.clef"))
    assert ops.log(str(tmp_path / "clean.clef"))["versions"][0]["version"] == 0
    assert ops.show_text(str(tmp_path / "clean.clef"), long=True)["text"] == ops.show_text(path, long=True)["text"]


def test_compact_keeps_tags_and_recent_versions(tmp_path, monkeypatch):
    import clefcore.history.project as projmod
    monkeypatch.setattr(projmod, "CHUNK", 4)
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=12, parts="violin")
    for k in range(1, 12):
        ops.write(path, f"b{k} | 11: 1 C5 1")
        if k == 3:
            ops.tag(path, "early")
    text = ops.show_text(path, long=True)["text"]
    r = ops.compact(path, keep_last=3)
    assert r["kept_versions"] == [0, 3, 9, 10, 11] and r["merged"] == 7
    assert ops.show_text(path, long=True)["text"] == text
    assert "C5" in ops.show_text(path, version=3, long=True)["text"] and "b5 | 11: 1 C5" not in ops.show_text(path, version=3, long=True)["text"]
    with pytest.raises(ops.ClefcoreError, match="merged"):
        ops.show_text(path, version=5, long=True)
    assert [b["version"] for b in ops.blame(path, "b4-b5")["bars"]] == [9, 9]
    ops.write(path, "b12 | 11: 1 D5 1")
    assert ops.log(path)["versions"][0]["version"] == 12 and "D5" in ops.show_text(path, version=12, long=True)["text"]
    ops.restore(path, "early")
    assert ops.show_text(path, long=True)["text"] == ops.show_text(path, version=3, long=True)["text"]


def test_canonical_bytes_match_saved_score_and_history(tmp_path):
    import hashlib
    from clefcore.score.model import canonical, score_hash

    score = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",), meta={"title": "Étude ♫"})
    path = tmp_path / "unicode.clef"
    project = Project.create(path, score)

    def check():
        expected = canonical(project.score).encode("utf-8")
        with zipfile.ZipFile(path) as archive:
            assert archive.read("score.json") == expected
        assert project.index[-1]["hash"] == hashlib.sha256(expected).hexdigest() == score_hash(project.score)
        assert score_hash(Project.open(path).score) == score_hash(project.score)

    check()
    updated = apply_batch(score, ["write b1 | 11: 1 C5 1"]).score
    project.commit(updated, "test", "write", [], [1])
    check()
    project.save()
    check()


def test_undo_and_redo_one_version_at_a_time(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=3, parts="violin")
    ops.write(path, "b1 | 11: 1 C5 1/4 stacc; 2 D5 1/4; 3 E5 1/2\nb2 | 11: 1 C6 1/4; 2 D6 1/4; 3 G3 1/2")
    ops.edit(path, ["dyn b1.1 p"])
    v = ops.info(path)["version"]
    ops.undo(path)
    ops.undo(path)
    assert ops.show_text(path, long=True)["text"] == "b1 | 11: 1 R 1\nb2 | 11: 1 R 1\nb3 | 11: 1 R 1"
    ops.redo(path)
    assert "C5" in ops.show_text(path, long=True)["text"] and "dyn" not in ops.show_text(path, marks=True, long=True)["marks"]
    ops.redo(path)
    assert "dyn b1.1 p" in ops.show_text(path, marks=True, long=True)["marks"]
    with pytest.raises(ops.ClefcoreError, match="nothing to redo"):
        ops.redo(path)
    assert ops.info(path)["version"] == v + 4
    ops.edit(path, ["dyn b2.1 f"])
    with pytest.raises(ops.ClefcoreError):
        ops.redo(path)


def test_undo_redo_skip_compacted_versions(tmp_path):
    path = str(tmp_path / "compacted.clef")
    ops.new(path, bars=1, parts="violin")
    for title in ("One", "Two", "Three", "Four"):
        ops.edit(path, [f"meta title {title}"])
    ops.tag(path, "middle", 2)
    assert ops.compact(path, keep_last=0)["kept_versions"] == [0, 2, 4]
    assert ops.undo(path)["state_of"] == 2
    assert ops.undo(path)["state_of"] == 0
    assert ops.redo(path)["state_of"] == 2
    # Compaction while undo is active retains the current target and redo endpoint.
    kept = ops.compact(path, keep_last=0)["kept_versions"]
    assert 2 in kept and 4 in kept
    assert ops.redo(path)["state_of"] == 4
    assert ops.info(path)["meta"]["title"] == "Four"
    with pytest.raises(ops.ClefcoreError, match="nothing to redo"):
        ops.redo(path)


LINES = [
    "b1 | R1: 1 D5 1/4 stacc; 2 B4+D5 1/8; 2+1/8 C5~ 1/8; 3 C5 1/4 acc ten; 4 r 1/4 | L1: 1 G2 1/2.; 4 r 1/4",
    "b2 | R1: 1 A4 1/12; 1+1/12 B4 1/12; 1+1/6 C5 1/12; 2 gC5 1/8; 2 Bb4 1/2.",
    "b2 | R2: 1 F4 1/2; 3 E4 1/2",
    "b2 | L1: 1 R 1",
]


def test_json_is_canonical_and_round_trips():
    s = edited(empty(bars=2, parts=("piano",)), "write " + LINES[0], "dyn b1.1 p", "slur R1/b1.1 b1.3", "tempo b1 96 1/4 \"Allegro\"")
    assert from_dict(to_dict(s)) == s
    assert canonical(from_dict(to_dict(s))) == canonical(s)
    assert score_hash(s) == score_hash(edited(empty(bars=2, parts=("piano",)), "write " + LINES[0], "dyn b1.1 p", "slur R1/b1.1 b1.3",
                                            "tempo b1 96 1/4 \"Allegro\""))
