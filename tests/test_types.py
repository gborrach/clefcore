"""The types that a program sees in `clefcore`: complete, and marked for type checkers."""
import inspect
import re
import sys
import typing
from importlib.resources import files
from pathlib import Path

import clefcore
import pytest
from clefcore import ClefcoreError, Project

ROOT = Path(__file__).resolve().parents[1]


def _functions(cls):
    for name, member in vars(cls).items():
        if isinstance(member, (classmethod, staticmethod)):
            member = member.__func__
        if inspect.isfunction(member) and (not name.startswith("_") or name == "__init__"):
            yield pytest.param(member, id=f"{cls.__name__}.{name}")


@pytest.mark.parametrize("function", [*_functions(Project), *_functions(ClefcoreError)])
def test_every_argument_and_answer_has_a_type(function):
    signature = inspect.signature(function)
    bare = [p.name for p in signature.parameters.values() if p.annotation is p.empty and p.name not in ("self", "cls")]
    assert bare == [] and signature.return_annotation is not signature.empty
    for name, kind in typing.get_type_hints(function, vars(sys.modules[function.__module__])).items():
        assert kind not in (dict, list), f"{name}: what it holds is not said"


def test_the_package_is_marked_and_the_marker_is_shipped():
    assert files("clefcore").joinpath("py.typed").is_file()
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'^"clefcore" = \["py.typed", "answers.schema.json"\]$', text, re.M)
    assert '"clefcore/py.typed"' in (ROOT / "tools/check_release.py").read_text(encoding="utf-8")


def test_the_names_of_the_package():
    assert {"ClefcoreError", "Project"} <= set(clefcore.__all__) and all(hasattr(clefcore, name) for name in clefcore.__all__)
    with pytest.raises(AttributeError, match="no attribute 'Projet'"):
        clefcore.Projet


def test_paths_are_text_or_path_objects(tmp_path):
    song = Project.new(tmp_path / "a.clef", bars=1, parts="violin")
    song.write("11 b1: C5/1")
    song.export(tmp_path / "a.musicxml")
    assert song.compare(tmp_path / "a.musicxml")["same"]
    assert Project.compare_files(tmp_path / "a.musicxml", song)["same"]
    assert Project.import_file(tmp_path / "a.musicxml", tmp_path / "b.clef").show()["text"] == song.show()["text"]
    Project.join(song, tmp_path / "b.clef", [tmp_path / "b.clef"], output=tmp_path / "c.clef")
    assert Project.open(tmp_path / "c.clef").info()["bar_count"] == 3
