# Tool calling

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

A program that calls a model through its API gives it functions to use. `Tools` has them ready: the names, descriptions and arguments of the
[MCP server](MCP.md), and the code that runs each call. It does not depend on a model, a service or another library.

```python
from pathlib import Path
from clefcore import Tools

Path("scores").mkdir(exist_ok=True)
tools = Tools("scores")                                  # the only folder that a call can read and write
functions = tools.definitions("openai")                  # what the request to the model has as its tools
text, failed = tools.call("new", {"path": "song.clef", "bars": 2, "parts": "violin"})
text, failed = tools.call("edit", '{"commands": ["dynn b1.1 p"]}')
print(failed, text)                                      # the error says: did you mean dyn
```

- `definitions(form)` lists the tools in the form that the API expects: the common ones and two that call the others, as the
  [MCP server](MCP.md#workflow) lists them. `Tools("scores", all_tools=True)` has them all in the list.
- `call(name, arguments)` runs a call and returns the text for the model and whether it is an error. The arguments can be an object or its JSON text, as the
  API gives them. A mistake of the model is an answer too, with what to correct, and not an exception.
- `instructions` is the workflow and the syntax in short, for the system prompt.

Use one `Tools` for each conversation: it remembers which project is open.

## Forms

<div align="center">

| Form | For | Each tool |
|:---|:---|:---|
| `schema` | Any other API | `name`, `description` and `parameters`, a JSON Schema |
| `openai` | Chat Completions, which many local servers accept too | `type` and `function`, which holds the three fields and `strict` |
| `openai-responses` | The Responses API | `type`, the three fields and `strict` |
| `anthropic` | The Messages API | `name`, `description` and `input_schema` |
| `mcp` | A server of your own | as `tools/list` gives them |

</div>

`strict` is false, because most arguments can be left out.

## A complete program

It asks a model for an edit and runs the calls until the model has no more. The address is the one of a server on this computer that accepts Chat
Completions: change it, and the name of the model, to yours.

```python
# ask.py
import json
import urllib.request

from clefcore import Tools

URL, MODEL = "http://localhost:8080/v1/chat/completions", "my-model"


def ask(messages: list, functions: list) -> dict:
    body = json.dumps({"model": MODEL, "messages": messages, "tools": functions}).encode()
    request = urllib.request.Request(URL, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request) as reply:
        return json.load(reply)["choices"][0]["message"]


tools = Tools("scores")
messages = [{"role": "system", "content": tools.instructions},
            {"role": "user", "content": "Open song.clef and make its first note piano."}]
for _ in range(20):                                      # a model that goes round in circles stops here
    message = ask(messages, tools.definitions("openai"))
    messages.append(message)
    if not message.get("tool_calls"):
        print(message["content"])
        break
    for call in message["tool_calls"]:
        text, failed = tools.call(call["function"]["name"], call["function"]["arguments"])
        messages.append({"role": "tool", "tool_call_id": call["id"], "content": text})
```

The other APIs give back `text` in their own way. With the Responses API it is the `output` of a `function_call_output`. With the Messages API it is the
`content` of a `tool_result`, and `failed` is its `is_error`.

## Which files a model can use

The program chooses the folder, and no call can leave it: not with a full path, with `..` or through a link that is in the folder. File names are relative
to it, also in the answers. `Tools("scores", project="song.clef")` opens a project before the first call.

A project that you give as a `Project` can be outside the folder, because the program chose it and not the model: the calls then edit that file too.

Without a folder, no call can read or write any file but the project that you give, which can be [in memory](Python-API.md#in-memory):

```python
from clefcore import Project, Tools

song = Project.new(bars=2, parts="violin")
tools = Tools(project=song)
tools.call("write", {"text": "11 b1: C5/4 D5 E5 F5"})
print(song.show()["text"])
```

The tools run in your program. Clefcore sends nothing to a service: what the model reads is what your program sends to it.

<!-- pages -->

---

← [Agents](Agents.md) · [Documentation](Home.md) · [Answers](Answers.md) →
