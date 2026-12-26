---
name: clefcore
description: Write, edit, check and convert music scores with the clefcore tools. Use it for sheet music, MusicXML (.musicxml, .mxl), MIDI and .clef files, and when someone asks to compose, transpose, correct, compare, print or play a score.
license: MIT
---

# Clefcore

Clefcore keeps a score in a project file (.clef) with its history, and its tools read and change it. Prefer them to editing MusicXML as text: they check every
change, refuse one that breaks the score, and can take it back.

1. `open` a project, or make one with `new`, or with `import` from MusicXML or MIDI. `info` gives the parts and their ids.
2. Before you write something for the first time, look it up: `guide` with a word as `topic`, such as slur, triplet or "first ending", gives the syntax with
   examples. Do not guess it.
3. `write` replaces bars and `edit` changes the rest. A call is applied whole or not at all, and an error says what to correct.
4. Read the result with `show`, and `diff` for what changed. Then run `check`.
5. `export` writes MusicXML or MIDI, and `render` draws the page. Give the person the file and say in words what changed, with the numbers of the bars.

## When the tools are missing

The server did not start. It needs `uv`, which gets Clefcore and Python. Run this in a terminal and tell the person what it says:

```sh
uvx --from "clefcore[render]==0.4.0b1" clefcore --version
```

- It prints a version: the server can start. Restart the client, since the first start may have been too slow.
- `uvx` is not found: `uv` is missing. The person can install it from https://docs.astral.sh/uv/ and then restart the client.
- Anything else: it says what could not be downloaded. Without a network the first start fails.
