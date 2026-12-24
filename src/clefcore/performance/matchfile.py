"""Match files (the [match] extra, through partitura): a performance aligned note by note with a
score, the format of the Vienna 4x22, Batik and (n)ASAP collections.

- write_match: clefcore's alignment as a match file. The score notes keep clefcore's head ids
  (partitura reads them from clefcore's MusicXML); the performed notes are p000001, p000002...
  as clefcore numbers them (partitura writes them with an n in front: np000001).
- read_match: the performed notes of a match file, and its alignment: pairs, deletions (written
  notes not played) and insertions (played notes not written), in clefcore's ids.
"""
from __future__ import annotations

import tempfile
import warnings
from pathlib import Path

from ..collector import resume
from ..adapters.extras import MissingComponent
from ..score.model import Score
from ..score.pitch import MusicError
from ..formats.musicxml import to_musicxml
from .perform import Alignment, Played


def _partitura():
    """partitura, imported without network access: when pyfluidsynth is installed, importing
    partitura downloads a soundfont from an FTP server (partitura.utils.fluidsynth). clefcore never
    synthesises audio, so fluidsynth is hidden while partitura is first imported."""
    import sys
    hidden = "fluidsynth" not in sys.modules or sys.modules["fluidsynth"] is not None
    resume()
    saved = sys.modules.get("fluidsynth")
    if "partitura" not in sys.modules and hidden:
        sys.modules["fluidsynth"] = None          # `import fluidsynth` fails: no soundfont download
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import partitura  # noqa: PLC0415
    except ImportError:
        raise MissingComponent("match files need partitura: pip install 'clefcore[match]'") from None
    finally:
        if saved is None:
            sys.modules.pop("fluidsynth", None)
        else:
            sys.modules["fluidsynth"] = saved
    return partitura


def _only(score: Score, parts: list[str] | None) -> Score:
    from ..score.model import only_parts
    return only_parts(score, parts)


def write_match(score: Score, played: list[Played], result: Alignment, out: str | Path,
                parts: list[str] | None = None, piece: str = "") -> None:
    if not played:
        raise MusicError("the performance has no notes, so there is nothing to write in a match file")
    pt = _partitura()
    import numpy as np
    from partitura.performance import PerformedPart
    notes = np.array([(p.onset, max(p.offset - p.onset, 1e-3), p.pitch, p.velocity, p.id) for p in played],
                     dtype=[("onset_sec", "f8"), ("duration_sec", "f8"), ("pitch", "i4"), ("velocity", "i4"),
                            ("id", "U32")])
    alignment = ([{"label": "match", "score_id": w, "performance_id": p} for w, p in result.pairs]
                 + [{"label": "deletion", "score_id": w} for w in result.missing]
                 + [{"label": "insertion", "performance_id": p} for p in result.extra])
    with tempfile.TemporaryDirectory(prefix="clefcore-") as tmp, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        source = Path(tmp) / "score.musicxml"
        source.write_text(to_musicxml(_only(score, parts), ids=True), encoding="utf-8")
        written = pt.score.merge_parts(pt.load_musicxml(str(source)).parts)         # partitura writes the first part alone
        pt.save_match(alignment, PerformedPart.from_note_array(notes), written, out=str(out),
                      piece=piece or None)


def _bare(pid: str) -> str:
    return pid[1:] if pid.startswith("np") else pid


def read_match(path: str | Path) -> tuple[list[Played], dict]:
    """The performed notes (in order of onset, numbered p000001...) and the alignment of a match
    file: {"pairs": [(score id, played id)], "missing": [score ids], "extra": [played ids]}."""
    pt = _partitura()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            performance, alignment = pt.load_match(str(path), create_score=False)[:2]
        except FileNotFoundError:
            raise
        except Exception as exc:                # partitura's own parse errors
            raise ValueError(f"not a match file partitura can read: {exc}") from None
    notes = performance.note_array()
    rows = sorted((float(n["onset_sec"]), int(n["pitch"]), int(n["velocity"]), float(n["duration_sec"]),
                   str(n["id"])) for n in notes)
    played, rename = [], {}
    for k, (on, pitch, vel, dur, old) in enumerate(rows):
        pid = f"p{k + 1:06d}"
        played.append(Played(pid, on, on + dur, pitch, vel))
        rename[old] = rename[_bare(old)] = pid
    found = {"pairs": [], "missing": [], "extra": []}
    for x in alignment:
        if x["label"] == "match":
            found["pairs"].append((str(x["score_id"]), rename.get(str(x["performance_id"]))))
        elif x["label"] == "deletion":
            found["missing"].append(str(x["score_id"]))
        elif x["label"] == "insertion":
            found["extra"].append(rename.get(str(x["performance_id"])))
    return played, found
