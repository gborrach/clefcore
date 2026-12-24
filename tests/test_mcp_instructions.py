"""What an agent reads as it connects: short enough for every client, and true."""
import json
import re

from clefcore.interface.mcp import INSTRUCTIONS, TOOLS, Server


def test_the_instructions_come_with_the_connection():
    answer = Server(author="agent:test").handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert answer["result"]["instructions"] == INSTRUCTIONS and len(INSTRUCTIONS) < 2000


def test_what_they_say_to_look_up_is_found():
    look_up = INSTRUCTIONS.partition("Look up")[2].partition("Workflow")[0]
    words = re.search(r"such as (.+?)\. It answers", look_up)[1]
    for word in re.findall(r'"([^"]+)"|(\w+)', words.replace(" or ", " ")):
        assert Server().call("guide", {"topic": word[0] or word[1]})["text"], word


def test_the_tool_list_is_short_and_the_guide_has_the_rest():
    assert len(json.dumps(TOOLS, ensure_ascii=False)) < 26_000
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
