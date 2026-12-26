"""Write the manifests of plugin/ from one source, and the version that everything starts. With --check, change nothing and fail for a file that differs.

`plugin/` holds the MCP server and a skill for the agents that people use. The formats: Agent Plugins (plugin.json, mcp.json), Claude Code
(.claude-plugin/) and Gemini CLI (gemini-extension.json). The skill and the page docs/Agents.md are written by hand, but for the version.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clefcore import __version__  # noqa: E402

REPOSITORY = "https://github.com/gborrach/clefcore"
PACKAGE = f"clefcore[render]=={__version__}"
ABOUT = {"name": "clefcore", "version": __version__, "description": "Write, edit and check music scores: MusicXML, MIDI, page images and a history of every change"}
MORE = {"author": {"name": "The clefcore authors", "url": REPOSITORY}, "homepage": REPOSITORY, "repository": REPOSITORY, "license": "MIT",
        "keywords": ["music", "score", "musicxml", "midi", "mcp"]}
SERVER = {"command": "uvx", "args": ["--from", PACKAGE, "clefcore", "mcp"]}
SCHEMAS = "https://agent-plugins.org/schemas/1.1.0/"
MANIFESTS = {
    "plugin/plugin.json": {"$schema": SCHEMAS + "plugin.schema.json", **ABOUT, "displayName": "Clefcore", **MORE},
    "plugin/mcp.json": {"$schema": SCHEMAS + "mcp.schema.json", "mcpServers": {"clefcore": {"type": "stdio", **SERVER}}},
    "plugin/.claude-plugin/plugin.json": {**ABOUT, "displayName": "Clefcore", **MORE, "mcpServers": {"clefcore": SERVER}},
    "plugin/gemini-extension.json": {**ABOUT, "mcpServers": {"clefcore": SERVER}},
    ".claude-plugin/marketplace.json": {
        "name": "clefcore", "owner": MORE["author"], "description": ABOUT["description"],
        "plugins": [{"name": "clefcore", "source": "./plugin", "description": ABOUT["description"]}]},
}
BY_HAND = ("plugin/skills/clefcore/SKILL.md", "docs/Agents.md")


def files() -> dict[str, str]:
    out = {name: json.dumps(data, indent=2, ensure_ascii=False) + "\n" for name, data in MANIFESTS.items()}
    for name in BY_HAND:
        out[name] = re.sub(r"clefcore\[render\]==[\w.]+", PACKAGE, (ROOT / name).read_text(encoding="utf-8"))
    return out


def main(check: bool) -> int:
    different = [name for name, text in files().items() if not (ROOT / name).is_file() or (ROOT / name).read_text(encoding="utf-8") != text]
    if check:
        for name in different:
            print(f"{name} is not current: run python tools/generate_plugin.py", file=sys.stderr)
        return int(bool(different))
    for name in different:
        (ROOT / name).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / name).write_text(files()[name], encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv[1:]))
