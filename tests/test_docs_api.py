"""Public names and generated reference tables must agree with the installed interfaces."""
import re
import subprocess
import sys
from pathlib import Path

from clefcore import Project
from clefcore.editing.catalog import verbs
from clefcore.editing.edit import COMMANDS
from clefcore.interface.cli import build_parser
from clefcore.interface.mcp import TOOLS

ROOT = Path(__file__).resolve().parents[1]


def names(page):
    text = (ROOT / "docs" / page).read_text(encoding="utf-8")
    return set(re.findall(r"^\| `([\w-]+)(?:\(|`)", text, re.M))


def test_generated_tables_are_current():
    subprocess.run([sys.executable, str(ROOT / "tools/generate_commands.py"), "--check"], check=True)


def test_edit_reference_covers_all_verbs():
    assert verbs() == set(COMMANDS) | {"write", "append"}


def test_python_methods():
    assert names("Python-API.md") == {n for n in dir(Project) if not n.startswith("_")}


def test_cli_subcommands():
    parser = build_parser()
    commands = next(action.choices for action in parser._actions if action.dest == "command")
    assert names("CLI.md") == set(commands)


def test_mcp_tools():
    assert names("MCP.md") == {tool["name"] for tool in TOOLS}
