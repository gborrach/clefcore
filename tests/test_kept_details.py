"""Kept elements in less usual places: bar lines, two staves, ornaments, the end of the score, damaged files."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import pytest

from clefcore.editing.edit import apply_batch
from clefcore.editing.merge import apply_patch, diff
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.formats.textformat import dumps, from_document, loads, to_document
from clefcore.review.describe import describe
from clefcore.review.views import views
from clefcore.score.kept import facts, items
from clefcore.score.model import excerpt
from clefcore.score.unfold import unfold
from clefcore.score.validate import errors, validate
from test_kept import DIAGRAM as BARE, line, note, read
from test_xsd import check, pytestmark as needs_schema, schema  # noqa: F401

WHOLE = note('C5', length=4)
DIAGRAM = BARE.replace('</frame-frets>', '</frame-frets><frame-note><string>5</string><fret>3</fret></frame-note>')


def bar_line(content, where='right'):
    return f'<barline location="{where}">{content}</barline>'


def names(score):
    return sorted(facts(x.value).name for x in items(score))


def bars_with(score, tag):
    """The numbers of the measures that hold an element, as export writes them."""
    return [int(m.get('number')) for m in ET.fromstring(to_musicxml(score)).iter('measure') for _ in m.iter(tag)]


def two_staves(tmp_path, attributes='', first=''):
    x = ('<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list><part id="P1">'
         f'<measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><staves>2</staves>{attributes}'
         f'</attributes>{first}' + WHOLE.replace('</type>', '</type><staff>1</staff>') + '<backup><duration>4</duration></backup>'
         + WHOLE.replace('<voice>1', '<voice>5').replace('</type>', '</type><staff>2</staff>') + '</measure></part></score-partwise>')
    path = tmp_path / 'two.musicxml'
    path.write_text(x, encoding='utf-8')
    return read_musicxml(path)


# ---- bar lines and the end of the score ----

def test_a_line_between_bar_lines_ends_in_its_own_bar(tmp_path):
    score = read(tmp_path, WHOLE, bar_line('<wavy-line type="start"/>', 'left') + WHOLE, WHOLE + bar_line('<wavy-line type="stop"/>'), WHOLE)
    assert bars_with(score, 'wavy-line') == [2, 3]


@pytest.mark.parametrize('command, bars', [('meter b1 2/4', [2]), ('insert bars 1 before b2', [1]), ('delete bars b2', [1])])
def test_a_sign_on_a_right_bar_line_stays_on_it(tmp_path, command, bars):
    score = read(tmp_path, WHOLE + bar_line('<fermata/>'), WHOLE, WHOLE)
    r = apply_batch(score, [command])
    assert bars_with(r.score, 'fermata') == bars and not r.dropped


def test_a_sign_goes_when_its_bar_line_goes(tmp_path):
    score = read(tmp_path, WHOLE + bar_line('<fermata/>'), WHOLE, WHOLE)
    r = apply_batch(score, ['meter b1 6/4'])
    assert not bars_with(r.score, 'fermata') and len(r.dropped) == 1 and 'its bar line is gone' in r.dropped[0]


@pytest.mark.parametrize('bar', [1, 2])
def test_the_end_of_a_shorter_bar_takes_its_signs_along(tmp_path, bar):
    short = note('C5', length=2) + '<note><rest/><duration>2</duration><voice>1</voice><type>half</type></note>'
    score = read(tmp_path, line('bracket', 'start') + short + bar_line('<fermata/>'), short + bar_line('<fermata/>') + line('bracket', 'stop'))
    r = apply_batch(score, [f'bar b{bar} length 2/4'])
    assert bars_with(r.score, 'fermata') == bars_with(r.score, 'bracket') == [1, 2] and not r.dropped


def test_what_stands_at_the_end_of_the_score_is_shown_and_copied(tmp_path):
    damp = '<direction><direction-type><damp-all/></direction-type></direction>'
    score = read(tmp_path, line('bracket', 'start') + WHOLE, WHOLE + line('bracket', 'stop') + damp)
    shown = views(score, ('notation',))['notation']['parts'][0]['kept']
    assert [x['element'] for x in shown] == ['bracket', 'bracket', 'damp-all']
    assert describe(score).count('bracket') == 2 and 'damp-all' in describe(score)
    assert names(excerpt(score, 1, 2)) == names(score) and 'damp-all' in names(excerpt(score, 2, 2))


# ---- two staves ----

def test_details_of_two_staves_stay_on_their_staves(tmp_path):
    score, report = two_staves(tmp_path, '<staff-details number="1"><staff-lines>5</staff-lines></staff-details>'
                                         '<staff-details number="2"><staff-lines>6</staff-lines></staff-details>')
    found = {x.get('number'): x.findtext('staff-lines') for x in ET.fromstring(to_musicxml(score)).iter('staff-details')}
    assert found == {'1': '5', '2': '6'} and report.kept


def voices(tag='principal-voice'):
    return ''.join(f'<direction><direction-type><{tag} type="{typ}" symbol="none"/></direction-type>'
                   f'{"<offset>2</offset>" if typ == "stop" else ""}<staff>{staff}</staff></direction>'
                   for staff in (1, 2) for typ in ('start', 'stop'))


# ---- ornaments ----

MARK = '<accidental-mark>quarter-sharp</accidental-mark>'          # those with a name of Clefcore's are read


def ornaments(content):
    return note('C5', length=4, notations=f'<ornaments>{content}</ornaments>')


def test_an_accidental_mark_follows_its_ornament(tmp_path):
    x = to_musicxml(read(tmp_path, ornaments(f'<trill-mark/>{MARK}<turn/>')))
    assert f'<trill-mark/>{MARK}<turn/>' in x


def test_an_accidental_mark_goes_with_its_ornament(tmp_path):
    score = read(tmp_path, ornaments(f'<turn slash="yes"/>{MARK}'))
    r = apply_batch(score, ['unmark b1.1 turn'])
    assert not names(r.score) and len(r.dropped) == 2


UPPER = (note('E5', length=4, notations=f'<ornaments><trill-mark/>{MARK}</ornaments>') + note('C5', length=4, chord=True))


def test_an_ornament_of_a_chord_keeps_its_accidental_mark(tmp_path):
    x = to_musicxml(read(tmp_path, UPPER))
    assert f'<trill-mark/>{MARK}</ornaments>' in x and x.count('<ornaments>') == 1


# ---- lines ----

def test_a_reversed_line_goes(tmp_path):
    score = read(tmp_path, note('C5', notations='<technical><hammer-on type="start"/></technical>') + note('D5', notations='<technical><hammer-on type="stop"/></technical>') + note('E5') + note('F5'))
    r = apply_batch(score, ['retrograde b1'])
    assert not names(r.score) and len(r.dropped) == 2


def test_the_middle_of_a_line_goes_with_it(tmp_path):
    score = read(tmp_path, line('bracket', 'start') + WHOLE, line('bracket', 'continue').replace(' line-end="up"', ' line-end="none"') + WHOLE,
                 WHOLE + line('bracket', 'stop'))
    assert names(apply_batch(score, ['transpose b1-b3 up M2']).score) == ['bracket'] * 3
    r = apply_batch(score, ['delete bars b1'])
    assert not names(r.score) and len(r.dropped) == 3


def test_a_line_that_the_file_left_open_survives_new_ids_and_undoing(tmp_path):
    score = read(tmp_path, line('bracket', 'start') + WHOLE + bar_line('<repeat direction="backward"/>'), WHOLE)
    assert names(unfold(score)[0]) == ['bracket'] * 2
    after = apply_batch(score, ['delete b1']).score
    assert names(apply_patch(after, diff(after, score))) == ['bracket']


# ---- what the answers say ----

@pytest.mark.parametrize('content, command, lost', [
    (note('C5', '<triple-tongue/>', 4), 'remove instrument violin', 'triple-tongue'), (DIAGRAM + WHOLE, 'remove chord symbol b1.1', 'frame'),
    (note('B4', '<string>2</string>').replace('<note>', '<note><grace/>').replace('<duration>1</duration>', '') + WHOLE, 'remove grace b1.1', 'string')])
def test_removing_something_else_names_what_went_with_it(tmp_path, content, command, lost):
    score = read(tmp_path, content)
    r = apply_batch(score, ['add instrument flute', command])
    assert len(r.dropped) == 1 and f' {lost}: ' in r.dropped[0]


def test_the_report_names_the_bar_of_what_is_lost(tmp_path):
    read(tmp_path, bar_line('<fermata/>', 'middle') + WHOLE, WHOLE + bar_line('<fermata/>'))
    _, report = read_musicxml(tmp_path / 'a.musicxml')
    assert report.kept == {'fermata on a bar line': [2]} and report.not_represented['fermata on a bar line'] == [1]


def test_the_second_of_two_different_signs_of_a_chord_is_reported(tmp_path):
    chord = (note('C5', length=4, notations='<fermata>double-square</fermata>')
             + note('E5', length=4, chord=True, notations='<fermata>double-dot</fermata>'))
    score = read(tmp_path, chord)
    _, report = read_musicxml(tmp_path / 'a.musicxml')
    assert len(report.kept) == len(report.not_represented) == 1 and next(iter(report.kept)).split()[-1] in to_musicxml(score)


def test_two_equal_chord_symbols_keep_their_own(tmp_path):
    symbol = '<harmony><root><root-step>C</root-step></root><kind>major</kind>{}</harmony>'
    score = read(tmp_path, symbol.format('<inversion>1</inversion>') + symbol.format('') + WHOLE)
    assert to_musicxml(score).count('<inversion>') == 1


def test_text_between_elements_is_kept(tmp_path):
    other = '<other-foo>mixed <b>x</b> tail</other-foo>'
    assert other in to_musicxml(read(tmp_path, note('C5', length=4, notations=other)))


# ---- damaged projects ----

@pytest.mark.parametrize('bad', ['<x', '<x/>', '|', 'a b|<x/>', 'pitch/step|<x/>', '|<pitch/>', '=|<x/>', 3, None])
def test_a_damaged_element_of_a_note_is_an_error_and_not_a_crash(tmp_path, bad):
    doc = to_document(read(tmp_path, note('C5', '<triple-tongue/>', 4)))
    kept = doc['parts'][0]['kept']['notes']
    kept[next(iter(kept))] = [bad]
    assert errors(validate(from_document(doc)))


@pytest.mark.parametrize('bad', ['<note><rest/></note>', '<backup><duration>1</duration></backup>', 'x', 3])
def test_a_damaged_element_of_a_place_is_an_error(tmp_path, bad):
    doc = to_document(read(tmp_path, line('bracket', 'start') + WHOLE))
    doc['parts'][0]['kept']['places'][0]['xml'] = bad
    assert errors(validate(from_document(doc)))


# ---- the schema ----

def staves(tag):
    return ''.join(f'<measure-style number="{n}"><{tag} type="start"/></measure-style>' for n in (1, 2))


@needs_schema
@pytest.mark.parametrize('content, commands', [
    (UPPER, ()), (ornaments(f'<turn slash="yes"/>{MARK}'), ['unmark b1.1 turn']), (ornaments(f'<trill-mark/>{MARK}'), ['unmark b1.1 trill']),
    ('<bookmark id="here"/>' + WHOLE, ()), (note('C5', '<triple-tongue/><string>2</string>', 4) + bar_line('<wavy-line type="stop"/><fermata/>'), ['copy b1', 'paste b2']),
    (line('bracket', 'start') + DIAGRAM + WHOLE + line('bracket', 'stop'), ['copy b1', 'paste b2', 'transpose b2 up M2']),
])
def test_export_is_valid(tmp_path, schema, content, commands):  # noqa: F811
    score = read(tmp_path, content, WHOLE)
    check(schema, to_musicxml(apply_batch(score, list(commands)).score if commands else score), tmp_path)


@needs_schema
@pytest.mark.parametrize('attributes, first', [(staves('slash'), ''), (staves('beat-repeat'), ''), ('', voices())])
def test_export_of_two_staves_is_valid(tmp_path, schema, attributes, first):  # noqa: F811
    score, report = two_staves(tmp_path, attributes, first)
    assert report.kept
    check(schema, to_musicxml(score), tmp_path)
    assert items(loads(dumps(to_document(score)))) == items(score)
    if first:
        assert re.findall(r'<principal-voice type="(\w+)"', to_musicxml(score)).count('stop') == 2
