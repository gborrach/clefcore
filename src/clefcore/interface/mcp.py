"""MCP server over stdio: JSON-RPC 2.0, one message per line, no SDK and no
network listener. Each tool calls the same operation as the matching `clefcore` command with --json.
One project per session: `new` or `open` chooses it. Nothing is cached between calls.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any

from .. import __version__
from . import ops
from .operations import BY_TOOL, OPERATIONS, Operation, call

PROTOCOL_VERSION = "2025-06-18"
S = {"type": "string"}
I = {"type": "integer"}  # noqa: E741
B = {"type": "boolean"}
A = {"type": "array", "items": {"type": "string"}}


SCHEMA_TYPES = {"str": S, "text": S, "int": I, "bool": B, "commands": A}


def _tool(op: Operation) -> dict:
    """An MCP tool from an operation of operations.py."""
    props, required = {}, []
    for p in op.params:
        name = p.mcp or p.arg
        if name == "-":
            continue
        props[name] = {**SCHEMA_TYPES[p.kind], "description": p.description}
        if p.required:
            required.append(name)
    return {"name": op.tool_name, "description": op.tool_summary or op.summary[:1].upper() + op.summary[1:] + ".",
            "inputSchema": {"type": "object", "properties": props, "required": required,
                            "additionalProperties": False}}


TOOLS = [_tool(op) for op in OPERATIONS if op.tool_name]
_TYPES = {"string": str, "integer": int, "boolean": bool}


def _type_errors(schema: dict, arguments: dict) -> list[str]:
    errors = []
    for key, value in arguments.items():
        spec = schema["properties"].get(key)
        if spec is None:
            errors.append(f"unknown argument {key}")
        elif spec["type"] == "array":
            if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                errors.append(f"{key} must be an array of strings")
        elif spec["type"] == "integer":
            if not isinstance(value, int) or isinstance(value, bool):
                errors.append(f"{key} must be an integer")
        elif not isinstance(value, _TYPES[spec["type"]]):
            errors.append(f"{key} must be a {spec['type']}")
    for key in schema["required"]:
        if key not in arguments:
            errors.append(f"{key} is required")
    return errors


class Server:
    def __init__(self, author: str = "") -> None:
        self.project: str | None = None
        self.author = author or os.environ.get("CLEFCORE_AUTHOR", "agent:mcp")

    def _need(self) -> str:
        if not self.project:
            raise ops.ClefcoreError(2, "no project in this session; call `new` or `open` first")
        return self.project

    def call(self, name: str, a: dict) -> dict:
        op = BY_TOOL.get(name)
        if op is None:
            raise ops.ClefcoreError(2, f"unknown tool {name}")
        values = {p.arg: a[p.mcp or p.arg] for p in op.params if (p.mcp or p.arg) in a}
        path = self._need() if op.project else None
        result = call(op, path, values, self.author)
        if op.opens:
            self.project = values[op.opens]
        return result

    def handle(self, msg: dict) -> dict | None:
        method, mid = msg.get("method"), msg.get("id")
        if mid is None:
            return None  # a notification
        if method == "initialize":
            result: Any = {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}},
                           "serverInfo": {"name": "clefcore", "version": __version__},
                           "instructions": "Call guide first: with list for every tool and edit command, with topic "
                                           "for the syntax of one. One project per session: new or open."}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = msg.get("params") or {}
            name, args = params.get("name"), params.get("arguments") or {}
            if not isinstance(args, dict):
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "arguments must be an object"}}
            tool = next((t for t in TOOLS if t["name"] == name), None)
            if tool is None:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool {name}"}}
            problems = _type_errors(tool["inputSchema"], args)
            if problems:
                data, is_error = {"schema": ops.SCHEMA, "ok": False, "error": "; ".join(problems), "exit_code": 2}, True
            else:
                try:
                    data, is_error = self.call(name, args), False
                except ops.ClefcoreError as exc:
                    data, is_error = exc.to_dict(), True
                except Exception as exc:  # a server must survive a failing call
                    data, is_error = {"schema": ops.SCHEMA, "ok": False, "error": f"internal error: {exc}",
                                      "exit_code": 3}, True
            result = {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}], "isError": is_error}
        else:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unknown method {method}"}}
        return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(stdin=None, stdout=None) -> int:
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    server = Server()
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            reply: dict | None = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            reply = server.handle(msg) if isinstance(msg, dict) else {
                "jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0
