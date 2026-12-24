"""The compact forms: bar text with a line for each voice, and commands that name their voice once.

    violin.11 b5: C5/4(stacc) D5/8 E5 r/4 [4] F5 | G5/1

A length follows its note without its `1`, and holds until the next one in the bar. Notes follow each other, so a beat is written,
in brackets, only after a gap. `show` prints this form, and `write` and `append` read it and the long one of cleftext.py.
"""
from __future__ import annotations

import re
from fractions import Fraction as Q
from itertools import groupby

from ..score.model import Event, Score
from ..score.pitch import MusicError
from ..score.text import GRACE_PREFIX, bar_shift, format_beat, format_whole, fraction
from .cleftext import Item, Lane, _BEAT, _PITCHES, event_text, lane_events, lane_text, parse_item, parse_lane, split_items

BARS = 8                                         # in one line, so that the voices of a passage stay near each other
_LINE = re.compile(r"^((?:[a-z][a-z0-9-]*\.)?(?:R|L|[1-9])[1-4])\s+b(\d+)\s*:(.*)$")
TRIPLET = "; a triplet eighth is `/12`, a triplet quarter `/6`"
_ITEM = re.compile(r"^([^()\[\]]*?)(/\d+\.*|\*[^()\[\]]+)?(?:\(([^()]*)\))?$")
_PREFIX = re.compile(r"^((?:[a-z][a-z0-9-]*(?:\.(?:R|L|[1-9])[1-4]?)?)|(?:R|L|[1-9])[1-4]?):\s+(.*)$")
_WORD = re.compile(r'"(?:\\.|[^"\\])*"|[^\s"]+')


# ---- bar text ---------------------------------------------------------------------------------

def _length(text: str) -> str:
    """A length after its note: '1/4.' -> '/4.', '1' -> '/1', '3/20' -> '*3/20'."""
    if text.startswith("1/"):
        return text[1:]
    return "/" + text if text.rstrip(".") == "1" else "*" + text


def _bar(score: Score, index: int, events: list[Event], ids: bool, keyboard: bool) -> str:
    bar, out, last = score.bars[index], [], ""
    at = note = bar.start                        # where the next note goes, and where the last one is
    for e in events:
        if e.onset != (note if e.grace == "after" else at):
            out.append(f"[{format_beat(score, index, e.onset - bar.start)}]")
            at = e.onset
        content, length, marks = event_text(score, e, ids, keyboard)
        if e.grace:
            text = content + ("" if length == "1/8" else _length(length))
        elif e.whole_bar and e.duration == bar.length:
            text = content
        else:
            text, last = content + ("" if length == last else _length(length)), length
        out.append(text + (f"({','.join(marks)})" if marks else ""))
        if not e.grace:
            at, note = e.end, e.onset
    return " ".join(out)


def show_compact(score: Score, first: int | None = None, last: int | None = None, part: str | None = None, ids: bool = False,
                 concert: bool = False) -> str:
    """Bars as compact text: for each group of bars, a line for each voice that has something there."""
    chosen = [i for i, b in enumerate(score.bars) if (first is None or b.number >= first) and (last is None or b.number <= last)]
    lines = []
    for start in range(0, len(chosen), BARS):
        group = chosen[start:start + BARS]
        for p in score.parts:
            if part and p.id != part:
                continue
            lanes: dict[tuple[int, int], dict[int, str]] = {}
            for index in group:
                for lane, events in lane_events(score, p, index, concert):
                    lanes.setdefault(lane, {})[index] = _bar(score, index, events, ids, p.keyboard)
            for lane, bars in sorted(lanes.items()):
                text = " | ".join(bars.get(i, "-") for i in range(min(bars), max(bars) + 1))
                lines.append(f"{lane_text(score, p.id, *lane)} b{score.bars[min(bars)].number}: {text}")
    return "\n".join(lines)


def bar_voices(score: Score) -> dict[tuple[int, str, int, int], str]:
    """The compact text of each voice in each bar, by (number of the bar, part, staff, voice)."""
    return {(b.number, p.id, *lane): _bar(score, i, events, False, p.keyboard)
            for i, b in enumerate(score.bars) for p in score.parts for lane, events in lane_events(score, p, i)}


def is_compact(text: str) -> bool:
    return bool(_LINE.match(text.strip()))


def _items(text: str) -> list[tuple[str, Item | None]]:
    """The items of compact text; a beat in brackets comes as (beat, None)."""
    out, length = [], ""
    if word := next((w for w in text.split() if w[0].isdigit()), ""):
        raise MusicError(f"{word!r} stands alone: a length follows its note without a space, as in `C5/4`, and a beat is in brackets, as in `[3] C5/4`{TRIPLET}")
    for word in text.split():
        if word[0] == "[" and word[-1] == "]":
            out.append((word[1:-1], None))
            continue
        m = _ITEM.match(word)
        if not m or not m[1]:
            raise MusicError(f"bad item {word!r}: use notes, a length and marks without spaces, e.g. `C5/4`, `D4+F4/8.` or `C5/4(stacc,acc)`{TRIPLET}")
        content, given, marks = m[1], m[2] or "", (m[3] or "").replace(",", " ")
        value = "" if not given else given[1:] if given[0] == "*" else "1" + (given[2:] if given.rstrip(".") == "/1" else given)
        if content in ("R", "S"):
            value = "1"                          # as long as its bar
        elif not _PITCHES.match(content) and content[0] in GRACE_PREFIX and _PITCHES.match(content[1:]):
            value = value or "0"
        else:
            value = length = value or length
            if not value and not _PITCHES.match(content) and re.match(r"[A-Ga-g][#bn]*\d", content):
                raise MusicError(f"bad item {word!r}: a pitch and a length with a slash between them, e.g. `C5/4`")
            if not value:
                raise MusicError(f"{word!r} needs a length, e.g. `{content}/4`; the first note of a bar always has one")
        out.append(("", parse_item(f"{content} {value} {marks}", False)[1]))
    return out


def parse_compact(score: Score, text: str) -> list[tuple[int, Lane, list[tuple[tuple[int, Q], Item]]]]:
    """A compact line as bars: their number, the voice, and the items with their beats."""
    m = _LINE.match(text.strip())
    if not m:
        raise MusicError(f"a compact line starts with a voice and a bar, e.g. `R1 b5: C5/4 D5 E5/2`: {text[:40]!r}")
    lane, out = parse_lane(m[1]), []
    if ";" in m[3]:
        raise MusicError(f"{m[1]} b{m[2]}: with the voice first, items have no beat and a space between them, e.g. `{m[1]} b{m[2]}: C5/4 D5 E5/2`")
    cells = m[3].strip().removesuffix("|").split("|")
    for number, cell in enumerate(cells, int(m[2])):
        if cell.strip() == "-":
            continue
        try:
            again = re.match(r"((?:[\w-]+\.)?(?:[RL]\d|\d\d)) +b\d+:", cell.strip()) if number > int(m[2]) else None
            if again:
                raise MusicError(f"after `|` the next bar of the same voice begins, without `{again[0]}`; another voice, or a bar further on, starts a new line")
            if not cell.strip():
                raise MusicError("the bar is empty; write `R` for a rest, or `-` to leave it as it is")
            known = number <= score.bars[-1].number
            index = score.bar_index(number) if known else len(score.bars) - 1
            unit = score.meter_at(index).beat
            at = note = score.quarters(bar_shift(score, index)) if known else Q(0)
            full = None if score.meter_at(index).free else at + score.quarters(score.bars[index].length) if known else score.meter_at(index).length
            items = []
            for beat, item in _items(cell):
                if item is None:
                    b = _BEAT.match(beat)
                    if not b:
                        raise MusicError(f"bad beat [{beat}]: use e.g. [3] or [2+1/8]")
                    at = (int(b[1]) - 1) * unit + 4 * fraction(b[2] or "0")
                    continue
                here = note if item.grace == "after" else at
                if full is not None and here >= full:
                    raise MusicError(f"the bar is full before its item {len(items) + 1}; `append` splits and ties notes across bars")
                items.append(((int(here // unit) + 1, (here % unit) / 4), item))
                if not item.grace:
                    at, note = here + item.duration, here
        except MusicError as exc:
            raise MusicError(f"{m[1]} b{number}: {exc}") from None
        out.append((number, lane, items))
    return out


def parse_sequence(text: str) -> list[Item]:
    """The items of `append` and `insert notes`, in the long form (`C5 1/4; D5 1/4`) or in the compact one (`C5/4 D5`)."""
    if ";" in text or re.search(r"\s\d", text):
        return [parse_item(t, False)[1] for t in split_items(text)]
    if "|" in text.split():
        raise MusicError("leave out the bar lines `|`: the notes are split where a bar ends")
    items = _items(text)
    if any(item is None for _, item in items):
        raise MusicError("the notes follow each other, so leave out the beats in brackets; `append VOICE from ADDRESS: ...` starts at a beat")
    return [item for _, item in items if item is not None]


# ---- commands ---------------------------------------------------------------------------------

def _split(text: str) -> list[str]:
    """Commands separated by `;`, which may stand in a text between quotes too."""
    return [x.strip() for x in re.findall(r'(?:"(?:\\.|[^"\\])*"|[^;"]|")+', text) if x.strip()]


def expand(command: str) -> list[str]:
    """`violin.11: dyn b5.1 p; slur b5.1 b5.3` -> `dyn violin.11/b5.1 p`, `slur violin.11/b5.1 b5.3`. Any other command as it is."""
    m = _PREFIX.match(command.strip())
    if not m:
        return [command]
    out = []
    for text in _split(m[2]):
        if text.split()[0] in ("write", "w", "append", "insert"):
            raise MusicError(f"`{text.split()[0]}` names its own voice; give it as a command of its own")
        first = next((w for w in _WORD.finditer(text) if re.match(r"^b\d", w[0])), None)
        out.append(f"{text[:first.start()]}{m[1]}/{text[first.start():]}" if first else text)
    return out


def grouped(lines: list[str]) -> list[str]:
    """Commands with neighbours of one voice in one line; `expand` gives each of them back."""
    def split(line: str) -> tuple[str, str]:
        word = next((w for w in _WORD.finditer(line) if re.match(r'^[^/"]+/b\d', w[0])), None)
        if word is None:
            return "", line
        prefix = word[0].partition("/")[0]
        short = line[:word.start()] + line[word.start() + len(prefix) + 1:]
        try:
            return (prefix, short) if expand(f"{prefix}: {short}") == [line] else ("", line)
        except MusicError:
            return "", line
    out = []
    for prefix, found in groupby(map(split, lines), key=lambda x: x[0]):
        texts = [text for _, text in found]
        out += [f"{prefix}: {'; '.join(texts)}"] if prefix and len(texts) > 1 else [expand(f"{prefix}: {x}")[0] if prefix else x for x in texts]
    return out
