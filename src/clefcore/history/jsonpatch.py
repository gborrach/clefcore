"""Minimal RFC 6902 JSON Patch (add, remove, replace) with RFC 6901 pointers.

``make_patch(a, b)`` returns operations that turn ``a`` into ``b``; lists are compared with a
sequence matcher on canonical element text, so inserting or deleting one beat in a long list
gives one operation rather than a cascade of replacements. ``apply_patch`` never mutates its
input and validates every operation.
"""
from __future__ import annotations

import copy
import json
from typing import Any


class PatchError(ValueError):
    pass


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _escape(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


def _unescape(token: str) -> str:
    return token.replace("~1", "/").replace("~0", "~")


def make_patch(a: Any, b: Any, path: str = "") -> list[dict]:
    if a is b:                       # shared parts of two documents (model.document) are unchanged
        return []
    if type(a) is not type(b) or not isinstance(a, (dict, list)):
        return [] if a == b and type(a) is type(b) else [{"op": "replace", "path": path, "value": b}]
    if isinstance(a, dict):
        ops: list[dict] = []
        for key in sorted(a.keys() - b.keys()):
            ops.append({"op": "remove", "path": f"{path}/{_escape(key)}"})
        for key in sorted(b.keys() - a.keys()):
            ops.append({"op": "add", "path": f"{path}/{_escape(key)}", "value": b[key]})
        for key in sorted(a.keys() & b.keys()):
            ops += make_patch(a[key], b[key], f"{path}/{_escape(key)}")
        return ops
    if len(a) == len(b):
        ops = []
        for i, (x, y) in enumerate(zip(a, b)):
            ops += make_patch(x, y, f"{path}/{i}")
        if len(ops) <= max(1, len(a) // 2):
            return ops
    # the common head and tail need no diff (shared or equal items); only the middle is matched
    head = 0
    while head < len(a) and head < len(b) and (a[head] is b[head] or a[head] == b[head]):
        head += 1
    tail = 0
    while tail < len(a) - head and tail < len(b) - head and (a[-1 - tail] is b[-1 - tail]
                                                             or a[-1 - tail] == b[-1 - tail]):
        tail += 1
    sa = [_canon(x) for x in a[head:len(a) - tail]]
    sb = [_canon(y) for y in b[head:len(b) - tail]]
    ops = []
    # walk the opcodes from the end so that earlier indices stay valid while applying
    import difflib                       # only a change to a list needs it
    for tag, i1, i2, j1, j2 in reversed(difflib.SequenceMatcher(None, sa, sb, autojunk=False).get_opcodes()):
        if tag == "equal":
            continue
        i1, i2, j1, j2 = i1 + head, i2 + head, j1 + head, j2 + head
        if tag == "replace" and i2 - i1 == j2 - j1:
            for k in range(i2 - i1):
                ops += make_patch(a[i1 + k], b[j1 + k], f"{path}/{i1 + k}")
            continue
        for i in range(i2 - 1, i1 - 1, -1):
            ops.append({"op": "remove", "path": f"{path}/{i}"})
        for k in range(j2 - j1):
            ops.append({"op": "add", "path": f"{path}/{i1 + k}", "value": b[j1 + k]})
    return ops


def _parent(doc: Any, path: str) -> tuple[Any, str]:
    if not path.startswith("/"):
        raise PatchError(f"invalid pointer {path!r}")
    tokens = [_unescape(t) for t in path[1:].split("/")]
    node = doc
    for t in tokens[:-1]:
        node = _child(node, t, path)
    return node, tokens[-1]


def _index(node: list, token: str, path: str, allow_end: bool = False) -> int:
    if token == "-" and allow_end:
        return len(node)
    if not token.isdigit() or (token != "0" and token.startswith("0")):
        raise PatchError(f"invalid list index in {path!r}")
    i = int(token)
    if i > len(node) or (i == len(node) and not allow_end):
        raise PatchError(f"index out of range in {path!r}")
    return i


def _child(node: Any, token: str, path: str) -> Any:
    if isinstance(node, dict):
        if token not in node:
            raise PatchError(f"missing member in {path!r}")
        return node[token]
    if isinstance(node, list):
        return node[_index(node, token, path)]
    raise PatchError(f"cannot descend into a scalar at {path!r}")


def apply_patch(doc: Any, ops: list[dict]) -> Any:
    return apply_patches(doc, [ops])


def apply_patches(doc: Any, patches: list[list[dict]]) -> Any:
    """Apply patches in order to one copy of the document (the document is not changed)."""
    doc = copy.deepcopy(doc)
    for ops in patches:
        doc = _apply(doc, ops)
    return doc


def _apply(doc: Any, ops: list[dict]) -> Any:
    """Apply one patch in place (a patch on the whole document returns a new one)."""
    if not isinstance(ops, list):
        raise PatchError("a patch is a list of operations")
    for op in ops:
        if not isinstance(op, dict) or op.get("op") not in ("add", "remove", "replace") or "path" not in op:
            raise PatchError(f"unsupported operation {op!r:.80}")
        kind, path = op["op"], op["path"]
        if kind != "remove" and "value" not in op:
            raise PatchError(f"{kind} without value at {path!r}")
        if path == "":
            if kind == "remove":
                raise PatchError("cannot remove the document")
            doc = copy.deepcopy(op["value"])
            continue
        parent, token = _parent(doc, path)
        if isinstance(parent, dict):
            if kind == "add":
                parent[token] = copy.deepcopy(op["value"])
            elif token not in parent:
                raise PatchError(f"missing member in {path!r}")
            elif kind == "remove":
                del parent[token]
            else:
                parent[token] = copy.deepcopy(op["value"])
        elif isinstance(parent, list):
            if kind == "add":
                parent.insert(_index(parent, token, path, allow_end=True), copy.deepcopy(op["value"]))
            elif kind == "remove":
                del parent[_index(parent, token, path)]
            else:
                parent[_index(parent, token, path)] = copy.deepcopy(op["value"])
        else:
            raise PatchError(f"cannot apply {kind} under a scalar at {path!r}")
    return doc
