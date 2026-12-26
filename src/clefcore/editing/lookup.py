"""Find an edit command by a word that says what it does: `staccato` leads to `mark`, `hairpin` to `cresc`.

The words are looked for in what the reference and the notes say of each command. WORDS has those that musicians use and the
reference does not, or not where they belong first.
"""
from __future__ import annotations

import re
from difflib import get_close_matches
from typing import Iterable, NamedTuple

NAME, SUMMARY, MEANING, NOTE = 8, 6, 3, 1             # what a word counts for, by where it stands
WORDS = {
    "mark": "staccato staccatissimo tenuto accent marcato spiccato articulation fermata hold corona pizzicato bowing bow",
    "ornament": "trill mordent turn prall short", "trill": "wavy line", "grace": "acciaccatura appoggiatura crushed",
    "cresc": "crescendo hairpin wedge louder", "dim": "diminuendo decrescendo hairpin wedge softer quieter",
    "dyn": "dynamics forte piano loud soft volume", "pedal": "sustain", "slur": "phrase legato", "tie": "hold",
    "rit": "ritardando ritenuto slower", "rall": "rallentando slower", "accel": "accelerando faster",
    "ottava": "8va 8vb 15ma octave line", "tempo": "metronome speed bpm modulation", "meter": "time signature", "key": "signature", "concert-pitch": "sounding conductor transposed c",
    "volta": "ending first second time", "jump": "dc ds da dal capo segno coda fine", "barline": "double final line",
    "add": "pickup upbeat anacrusis", "delete": "rest silence empty", "bar": "page system line break layout",
    "tuplet": "triplet quintuplet sextuplet duplet", "bar-text": "triplet quintuplet length duration dotted chord rest syntax",
    "meta": "title subtitle composer lyricist copyright author", "lyrics": "words syllable verse", "text": "words expression",
    "chord": "symbol harmony", "color": "colour red blue green", "courtesy": "accidental natural parentheses", "enharmonic": "respell",
    "paste": "copy move another part", "cut": "move another part", "insert": "bars", "size": "small cue", "swap": "exchange voices",
    # operations
    "proof": "pdf page images print staff size width", "render": "picture image drawing staff size width", "log": "history versions", "diff": "difference between two versions changed",
    "compare": "difference reference file", "compare-files": "difference two files", "restore": "earlier version go back", "revert": "go back version", "compact": "delete old versions history",
    "blame": "who changed", "tag": "name version", "merge": "combine two scores changes", "join": "combine two scores concatenate", "overlay":
    "combine two scores ensemble together", "align": "performance midi played", "fit": "performance midi wrong rhythm", "performance": "midi played",
    "describe": "read aloud screen reader sentences", "view": "json data", "summary": "statistics count range", "instruments": "instrument names list",
    "export": "save excerpt extract part midi musicxml", "repair": "fix problems errors", "check": "validate errors problems",
    "unfold": "repeats played out", "import": "load open musicxml midi",
}
# words that ask for the same thing, whatever entry speaks of it
SAME = {**dict.fromkeys(("hide", "hidden", "invisible", "visible", "unprinted", "conceal"), ("hide", "hidden", "not printed", "printed as nothing")),
        **dict.fromkeys(("scale", "scaling", "zoom"), ("size", "small"))}
SMALL = {"a", "an", "the", "of", "to", "in", "on", "for", "and", "or", "with", "how", "do", "i", "my", "command", "syntax", "add", "write", "make",
         "set", "change", "note", "notes", "bar", "bars", "mark", "sign"}


class Entry(NamedTuple):
    kind: str                                         # chapter | operation | edit command
    name: str
    summary: str
    lines: tuple[tuple[int, str], ...]                # (what a word counts for here, a line of the entry)


class Match(NamedTuple):
    entry: Entry
    line: str                                         # the line that has the word, "" when the name or the summary has it
    sure: bool                                        # every word is a name of the entry, or one of its WORDS


def _pattern(word: str) -> re.Pattern:
    """The word, its plural and the longer words that start with it, or the words that ask for the same."""
    return re.compile("|".join(_stem(w) for w in SAME.get(word, (word,))))


def _stem(word: str) -> str:
    stem = word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith("ss") else word
    return rf"(?<![a-z]){re.escape(stem)}" + ("" if len(stem) > 3 else r"s?(?![a-z])")


def example(entry, word: str) -> str:
    """The example of an entry that says most of the word: `bar b3 system-break on` for `line-break`."""
    asked = [_pattern(w) for w in re.findall(r"[a-z0-9]+", word.lower())]
    return max(entry.examples, key=lambda x: sum(bool(p.search(x.lower())) for p in asked))


def search(query: str, entries: Iterable[Entry], most: int = 6) -> list[Match]:
    """The entries that speak of every word of the query, or of most of them, the best first."""
    words = re.findall(r"[a-z0-9#*]+", query.lower())
    words = [w for w in words if w not in SMALL] or words
    patterns, shared = [_pattern(w) for w in words], any(w in SAME for w in words)      # many entries hide something: `hide` is not the only one
    found = []
    for k, entry in enumerate(entries):
        lines = ((NAME, entry.name.replace("-", " ")), (NAME, WORDS.get(entry.name, "")), (SUMMARY, entry.summary), *entry.lines)
        score, seen, best = 0, 0, (0, "")
        for p in patterns:
            hits = [(weight, text) for weight, text in lines if p.search(text.lower())]
            if hits:
                top = max(hits, key=lambda x: x[0])
                seen, score = seen + 1, score + top[0]
                if top[0] < SUMMARY and top[0] > best[0]:
                    best = top[0], _around(top[1], p)
        if seen:
            found.append((-seen, -score, k, Match(entry, best[1], score == NAME * len(patterns) and not (shared and entry.name in SAME))))
    if not found:
        return []
    found.sort(key=lambda x: x[:3])
    return [m for seen, _, _, m in found if seen == found[0][0]][:most + 2 * shared]


def meant(word: str) -> str:
    """The word of WORDS that a misspelled one stands for, or the word itself."""
    return next(iter(get_close_matches(word.strip().lower(), {w for text in WORDS.values() for w in text.split()}, 1, 0.8)), word)


def _around(text: str, p: re.Pattern, room: int = 160) -> str:
    """The part of a long line where the word stands."""
    text = " ".join(text.split())
    at = p.search(text.lower())
    if len(text) <= room or at is None:
        return text
    start = max(0, at.start() - room // 2)
    start = text.find(" ", start) + 1 if start else 0
    end = len(text) if start + room >= len(text) else text.rfind(" ", start, start + room)
    return ("… " if start else "") + text[start:end] + (" …" if end < len(text) else "")


def commands() -> list[Entry]:
    """What can be searched of each edit command."""
    from .reference import ENTRIES, details
    out = []
    for c in ENTRIES.values():
        lines = [(MEANING, f"{a}: {b}") for a, b in (*c.forms, *c.options, *c.values)]
        out.append(Entry("edit command", c.name, c.summary, (*lines, *((NOTE, x) for x in (*c.examples, *details(c.name).splitlines())))))
    return out
