"""MusicXML ordered by measure (score-timewise) reads as the same score ordered by part."""
from __future__ import annotations

import pytest

from clefcore.formats.musicxml_reader import read_musicxml

START = ("<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>"
         "<clef><sign>G</sign><line>2</line></clef></attributes>")


def note(step):
    return f"<note><pitch><step>{step}</step><octave>5</octave></pitch><duration>4</duration><type>whole</type></note>"


@pytest.mark.parametrize("bars", [1, 2, 3])
@pytest.mark.parametrize("parts", [1, 2])
def test_timewise_reads_as_partwise(tmp_path, bars, parts):
    names = "".join(f'<score-part id="P{k}"><part-name>Flute</part-name></score-part>' for k in range(parts))
    content = [[(START if b == 0 else "") + note("CDEFGA"[k * 3 + b]) for b in range(bars)] for k in range(parts)]
    partwise = "".join(f'<part id="P{k}">' + "".join(f'<measure number="{b + 1}">{content[k][b]}</measure>' for b in range(bars))
                       + "</part>" for k in range(parts))
    timewise = "".join(f'<measure number="{b + 1}">' + "".join(f'<part id="P{k}">{content[k][b]}</part>' for k in range(parts))
                       + "</measure>" for b in range(bars))
    found = []
    for kind, body in (("score-partwise", partwise), ("score-timewise", timewise)):
        text = f"<{kind}><part-list>{names}</part-list>{body}</{kind}>"
        path = tmp_path / f"{kind}.musicxml"
        path.write_text(text, encoding="utf-8")
        score, report = read_musicxml(path)
        found.append((score, report.to_dict()))
    assert found[0] == found[1]
    assert len(found[1][0].bars) == bars and len(found[1][0].parts) == parts
