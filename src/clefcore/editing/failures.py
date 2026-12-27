"""The commands of a batch that failed. The ones after a mistake are tried all the same, on the score without it, so an error can be there only
because an earlier command did not run: a note for a part that was not added is no second mistake."""
from __future__ import annotations

import re
from dataclasses import dataclass

# commands that can add, take away or move parts, voices or bars, change how long bars are, or fill the clipboard: any later one can depend on them
_REACHING = re.compile(r"(add(?! note)|append|augment|bar \S+ (length|count)|change|copy|cut|delete bars|diminish|duplicate|insert|join|meter|move|paste"
                       r"|remove (instrument|meter)|repeat|replace|shift|swap|unfold|.* --shift)(?![\w-])")
_BARS = re.compile(r"(?<![\w.#-])b(\d+)(?:\.(?:\d+|end)(?:\+[\d/]+)?)?(?:-b?(\d+))?")
_TEXT = re.compile(r'"(?:\\.|[^"\\])*"')
_PART = re.compile(r"(?<![\w.-])([a-z][a-z0-9-]*)(?=/b\d|\.(?:R|L|[1-9])[1-4]?(?![\w]))")
_NAME = re.compile(r"[a-z][a-z0-9-]*")


@dataclass(frozen=True)
class Failure:
    index: int                           # of the command, from 1
    command: str
    error: str
    suggestion: str = ""
    meant: tuple[str, ...] | None = None        # for a command that does not exist: the names close to it
    may_follow: bool = False             # the error may be there only because an earlier command failed

    def reaches_far(self) -> bool:
        """Whether the command, or one that it may be meant for, could have changed the score far from the place it names."""
        verb, _, rest = _TEXT.sub('""', self.command).partition(" ")
        return any(_REACHING.match(f"{name} {rest.strip()}") for name in (verb.lower(), *(self.meant or ())))


def _bars(command: str) -> tuple[int, int] | None:
    """The first and the last bar that a command names; a line of notes goes on for as many bars as it has."""
    found = [int(x) for m in _BARS.finditer(_TEXT.sub('""', command)) for x in m.groups() if x]
    if not found:
        return None
    longer = command.strip().removesuffix("|").count("|") if _writes(command) else 0
    return min(found), max(found) + longer


def _writes(command: str) -> bool:
    return command.split(" ", 1)[0].lower() in ("write", "w")


def may_follow(failure: Failure, before: list[Failure]) -> bool:
    """Whether an error may come from the earlier ones. When it cannot be told, it may."""
    if failure.meant is not None:
        return False                                     # a command that does not exist is a mistake whatever came before
    bars = _bars(failure.command)
    parts = {x for x in _PART.findall(_TEXT.sub('""', failure.command)) if not re.fullmatch(r"b\d+", x)}
    if any(old.error == failure.error and not old.may_follow for old in before):
        return False                                     # the same mistake again, such as a bar that the score does not have
    for old in before:
        if old.reaches_far():
            return True
        if _writes(old.command) and _writes(failure.command):
            continue                                     # notes that are written do not depend on what was there
        there = _bars(old.command)
        if bars and there and bars[0] <= there[1] and there[0] <= bars[1]:
            return True
        if parts & set(_NAME.findall(_TEXT.sub('""', old.command).partition(" ")[2])):
            return True
    return False
