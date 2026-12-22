"""The import report names the bar that `show` gives to the same music."""
import zipfile

import pytest

from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.interface import ops


def score(lengths, lost=(), header=""):
    """4/4 bars of one note each, in quarters, with a schleifer in the measures of `lost` (from 0)."""
    x = f'<score-partwise version="4.0">{header}<part-list><score-part id="P1"><part-name>Flute</part-name></score-part>' \
        '</part-list><part id="P1">'
    for k, n in enumerate(lengths):
        x += f'<measure number="{k if lengths[0] < 4 else k + 1}"' + (' implicit="yes"' if not k and n < 4 else "") + ">"
        if not k:
            x += "<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
        x += f"<note><pitch><step>G</step><octave>4</octave></pitch><duration>{n}</duration><voice>1</voice>"
        x += f"<type>{ {1: 'quarter', 2: 'half', 4: 'whole'}[n]}</type>"
        x += ("<notations><ornaments><schleifer/></ornaments></notations>" if k in lost else "") + "</note></measure>"
    return x + "</part></score-partwise>"


@pytest.mark.parametrize("lengths, lost, bars", [
    ([4, 4, 4], [0, 2], [1, 3]),
    ([1, 4, 4], [0, 2], [0, 2]),                        # a pickup is bar 0
])
def test_a_lost_element_is_reported_in_its_bar(tmp_path, lengths, lost, bars):
    path = tmp_path / "a.musicxml"
    path.write_text(score(lengths, lost), encoding="utf-8")
    found = ops.import_file(str(path), str(tmp_path / "a.clef"))["report"]["not_represented"]
    assert found == {"schleifer": bars}
    lines = ops.show_text(str(tmp_path / "a.clef"))["text"].splitlines()
    assert [lines[k].split(" ")[0] for k in lost] == [f"b{n}" for n in bars]


def test_an_element_outside_the_bars_is_reported_as_bar_0(tmp_path):
    path = tmp_path / "a.musicxml"
    path.write_text(score([4, 4], header="<defaults><unknown-thing/></defaults>"), encoding="utf-8")
    report = read_musicxml(path)[1]
    assert {tuple(v) for v in report.not_represented.values()} == {(0,)}


@pytest.mark.parametrize("second", [[4, 4], [1, 4]])
def test_movements_joined_from_one_file_count_on(tmp_path, second):
    path = tmp_path / "a.mxl"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="opus.musicxml"/></rootfiles></container>')
        z.writestr("opus.musicxml", '<opus version="4.0" xmlns:xlink="http://www.w3.org/1999/xlink"><title>Two</title>'
                                    '<score xlink:href="1.musicxml"/><score xlink:href="2.musicxml"/></opus>')
        z.writestr("1.musicxml", score([4, 4], [1]))
        z.writestr("2.musicxml", score(second, [0, 1]))
    joined, report = read_musicxml(path)
    assert report.not_represented["schleifer"] == [joined.bars[k].number for k in (1, 2, 3)] == [2, 3, 4]
