"""The tools for a program that calls a model itself, without MCP: the same names, descriptions and answers as the MCP server.

    from clefcore import Tools

    tools = Tools("scores")                                     # the only folder that is read and written
    functions = tools.definitions("openai")                     # for the request to the model
    text, failed = tools.call("open", {"path": "song.clef"})    # for each call that the model asks for
"""
from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, Any, NamedTuple

from . import ops
from .mcp import SHOWN, TOOLS, NotCalled, Server, instructions
from .operations import BY_TOOL

if TYPE_CHECKING:
    from .api import Project

FORMS = {
    "schema": lambda t: {"name": t["name"], "description": t["description"], "parameters": t["inputSchema"]},
    # strict is written out: when it is missing, the Responses API can make every argument required
    "openai": lambda t: {"type": "function", "function": {**FORMS["schema"](t), "strict": False}},
    "openai-responses": lambda t: {"type": "function", **FORMS["schema"](t), "strict": False},
    "anthropic": lambda t: {"name": t["name"], "description": t["description"], "input_schema": t["inputSchema"]},
    "mcp": lambda t: t,
}


class ToolAnswer(NamedTuple):
    text: str                                                    # JSON, as the MCP server gives it
    is_error: bool


class Tools:
    """The tools for one conversation with a model. A call cannot reach a file outside `folder`; without a folder it reaches no file
    but `project`, on which the tools work. A project that the program gives as a `Project` can be anywhere, or in memory: the program chose it. Use one for each conversation: it remembers which project is open."""

    def __init__(self, folder: str | os.PathLike[str] | None = None, *, project: Project | str | os.PathLike[str] | None = None,
                 all_tools: bool = False, author: str = "agent") -> None:
        if folder is None and project is None:
            raise ops.ClefcoreError(2, "give the folder with the scores, or a project, or both")
        only = ops.Folder(None) if folder is None else ops.folder(folder)
        self._server = Server(author, all_tools, only)
        if project is not None:
            path = getattr(project, "path", None)                # of a Project, which can be anywhere: the program chose it
            path = path or (ops.place(project) if folder is None else ops.places(only, {"path": str(project)})["path"])
            ops.info(path)                                       # a project that cannot be read is refused here
            self._server.project = path
        self._opened = project is not None
        self._folder = only

    @property
    def instructions(self) -> str:
        """The workflow and the syntax in short, for the system prompt."""
        return instructions(self._server.all_tools, self._folder, self._opened)

    def definitions(self, form: str = "schema") -> list[dict[str, Any]]:
        """The tools to offer to a model: the common ones and two that call the others, or every one with `all_tools`. The forms are
        `schema` (a name, a description and a JSON Schema), `openai` (Chat Completions, which local servers accept too),
        `openai-responses`, `anthropic` and `mcp`."""
        if form not in FORMS:
            raise ops.ClefcoreError(2, f"unknown form {form!r}; choose from: {', '.join(FORMS)}")
        tools = TOOLS if self._server.all_tools else SHOWN
        if self._folder.root is None:                            # a tool that always needs a file has no use
            tools = [t for t in tools if t["name"] not in BY_TOOL or not any(p.file and p.required for p in BY_TOOL[t["name"]].params)]
        return json.loads(json.dumps([FORMS[form](t) for t in tools]))       # a copy: the caller may change it

    def call(self, name: str, arguments: dict[str, Any] | str | None = None) -> ToolAnswer:
        """Run a call that a model asked for. The arguments are an object or its JSON text, as the model gave them. A mistake is an answer
        too, for the model to correct, and never an exception."""
        try:
            given = json.loads(arguments or "{}") if isinstance(arguments, (str, type(None))) else arguments
        except ValueError as exc:
            return _refused(f"the arguments of {name} are not valid JSON: {exc}")
        if not isinstance(given, dict):
            return _refused(f"the arguments of {name} must be an object")
        try:
            return ToolAnswer(*self._server.answer(name, given))
        except NotCalled as exc:
            return _refused(str(exc))


def _refused(message: str) -> ToolAnswer:
    return ToolAnswer(json.dumps(ops.ClefcoreError(2, message).to_dict(), ensure_ascii=False, separators=(",", ":")), True)
