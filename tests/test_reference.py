"""A reference stored in the project."""
from __future__ import annotations

import json
import zipfile

from clefcore.interface import ops
from clefcore.interface.cli import main
from clefcore.interface.mcp import TOOLS
from clefcore.formats.musicxml import to_musicxml
from clefcore.editing.edit import apply_batch
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter


def _files(tmp_path):
    ref = apply_batch(new_score(parse_meter("4/4"), parse_key("D"), 2, ("piano",)),
                      ["write b1 | R1: 1 C5 1/2; 3 D5 1/2", "write b2 | R1: 1 E5 1", "rehearsal b2 A"]).score
    (tmp_path / "ref.musicxml").write_text(to_musicxml(ref), encoding="utf-8")
    ops.new(str(tmp_path / "s.clef"), bars=2)
    ops.write(str(tmp_path / "s.clef"), "b1 | R1: 1 C5 1/2; 3 D5 1/2")
    return str(tmp_path / "s.clef"), str(tmp_path / "ref.musicxml")


def test_a_stored_reference_serves_compare_and_apply_structure(tmp_path):
    project, ref = _files(tmp_path)
    assert ops.reference(project)["reference"] is None
    version = ops.log(project)["versions"][0]["version"]
    r = ops.reference(project, ref)
    assert r["reference"]["name"] == "ref.musicxml" and r["reference"]["bar_count"] == 2
    assert ops.log(project)["versions"][0]["version"] == version          # not a version
    by_file, stored = ops.compare(project, ref), ops.compare(project)
    assert stored["reference_name"] == "ref.musicxml"
    assert {k: v for k, v in stored.items() if k != "reference"} == {k: v for k, v in by_file.items() if k != "reference"}
    assert not stored["same"] and stored["matched"] == 2
    changed = ops.apply_structure(project)
    assert "keys" in changed["changes"] and "rehearsal marks" in changed["changes"]
    assert ops.log(project)["versions"][0]["message"] == "apply structure from ref.musicxml"
    # the stored copy does not follow the file
    (tmp_path / "ref.musicxml").write_text("not music", encoding="utf-8")
    assert ops.compare(project)["matched"] == 2
    ops.reference(project, clear=True)
    try:
        ops.compare(project)
    except ops.ClefcoreError as exc:
        assert "no reference" in exc.message
    else:
        raise AssertionError("compare without a reference")


def test_reference_on_the_command_line_and_as_a_tool(tmp_path, capsys):
    project, ref = _files(tmp_path)
    assert main(["reference", project, ref]) == 0
    assert "reference ref.musicxml: 2 bars, parts piano" in capsys.readouterr().out
    assert main(["compare", project]) == 0 and "note F1" in capsys.readouterr().out
    assert main(["reference", project, "--clear"]) == 0 and "no reference" in capsys.readouterr().out
    tool = next(t for t in TOOLS if t["name"] == "reference")
    assert set(tool["inputSchema"]["properties"]) >= {"source", "clear"} and not tool["inputSchema"]["required"]
    compare = next(t for t in TOOLS if t["name"] == "compare")
    assert "reference" not in compare["inputSchema"]["required"]


def test_a_damaged_reference_is_found_on_open(tmp_path):
    project, ref = _files(tmp_path)
    ops.reference(project, ref)
    with zipfile.ZipFile(project) as z:
        files = {n: z.read(n) for n in z.namelist()}
    files["reference.json"] = json.dumps({"name": "x", "sha256": "", "spelled": True, "score": {"parts": 3}}).encode()
    with zipfile.ZipFile(project, "w") as z:
        for n, data in files.items():
            z.writestr(n, data)
    try:
        ops.check(project)
    except ops.ClefcoreError as exc:
        assert "damaged" in exc.message
    else:
        raise AssertionError("a damaged reference")


def _rewrite(project, name, data):
    with zipfile.ZipFile(project) as z:
        files = {n: z.read(n) for n in z.namelist()}
    files[name] = data
    with zipfile.ZipFile(project, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return files


def test_opening_reads_the_history_only_when_needed(tmp_path):
    from clefcore.history.project import Project
    project, _ = _files(tmp_path)
    for k in range(3):
        ops.edit(project, [f"dyn b1.{k + 1} p"])
    p = Project.open(project)
    assert all(isinstance(c, bytes) for c in p.chunks)          # not parsed by opening
    assert ops.show_text(project, long=True)["text"] and ops.check(project)["ok"]
    assert [p.state(n).parts[0].events for n in range(p.version + 1)]   # every version still rebuilds
    ops.edit(project, ["dyn b2.1 f"])
    assert Project.open(project).state(1) == p.state(1)
    # a score.json written in another layout opens (hash of its document); changed content does not
    files = _rewrite(project, "score.json", json.dumps(json.loads(_score_bytes(project)), indent=1).encode())
    assert ops.check(project)["ok"]
    changed = json.loads(files["score.json"])
    changed["parts"][0]["events"][0]["duration"] = "3"
    _rewrite(project, "score.json", json.dumps(changed).encode())
    try:
        ops.check(project)
    except ops.ClefcoreError as exc:
        assert "damaged" in exc.message
    else:
        raise AssertionError("changed score.json")


def test_a_damaged_history_chunk_is_reported_when_it_is_read(tmp_path):
    project, _ = _files(tmp_path)
    _rewrite(project, "history/chunk-0000.json", b"{not json")
    assert ops.check(project)["ok"]                              # reading the score needs no history
    try:
        ops.restore(project, 0)
    except ops.ClefcoreError as exc:
        assert "damaged" in exc.message and "chunk 0" in exc.message
    else:
        raise AssertionError("a damaged chunk")


def _score_bytes(project):
    with zipfile.ZipFile(project) as z:
        return z.read("score.json")
