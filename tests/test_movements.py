"""Movements: titled sections of one project, with their own headings and bar numbering.

`Score.movements` records `(title, first bar index)` for each movement. A movement is a boundary
and a title only: the music stays in one timeline, so editing a later movement never touches an
earlier one. Bar numbering restarts at each movement's first bar (`Score.local_numbers`), which is
what a notation program prints; the score's own bar numbers stay the global addresses used by
every command. Movements survive clefcore/1, cleftext and excerpts, and follow inserted and
deleted bars.
"""
from __future__ import annotations

import re
import zipfile

import pytest

from clefcore.editing.cleftext import show_marks
from clefcore.editing.edit import EditError
from clefcore.formats.musicxml import write_mxl
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.interface import ops
from clefcore.review.describe import describe
from clefcore.score.model import Movement, excerpt, from_dict, new_score, to_dict
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate

from helpers import edited, empty, read_back


def _score(bars=16):
    return empty(bars=bars, parts=("flute",))


def _two(s):
    return edited(s, 'movement b1 "Allegro"', 'movement b9 "Adagio"')


# ---- the model ----------------------------------------------------------------------------------

def test_a_new_score_has_no_movements():
    assert _score().movements == ()


def test_a_movement_records_its_title_and_first_bar():
    s = _two(_score())
    assert s.movements == (Movement("Allegro", 0), Movement("Adagio", 8))
    assert not errors(validate(s))


def test_movements_are_kept_in_bar_order():
    s = edited(_score(), 'movement b9 "Adagio"', 'movement b1 "Allegro"')
    assert [m.first for m in s.movements] == [0, 8]


def test_movement_at_finds_the_movement_a_bar_falls_in():
    s = _two(_score())
    assert s.movement_at(0) == Movement("Allegro", 0)
    assert s.movement_at(7) == Movement("Allegro", 0)
    assert s.movement_at(8) == Movement("Adagio", 8)
    assert s.movement_at(15) == Movement("Adagio", 8)


def test_movement_at_is_none_before_the_first_movement():
    s = edited(_score(), 'movement b5 "Adagio"')
    assert s.movement_at(0) is None and s.movement_at(3) is None
    assert s.movement_at(4) == Movement("Adagio", 4)


def test_local_numbers_restart_at_each_movement():
    s = _two(_score())
    assert s.local_numbers() == [1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 4, 5, 6, 7, 8]


def test_local_numbers_are_none_before_the_first_movement():
    s = edited(_score(), 'movement b5 "Adagio"')
    assert s.local_numbers()[:4] == [None, None, None, None]
    assert s.local_numbers()[4] == 1


# ---- the movement command ----------------------------------------------------------------------

def test_movement_sets_a_title_at_a_bar():
    s = edited(_score(), 'movement b9 "Adagio"')
    assert s.movements == (Movement("Adagio", 8),)


def test_movement_replaces_a_movement_already_at_that_bar():
    s = edited(_score(), 'movement b9 "Adagio"', 'movement b9 "Allegro"')
    assert s.movements == (Movement("Allegro", 8),)


def test_movement_needs_a_title():
    with pytest.raises(EditError):
        edited(_score(), "movement b9")


def test_movement_rejects_a_bar_that_is_not_there():
    with pytest.raises(EditError):
        edited(_score(4), 'movement b9 "Adagio"')


def test_remove_movement_drops_the_movement_at_a_bar():
    s = edited(_two(_score()), "remove movement b9")
    assert s.movements == (Movement("Allegro", 0),)


def test_remove_movement_reports_a_bar_with_no_movement():
    with pytest.raises(EditError):
        edited(_score(), "remove movement b9")


# ---- editing keeps movements where the music is ------------------------------------------------

def test_inserting_bars_moves_a_later_movement():
    s = edited(_two(_score()), "insert bars 2 after b4")
    assert s.movements == (Movement("Allegro", 0), Movement("Adagio", 10))


def test_deleting_bars_before_a_movement_shifts_it_back():
    s = edited(_two(_score()), "delete bars b1-b2")
    assert s.movements == (Movement("Adagio", 6),)


def test_deleting_a_whole_movement_drops_it():
    s = edited(_two(_score()), "delete bars b9-b16")
    assert s.movements == (Movement("Allegro", 0),)


def test_editing_the_second_movement_leaves_the_first_alone():
    s = edited(_score(), "write b1 | 11: 1 C4 1", 'movement b1 "Allegro"', 'movement b9 "Adagio"')
    second_movement_start = s.bars[8].start
    before = tuple(e for e in s.part("flute").events if e.onset < second_movement_start)
    after = edited(s, "write b12 | 11: 1 G4 1")
    assert after.movements == s.movements
    assert tuple(e for e in after.part("flute").events if e.onset < second_movement_start) == before


# ---- serialization ----------------------------------------------------------------------------

def test_movements_round_trip_through_clefcore_1():
    s = _two(_score())
    assert from_dict(to_dict(s)).movements == s.movements


def test_movements_round_trip_through_cleftext():
    s = _two(_score())
    marks = show_marks(s).splitlines()
    assert 'movement b1 "Allegro"' in marks and 'movement b9 "Adagio"' in marks
    again = edited(_score(), *marks)
    assert again.movements == s.movements


def test_an_excerpt_keeps_the_movements_inside_it():
    s = _two(_score())
    ex = excerpt(s, 9, 16)
    assert ex.movements == (Movement("Adagio", 0),)


def test_an_excerpt_drops_movements_outside_it():
    s = _two(_score())
    ex = excerpt(s, 1, 8)
    assert ex.movements == (Movement("Allegro", 0),)


# ---- review ------------------------------------------------------------------------------------

def test_describe_gives_each_movement_a_heading():
    text = describe(_two(_score()))
    assert "Movement 1: Allegro" in text and "Movement 2: Adagio" in text


# ---- plain MusicXML ----------------------------------------------------------------------------

@pytest.mark.parametrize("commands", [
    ('movement b1 "Allegro"', 'movement b9 "Adagio & fuga"'),
    ('movement b5 "Trio"',),
    ('movement b9 "Adagio"', 'text b9.1 "dolce"', "rehearsal b9 A", "tempo b9 60 \"Lento\""),
])
def test_a_plain_file_keeps_the_movements(tmp_path, commands):
    score = edited(_score(), *commands)
    _, back, report = read_back(tmp_path, score)
    assert back.movements == score.movements and back.local_numbers() == score.local_numbers()
    assert [d.value for d in back.parts[0].directions] == [d.value for d in score.parts[0].directions]
    assert not report.not_represented and not report.altered


def test_words_without_the_id_of_a_title_are_a_text(tmp_path):
    """Another program may write the file again without the id, and a bold text of its own is no movement."""
    _, back, _ = read_back(tmp_path, _two(_score()), lambda text: re.sub(r' id="movement\.\d+"', "", text))
    assert back.movements == () and [d.value for d in back.parts[0].directions] == ["Allegro", "Adagio"]


def test_the_titles_are_written_once_in_a_file_with_more_parts(tmp_path):
    text, back, _ = read_back(tmp_path, edited(empty(bars=2, parts=("flute", "piano")), 'movement b2 "Trio"'))
    assert text.count(">Trio</words>") == 1 and back.movements == (Movement("Trio", 1),)


def test_an_opus_has_each_title_once(tmp_path):
    write_mxl(_two(_score()), tmp_path / "a.mxl")
    with zipfile.ZipFile(tmp_path / "a.mxl") as package:
        assert [package.read(f"mvt{k}.musicxml").decode("utf-8").count(title) for k, title in ((1, "Allegro"), (2, "Adagio"))] == [1, 1]


# ---- MusicXML opus export (.mxl) ------------------------------------------------------------------

def _titled_two():
    s = new_score(parse_meter("4/4"), parse_key("C"), 16, ("flute",), meta={"title": "Sonata"})
    return _two(s)


def _opus(tmp_path, s, name="opus.mxl"):
    out = tmp_path / name
    write_mxl(s, out)
    return out


def _measures(text):
    return re.findall(r'<measure number="(\d+)"', text)


def test_a_score_with_movements_exports_one_file_a_movement(tmp_path):
    with zipfile.ZipFile(_opus(tmp_path, _titled_two())) as z:
        names = z.namelist()
    assert "opus.musicxml" in names and "mvt1.musicxml" in names and "mvt2.musicxml" in names
    assert "score.musicxml" not in names


def test_a_score_without_movements_exports_a_single_score(tmp_path):
    with zipfile.ZipFile(_opus(tmp_path, _score())) as z:
        names = z.namelist()
    assert "score.musicxml" in names and "opus.musicxml" not in names


def test_the_container_points_at_the_opus(tmp_path):
    with zipfile.ZipFile(_opus(tmp_path, _titled_two())) as z:
        container = z.read("META-INF/container.xml").decode()
    assert 'full-path="opus.musicxml"' in container


def test_the_mimetype_is_the_musicxml_media_type_and_is_stored(tmp_path):
    with zipfile.ZipFile(_opus(tmp_path, _titled_two())) as z:
        assert z.read("mimetype") == b"application/vnd.recordare.musicxml"
        assert z.getinfo("mimetype").compress_type == zipfile.ZIP_STORED


def test_the_opus_manifest_names_the_work_and_links_each_movement(tmp_path):
    with zipfile.ZipFile(_opus(tmp_path, _titled_two())) as z:
        opus = z.read("opus.musicxml").decode()
    assert '<opus version="4.0"' in opus
    assert "<title>Sonata</title>" in opus
    assert '<score xlink:href="mvt1.musicxml"/>' in opus
    assert '<score xlink:href="mvt2.musicxml"/>' in opus


def test_each_movement_file_carries_its_number_and_title(tmp_path):
    with zipfile.ZipFile(_opus(tmp_path, _titled_two())) as z:
        first, second = z.read("mvt1.musicxml").decode(), z.read("mvt2.musicxml").decode()
    assert "<movement-number>1</movement-number>" in first and "<movement-title>Allegro</movement-title>" in first
    assert "<movement-number>2</movement-number>" in second and "<movement-title>Adagio</movement-title>" in second


def test_measure_numbers_restart_in_each_movement(tmp_path):
    with zipfile.ZipFile(_opus(tmp_path, _titled_two())) as z:
        first, second = z.read("mvt1.musicxml").decode(), z.read("mvt2.musicxml").decode()
    assert _measures(first) == [str(i) for i in range(1, 9)]
    assert _measures(second) == [str(i) for i in range(1, 9)]


def test_bars_before_the_first_movement_survive_the_opus(tmp_path):
    s = edited(_score(), 'movement b5 "Adagio"')
    with zipfile.ZipFile(_opus(tmp_path, s)) as z:
        first = z.read("mvt1.musicxml").decode()
    restored, _ = read_musicxml(tmp_path / "opus.mxl")
    assert len(restored.bars) == 16 and restored.movements == s.movements
    assert _measures(first) == [str(i) for i in range(1, 13)]   # bars 5-16, twelve bars


def test_each_movement_file_reads_back_lossless(tmp_path):
    out = _opus(tmp_path, _titled_two())
    with zipfile.ZipFile(out) as z:
        for name in ("mvt1.musicxml", "mvt2.musicxml"):
            z.extract(name, tmp_path / "back")
    for name in ("mvt1.musicxml", "mvt2.musicxml"):
        score, report = read_musicxml(tmp_path / "back" / name)
        assert len(score.bars) == 8 and report.lossless


def test_the_mxl_package_is_deterministic(tmp_path):
    a, b = _opus(tmp_path, _titled_two(), "a.mxl"), _opus(tmp_path, _titled_two(), "b.mxl")
    assert a.read_bytes() == b.read_bytes()


def test_export_recognises_the_mxl_extension(tmp_path):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=16, parts="flute", title="Sonata")
    ops.edit(path, ['movement b1 "Allegro"', 'movement b9 "Adagio"'])
    r = ops.export(path, str(tmp_path / "opus.mxl"))
    assert r["format"] == "mxl"
    assert zipfile.is_zipfile(tmp_path / "opus.mxl")

def test_import_entire_opus(tmp_path):
    s = edited(_titled_two(), "write b9 | 11: 1 D5 1")
    restored, report = read_musicxml(_opus(tmp_path, s))
    assert report.lossless and not errors(validate(restored))
    assert restored.movements == s.movements and restored.local_numbers() == s.local_numbers()
    assert restored.meta_value("title") == "Sonata"
    assert [(e.onset, h.pitch) for e in restored.parts[0].events for h in e.heads] == [
        (e.onset, h.pitch) for e in s.parts[0].events for h in e.heads]


@pytest.mark.parametrize("href", ["missing.xml", "../outside.xml", "https://example.org/x", ""])
def test_invalid_opus_reference(tmp_path, href):
    from clefcore.score.pitch import MusicError
    path = tmp_path / "bad.mxl"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", '<container><rootfile full-path="opus.xml"/></container>')
        z.writestr("opus.xml", f'<opus xmlns:xlink="http://www.w3.org/1999/xlink"><score xlink:href="{href}"/></opus>')
    with pytest.raises(MusicError, match="opus"):
        read_musicxml(path)


@pytest.mark.parametrize("large", ["META-INF/container.xml", "score.xml"])
def test_mxl_limits_uncompressed_xml_members(tmp_path, monkeypatch, large):
    import zipfile
    from clefcore.formats import musicxml_reader as reader
    from clefcore.score.pitch import MusicError

    path = tmp_path / "large.mxl"
    members = {"META-INF/container.xml": '<container><rootfile full-path="score.xml"/></container>',
               "score.xml": "<score-partwise/>"}
    members[large] += " " * 2048
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, xml in members.items():
            archive.writestr(name, xml)
    monkeypatch.setattr(reader, "MAX_BYTES", 1024)
    assert path.stat().st_size < reader.MAX_BYTES
    with pytest.raises(MusicError, match="size limit"):
        reader.read_musicxml(path)
