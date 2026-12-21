"""Read immutable projects produced by the published alpha."""
import shutil
from pathlib import Path
import zipfile
import json

import pytest

from clefcore.history.project import Project, ProjectError
from clefcore.interface import ops
from clefcore.score.model import canonical

FIXTURES = Path(__file__).parent / "fixtures" / "compatibility"


@pytest.mark.parametrize("name", ["simple", "history"])
def test_open_and_extend_published_alpha(tmp_path, name):
    path = tmp_path / "score.clef"
    shutil.copyfile(FIXTURES / f"0.1.0a1-{name}.clef", path)
    original = path.read_bytes()
    project = Project.open(path)
    states = [canonical(project.state(i)) for i in range(project.version + 1)]
    tags = project.tags.copy()
    assert project.upgrade() == 0
    assert path.read_bytes() == original
    ops.edit(str(path), ["dyn b1 p"])
    current = Project.open(path)
    assert current.version == project.version + 1
    assert current.tags == tags
    assert [canonical(current.state(i)) for i in range(project.version + 1)] == states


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
