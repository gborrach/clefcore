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
