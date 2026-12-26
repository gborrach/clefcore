"""What an agent reads as it connects: short enough for every client, and true."""
import json
import re
import subprocess
import sys

from clefcore.interface.mcp import FINDS_TOOLS, INSTRUCTIONS, SHOWN, TOOLS, Server
from clefcore.interface.operations import BY_TOOL, LISTED


def test_the_instructions_come_with_the_connection():
    answer = Server(author="agent:test").handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert answer["result"]["instructions"] == INSTRUCTIONS and len(INSTRUCTIONS) < 2000


def test_what_they_say_to_look_up_is_found():
    look_up = INSTRUCTIONS.partition("Look up")[2].partition("Workflow")[0]
    words = re.search(r"such as (.+?)\. It answers", look_up)[1]
    for word in re.findall(r'"([^"]+)"|(\w+)', words.replace(" or ", " ")):
        assert Server().call("guide", {"topic": word[0] or word[1]})["text"], word


def _call(server, name, arguments):
    answer = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})["result"]
    return json.loads(answer["content"][0]["text"])


def test_the_tools_that_are_not_listed_are_found_and_called(tmp_path):
    server = Server(author="agent:test")
    shown = {t["name"] for t in server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]}
    others = {t["name"] for t in TOOLS} - shown
    assert shown == {*LISTED, "run_read", "run_write"} and len(others) > 20
    listing = server.call("guide", {"list": True})["text"]
    for name in others:                                          # each is named in the list, and its page says how to call it
        way = "run_read" if BY_TOOL[name].effect == "reads" else "run_write"
        assert f"- {name}: " in listing.partition(f"called with `{way}`")[2].partition("More tools")[0]
        assert f"called with `{way}`" in server.call("guide", {"topic": name})["text"]
    _call(server, "new", {"path": str(tmp_path / "a.clef"), "bars": 2})
    _call(server, "write", {"text": "R1 b1: C5/1"})
    through = _call(server, "run_read", {"tool": "diff", "arguments": {"a": 0}})
    assert through["ok"] and through == _call(server, "diff", {"a": 0})        # a client that knows the name can call it directly
    assert _call(server, "run_read", {"tool": "summary"})["ok"] and _call(server, "run_write", {"tool": "tag", "arguments": {"name": "x"}})["ok"]


def test_every_tool_is_listed_on_request():
    server = Server(all_tools=True)

    def ask(method):
        return server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": {}})["result"]
    assert ask("tools/list")["tools"] == TOOLS
    texts = [ask("initialize")["instructions"], server.call("guide", {"list": True})["text"], server.call("guide", {"topic": "diff"})["text"],
             _call(server, "guide", {"topic": "history"})["text"]]
    assert not any("`run_" in text for text in texts) and FINDS_TOOLS in INSTRUCTIONS
    assert all(f"- {t['name']}: " in texts[1] for t in TOOLS)


def test_the_server_command_has_the_option():
    lines = '{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n'
    counts = [len(json.loads(subprocess.run([sys.executable, "-m", "clefcore", "mcp", *option], input=lines, capture_output=True, encoding="utf-8", check=True).stdout)["result"]["tools"])
              for option in ([], ["--all-tools"])]
    assert counts == [len(LISTED) + 2, len(TOOLS)]


def test_a_wrong_call_through_run_is_explained(tmp_path):
    server = Server(author="agent:test")
    for arguments, says in (({"tool": "photograph"}, "no tool is called photograph"), ({}, "tool is required: "), ({"tool": "run_read"}, "no tool is called run_read"),
                            ({"tool": "diff", "arguments": {"c": 1}}, "the arguments are a, b"), ({"tool": "diff", "arguments": "a"}, "arguments must be an object"),
                            ({"tool": "log"}, "no project")):
        answer = _call(server, "run_read", arguments)
        assert not answer["ok"] and says in answer["error"]


def test_each_of_the_two_refuses_the_tools_of_the_other(tmp_path):
    """A client may allow every call of `run_read` without asking, so nothing that can write goes through it."""
    server = Server(author="agent:test")
    _call(server, "new", {"path": str(tmp_path / "a.clef"), "bars": 2})
    hints = {t["name"]: t["annotations"] for t in SHOWN}
    assert hints["run_read"]["readOnlyHint"] and hints["run_write"]["destructiveHint"] and not hints["run_write"]["readOnlyHint"]
    before = (tmp_path / "a.clef").read_bytes()
    for name, op in BY_TOOL.items():
        right, wrong = ("run_read", "run_write") if op.effect == "reads" else ("run_write", "run_read")
        answer = _call(server, wrong, {"tool": name})
        assert not answer["ok"] and answer["error"].startswith(f"{name} ") and f"call it with `{right}`" in answer["error"]
    assert (tmp_path / "a.clef").read_bytes() == before


def test_the_tool_that_they_replace_is_explained():
    answer = Server().handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "run", "arguments": {"tool": "diff"}}})
    assert "run_read" in answer["error"]["message"] and "run_write" in answer["error"]["message"]


def test_every_tool_has_a_title_of_its_own():
    titles = [t["title"] for t in (*TOOLS, *SHOWN[-2:])]
    assert all(titles) and len(set(titles)) == len(titles) and max(map(len, titles)) <= 40


def test_the_tool_list_is_short_and_the_guide_has_the_rest():
    assert len(json.dumps(SHOWN, ensure_ascii=False, separators=(",", ":"))) < 12_800        # as it is sent
    engine = next(t for t in TOOLS if t["name"] == "render")["inputSchema"]["properties"]["engine"]
    assert "[render] extra" not in engine["description"] and engine["enum"] == ["verovio", "musescore"]
    assert "[render] extra" in Server().call("guide", {"topic": "render"})["text"]


def test_the_tools_they_name_exist():
    steps = INSTRUCTIONS.partition("Workflow")[2].partition("Bar text")[0]
    named = set(re.findall(r"`([a-z]+)`", steps))
    assert len(named) >= 10 and named <= {t["name"] for t in TOOLS}


def test_the_examples_work(tmp_path):
    server = Server(author="agent:test")

    def call(name, **arguments):
        answer = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        assert not answer["result"].get("isError"), answer
        return json.loads(answer["result"]["content"][0]["text"])
    call("new", path=str(tmp_path / "a.clef"), parts="piano", bars=2)
    call("write", text=re.search(r"`(R1 b1:[^`]+)`", INSTRUCTIONS)[1])
    commands = re.findall(r"`([^`]+)`", INSTRUCTIONS.partition("Commands, for `edit`:")[2].partition("\n")[0])
    assert len(commands) == 4
    call("edit", commands=commands)
    assert call("check")["ok"]


def test_a_missing_argument_is_answered_with_what_it_takes():
    from clefcore.interface.mcp import Server
    reply = Server().handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "run_read", "arguments": {"tool": "view", "arguments": {}}}})
    assert "kind is required: notation, graphics or playback" in reply["result"]["content"][0]["text"]
