"""The files that give the server and the skill to the agents that people use."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from clefcore import __version__
from clefcore.interface import cli
from clefcore.interface.mcp import SHOWN, TOOLS

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugin"
SKILL = (PLUGIN / "skills/clefcore/SKILL.md").read_text(encoding="utf-8")


def read(name: str) -> dict:
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def test_the_files_come_from_one_source():
    done = subprocess.run([sys.executable, ROOT / "tools/generate_plugin.py", "--check"], capture_output=True, encoding="utf-8")
    assert (done.returncode, done.stderr) == (0, "")


def test_every_client_starts_the_same_server():
    servers = [read(f"plugin/{name}")["mcpServers"]["clefcore"] for name in ("mcp.json", ".claude-plugin/plugin.json", "gemini-extension.json")]
    assert servers[0].pop("type") == "stdio" and servers[0] == servers[1] == servers[2]
    program, args = servers[0]["command"], servers[0]["args"]
    assert program == "uvx" and args[:2] == ["--from", f"clefcore[render]=={__version__}"] and args[2] == "clefcore"
    assert cli.build_parser().parse_args(args[3:]).command == "mcp"
    assert {read(f"plugin/{name}")["version"] for name in ("plugin.json", ".claude-plugin/plugin.json", "gemini-extension.json")} == {__version__}


def test_the_open_format():
    plugin, server = read("plugin/plugin.json"), read("plugin/mcp.json")
    assert plugin["$schema"].endswith("/1.1.0/plugin.schema.json") and server["$schema"].endswith("/1.1.0/mcp.schema.json") and set(server) == {"$schema", "mcpServers"}
    assert set(plugin) <= {"$schema", "name", "displayName", "version", "description", "author", "homepage", "repository", "license", "keywords"}
    assert set(server["mcpServers"]["clefcore"]) <= {"type", "command", "args", "env", "cwd"}


def test_the_marketplace_leads_to_the_folder():
    entry, = read(".claude-plugin/marketplace.json")["plugins"]
    assert (ROOT / entry["source"]).resolve() == PLUGIN and entry["name"] == read("plugin/.claude-plugin/plugin.json")["name"]


def test_the_skill():
    head, body = SKILL.split("---\n", 2)[1:]
    fields = dict(line.split(": ", 1) for line in head.splitlines())
    assert fields["name"] == "clefcore" and 0 < len(fields["description"]) <= 1024 and len(body.splitlines()) < 60
    named = set(re.findall(r"`([a-z_]+)`", body)) - {"topic", "uv", "uvx"}
    assert "guide" in named and named <= {t["name"] for t in TOOLS} and named - {"diff"} <= {t["name"] for t in SHOWN}


@pytest.mark.parametrize("name", ["plugin/skills/clefcore/SKILL.md", "src/clefcore/interface/guide.md"])
def test_nothing_depends_on_one_model(name):
    assert not re.search(r"claude|anthropic|openai|gpt|gemini|mistral|llama", (ROOT / name).read_text(encoding="utf-8"), re.I)


def test_the_page_starts_this_version_too():
    page = (ROOT / "docs/Agents.md").read_text(encoding="utf-8")
    assert set(re.findall(r"clefcore\[render\]==([\w.]+)", page + SKILL)) == {__version__}
    entry = json.loads(re.search(r"```json\n(.*?)```", page, re.S)[1])["mcpServers"]["clefcore"]
    assert entry == read("plugin/gemini-extension.json")["mcpServers"]["clefcore"]
