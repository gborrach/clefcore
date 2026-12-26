"""The MCP server as a client sees it: a process that exchanges bytes."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from clefcore import Project
from clefcore.interface import mcp

PING = {"jsonrpc": "2.0", "id": 99, "method": "ping"}
PONG = {"jsonrpc": "2.0", "id": 99, "result": {}}


def tool(mid, name, **arguments):
    return {"jsonrpc": "2.0", "id": mid, "method": "tools/call", "params": {"name": name, "arguments": arguments}}


def session(cwd, *messages, **env):
    lines = [m if isinstance(m, bytes) else json.dumps(m, ensure_ascii=False).encode("utf-8") for m in messages]
    import clefcore
    source = os.path.dirname(os.path.dirname(os.path.abspath(clefcore.__file__)))
    run = subprocess.run([sys.executable, "-m", "clefcore", "mcp"], input=b"\n".join(lines) + b"\n", cwd=cwd,
                         capture_output=True, timeout=60, env={**os.environ, "PYTHONPATH": source, **env})
    assert run.returncode == 0, run.stderr.decode("utf-8", "replace")
    return [json.loads(line) for line in run.stdout.decode("utf-8").splitlines()]


def body(reply):
    return json.loads(reply["result"]["content"][0]["text"])


def test_malformed_messages_are_answered_and_the_server_goes_on(tmp_path):
    bad = [
        (b"not json", -32700), (b"[" * 200_000, -32700), (b'{"id":1,"method":"\xff"}', -32700),
        (b'{"id":1,"method":"\\ud800"}', -32700), (b"[]", -32600), (b"3", -32600),
        ({"id": 1}, -32600), ({"id": 1, "method": 5}, -32600), ({"id": 1, "method": "nope"}, -32601),
        ({"id": 1, "method": "tools/call"}, -32602), ({"id": 1, "method": "tools/call", "params": ["x"]}, -32602),
        ({"id": 1, "method": "tools/call", "params": {"name": {}}}, -32602),
        ({"id": 1, "method": "tools/call", "params": {"name": "guide", "arguments": []}}, -32602),
    ]
    replies = session(tmp_path, *(m for m, _ in bad), {"id": 7, "result": {}}, {"method": "notifications/x"}, PING)
    assert [r["error"]["code"] for r in replies[:-1]] == [code for _, code in bad]
    assert replies[-1] == PONG


def test_a_failure_inside_the_server_is_an_error_reply(monkeypatch):
    monkeypatch.setattr(mcp.Server, "handle", lambda self, msg: 1 / 0)
    assert mcp._answer(mcp.Server(), json.dumps(PING))["error"]["code"] == -32603


@pytest.mark.parametrize("encoding", ["cp1252", "ascii", "utf-8"])
def test_text_is_utf8_whatever_the_locale(tmp_path, encoding):
    title = "Übung in B♭ – Dvořák 練習曲"
    replies = session(tmp_path, tool(1, "new", path="a.clef", bars=1, title=title), tool(2, "info"), PING,
                      PYTHONIOENCODING=encoding, PYTHONUTF8="0")
    assert body(replies[1])["meta"]["title"] == title and replies[-1] == PONG
    assert Project.open(str(tmp_path / "a.clef")).info()["meta"]["title"] == title


def test_what_a_library_prints_stays_out_of_the_protocol(tmp_path):
    code = ("import os; from clefcore.interface import mcp; f = mcp.Server.handle\n"
            "def noisy(self, msg):\n    print('noise'); os.write(1, b'more noise'); return f(self, msg)\n"
            "mcp.Server.handle = noisy; mcp.serve(); print('after')")
    import clefcore
    source = os.path.dirname(os.path.dirname(os.path.abspath(clefcore.__file__)))
    run = subprocess.run([sys.executable, "-c", code], input=json.dumps(PING).encode() + b"\n", cwd=tmp_path,
                         capture_output=True, timeout=60, env={**os.environ, "PYTHONPATH": source})
    lines = run.stdout.decode().splitlines()
    assert json.loads(lines[0]) == PONG and lines[1:] == ["after"]
    assert b"more noise" in run.stderr and b"noise" in run.stderr


# ---- what a client is told -------------------------------------------------------------------

def _files(path):
    return {p.name: p.read_bytes() for p in path.iterdir()}


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    server = mcp.Server()
    server.call("new", {"path": "a.clef", "parts": "violin", "bars": 2})
    server.call("write", {"text": "b1 | 11: 1 C5 1/2; 3 D5 1/2"})
    return server


def ask(server, name, **arguments):
    reply = server.handle(tool(1, name, **arguments))["result"]
    return json.loads(reply["content"][0]["text"]), reply["isError"]


def test_descriptions_speak_of_tools_and_arguments():
    text = json.dumps(mcp.TOOLS)
    for word in ("clefcore ", "--", "standard input"):
        assert word not in text


@pytest.mark.parametrize("name, arguments, words", [
    ("write", {"text": "b1 | 11: 1 C5 1/4"}, "`fill`"),
    ("edit", {"commands": ["slurr b1.1 b1.3"]}, "`guide` with `topic`: slur"),
    ("compare", {}, "the `reference` tool"), ("open", {"path": "none.clef"}, "the `new` tool"),
    ("merge", {"base": "a.clef", "a": "a.clef", "b": "a.clef"}, "`output`: merged.clef"),
])
def test_errors_speak_of_tools_and_arguments(server, name, arguments, words):
    data, failed = ask(server, name, **arguments)
    said = data["error"] + data.get("suggestion", "")
    assert failed and words in said and "`clefcore" not in said and " --" not in said


def test_an_unknown_topic_gives_the_next_call(server):
    data, failed = ask(server, "guide", topic="slurr")
    assert failed and data["query"] == {"tool": "guide", "arguments": {"topic": "slur"}}
    assert not ask(server, data["query"]["tool"], **data["query"]["arguments"])[1]


def test_fixed_values_are_in_the_schema_and_checked(server):
    schemas = {t["name"]: t["inputSchema"]["properties"] for t in mcp.TOOLS}
    assert schemas["overlay"]["align"]["enum"] == ["downbeat", "bar"] and "mxl" in schemas["export"]["format"]["enum"]
    data, failed = ask(server, "export", output="x.bin", format="doc")
    assert failed and "format must be one of: musicxml" in data["error"]


@pytest.mark.parametrize("version", [1, "1", "first"])
def test_restore_takes_a_number_or_a_tag(server, version):
    server.call("tag", {"name": "first", "version": 1})
    assert ask(server, "restore", version=version)[0]["restored"] == 1
    assert ask(server, "restore", version=True)[1]


def test_read_only_tools_write_nothing(server, tmp_path):
    from clefcore.interface.operations import BY_TOOL
    ops_with = {"diff": {"a": 0}, "open": {"path": "a.clef"}, "compare": {"reference": "a.clef"}, "compare_files": {"score": "a.clef", "reference": "a.clef"}, "find": {"pitch": "C5"},
                "view": {"kind": "notation,graphics,playback"}}
    before = _files(tmp_path)
    for t in mcp.TOOLS:
        hints = t["annotations"]
        assert not (hints["readOnlyHint"] and hints["destructiveHint"])
        if hints["readOnlyHint"] and t["name"] != "fit":            # fit needs a performance and an extra
            data, failed = ask(server, t["name"], **ops_with.get(t["name"], {}))
            assert not failed, (t["name"], data)
        assert BY_TOOL[t["name"]].effect in ("reads", "adds", "replaces")
    assert _files(tmp_path) == before


def test_long_results_are_cut_at_a_line_and_say_so(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    server = mcp.Server()
    server.call("new", {"path": "long.clef", "parts": "violin", "bars": 6000})
    server.call("write", {"text": "\n".join(f"b{n} | 11: " + "; ".join(f"{k} C5 1/4" for k in range(1, 5))
                                              for n in range(1, 6001))})
    for name, arguments, field in (("show", {}, "text"), ("describe", {}, "text"), ("blame", {}, "bars"),
                                   ("find", {"pitch": "C5"}, "found")):
        reply = server.handle(tool(1, name, **arguments))["result"]["content"][0]["text"]
        data = json.loads(reply)
        (cut,) = data["truncated"]["fields"]
        assert len(reply) <= 50_000 and cut["field"] == field and 0 < cut["kept"] < cut["of"]
        assert list(data)[:2] == ["ok", "truncated"]
    lines = json.loads(server.handle(tool(1, "show"))["result"]["content"][0]["text"])["text"].splitlines()
    assert lines[-1].endswith("C5/4 C5 C5 C5")
    assert "truncated" not in ask(server, "show", bars="b1-b400")[0]


def test_tool_examples_are_valid_calls():
    from clefcore.interface.mcp_text import _as_call
    from clefcore.interface.operations import OPERATIONS
    schemas = {t["name"]: t["inputSchema"] for t in mcp.TOOLS}
    for op in OPERATIONS:
        for line in op.examples if op.tool_name else ():
            arguments = _as_call(op, line)
            if arguments is not None:
                assert mcp._type_errors(schemas[op.tool_name], arguments) == [], line
