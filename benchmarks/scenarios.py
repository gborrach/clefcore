"""What an agent spends on real tasks: time, memory and tokens, for a piano, a string quartet and an orchestra.

    python benchmarks/scenarios.py                                    # 3 scores of 150, 500 and 1000 bars
    python benchmarks/scenarios.py --scores piano --bars 150 --json before.json
    python benchmarks/scenarios.py --compare before.json after.json   # what changed between two runs

The scores are made from a seed and hold many kinds of elements, so that each run is also a test: the operations
must give back the music that they should, and the exit code is 1 when one does not.

Every operation is a call to an MCP server that has answered `info` on the same project, as in the middle of a session;
"Open a project" is the first call. Its time holds saving the project where it changes. The memory peak is what Python
holds and allocates, the project that the server keeps included, measured in a separate run with `tracemalloc`. Tokens are an
estimate with a fixed rule (see `tokens`), because no tokenizer is among the dependencies: compare them, do not
read them as the count of a model.
"""
from __future__ import annotations

import argparse
import gc
import json
import random
import re
import statistics
import sys
import tempfile
import time
import tracemalloc
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction as Q
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from clefcore.editing.cleftext import show_marks  # noqa: E402
from clefcore.history.project import Project  # noqa: E402
from clefcore.interface import ops  # noqa: E402
from clefcore.interface.mcp import Server  # noqa: E402
from clefcore.score.instruments import TABLE as INSTRUMENTS  # noqa: E402

SCORES = {
    "piano": ["piano"],
    "quartet": ["violin", "violin", "viola", "cello"],
    "orchestra": ["flute", "oboe", "clarinet-bb", "bassoon", "horn", "trumpet-bb", "trombone", "tuba", "timpani", "drums",
                  "soprano", "violin", "violin", "viola", "cello", "double-bass"],
}
BARS = (150, 500, 1000)
SECTION = 16                                    # bars with one meter and one key
METERS = ("4/4", "3/4", "6/8", "2/4")
KEYS = ("C", "G", "Bb", "D", "Eb", "Am", "F#m")
SCALES = {"C": "", "G": "F#", "Bb": "Bb Eb", "D": "F# C#", "Eb": "Bb Eb Ab", "Am": "", "F#m": "F# C# G#"}
QUARTER = (("1/4",), ("1/8", "1/8"), ("1/16",) * 4, ("1/8.", "1/16"), ("1/12",) * 3, ("1/8", "1/16", "1/16"))
DOTTED = (("1/4.",), ("1/8",) * 3, ("1/4", "1/8"), ("1/16",) * 6)
WORDS = ("dolce", "espressivo", "sotto voce; legato", "marcato")
_TOKEN = re.compile(r" ?[^\W\d_]+| ?\d{1,3}|\s+| ?[^\w\s]{1,2}|_")


def tokens(text: str) -> int:
    """An estimate: one for each 5 letters of a word, 3 digits of a number, pair of signs and run of spaces."""
    count = 0
    for piece in _TOKEN.findall(text):
        word = piece.strip()
        count += -(-len(word) // 5) if word[:1].isalpha() else 1
    return count


# ---- the scores ------------------------------------------------------------------------------

def _length(text: str) -> Q:
    value = Q(text.rstrip("."))
    return value * Q(3, 2) if text.endswith(".") else value


def _beat(at: Q, unit: Q) -> str:
    beat, rest = divmod(at, unit)
    return f"{beat + 1}+{rest}" if rest else str(beat + 1)


class Voice:
    """One voice, bar after bar: a walk on the scale, with chords, ties, grace notes and marks here and there."""

    def __init__(self, rng: random.Random, lane: str, instrument: str, chords: bool, busy: float, around: int = 0) -> None:
        self.rng, self.lane, self.instrument = rng, lane, instrument
        self.chords, self.busy, self.held = chords, busy, ""
        i = INSTRUMENTS[instrument]
        # the steps of the scale that an instrument plays with ease, as written, with room above for a chord; `around`: near this one
        middle = around or (i.low + i.high) // 2 - i.transposition[1]
        room = min(9, (i.high - i.low) // 2 - 3)
        self.steps = [k for k in range(70) if middle - room <= 12 * (k // 7 + 1) + (0, 2, 4, 5, 7, 9, 11)[k % 7] <= middle + room]
        self.step = self.steps[len(self.steps) // 2]

    def pitch(self, scale: dict[str, str], move: int = 0) -> str:
        octave, letter = divmod(self.step + move, 7)
        name = "CDEFGAB"[letter]
        return f"{scale.get(name, name)}{octave}"

    def notes(self, scale: dict[str, str]) -> str:
        rng = self.rng
        if self.instrument == "drums":
            return rng.choice(("kick+hihat", "hihat", "snare+hihat", "snare", "kick+open-hihat"))
        self.step = max(self.steps[0], min(self.steps[-1], self.step + rng.choice((-2, -1, -1, 1, 1, 2, 3, -3))))
        name = self.pitch(scale)
        if self.chords and rng.random() < 0.3:
            return "+".join([name, self.pitch(scale, 2)] + ([self.pitch(scale, 4)] if rng.random() < 0.5 else []))
        extra = rng.random()
        return name + ("?" if extra < 0.02 else "^2" if extra < 0.05 else "=90" if extra < 0.07 else "/diamond" if extra < 0.08 else "")

    def bar(self, cells: int, dotted: bool, unit: Q, scale: dict[str, str], last: bool) -> tuple[str, list[str]]:
        """The items of a bar, and the beats of its notes."""
        rng, items, beats, at = self.rng, [], [], Q(0)
        if not self.held and rng.random() > self.busy:
            return "1 R " + ("1" if cells == 4 else "1/2." if cells == 3 or dotted else "1/2"), []
        for _ in range(cells):
            for length in rng.choice(DOTTED if dotted else QUARTER) if rng.random() < self.busy else (("1/4.",) if dotted else ("1/4",)):
                beat, name = _beat(at, unit), self.held or ("r" if rng.random() < 0.08 else self.notes(scale))
                pitched = name != "r" and self.instrument != "drums"
                if pitched and not self.held and rng.random() < 0.03:
                    items.append(f"{beat} {rng.choice('gG')}{self.pitch(scale, 1)} 1/8")
                mark = rng.random()
                marks = "" if name == "r" or self.held else " stacc" if mark < 0.1 else " acc" if mark < 0.15 else " ten" if mark < 0.18 \
                    else " tr" if mark < 0.19 and pitched else " stacc acc" if mark < 0.2 else ""
                self.held = ""
                if name != "r":
                    beats.append(beat)
                items.append(f"{beat} {name} {length}{marks}")
                at += _length(length)
        content = items[-1].split(" ")
        if beats and content[1].isalnum() and content[1] != "r" and self.instrument != "drums" and not last and rng.random() < 0.15:
            self.held = content[1]                                          # tied over the bar line
            items[-1] = " ".join([content[0], content[1] + "~", *content[2:]])
        return "; ".join(items), beats


def make(folder: Path, kind: str, bars: int) -> tuple[Path, Path]:
    """The project of a score, and one with its bars still empty."""
    rng = random.Random(f"{kind} {bars}")
    path, empty = folder / "score.clef", folder / "empty.clef"
    names = SCORES[kind]
    ops.new(str(empty), bars=bars, parts=",".join(names))
    ids = [p["id"] for p in ops.info(str(empty))["parts"]]
    plan = [(METERS[k % len(METERS)], KEYS[k % len(KEYS)]) for k in range(-(-bars // SECTION))]
    ops.edit(str(empty), [x for k, (meter, key) in enumerate(plan) if k
                          for x in (f"meter b{k * SECTION + 1} {meter}", f"key b{k * SECTION + 1} {key}")])
    voices = []
    for pid, name in zip(ids, names):
        if name == "piano":
            voices += [Voice(rng, "R1", name, True, 0.9, 74), Voice(rng, "R2", name, False, 0.35, 62), Voice(rng, "L1", name, True, 0.7, 48)]
        else:
            voices.append(Voice(rng, f"{pid}.11", name, name in ("violin", "viola", "cello"), 0.8 if kind == "quartet" else 0.6))
    lines, signs = [], []
    for n in range(1, bars + 1):
        meter, key = plan[(n - 1) // SECTION]
        cells, unit = int(meter[0]), Q(1, int(meter[2]))
        dotted = meter == "6/8"
        cells = 2 if dotted else cells
        scale = {name[0]: name for name in SCALES[key].split()}
        blocks = []
        for v in voices:
            text, beats = v.bar(cells, dotted, unit, scale, n == bars or n % SECTION == 0)
            blocks.append(f"{v.lane}: {text}")
            signs += _signs(rng, v, n, beats)
        lines.append(f"b{n} | " + " | ".join(blocks))
        if n % SECTION == 1 and n > 1:
            signs += [f"rehearsal b{n} {n // SECTION}", f"tempo b{n} {rng.randrange(60, 140)}" + rng.choice(("", ' 1/4 "Allegro"'))]
    signs += ["repeat b2-b9", "volta b8-b9 1", "volta b10 2", "meta composer \"A. Seed\""]
    path.write_bytes(empty.read_bytes())
    ops.write(str(path), "\n".join(lines))
    ops.edit(str(path), signs)
    return path, empty


def _signs(rng: random.Random, v: Voice, n: int, beats: list[str]) -> list[str]:
    """The signs of one voice in one bar."""
    out, staff = [], v.lane[:-1]
    if len(beats) > 1 and v.instrument != "drums" and rng.random() < 0.3:
        out.append(f"slur {v.lane}/b{n}.{beats[0]} b{n}.{beats[-1]}")
    if v.lane.endswith("2") or not beats:
        return out
    chance = rng.random()
    if chance < 0.12:
        out.append(f"dyn {staff}/b{n}.{beats[0]} {rng.choice(('pp', 'p', 'mf', 'f', 'sfz'))}")
    elif chance < 0.18 and len(beats) > 1:
        out.append(f"{rng.choice(('cresc', 'dim'))} {staff}/b{n}.{beats[0]} b{n}.{beats[-1]}")
    elif chance < 0.21:
        out.append(f"text {staff}/b{n}.{beats[0]} \"{rng.choice(WORDS)}\"")
    if v.instrument == "soprano":
        out.append(f"lyrics {v.lane}/b{n}.{beats[0]} \"" + " ".join(("la", "lu-", "mi", "o")[k % 4] for k in range(len(beats))) + '"')
    if v.lane == "L1" and rng.random() < 0.3 and len(beats) > 1:
        out.append(f"pedal L/b{n}.{beats[0]} b{n}.{beats[-1]}")
    if v.lane == "R1" and rng.random() < 0.2:
        out.append(f"chord symbol R/b{n}.{beats[0]} {rng.choice(('C', 'Dm7', 'G7', 'Bb/D'))}")
    return out


# ---- the operations --------------------------------------------------------------------------

class Bench:
    """A score in a folder of its own, and the calls that an agent makes on it."""

    def __init__(self, folder: Path, kind: str, bars: int) -> None:
        self.folder, self.bars = folder, bars
        self.path, self.empty = make(folder, kind, bars)
        self.work = folder / "work.clef"
        self.xml, self.midi = folder / "score.musicxml", folder / "score.mid"
        ops.export(str(self.path), str(self.xml))
        info = ops.info(str(self.path))
        first = info["parts"][0]
        self.lane = ("" if len(info["parts"]) == 1 else first["id"] + ".") + ("R1" if first["staves"] == 2 else "11")
        self.at = bars // 3 // SECTION * SECTION + 1                            # the start of a section
        self.eight, self.four = f"b{self.at}-b{self.at + 7}", f"b{self.at}-b{self.at + 3}"
        for name, bar, dynamic in (("mine", 1, "fff"), ("yours", bars, "ppp")):
            (folder / f"{name}.clef").write_bytes(self.path.read_bytes())
            ops.edit(str(folder / f"{name}.clef"), [f"dyn {self.lane[:-1]}/b{bar}.1 {dynamic}"])
        self.all = ops.show_text(str(self.path))["text"]
        self.part = ops.show_text(str(self.path), self.eight)["text"]

    def calls(self) -> list[tuple[str, str, dict]]:
        lane, staff, n = self.lane, self.lane[:-1], self.at
        d = str(self.folder)
        return [
            ("Open a project", "open", {"path": str(self.work)}),
            ("Describe the project (info)", "info", {}),
            ("Read 8 bars", "show", {"bars": self.eight}),
            ("Read 8 bars with ids", "show", {"bars": self.eight, "ids": True}),
            ("Read 8 bars with their signs", "show", {"bars": self.eight, "marks": True}),
            ("View 4 bars: notation", "view", {"kind": "notation", "bars": self.four}),
            ("View 4 bars: graphics", "view", {"kind": "graphics", "bars": self.four}),
            ("View 4 bars: playback", "view", {"kind": "playback", "bars": self.four}),
            ("Describe 4 bars in words", "describe", {"bars": self.four}),
            ("Find the dynamics of 8 bars", "find", {"kind": "dyn", "range": self.eight}),
            ("Validate the score", "check", {}),
            ("Edit three signs of a voice", "edit", {"commands": [f"dyn {staff}/b{n}.1 ff", f"text {staff}/b{n + 1}.1 \"cantabile\"",
                                                                   f"dyn {staff}/b{n + 2}.1 p"]}),
            ("Write 8 bars again", "write", {"text": self.part}),
            ("Write the whole score", "write", {"text": self.all}),
            ("Transpose the whole score", "edit", {"commands": [f"transpose b1-b{self.bars} up M2"]}),
            ("Compare two versions", "diff", {"a": ops.log(d + "/mine.clef")["versions"][0]["version"] - 1}),
            ("Merge two edited versions", "merge", {"base": str(self.path), "a": d + "/mine.clef", "b": d + "/yours.clef",
                                                    "output": d + "/merged.clef"}),
            ("Read a MusicXML file", "import", {"source": str(self.xml), "path": d + "/imported.clef"}),
            ("Write a MusicXML file", "export", {"output": d + "/out.musicxml"}),
            ("Write a MIDI file", "export", {"output": d + "/out.mid"}),
        ]

    def call(self, label: str, tool: str, arguments: dict):
        """A function that makes the call and gives its answer, on a project as it was."""
        for name in ("merged.clef", "imported.clef", "out.musicxml", "out.mid"):
            (self.folder / name).unlink(missing_ok=True)
        source = {"Write the whole score": self.empty, "Compare two versions": self.folder / "mine.clef"}.get(label, self.path)
        self.work.write_bytes(source.read_bytes())
        server = Server()
        server.project = str(self.work)
        if tool != "open":
            server.call("info", {})
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}

        def run() -> str:
            result = server.handle(message)
            if "error" in result or result["result"]["isError"]:
                raise RuntimeError(f"{label}: {result}"[:600])
            return result["result"]["content"][0]["text"]
        return run

    def measure(self, runs: int) -> dict:
        out = {"Connect: instructions and tools": self.connect()}
        for label, tool, arguments in self.calls():
            times = []
            for _ in range(runs):
                run = self.call(label, tool, arguments)
                gc.collect()
                start = time.perf_counter()
                answer = run()
                times.append((time.perf_counter() - start) * 1000)
            tracemalloc.start()
            run = self.call(label, tool, arguments)
            gc.collect()
            tracemalloc.reset_peak()
            run()
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            sent = json.dumps(arguments, ensure_ascii=False)
            out[label] = {"ms": statistics.median(times), "MB": peak / 1e6, "tokens_in": tokens(sent), "tokens_out": tokens(answer),
                          "chars_in": len(sent), "chars_out": len(answer)}
        return out

    @staticmethod
    def connect() -> dict:
        server, answers, start = Server(), [], time.perf_counter()
        for method in ("initialize", "tools/list"):
            answers.append(json.dumps(server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": {}})["result"], ensure_ascii=False))
        text = "".join(answers)
        return {"ms": (time.perf_counter() - start) * 1000, "MB": 0, "tokens_in": 0, "tokens_out": tokens(text), "chars_in": 0, "chars_out": len(text)}

    def verify(self) -> dict[str, bool]:
        """What the operations must leave behind: the measured calls again, with a look at the music."""
        def after(*labels: str) -> str:
            chosen = {label: (tool, arguments) for label, tool, arguments in self.calls()}
            for label in labels:
                self.call(label, *chosen[label])()
            return str(self.work)

        def text(path) -> str:
            return ops.show_text(str(path))["text"]

        def signs(path) -> list[str]:
            return show_marks(Project.open(path).score).splitlines()
        found = {"the score is valid": ops.check(str(self.path))["valid"]}
        found["8 bars written again are the same"] = text(after("Write 8 bars again")) == self.all
        found["the whole score written again is the same"] = text(after("Write the whole score")) == self.all
        path = after("Transpose the whole score")
        moved = text(path)
        ops.edit(path, [f"transpose b1-b{self.bars} down M2"])
        found["up and down a tone changes the notes and gives them back"] = moved != self.all == text(path)
        path = after("Edit three signs of a voice")
        ops.undo(path)
        found["undo gives back the signs"] = signs(path) == signs(self.path)
        after("Merge two edited versions")
        merged, start = set(signs(self.folder / "merged.clef")), set(signs(self.path))
        added = [set(signs(self.folder / f"{name}.clef")) - start for name in ("mine", "yours")]
        found["the merged score has both edits"] = all(x and x <= merged for x in added)
        after("Read a MusicXML file")
        found["MusicXML gives back the notes"] = text(self.folder / "imported.clef") == self.all
        found["MusicXML gives back the signs"] = sorted(signs(self.folder / "imported.clef")) == sorted(signs(self.path))
        after("Write a MIDI file")
        found["the MIDI file has a track for each part"] = (self.folder / "out.mid").read_bytes().count(b"MTrk") > len(ops.info(str(self.path))["parts"])
        return found


def run(job: tuple[str, int, int]) -> tuple[str, dict]:
    kind, bars, runs = job
    with tempfile.TemporaryDirectory() as d:
        bench = Bench(Path(d), kind, bars)
        score = ops.summary(str(bench.path))["parts"]
        return f"{kind}-{bars}", {"parts": len(score), "checks": bench.verify(), "operations": bench.measure(runs)}


# ---- the tables ------------------------------------------------------------------------------

def table(results: dict) -> str:
    out = []
    for name, found in results.items():
        out += [f"## {name}", "", "| Operation | Time | Peak Python memory | Tokens sent | Tokens received |", "|:---|---:|---:|---:|---:|"]
        out += [f"| {label} | {x['ms']:.0f} ms | {x['MB']:.0f} MB | {x['tokens_in']:,} | {x['tokens_out']:,} |" for label, x in found["operations"].items()]
        wrong = [label for label, ok in found["checks"].items() if not ok]
        out += ["", f"Checks: {len(found['checks']) - len(wrong)} of {len(found['checks'])} passed" + "".join(f"\n- WRONG: {x}" for x in wrong), ""]
    return "\n".join(out)


def compare(before: dict, after: dict) -> str:
    """For each score and operation, before and after, and the change of the tokens in all."""
    out = []
    for name in (x for x in before if x in after):
        a, b = before[name]["operations"], after[name]["operations"]
        out += [f"## {name}", "", "| Operation | Time | Peak Python memory | Tokens sent and received | Change |", "|:---|---:|---:|---:|---:|"]
        for label in (x for x in a if x in b):
            x, y = a[label], b[label]
            old, new = (z["tokens_in"] + z["tokens_out"] for z in (x, y))
            out.append(f"| {label} | {x['ms']:.0f} → {y['ms']:.0f} ms | {x['MB']:.0f} → {y['MB']:.0f} MB | {old:,} → {new:,} | {100 * (new - old) / old:+.0f}% |")
        out.append("")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scores", default=",".join(SCORES), help="piano, quartet, orchestra")
    parser.add_argument("--bars", default=",".join(map(str, BARS)), help="numbers of bars, from 32")
    parser.add_argument("--runs", type=int, default=3, help="timed runs of each operation")
    parser.add_argument("--jobs", type=int, default=1, help="scores measured at the same time; times are steadier with 1")
    parser.add_argument("--json", help="also write the results here")
    parser.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), help="compare two results and measure nothing")
    a = parser.parse_args()
    if a.compare:
        print(compare(*(json.loads(Path(x).read_text(encoding="utf-8")) for x in a.compare)))
        return 0
    jobs = [(kind, int(bars), a.runs) for kind in a.scores.split(",") for bars in a.bars.split(",")]
    if a.runs < 1 or any(kind not in SCORES or bars < 2 * SECTION for kind, bars, _ in jobs):
        parser.error(f"--scores takes {', '.join(SCORES)}, --bars numbers from {2 * SECTION} and --runs from 1")
    if a.jobs > 1:
        with ProcessPoolExecutor(a.jobs) as pool:
            results = dict(pool.map(run, jobs))
    else:
        results = dict(map(run, jobs))
    print(table(results))
    if a.json:
        Path(a.json).write_text(json.dumps(results, indent=1), encoding="utf-8")
    return 0 if all(all(x["checks"].values()) for x in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
