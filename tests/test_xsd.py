"""MusicXML 4.0 schema checks, kept apart from the package.

Needs the schema in tests/schema (tools/fetch_musicxml_xsd.sh) and xmllint; skipped otherwise.
No network: the schema's remote imports are pointed at the local copies.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from clefcore.editing.edit import apply_batch
from clefcore.score.model import new_score
from clefcore.formats.musicxml import to_musicxml
from clefcore.score.pitch import parse_key, parse_meter

from helpers import empty, piece, song

SCHEMA = Path(__file__).parent / "schema"
NEEDED = os.environ.get("CLEFCORE_NEEDS_SCHEMA")         # a missing schema then fails instead of skipping
pytestmark = pytest.mark.skipif(not NEEDED and (not (SCHEMA / "musicxml.xsd").is_file() or not shutil.which("xmllint")),
                                reason="no MusicXML schema (run tools/fetch_musicxml_xsd.sh) or no xmllint")


@pytest.fixture(scope="module")
def schema(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("xsd")
    for f in ("xlink.xsd", "xml.xsd"):
        shutil.copy(SCHEMA / f, d / f)
    text = (SCHEMA / "musicxml.xsd").read_text(encoding="utf-8")
    text = text.replace("http://www.musicxml.org/xsd/xml.xsd", "xml.xsd")
    text = text.replace("http://www.musicxml.org/xsd/xlink.xsd", "xlink.xsd")
    (d / "musicxml.xsd").write_text(text, encoding="utf-8")
    return d / "musicxml.xsd"


def check(schema: Path, xml: str, tmp_path: Path) -> None:
    path = tmp_path / "score.musicxml"
    path.write_text(xml, encoding="utf-8")
    r = subprocess.run(["xmllint", "--nonet", "--noout", "--schema", str(schema), str(path)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr[-2000:]


def everything():
    """A score that uses every feature the writer knows."""
    s = empty(key="D", parts=("piano", "clarinet-bb", "soprano"))
    return apply_batch(s, [
        'meta title "Schema test"', 'meta composer "Nobody"', 'movement b1 "Allegro"', 'movement b3 "Adagio"',
        "write b1 | piano.R1: 1 D5+F#5 1/4 stacc; 2 E5 1/12; 2+1/12 F#5 1/12; 2+1/6 G5 1/12; 3 A5 1/2 accent "
        "| piano.R2: 1 A4 1 | piano.L1: 1 D3 1/2; 3 A2 1/2",
        "write b2 | piano.R1: 1 gA5 1/8; 1 B5~ 1/2; 3 B5 1/4; 4 r 1/4 | piano.L1: 1 G2 1",
        "write b1 | clarinet.11: 1 E5 1/2; 3 F#5 1/2",
        "write b1 | soprano.11: 1 D5 1/4; 2 E5 1/4; 3 F#5 1/2",
        'lyrics soprano/b1.1 "Sun- light‿o- ver"',
        "sound piano program 5 volume 80.5 pan -30", "sound piano/b3 program 7 volume auto",
        "stem soprano/b1.1 up", "color soprano/b1.2 #C00000", "color soprano/b1.3 #0000C0", "place piano.R1/b1.1 stacc above",
        "bracket piano.R1/b1.2 yes",
        "dyn piano.L/b2.1 mf=70", 'dyn piano.L/b3.1 --text "sotto voce" --velocity 30',
        "dyn piano.R/b1.1 p", "cresc piano.R/b1.1 b1.4", "slur piano.R1/b1.2 b1.3", "line slur piano.R1/b1.2 dashed", "place slur piano.R1/b1.2 below",
        "line cresc piano.R/b1.1 dotted", "place cresc piano.R/b1.1 above", "color slur piano.R1/b1.2 #008000", "pedal piano.L/b1.1 b2.4",
        "text piano.R/b2.1 dolce", "tempo b1 96 1/4", "rehearsal b3 A", "clef piano.L/b3 treble",
        "key b3 Bb", "meter b4 3/4", "barline b4 final", "mark piano.R1/b2.3 fermata",
        "group piano soprano bracket", "repeat b1-b2", "volta b2 1",
        "jump b4 fine",
        "chord symbol piano.R/b1.1 D", "chord symbol piano.R/b1.3 Bbm7b5/E", "chord symbol piano.R/b2.1 N.C.",
        "chord symbol piano.R/b2.3 C7b9", "chord symbol piano.R/b2.4 F#m7add11",
        "mark clarinet.11/b1.3 cue", "slur piano.R1/b1.1 piano.L1/b1.3",
        "write b2 | clarinet.11: 1 E5 1/12; 1+1/12 D5 1/18; 1+5/36 C5 1/18; 1+7/36 B4 1/18; 2 C5 1/4; 3 D5 1/2",
        "tuplet 3:2 clarinet.11/b2.1 b2.1+7/36 3:2 b2.1+1/12 b2.1+7/36",
        "write b3 | piano.R1: 1 C5/diamond^2=100 1/4 tr; 1 aB4 1/16; 2 D5? 1/4 mord; 3 C5+E5=60+G5 1/4 arp-up; 4 G5 1/4 trem2 breath "
        "| piano.L1: 1 C3 1/2 lv; 3 G2/x 1/4 caes; 4 r 1/4",
        "ottava piano.R/b3.1 b3.3 8va", "glissando piano.R1/b3.1 b3.2", "trill piano.R1/b3.2 b3.4",
        "tremolo soprano/b1.1 b1.3 3",
        "rit piano.R/b3.1 b3.4", "bar b3 count off",
    ]).score


def test_writer_output_is_schema_valid(schema, tmp_path):
    check(schema, to_musicxml(everything()), tmp_path)


def test_a_score_at_concert_pitch_is_schema_valid(schema, tmp_path):
    check(schema, to_musicxml(apply_batch(everything(), ["concert-pitch on"]).score), tmp_path)
    low = apply_batch(empty(bars=3, parts=("bass-clarinet", "harp")), [
        "write bass.11 b1: D4/2 E4 | A4/1", "clef bass/b1.3 bass", "clef bass/b2 treble", "change instrument bass/b3 clarinet-a",
        "transposition harp D", "write harp.L1 b1: C2/1", "concert-pitch on"]).score
    check(schema, to_musicxml(low), tmp_path)
    assert to_musicxml(low).count("<for-part") == 6


def test_test_pieces_are_schema_valid(schema, tmp_path):
    for s in (piece(), song()):
        check(schema, to_musicxml(s), tmp_path)


def test_explicit_tuplets_and_midi_imports_are_schema_valid(schema, tmp_path):
    from clefcore.formats.midi import read_midi, to_midi
    s = apply_batch(new_score(parse_meter("6/8"), parse_key("C"), 1, ("flute",)),
                    ["write b1 | 11: 1 C5 3/16; 2+1/16 D5 3/16; 4 E5 3/8", "tuplet 2:3 b1.1 b1.2+1/16"]).score
    check(schema, to_musicxml(s), tmp_path)
    (tmp_path / "p.mid").write_bytes(to_midi(piece()))
    check(schema, to_musicxml(read_midi(tmp_path / "p.mid")[0]), tmp_path)


def test_measure_repeats_are_schema_valid(schema, tmp_path):
    from dataclasses import replace
    s = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 4, ("flute",)),
                    [f"write b{b} | 11: 1 C4 1/4; 2 D4 1/4; 3 E4 1/4; 4 F4 1/4" for b in range(1, 5)]).score
    s = s.with_part(replace(s.parts[0], repeats=((1, 2),)))
    check(schema, to_musicxml(s), tmp_path)


def test_instrument_reset(schema, tmp_path):
    s = new_score(parse_meter("4/4"), parse_key("G"), 3, ("violin",))
    s = apply_batch(s, ["change instrument violin/b2 clarinet-bb", "change instrument violin/b3 violin"]).score
    check(schema, to_musicxml(s), tmp_path)
