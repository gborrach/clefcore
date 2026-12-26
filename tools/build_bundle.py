"""Build clefcore-VERSION.mcpb, the file that installs the MCP server in a desktop application by opening it.

    python tools/build_bundle.py FOLDER                # starts the published package of this version
    python tools/build_bundle.py FOLDER --wheel FILE   # with this package inside, to try a version before it is published

The application runs it with uv, which gets Python and the package, so nothing is installed by hand. The names and the descriptions of the tools are
those of the server. The format: https://github.com/modelcontextprotocol/mcpb
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clefcore import __version__  # noqa: E402
from clefcore.interface.mcp import SHOWN  # noqa: E402

REPOSITORY = "https://github.com/gborrach/clefcore"
PYTHON = "3.13"                          # all the packages that draw have files ready for it
SERVER = '''"""Start the MCP server of clefcore, for one folder."""
import sys

from clefcore.interface.cli import main

sys.exit(main(["mcp", *sys.argv[1:]]))
'''


def semver(version: str) -> str:
    """A version of Python as the format writes it: 0.4.0b1 -> 0.4.0-beta.1."""
    number, kind, n = re.fullmatch(r"(\d+\.\d+\.\d+)(?:(a|b|rc)(\d+))?", version).groups()
    return number + (f"-{ {'a': 'alpha', 'b': 'beta', 'rc': 'rc'}[kind]}.{n}" if kind else "")


def manifest() -> dict:
    return {
        "manifest_version": "0.4", "name": "clefcore", "display_name": "Clefcore", "version": semver(__version__),
        "description": "Write, edit and check music scores in a folder that you choose",
        "long_description": "Clefcore lets a model write and edit music scores: it reads and writes MusicXML and MIDI, draws the pages, checks every change and keeps the "
                            "history. It runs on this computer, and uses only the files of the folder that you choose.",
        "author": {"name": "The clefcore authors", "url": REPOSITORY}, "repository": {"type": "git", "url": REPOSITORY + ".git"},
        "homepage": REPOSITORY, "documentation": f"{REPOSITORY}/blob/main/docs/MCP.md", "support": f"{REPOSITORY}/issues", "license": "MIT",
        "keywords": ["music", "score", "musicxml", "midi"],
        "server": {"type": "uv", "entry_point": "src/server.py", "mcp_config": {
            "command": "uv", "args": ["run", "--directory", "${__dirname}", "src/server.py", "--folder", "${user_config.folder}"],
            "env": {"CLEFCORE_AUTHOR": "agent:mcp"}}},
        "user_config": {"folder": {"type": "directory", "title": "Folder with the scores", "required": True,
                                   "description": "The only folder that Clefcore reads and writes"}},
        "tools": [{"name": t["name"], "description": t["title"]} for t in SHOWN], "tools_generated": False,
        "compatibility": {"platforms": ["darwin", "win32", "linux"]},
    }


def project(wheel: str = "") -> str:
    source = f'\n[tool.uv.sources]\nclefcore = {{ path = "wheels/{wheel}" }}\n' if wheel else ""
    return (f'[project]\nname = "clefcore-desktop"\nversion = "{__version__}"\nrequires-python = ">=3.10"\n'
            f'dependencies = ["clefcore[render]=={__version__}"]\n\n[tool.uv]\npackage = false\n{source}')


def build(folder: Path, wheel: Path | None = None) -> Path:
    if wheel and not wheel.name.startswith(f"clefcore-{__version__}-"):
        raise SystemExit(f"{wheel.name} is not the package of version {__version__}")
    files = {"manifest.json": json.dumps(manifest(), indent=2, ensure_ascii=False) + "\n", "pyproject.toml": project(wheel.name if wheel else ""),
             "src/server.py": SERVER, ".python-version": PYTHON + "\n", "LICENSE": (ROOT / "LICENSE").read_text(encoding="utf-8")}
    content = {name: text.encode("utf-8") for name, text in files.items()}
    if wheel:
        content[f"wheels/{wheel.name}"] = wheel.read_bytes()
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"clefcore-{__version__}{'-trial' if wheel else ''}.mcpb"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(content):                                             # the same bytes each time
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(info, content[name])
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--wheel", type=Path)
    args = parser.parse_args()
    print(build(args.folder, args.wheel))
