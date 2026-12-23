"""Write project fixtures with the clefcore version on the import path.

Run it with the source of the published version, never with the working tree:

    git archive v0.1.0a2 src | tar -x -C DIR
    PYTHONPATH=DIR/src python tools/make_compatibility_fixtures.py OUT_DIR

Copy the results to tests/fixtures/compatibility and never regenerate files already there.
`events` describes the notes of every version. The tests compare it with the current reader.
"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

DATE = (2026, 1, 1, 0, 0, 0)


def events(project) -> dict[str, list[str]]:
    """version -> its notes and rests: part, staff and voice, id, onset and length in quarters, heads with ids"""
    out = {}
    for record in project.index:
        score = project.state(record["n"])
        out[str(record["n"])] = [
            f"{part.id} {e.staff}{e.voice} {e.id} {score.quarters(e.onset)} {score.quarters(e.duration)} "
            + ("+".join(f"{h.pitch.name}@{h.id}{'~' if h.tie else ''}" for h in e.heads) or "r")
            for part in score.parts for e in part.events]
    return out


def _fixed_dates(path: Path) -> None:
    with zipfile.ZipFile(path) as z:
        items = [(name, z.read(name)) for name in sorted(z.namelist())]
    with zipfile.ZipFile(path, "w") as z:
        for name, data in items:
            z.writestr(zipfile.ZipInfo(name, DATE), data, zipfile.ZIP_DEFLATED)


def history(ops, path: Path, work: Path) -> None:
    """Tags, marks, an undo and every optional entry of the archive."""
    s = str(path)
    ops.new(s, parts="piano", bars=4, key="D", meter="3/4", title="Compatibility")
    ops.write(s, "b1 | R1: 1 F#5 1/4; 2 A5~ 1/2 | L1: 1 D3+A3 1/2.\n"
                 "b2 | R1: 1 A5 1/4; 2 G5 1/6; 2+1/6 F#5 1/12; 3 E5? 1/4 stacc | L1: 1 A2 1/2.", message="melody")
    ops.tag(s, "draft")
    ops.edit(s, ["dyn R1/b1.1 p", "slur R1/b2.1 b2.3", "cresc b1.1 b2.1", 'lyrics R1/b1.1 "Sing now"',
                 "repeat b1-b2"], message="marks")
    ops.edit(s, ["copy b1-b2"])
    ops.edit(s, ["paste b3"], message="repeat the phrase")
    ops.undo(s)
    midi = str(work / "reference.mid")
    ops.export(s, midi)
    ops.reference(s, midi)
    ops.performance(s, midi)
    ops.tag(s, "marked", 3)


def excerpt(ops, path: Path, work: Path) -> None:
    """One bar that starts and ends inside a tie, as a project and as cleftext."""
    source, xml = str(work / "source.clef"), str(work / "excerpt.musicxml")
    ops.new(source, parts="violin", bars=3)
    ops.write(source, "b1 | 11: 1 C5~ 1\nb2 | 11: 1 C5~ 1\nb3 | 11: 1 C5 1")
    ops.export(source, xml, bars="b2", ties=True)
    ops.import_file(xml, str(path))
    ops.export(str(path), str(path.with_suffix(".cleft")))


def compacted(ops, path: Path, work: Path) -> None:
    """Retained versions 0, 2 (tagged), 5 and 6."""
    s = str(path)
    ops.new(s, parts="violin", bars=1)
    for i, pitch in enumerate(("C5", "D5", "E5", "F5", "G5", "A5")):
        ops.write(s, f"b1 | 11: 1 {pitch} 1")
        if i == 1:
            ops.tag(s, "kept")
    ops.compact(s, keep_last=2)


def notation(ops, path: Path, work: Path) -> None:
    """What projects can hold since 0.2: quarter tones, keys and transpositions of one part, clefs, fermatas."""
    s = str(path)
    ops.new(s, parts="trumpet-c,violin", bars=4, key="D")
    ops.edit(s, ["transposition trumpet Eb", "transposition trumpet/b3 F", "key violin/b2 G", "key violin/b4 off",
                 "clef violin/b3 french",
                 "write b1 | trumpet.11: 1 B4 1 | violin.11: 1 Gqs4 1/4; 2 Atqf4 1/4 ferm-short; 3 D5 1/2 ferm-long"])


def kept(ops, path: Path, work: Path) -> None:
    """What projects can hold since 0.3: sounds, choices about the look, kinds of signs and elements kept from a file."""
    s, source = str(path), work / "bowed.musicxml"
    ops.new(str(work / "bowed.clef"), parts="violin", bars=4)
    ops.write(str(work / "bowed.clef"), "b1 | 11: 1 G4 1/4 stacc; 2 A4 1/4; 3 B4 1/2\nb2 | 11: 1 C5 1/2; 3 D5 1/2")
    ops.export(str(work / "bowed.clef"), str(source))
    text = source.read_text(encoding="utf-8")
    assert text.count("<staccato/>") == 1
    source.write_text(text.replace("<staccato/>", "<staccato/></articulations><technical><up-bow/></technical><articulations>"),
                      encoding="utf-8")
    ops.import_file(str(source), s)
    ops.edit(s, ["sound violin program 49 volume 80 pan -30", "dyn b1.1 p=40", "place dyn b1.1 above", "stem b1.2 down",
                 "color b1.3 #C00000", "slur b2.1 b2.3", "line slur b2.1 dashed", "barline b2 dashed", "breath b2.1 tick",
                 "caesura b2.3 thick"])


def main(out: Path) -> None:
    import tempfile

    import clefcore
    from clefcore.history.project import Project
    from clefcore.interface import ops
    out.mkdir(parents=True)
    expected = {}
    for make in (history, excerpt, compacted, notation, kept):
        path = out / f"{clefcore.__version__}-{make.__name__}.clef"
        with tempfile.TemporaryDirectory() as work:
            make(ops, path, Path(work))
        _fixed_dates(path)
        expected[path.name] = events(Project.open(path))
    text = json.dumps(expected, indent=1, sort_keys=True, ensure_ascii=False)
    (out / f"{clefcore.__version__}-events.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
