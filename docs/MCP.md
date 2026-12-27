# MCP

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · **MCP**
<!-- /nav -->

Give an agent the tools to write, edit and check scores, through a local server.

[Agents](Agents.md) has the steps for the client that you use. This page describes the server.

Run `clefcore mcp` as a local stdio server. The server exchanges JSON-RPC
messages, one JSON object per line in UTF-8 on every system. Install clefcore in the environment used
by the client. Use this entry in the client configuration.

```json
{
  "mcpServers": {
    "clefcore": {
      "command": "clefcore",
      "args": ["mcp"],
      "env": {"CLEFCORE_AUTHOR": "agent:mcp"}
    }
  }
}
```

Use the absolute path to the executable if it is absent from the client's
PATH. The default author is `agent:mcp`.

`--folder` names the only folder that the server reads and writes, for a client that you do not want to let near other files:
`"args": ["mcp", "--folder", "/path/to/scores"]`. File names are then relative to it, and a name outside it is refused, also through a link. Without it the
server uses any file that you can use yourself.

A program that calls a model itself, without MCP, gets the same tools from [Python](Tool-calling.md).

## Desktop applications

A file ending in `.mcpb` installs the server in an application that supports this format, such as Claude Desktop: no Python to install and no configuration to
write. From the next version on, it is among the files of each [release](https://github.com/gborrach/clefcore/releases).

1. Download `clefcore-VERSION.mcpb` and open it, or drag it into the settings of the application.
2. Choose the folder with your scores. The server uses no other folder.
3. Ask, for example: *make a score for piano with four bars in 3/4 and write a waltz in it*.

The first start needs the network, because the application gets Python and the packages, also those that draw the pages. After that the scores stay on your
computer, except for what the application sends to its model.

## Workflow

The answer to `initialize` has `instructions`: the workflow, the bar text and the addresses in short, for the agent to read as it
connects. Whether an agent sees them depends on its client.

The tool list is short, and an agent asks for the rest when it needs it. `guide` with `topic` takes the name of a tool,
an edit command or a chapter, such as `export`, `slur` or `bar-text`, and returns its syntax, options, accepted values, defaults
and examples. It also takes a word for what is wanted, such as `staccato` or `first ending`: it returns the entry for that word, or
the few that speak of it. With `list` set to true it names every tool, edit command and chapter in one line each.
Without arguments it returns the whole guide.

`tools/list` has only the common tools: `guide`, `new`, `open`, `import`, `info`, `show`, `find`, `write`, `append`, `edit`, `check`,
`render`, `export` and `undo`, and two that call any other: `run_read` for the tools that only read and `run_write` for those that can write. `guide` finds the others by a name or a word, such as `pdf` or
`combine two scores`, and shows the call: `run_read` with `tool`: `diff` and `arguments`: `{"a": 3}`. A client that knows the name of
a tool can also call it directly. The table below has them all. `clefcore mcp --all-tools` puts every tool in the list from the start:
the client then reads about twice as much as it connects. `guide` with `list` names them all in both cases.

The guide and the errors name tools and
arguments, not command-line options.
`new`, `open` or `import` selects the project for the session. Paths refer
to the server's filesystem. Subsequent project tools use that selection.
Edits are saved to the project file. The server keeps the project in memory while the file does not change, and reads it again when
another program has changed it. Use `write` for bar text and `edit`
for an atomic list of commands. Inspect `show` and `check` afterward.

## Minimal protocol example

With clefcore installed, run the following in an empty directory. Each line
is a separate message. The project is created in the server's working directory.

```sh
clefcore mcp <<'MESSAGES'
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"example","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list"}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"new","arguments":{"path":"song.clef","bars":2,"parts":"piano"}}}
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"write","arguments":{"text":"R1 b1: C5/4","fill":true}}}
{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"show","arguments":{"bars":"b1"}}}
MESSAGES
```

## Tool hints

Each tool declares what it does through the standard annotations, which a client may use when it
asks for permission. `readOnlyHint` marks tools that write nothing, and `run_read`,
which refuses those that can write: a client can allow all of them without asking. Every tool has a `title` for people. `destructiveHint` marks tools
that can replace a file or stored data: `run_write`, which can call the others, `render`, `proof`, `export` and `align` (with `match`),
`reference`, `performance`, `tag` and `compact`. Edits are not marked because every edit is a new version that `undo`
and `restore` can take back. Every tool works on local files only. Arguments with fixed values
list them as `enum` in the schema.

## Results and errors

The tools declare no output schema: a result leaves out what is empty and turns long lists into tables, to be short for a model. A program that needs every
field finds them in [Answers](Answers.md), as Python and `--json` give them.

A failed `edit` or `write` changes nothing. Its error gives `command_index`, counted from 1, and
`command`: the one that failed, or that made the result break a rule of the score. When several commands fail, `failed` lists them all, and
`may_follow` marks an error that [may only come from an earlier one](CLI.md#mistakes-in-a-batch).

A result longer than 50,000 characters is cut after a whole line or item. The field `truncated`
then says which field was cut, how much was kept and which argument asks for less, such as `bars`.

A tool call returns text content containing a JSON object with `ok`. A field that is empty is left out: without `warnings` there
are none. In `view` and `find` a list of three items or more is a table: a line with the names of the columns, then a line for each item, with `-` for a
value that it does not have and `name=value` for what few items have. `--json` on the command line gives every field and plain lists.

Check `isError` on the tool result and `exit_code` in the error
object: [Exit codes](CLI.md#exit-codes) lists the codes. JSON-RPC errors cover malformed requests and unknown methods or
tools. The server answers a malformed message with an error and keeps
running. Tool schemas from `tools/list` specify required arguments and types.

See [CLI](CLI.md), [Commands](Commands.md) and [Bar text](Bar-text.md).

## Tool arguments

<!-- reference:start -->

<div align="center">

| Tool | Required | Optional |
|:---|:---|:---|
| `guide` | — | `topic` (string), `list` (boolean) |
| `new` | `path` (string) | `meter` (string), `key` (string), `bars` (integer), `parts` (string), `pickup` (string), `tempo` (string), `title` (string), `subtitle` (string), `composer` (string), `arranger` (string), `lyricist` (string), `poet` (string), `translator` (string), `copyright` (string) |
| `open` | `path` (string) | — |
| `import` | `source` (string), `path` (string) | `strict` (boolean), `quantize` (string) |
| `info` | — | — |
| `show` | — | `bars` (string), `part` (string), `ids` (boolean), `marks` (boolean), `version` (integer), `concert` (boolean), `long` (boolean) |
| `describe` | — | `bars` (string), `part` (string), `version` (integer), `concert` (boolean) |
| `view` | `kind` (string) | `bars` (string), `part` (string), `version` (integer), `as_written` (boolean), `without_ornaments` (boolean), `without_fermatas` (boolean), `written_pitch` (boolean) |
| `write` | `text` (string) | `fill` (boolean), `dry_run` (boolean), `message` (string), `diff` (boolean), `only_bars` (string), `only_parts` (string) |
| `append` | `lane` (string), `text` (string) | `start` (string), `bar` (string), `dry_run` (boolean), `message` (string), `diff` (boolean), `only_bars` (string), `only_parts` (string) |
| `edit` | `commands` (string[]) | `dry_run` (boolean), `message` (string), `diff` (boolean), `only_bars` (string), `only_parts` (string) |
| `unfold` | — | `dry_run` (boolean), `message` (string) |
| `performance` | — | `source` (string), `clear` (boolean) |
| `align` | — | `performance` (string), `parts` (string), `version` (integer), `match` (string), `unfold` (boolean) |
| `fit` | — | `performance` (string), `parts` (string), `version` (integer), `unfold` (boolean) |
| `reference` | — | `source` (string), `clear` (boolean) |
| `compare` | — | `reference` (string), `version` (integer), `kind` (string) |
| `compare_files` | `score` (string), `reference` (string) | `kind` (string) |
| `apply_structure` | — | `reference` (string), `dry_run` (boolean) |
| `check` | — | — |
| `repair` | — | `codes` (string), `dry_run` (boolean), `message` (string) |
| `render` | `output` (string) | `bars` (string), `parts` (string), `version` (integer), `engine` (string), `staff_size` (number) |
| `proof` | `output` (string) | `parts` (string), `version` (integer), `engine` (string), `staff_size` (number) |
| `export` | `output` (string) | `format` (string), `parts` (string), `each` (boolean), `unfold` (boolean), `as_written` (boolean), `without_ornaments` (boolean), `without_fermatas` (boolean), `bars` (string), `ties` (boolean) |
| `log` | — | `limit` (integer) |
| `diff` | `a` (integer) | `b` (integer), `kind` (string) |
| `restore` | `version` (integer or string) | — |
| `undo` | — | — |
| `redo` | — | — |
| `merge` | `base` (string), `a` (string), `b` (string) | `output` (string), `dry_run` (boolean), `strict` (boolean), `keep_signs` (boolean), `message` (string) |
| `revert` | `version` (integer) | `output` (string), `dry_run` (boolean), `message` (string) |
| `join` | `a` (string), `b` (string) | `more` (string[]), `output` (string), `dry_run` (boolean), `keep_signs` (boolean), `message` (string) |
| `overlay` | `a` (string), `b` (string) | `output` (string), `align` (string), `dry_run` (boolean), `message` (string) |
| `find` | — | `pattern` (string), `kind` (string), `value` (string), `pitch` (string), `mark` (string), `lyrics` (string), `out_of_range` (boolean), `text` (string), `bpm` (string), `tempo` (string), `range` (string) |
| `summary` | — | `part` (string) |
| `tag` | `name` (string) | `version` (integer) |
| `blame` | — | `bars` (string) |
| `compact` | — | `keep_last` (integer) |
| `instruments` | — | — |

</div>

<!-- reference:end -->

<!-- pages -->

---

← [Python API](Python-API.md) · [Documentation](Home.md) · [Agents](Agents.md) →
