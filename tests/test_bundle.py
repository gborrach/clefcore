"""The file that installs the server in a desktop application."""
import io
import json
import re
import runpy
import sys
import zipfile
from pathlib import Path

import pytest

from clefcore import Project, __version__
from clefcore.interface.mcp import SHOWN

ROOT = Path(__file__).resolve().parents[1]
TOOL = runpy.run_path(str(ROOT / "tools/build_bundle.py"))
# the fields of version 0.4 of the format, whose schema refuses any other
FIELDS = {"manifest_version", "name", "display_name", "version", "description", "long_description", "author", "repository", "homepage", "documentation",
          "support", "server", "tools", "tools_generated", "keywords", "license", "compatibility", "user_config"}


@pytest.fixture
def bundle(tmp_path):
    return zipfile.ZipFile(TOOL["build"](tmp_path / "out"))


def test_what_it_holds(bundle, tmp_path):
    assert bundle.filename.endswith(f"clefcore-{__version__}.mcpb")
    assert bundle.namelist() == [".python-version", "LICENSE", "manifest.json", "pyproject.toml", "src/server.py"]
    assert TOOL["build"](tmp_path / "again").read_bytes() == Path(bundle.filename).read_bytes()
    assert f'"clefcore[render]=={__version__}"' in bundle.read("pyproject.toml").decode() and "sources" not in bundle.read("pyproject.toml").decode()


def test_the_manifest(bundle):
    data = json.loads(bundle.read("manifest.json"))
    assert set(data) == FIELDS and data["manifest_version"] == "0.4" and re.fullmatch(r"\d+\.\d+\.\d+(-(alpha|beta|rc)\.\d+)?", data["version"])
    assert [t["name"] for t in data["tools"]] == [t["name"] for t in SHOWN] and all(set(t) == {"name", "description"} for t in data["tools"])
    server = data["server"]
    assert set(server) == {"type", "entry_point", "mcp_config"} and server["type"] == "uv" and server["entry_point"] in bundle.namelist()
    named = set(re.findall(r"\$\{user_config\.(\w+)\}", json.dumps(server)))
    assert named == set(data["user_config"]) == {"folder"}
    assert set(data["user_config"]["folder"]) == {"type", "title", "description", "required"} and data["user_config"]["folder"]["required"] is True


@pytest.mark.parametrize("python, other", [("0.4.0b1", "0.4.0-beta.1"), ("1.0.0", "1.0.0"), ("1.2.3rc10", "1.2.3-rc.10"), ("1.0.0a2", "1.0.0-alpha.2")])
def test_versions(python, other):
    assert TOOL["semver"](python) == other


def test_a_package_that_is_not_published_goes_inside(tmp_path):
    wheel = tmp_path / f"clefcore-{__version__}-py3-none-any.whl"
    wheel.write_bytes(b"x")
    with zipfile.ZipFile(TOOL["build"](tmp_path, wheel)) as z:
        assert z.read(f"wheels/{wheel.name}") == b"x" and f'path = "wheels/{wheel.name}"' in z.read("pyproject.toml").decode()
    with pytest.raises(SystemExit, match="is not the package"):
        TOOL["build"](tmp_path, tmp_path / "clefcore-9.9.9-py3-none-any.whl")


def test_its_program_serves_the_folder(bundle, tmp_path, monkeypatch):
    """What the application starts, with the arguments of the manifest."""
    (tmp_path / "scores").mkdir()
    Project.new(tmp_path / "scores/a.clef", bars=1)
    args = [a.replace("${user_config.folder}", str(tmp_path / "scores")) for a in json.loads(bundle.read("manifest.json"))["server"]["mcp_config"]["args"]]
    program = args.index("src/server.py")
    from clefcore.interface import mcp
    calls = "".join(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "open", "arguments": {"path": p}}}) + "\n" for p in ("a.clef", "/etc/hosts"))
    out, serve = io.StringIO(), mcp.serve
    monkeypatch.setattr(mcp, "serve", lambda **k: serve(io.StringIO(calls), out, **k))
    monkeypatch.setattr(sys, "argv", args[program:])
    with pytest.raises(SystemExit) as done:
        exec(compile(bundle.read(args[program]), args[program], "exec"), {"__name__": "__main__"})
    assert done.value.code == 0 and [json.loads(x)["result"]["isError"] for x in out.getvalue().splitlines()] == [False, True]
