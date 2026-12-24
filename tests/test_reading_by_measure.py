"""MusicXML is read one measure at a time, in two passes over the file and in whole ticks."""
from __future__ import annotations

import tracemalloc
import xml.etree.ElementTree as ET
import zipfile

import pytest

from clefcore.formats import musicxml_reader as reader
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.model import check_ticks, new_score
from clefcore.score.pitch import MusicError, parse_key, parse_meter


def note(step, duration, kind="", extra="", octave=5):
    return (f"<note><pitch><step>{step}</step><octave>{octave}</octave></pitch><duration>{duration}</duration>"
            f"{f'<type>{kind}</type>' if kind else ''}{extra}</note>")


def attrs(divisions, rest=""):
    return f"<attributes><divisions>{divisions}</divisions>{rest}</attributes>"


START = ("<key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time>"
         "<clef><sign>G</sign><line>2</line></clef>")


def document(*parts):
    names = "".join(f'<score-part id="P{k}"><part-name>Flute</part-name></score-part>' for k in range(len(parts)))
    body = "".join(f'<part id="P{k}">' + "".join(f'<measure number="{n}">{m}</measure>' for n, m in enumerate(measures, 1))
                   + "</part>" for k, measures in enumerate(parts))
    return f'<?xml version="1.0"?><score-partwise version="4.0"><part-list>{names}</part-list>{body}</score-partwise>'


def read(tmp_path, text):
    path = tmp_path / "a.musicxml"
    path.write_text(text, encoding="utf-8")
    return read_musicxml(path)


def lengths(score, part=0):
    return [str(score.quarters(e.duration)) for e in score.parts[part].events]


WHOLE = attrs(1, START) + note("C", 4, "whole")


def test_only_one_measure_is_held(tmp_path):
    path = tmp_path / "a.musicxml"
    path.write_text(document([WHOLE, note("D", 4), note("E", 4)], [WHOLE, note("F", 4), note("G", 4)]), encoding="utf-8")
    with open(path, "rb") as stream:
        source, seen = reader._File(stream), []
        counts = []
        header = source.scan(counts.append, lambda m: counts.append(len(m)))
        assert counts == [2, 1, 1, "P0", 2, 1, 1, "P1"] and [x.tag for x in header] == ["part-list"]
        parts = source.parts()
        for _ in range(2):
            for measure in next(parts):
                assert len(measure) and all(len(m) == 0 for m in seen)
                seen.append(measure)
        assert len(seen) == 6


@pytest.mark.parametrize("block", (1, 7, 100, 1 << 20))
def test_a_file_reads_the_same_in_blocks_of_any_size(tmp_path, monkeypatch, block):
    lyric = "<lyric><text>caffè</text></lyric>"
    text = document([WHOLE, note("D", 4, extra=lyric), note("E", 4)], [WHOLE, note("F", 2) + note("G", 2), note("G", 4)])
    expected = read(tmp_path, text)
    monkeypatch.setattr(reader, "BLOCK", block)
    score, report = read(tmp_path, text)
    assert score == expected[0] and vars(report) == vars(expected[1])
    with pytest.raises(MusicError, match="cannot read a.musicxml as MusicXML"):
        read(tmp_path, text[:-30])


def test_the_peak_of_memory_stays_near_the_size_of_the_score(tmp_path):
    score = new_score(parse_meter("4/4"), parse_key("C"), 1, ("piano",))
    path = tmp_path / "a.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    read_musicxml(path)                                         # modules and caches
    bar = "".join(note("CDEF"[k % 4], 1, "eighth") for k in range(8))
    path.write_text(document([attrs(2, START) + bar] + [bar] * 299), encoding="utf-8")
    path.write_text(to_musicxml(read_musicxml(path)[0]), encoding="utf-8")     # as programs write it
    tracemalloc.start()
    try:
        tree = ET.parse(path)
        whole = tracemalloc.get_traced_memory()[0]
        del tree
        tracemalloc.reset_peak()
        kept = read_musicxml(path)
        held, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(kept[0].parts[0].events) == 2400
    assert peak < whole, (peak, whole, held)


def test_the_same_score_from_every_container(tmp_path):
    second = attrs(1, START) + note("E", 2, "half") + note("G", 2, "half")
    text = document([WHOLE, note("D", 4, "whole")], [second, second])
    score, report = read(tmp_path, text)
    mxl = tmp_path / "a.mxl"
    with zipfile.ZipFile(mxl, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="s.xml"/></rootfiles></container>')
        z.writestr("s.xml", text)
    root = ET.fromstring(text)
    timewise = ET.Element("score-timewise")
    timewise.append(root.find("part-list"))
    for k in range(2):
        measure = ET.SubElement(timewise, "measure", number=str(k + 1))
        for p in root.findall("part"):
            ET.SubElement(measure, "part", id=p.get("id")).extend(list(p[k]))
    time = tmp_path / "t.musicxml"
    ET.ElementTree(timewise).write(time)
    for path in (mxl, time):
        again, details = read_musicxml(path)
        assert again == score and details.to_dict() == report.to_dict()


def test_a_later_part_can_make_a_bar_longer(tmp_path):
    long = attrs(1, START) + note("C", 6)
    score, report = read(tmp_path, document([WHOLE, WHOLE], [long, note("D", 4, "whole")]))
    assert [str(score.quarters(b.length)) for b in score.bars] == ["6", "4"]
    assert any("bar 1: an irregular length of 6 quarters" in n for n in report.notes)


@pytest.mark.parametrize("divisions, bar, expected", [
    (2, note("C", 1, "eighth") * 2 + attrs(3) + note("D", 9, "half", "<dot/>"), ["1/2", "1/2", "3"]),        # new divisions in a bar
    (256, note("C", 85, "eighth", "<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes>"
          "</time-modification>") * 3 + note("D", 768, "half", "<dot/>"), ["1/3"] * 3 + ["3"]),              # rounded triplets
    (7, note("C", 14, "half") + note("D", 14, "half"), ["2", "2"]),
])
def test_lengths_are_exact(tmp_path, divisions, bar, expected):
    score, _ = read(tmp_path, document([attrs(divisions, START) + bar]))
    assert lengths(score) == expected and not check_ticks(score)


def test_a_chord_note_can_have_a_rounded_length_of_its_own(tmp_path):
    fifth = "<time-modification><actual-notes>5</actual-notes><normal-notes>4</normal-notes></time-modification>"
    chord = note("E", 51, "16th", fifth).replace("<note>", "<note><chord/>")
    score, _ = read(tmp_path, document([attrs(256, START) + note("C", 256, "quarter") + chord + note("D", 768, "half", "<dot/>")]))
    assert lengths(score)[-1] == "3" and not check_ticks(score)


def test_a_meter_finer_than_the_lengths(tmp_path):
    fine = START.replace("<beats>4</beats><beat-type>4", "<beats>9</beats><beat-type>1024")
    score, _ = read(tmp_path, document([attrs(256, fine) + note("C", 9), note("C", 9)]))
    assert [str(score.quarters(b.length)) for b in score.bars] == ["9/256", "9/256"] and not check_ticks(score)


def test_the_resolution_is_the_coarsest_that_holds_the_times(tmp_path):
    assert read(tmp_path, document([WHOLE]))[0].tpq == 1
    assert read(tmp_path, document([attrs(10080, START) + note("C", 20160, "half") + note("D", 5040, "eighth") * 4]))[0].tpq == 2


def test_parts_of_different_length_are_refused(tmp_path):
    with pytest.raises(MusicError, match="has 1 measures, the first part 2"):
        read(tmp_path, document([WHOLE, WHOLE], [WHOLE]))


@pytest.mark.parametrize("text, message", [
    ("", "cannot read a.musicxml as MusicXML"), ("<score-partwise>", "cannot read a.musicxml as MusicXML"),
    (document([WHOLE])[:-20], "cannot read a.musicxml as MusicXML"), ("<svg/>", "is not a MusicXML score"),
    ("<score-partwise/>", "no parts or no measures"),
])
def test_broken_files_are_refused(tmp_path, text, message):
    with pytest.raises(MusicError, match=message):
        read(tmp_path, text)


def test_lost_elements_name_their_bar(tmp_path):
    slide = '<notations><slide type="start"/></notations>'
    _, report = read(tmp_path, document([attrs(1, START) + note("C", 1, "quarter"), note("D", 4, "whole", slide)],
                                        [WHOLE, WHOLE]))
    assert report.to_dict()["kept"] == {"slide": [2]}
