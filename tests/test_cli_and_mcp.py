"""The command line and the MCP server come from one table of operations."""
import json
import io

from clefcore.interface.cli import main
from clefcore.interface.mcp import Server, TOOLS, serve
from clefcore.interface import ops
from clefcore.interface.operations import LISTED


def test_cli_exit_codes_and_json(tmp_path, capsys):
    path = str(tmp_path / "a.clef")
    assert main(["new", path, "--parts", "violin", "--bars", "1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"]
    assert main(["write", path, "b1 | 11: 1 C5 1/4"]) == 1                  # invalid score
    assert main(["edit", path, "dyn b1.1 loud"]) == 2                        # bad input
    assert main(["show", str(tmp_path / "missing.clef")]) == 6                # file error
    assert main(["export", path, str(tmp_path / "a.pdf")]) == 2
    assert main(["write", path, "--fill", "b1 | 11: 1 C5 1/4", "--json"]) == 0
    out = capsys.readouterr().out.strip().splitlines()[-1]
    assert json.loads(out)["version"] == 1
    assert main(["export", path, str(tmp_path / "a.musicxml")]) == 0
    assert (tmp_path / "a.musicxml").read_text(encoding="utf-8").startswith("<?xml")


def test_catalog_lists_every_edit_verb_once():
    from clefcore.editing.catalog import ROWS, verbs
    from clefcore.editing.edit import COMMANDS
    listed = [v for _, rows in ROWS for _, vs, _ in rows for v in vs]
    assert len(listed) == len(set(listed))
    assert verbs() == set(COMMANDS) | {"write", "append"}


def test_operations_table_drives_cli_and_mcp():
    from clefcore.interface.cli import build_parser
    from clefcore.interface.mcp import TOOLS
    from clefcore.interface.operations import OPERATIONS
    names = {t["name"] for t in TOOLS}
    assert names == {op.tool_name for op in OPERATIONS if op.tool_name}
    sub = next(a for a in build_parser()._actions if a.__class__.__name__ == "_SubParsersAction")
    assert set(sub.choices) == {op.name for op in OPERATIONS if op.cli} | {"mcp", "help"}


def test_guide_documents_every_command():
    text = ops.guide()["text"]
    from clefcore.editing.edit import COMMANDS
    for verb in COMMANDS:
        assert f"`{verb}" in text or f" {verb} " in text, verb


def test_mcp_matches_cli(tmp_path):
    path = str(tmp_path / "a.clef")
    server = Server(author="agent:test")
    lines = [json.dumps(m) for m in [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "new", "arguments": {
            "path": path, "parts": "violin", "bars": 1}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "write", "arguments": {
            "text": "b1 | 11: 1 C5 1"}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "edit", "arguments": {
            "commands": ["dyn b1.1 loud"]}}},
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "show", "arguments": {"bars": 3}}},
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "show", "arguments": {}}},
    ]]
    out = io.StringIO()
    serve(io.StringIO("\n".join(lines) + "\n"), out)
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    assert [r["id"] for r in replies] == [1, 2, 3, 4, 5, 6, 7]
    assert {t["name"] for t in replies[1]["result"]["tools"]} == {*LISTED, "run_read", "run_write"}
    body = lambda r: json.loads(r["result"]["content"][0]["text"])  # noqa: E731
    assert body(replies[3])["version"] == 1
    assert replies[4]["result"]["isError"] and body(replies[4])["exit_code"] == 2
    assert replies[5]["result"]["isError"] and body(replies[5])["error"] == "bars must be a string"
    assert body(replies[6])["text"] == ops.show_text(path)["text"]
    assert server.project is None  # serve() uses its own server


def test_bad_versions_bars_and_parts_are_clean_errors(tmp_path, capsys):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=2)
    assert main(["show", path, "--at", "999"]) == 2
    assert main(["show", path, "b99"]) == 2
    assert main(["show", path, "--part", "nope"]) == 2
    lines = [json.dumps(m) for m in [
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "open", "arguments": {"path": path}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "show", "arguments": {"version": 999}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "show", "arguments": [1]}},
        {"jsonrpc": "2.0", "id": 4, "method": "ping"},
    ]]
    out = io.StringIO()
    serve(io.StringIO("\n".join(lines) + "\n"), out)
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    assert [r["id"] for r in replies] == [1, 2, 3, 4]
    assert replies[1]["result"]["isError"] and "error" in replies[2]


def test_variadic_cli_arguments_allow_interleaved_flags():
    from clefcore.interface.cli import build_parser

    parser = build_parser()
    args = parser.parse_args(["write", "a.clef", "--fill", "first", "--json", "second"])
    assert args.text == ["first", "second"] and args.fill and args.json
    assert parser.parse_args(["edit", "a.clef", "--dry-run", "first", "second"]).commands == ["first", "second"]
    assert parser.parse_args(["append", "a.clef", "11", "--from", "b2", "-"]).text == ["-"]
    assert parser.parse_args(["write", "a.clef", "--fill"]).text == []
