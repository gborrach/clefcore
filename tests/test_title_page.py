"""The texts of the first page and the information about the work, in every format and view."""
import re

import pytest

from clefcore import Project
from clefcore.editing.edit import apply_batch
from clefcore.formats.kern import to_kern
from clefcore.formats.midi import to_midi
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.review.views import views
from clefcore.score.model import META_FIELDS, PRINTED_META, new_score
from clefcore.score.pitch import parse_key, parse_meter

ALL = {f: f"The {f} & more" for f in META_FIELDS}


def piece(fields=ALL):
    return apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 1, ("voice",)), [f'meta {k} "{v}"' for k, v in fields.items()]).score


def reread(tmp_path, text):
    path = tmp_path / "a.musicxml"
    path.write_text(text, encoding="utf-8")
    return read_musicxml(path)


def test_every_field_survives_musicxml(tmp_path):
    score = piece()
    back, report = reread(tmp_path, to_musicxml(score))
    assert back.meta == score.meta and report.lossless and not any("not kept" in n for n in report.notes)


@pytest.mark.parametrize("field", META_FIELDS)
def test_one_field_alone_survives(field, tmp_path):
    back, _ = reread(tmp_path, to_musicxml(piece({field: "Alone"})))
    assert dict(back.meta) == ({"title": "Alone"} if field == "movement-title" else {field: "Alone"})     # a piece needs a title


def test_text_has_every_field_and_graphics_what_is_printed():
    shown = views(piece(), ("notation", "graphics"))
    assert shown["notation"]["meta"] == ALL and set(shown["graphics"]["heading"]) == set(PRINTED_META)


def test_printed_texts_have_places_that_do_not_overlap():
    text = to_musicxml(piece())
    places = re.findall(r'<credit-words default-x="(\d+)" default-y="(\d+)"', text)
    assert len(places) == text.count("<credit-words") == 5 and len(set(places)) == 5


def test_a_file_with_several_authors_and_rights(tmp_path):
    text = to_musicxml(piece({"title": "T"})).replace("<identification>", (
        '<identification><creator type="composer">A</creator><creator type="composer">B</creator><creator type="editor">E</creator>'
        "<rights>One</rights><rights>Two</rights>"))
    back, report = reread(tmp_path, text)
    assert dict(back.meta) == {"title": "T", "composer": "A, B", "copyright": "One; Two"}
    assert "not kept: creator editor" in report.notes


def test_a_subtitle_of_an_earlier_version_is_read_as_one(tmp_path):
    text = to_musicxml(piece({"title": "T"})).replace("<identification>", "<movement-title>S</movement-title><identification>").replace(
        "<part-list>", '<credit page="1"><credit-type>subtitle</credit-type><credit-words>S</credit-words></credit><part-list>')
    assert dict(reread(tmp_path, text)[0].meta) == {"title": "T", "subtitle": "S"}


def test_other_formats_and_the_new_command(tmp_path):
    score = piece()
    assert "!!!LAR: The arranger & more" in to_kern(score) and "!!!OPS: The work-number & more" in to_kern(score)
    assert b"The copyright & more" in to_midi(score)
    song = Project.new(str(tmp_path / "s.clef"), parts="violin", copyright="(c) Nobody", translator="T")
    assert song.info()["meta"] == {"copyright": "(c) Nobody", "translator": "T"}
