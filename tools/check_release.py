"""Verify one release pair, then exercise the installed wheel with networking disabled externally."""
import hashlib
import os
from email.parser import BytesParser
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import venv
import xml.etree.ElementTree as ET
import zipfile


ROOT = Path(__file__).resolve().parents[1]
NOTICES = {"LICENSE", "NOTICE.md", "SECURITY.md"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(wheel, source):
    package = {p.relative_to(ROOT / "src").as_posix(): p.read_bytes()
               for p in (ROOT / "src/clefcore").rglob("*") if p.suffix == ".py"}
    for name in ("clefcore/interface/guide.md", "clefcore/py.typed", "clefcore/answers.schema.json"):
        package[name] = (ROOT / "src" / name).read_bytes()
    with zipfile.ZipFile(wheel) as archive:
        metadata, = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
        info = BytesParser().parsebytes(archive.read(metadata))
        version = info["Version"]
        prefix = f"clefcore-{version}"
        require(info["Name"] == "clefcore" and info["License-Expression"] == "MIT", "unexpected metadata")
        require(info["Requires-Python"] == ">=3.10", "unexpected Python requirement")
        require(all("extra ==" in dep for dep in info.get_all("Requires-Dist", [])), "core dependency")
        require(wheel.name == f"{prefix}-py3-none-any.whl", "unexpected wheel name")
        files = dict(package)
        for name in NOTICES:
            files[f"{prefix}.dist-info/licenses/{name}"] = (ROOT / name).read_bytes()
        for name, data in files.items():
            require(archive.read(name) == data, f"wheel mismatch in {name}")
        allowed = {f"{prefix}.dist-info/{n}" for n in
                   ("METADATA", "WHEEL", "entry_points.txt", "top_level.txt", "RECORD")}
        require(set(archive.namelist()) <= files.keys() | allowed, "unexpected wheel content")
        require(len(archive.namelist()) == len(set(archive.namelist())), "duplicate wheel entry")

    require(source.name == f"{prefix}.tar.gz", "mismatched source archive")
    with tarfile.open(source) as archive:
        members = {}
        for entry in archive:
            if entry.isdir():
                continue
            require(entry.isfile() and entry.name.startswith(prefix + "/"), "invalid source entry")
            name = entry.name[len(prefix) + 1:]
            require(name not in members and ".." not in name.split("/"), "invalid source path")
            members[name] = entry
        expected = {"src/" + name: data for name, data in package.items()}
        for name in NOTICES | {"pyproject.toml", "README.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md",
                               "MANIFEST.in", "setup.py"}:
            expected[name] = (ROOT / name).read_bytes()
        expected.update({p.relative_to(ROOT).as_posix(): p.read_bytes() for p in (ROOT / "docs").rglob("*")
                         if p.is_file() and p.name != ".DS_Store"})
        for name, data in expected.items():
            require(archive.extractfile(members[name]).read() == data, f"source mismatch in {name}")
        generated = {"setup.cfg", "PKG-INFO"}
        generated.update("src/clefcore.egg-info/" + name for name in (
            "PKG-INFO", "SOURCES.txt", "dependency_links.txt", "entry_points.txt",
            "requires.txt", "top_level.txt",
        ))
        unexpected = members.keys() - expected.keys() - generated
        require(not unexpected, f"unexpected source files {unexpected}")
        src_info = BytesParser().parse(archive.extractfile(members["PKG-INFO"]))
        for key in ("Name", "Version", "License-Expression", "Requires-Python", "Project-URL", "Requires-Dist"):
            require(src_info.get_all(key) == info.get_all(key), f"metadata mismatch for {key}")
    return version


def smoke(wheel, version):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        require(not work.is_relative_to(ROOT), "run outside the checkout")
        venv.create(work / "env", with_pip=True)
        bin_dir = work / "env" / ("Scripts" if os.name == "nt" else "bin")
        env = dict(os.environ, PYTHONPATH="", PIP_CONFIG_FILE=os.devnull)

        def run(program, *args):
            return subprocess.check_output([bin_dir / program, *args], cwd=work, env=env, text=True, encoding="utf-8")

        run("python", "-m", "pip", "--isolated", "install", "--no-index", "--no-deps", str(wheel))
        require(run("clefcore", "--version").strip() == f"clefcore {version}", "wrong CLI version")
        run("python", "-c", "from importlib.resources import files; assert files('clefcore').joinpath('py.typed').is_file()")
        run("clefcore", "new", "smoke.clef", "--parts", "violin", "--bars", "1")
        run("clefcore", "write", "smoke.clef", "b1 | 11: 1 G4 1/4; 2 A4 1/4; 3 B4 1/2")
        require("G4" in run("clefcore", "show", "smoke.clef"), "missing note")
        run("clefcore", "export", "smoke.clef", "score.musicxml")
        score = ET.parse(work / "score.musicxml")
        pitches = [(p.findtext("step"), p.findtext("octave")) for p in score.findall(".//note/pitch")]
        require(pitches == [("G", "4"), ("A", "4"), ("B", "4")], "wrong exported notes")


if __name__ == "__main__":
    dist = Path(sys.argv[1]).resolve()
    wheel, = dist.glob("*.whl")
    source, = dist.glob("*.tar.gz")
    smoke(wheel, verify(wheel, source))
    for path in (wheel, source):
        print(hashlib.sha256(path.read_bytes()).hexdigest(), path.name)
