# Agents

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

How to give Clefcore to the agent that you use. The folder [`plugin`](https://github.com/gborrach/clefcore/tree/main/plugin) of the repository has the
[MCP server](MCP.md) and a short skill, which says when to use it and sends the agent to the built-in guide. Every agent gets the same tools and the same instructions.

## Before you start

The server is started by [uv](https://docs.astral.sh/uv/), which gets Python and a fixed version of Clefcore from the package index. Install uv, then run this once: it
downloads what is needed, so that the first start is not too slow for the agent.

```sh
uvx --from "clefcore[render]==0.4.0b1" clefcore --version
```

If it prints a version, the server can start. If `uvx` is not found, uv is missing or not on the PATH. Any other message says what could not be downloaded.

## Claude Code

```sh
claude plugin marketplace add gborrach/clefcore
claude plugin install clefcore@clefcore
```

## Gemini CLI

The files are in a folder of the repository, so it is copied first:

```sh
git clone --depth 1 https://github.com/gborrach/clefcore.git
gemini extensions install ./clefcore/plugin
```

## Clients of the Agent Plugins format

The folder `plugin` follows the open [Agent Plugins](https://github.com/agentplugins/agent-plugins-spec) format: `plugin.json`, `mcp.json` and `skills`. Copy the repository as above and
give the client the folder `plugin`, in the way that its documentation says.

## Any other client of MCP

Add this server where the client keeps its configuration. Its documentation says in which file, and some clients use another name for `mcpServers`:

```json
{
  "mcpServers": {
    "clefcore": {
      "command": "uvx",
      "args": ["--from", "clefcore[render]==0.4.0b1", "clefcore", "mcp"]
    }
  }
}
```

To hold the server to one folder, add `"--folder", "/path/to/scores"` at the end of `args`; this needs a version after 0.4.0b1. The server gives its instructions as it connects. If the client reads skills, copy
[`plugin/skills/clefcore`](https://github.com/gborrach/clefcore/tree/main/plugin/skills/clefcore) where it keeps them.

## Desktop applications

[One file](MCP.md#desktop-applications) installs the server without a terminal.

## Models on your computer

A model that runs on your computer works in two ways: in a client of MCP that can use it, set up as above, or in a program of your own that gives it the
[tools](Tool-calling.md). The model has to be able to call tools. No such model was tried yet.

## What was tried

<div align="center">

| Client | Version | Date | Result |
|:---|:---|:---|:---|
| Claude Code | 2.1.329 | 2026-12-26 | The files are valid. With the package of the `main` branch, the server and the skill load, and the agent does the example below |
| Gemini CLI | — | — | Not tried. The files follow its documentation |
| Agent Plugins | — | — | Not tried in a client. The files follow version 1.1.0 of the format |

</div>

The example: *import minuet.musicxml, lower bar 2 by a third and show me what changed*. If you use another client, tell us in an
[issue](https://github.com/gborrach/clefcore/issues) whether it works.

<!-- pages -->

---

← [MCP](MCP.md) · [Documentation](Home.md) · [Tool calling](Tool-calling.md) →
