"""Elements of a MusicXML file that clefcore does not understand: kept beside the notes, moved by edits, written back."""
from __future__ import annotations

import re
from dataclasses import replace

import pytest

from clefcore.editing.cleftext import show_marks
from clefcore.editing.edit import EditError, apply_batch
from clefcore.editing.merge import three_way
from clefcore.editing.overlay import overlay
from clefcore.formats.kern import to_kern
from clefcore.formats.midi import to_midi
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.formats.textformat import dumps, from_document, loads, to_document
from clefcore.interface import cli, ops
from clefcore.history.project import Project
from clefcore.review.describe import describe
from clefcore.review.views import views
from clefcore.score.join import join
from clefcore.score.kept import facts, items, without
from clefcore.score.model import excerpt
from clefcore.score.unfold import unfold
from clefcore.score.validate import errors, validate



def note(p, tech='', length=1, chord=False, notations=''):
    kind = {1: 'quarter', 2: 'half', 4: 'whole'}[length]
    inside = (f'<technical>{tech}</technical>' if tech else '') + notations
    return (f'<note>{"<chord/>" if chord else ""}<pitch><step>{p[0]}</step><octave>{p[1]}</octave></pitch><duration>{length}</duration>'
            f'<voice>1</voice><type>{kind}</type>{f"<notations>{inside}</notations>" if inside else ""}</note>')


def line(tag, typ, number=1):
    end = ' line-end="up"' if tag == 'bracket' else ''
    return f'<direction><direction-type><{tag} type="{typ}"{end} number="{number}"/></direction-type></direction>'


def read(tmp_path, *bars):
    x = '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Violin</part-name></score-part></part-list><part id="P1">'
    for i, b in enumerate(bars, 1):
        first = '<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>' if i == 1 else ''
        x += f'<measure number="{i}">{first}{b}</measure>'
    f = tmp_path / 'a.musicxml'
    f.write_text(x + '</part></score-partwise>', encoding='utf-8')
    return read_musicxml(f)[0]


def edit(score, *commands):
    r = apply_batch(score, list(commands))
    return to_musicxml(r.score), list(r.dropped)


REST = note('C5', length=4)
FULL = note('C5', '<triple-tongue/><string>2</string>') + note('D5') + note('E5') + note('F5')


# 1. the pitch
@pytest.mark.parametrize('command', ['pitch b1.1:C5 B4', 'transpose b1 up M2', 'replace C5 B4 in b1', 'transpose b1 down P8'])
def test_what_depends_on_the_pitch_goes_with_it(tmp_path, command):
    x, dropped = edit(read(tmp_path, FULL, REST), command)
    assert '<string' not in x and '<triple-tongue' in x
    assert dropped == ['violin/b1: string: it does not fit the new pitch']


@pytest.mark.parametrize('command', ['set length b1.1 1/8', 'dyn b1.1 p', 'set voice b1.1 2', 'enharmonic b1.1:C5', 'pitch b1.2:D5 E5'])
def test_the_same_pitch_keeps_it(tmp_path, command):
    x, dropped = edit(read(tmp_path, FULL, REST), command)
    assert '<string>2</string>' in x and '<triple-tongue' in x and not dropped


def test_a_copy_at_the_octave_keeps_only_the_bowing(tmp_path):
    r = apply_batch(read(tmp_path, FULL, REST), ['copy b1', 'paste b2 --octave up'])
    x = to_musicxml(r.score)
    assert x.count('<triple-tongue') == 2 and x.count('<string') == 1
    assert list(r.dropped) == ['violin/b2: string: not copied, it does not fit the new pitch']


# 2. the ends of lines
HAMMER = note('C5', '<hammer-on type="start" number="1">H</hammer-on>') + note('D5', '<hammer-on type="stop" number="1"/>') + note('E5') + note('F5')
BRACKET = line('bracket', 'start') + FULL, REST, note('C5', length=2) + line('bracket', 'stop') + note('D5', length=2), REST


@pytest.mark.parametrize('command', ['delete b1.1', 'delete b1.2'])
def test_a_line_that_loses_an_end_goes(tmp_path, command):
    x, dropped = edit(read(tmp_path, HAMMER, REST), command)
    assert '<hammer-on' not in x
    assert sorted(dropped) == ['violin/b1: hammer-on: it was removed with its note', 'violin/b1: hammer-on: its other end is missing']


def test_a_line_over_bars(tmp_path):
    s = read(tmp_path, *BRACKET)
    x, dropped = edit(s, 'delete bars b3')
    assert '<bracket' not in x and len([d for d in dropped if 'bracket' in d]) == 2
    x, dropped = edit(s, 'delete bars b2')
    assert x.count('<bracket') == 2 and not [d for d in dropped if 'bracket' in d]
    x, dropped = edit(s, 'insert bars 1 after b1', 'transpose b1-b5 up P8')
    assert x.count('<bracket') == 2


def test_half_a_line_is_not_copied_and_the_first_one_stays(tmp_path):
    x, dropped = edit(read(tmp_path, *BRACKET), 'copy b1 to b2')
    assert x.count('<bracket') == 2 and x.index('<bracket') < x.index('<measure number="2"')
    assert 'violin/b2: bracket: not copied, its other end is missing' in dropped
    x, dropped = edit(read(tmp_path, HAMMER, REST), 'copy b1 to b2')
    assert x.count('<hammer-on') == 4 and not dropped


def test_a_line_that_the_file_left_open_stays(tmp_path):
    x, dropped = edit(read(tmp_path, line('bracket', 'start') + FULL, REST), 'dyn b1.1 p')
    assert '<bracket' in x and not dropped


# 3. split notes
def test_a_split_note_keeps_one_sign(tmp_path):
    half = note('C5', length=2) + note('D5', '<triple-tongue/><slide-x/>', 2)
    s = read(tmp_path, half.replace('<duration>2</duration>', '<duration>1</duration>', 1).replace('half', 'quarter', 1)
             + note('E5'), REST)
    x, dropped = edit(s, 'meter b1 2/4')
    assert '<tie type="start"/>' in x or '<tie type="start" />' in x
    assert x.count('<triple-tongue') == 1 and not dropped


def test_a_split_note_starts_its_line_from_the_last_piece(tmp_path):
    slide = note('C5', length=1) + note('D5', length=2, notations='<technical><hammer-on type="start" number="1"/></technical>') + note('E5', notations='<technical><hammer-on type="stop" number="1"/></technical>')
    x, dropped = edit(read(tmp_path, slide, REST), 'meter b1 2/4')
    assert x.count('<hammer-on') == 2 and not dropped
    second = x[x.index('<measure number="2"'):]
    assert second.count('<hammer-on') == 2


def test_a_split_breath_stays_where_the_breath_is(tmp_path):
    s = read(tmp_path, note('C5', length=1) + note('D5', length=2, notations='<articulations><breath-mark>salzedo</breath-mark></articulations>') + note('E5'), REST)
    x, _ = edit(s, 'meter b1 2/4')
    assert x.count('<breath-mark') == 1 and 'salzedo' in x


# 4. names
@pytest.mark.parametrize('command', ['write b1 | R1: 1 G5 1/1', 'delete b1.1', 'delete b1.1:C5', 'delete b1', 'delete bars b1'])
def test_what_goes_with_its_note_is_named(tmp_path, command):
    x, dropped = edit(read(tmp_path, FULL, REST), command)
    assert '<triple-tongue' not in x
    assert dropped == ['violin/b1: string: it was removed with its note', 'violin/b1: triple-tongue: it was removed with its note'] or \
        sorted(dropped) == ['violin/b1: string: it was removed with its note', 'violin/b1: triple-tongue: it was removed with its note']


def test_a_sign_that_the_user_removes_takes_its_details(tmp_path):
    s = read(tmp_path, note('C5', length=4, notations='<ornaments><turn slash="yes"/></ornaments>'), REST)
    assert '<turn slash="yes"' in to_musicxml(s)
    x, dropped = edit(s, 'unmark b1.1 turn')
    assert '<turn' not in x and dropped == ['violin/b1: turn: its sign was removed']


def test_a_detail_on_an_upper_note_of_a_chord_does_not_double_the_sign(tmp_path):
    s = read(tmp_path, note('C5', length=4) + note('E5', length=4, chord=True, notations='<ornaments><turn slash="yes"/></ornaments>'), REST)
    assert to_musicxml(s).count('<turn') == 1


def test_undoing_by_hand_and_a_batch_name_each_loss_once(tmp_path):
    _, dropped = edit(read(tmp_path, FULL, REST), 'pitch b1.1:C5 B4', 'delete b1.1')
    assert dropped == ['violin/b1: string: it does not fit the new pitch', 'violin/b1: triple-tongue: it was removed with its note']


# ---- in files, views and whole-score operations ----

ENDS = line('bracket', 'start'), line('bracket', 'stop')
DIAGRAM = ('<harmony><root><root-step>C</root-step></root><kind>major</kind>'
         '<frame><frame-strings>6</frame-strings><frame-frets>4</frame-frets></frame></harmony>')
WHOLE = (ENDS[0] + DIAGRAM + note('G4', '<triple-tongue/><string>4</string>') + note('A4') + ENDS[1] + note('B4', length=2),
         note('C5', length=4) + '<barline location="right"><fermata/></barline>')


def kept(score):
    return [(facts(x.value).name, x.part, x.at) for x in items(score)]


def test_a_file_comes_back_with_what_was_kept(tmp_path):
    score = read(tmp_path, *WHOLE)
    x = to_musicxml(score)
    for tag in ('<triple-tongue/>', '<string>4</string>', '<frame>', '<bracket type="start"', '<bracket type="stop"'):
        assert x.count(tag) == 1, tag
    path = tmp_path / 'again.musicxml'
    path.write_text(x, encoding='utf-8')
    again, report = read_musicxml(path)
    assert sorted(kept(again)) == sorted(kept(score)) and to_musicxml(again) == x
    assert report.lossless and set(report.kept) == {'bracket', 'fermata on a bar line', 'frame', 'frame-frets', 'frame-strings', 'string', 'triple-tongue'}


@pytest.mark.parametrize('suffix', ['clef', 'cleft'])
def test_projects_and_text_files_hold_it(tmp_path, suffix):
    score = read(tmp_path, *WHOLE)
    if suffix == 'clef':
        Project.create(str(tmp_path / 'x.clef'), score)
        again = Project.open(str(tmp_path / 'x.clef')).score
    else:
        again = loads(dumps(to_document(score)))
    assert items(again) == items(score)


def test_a_project_holds_it_apart_from_the_music(tmp_path):
    """A version that does not know the "kept" of a part reads the rest as it was."""
    score = read(tmp_path, *WHOLE)
    doc = to_document(score)
    for part in doc['parts']:
        del part['kept']
    assert to_document(from_document(doc)) == doc and not items(from_document(doc))
    assert [d.kind for d in from_document(doc).parts[0].directions] == ['chord']


def test_only_what_clefcore_does_not_read_is_kept(tmp_path):
    words = ('<direction><direction-type><dynamics><p/><invented/></dynamics></direction-type>'
             '<direction-type><words>dolce</words></direction-type></direction>')
    x = to_musicxml(read(tmp_path, words + note('G4', length=4)))
    assert (x.count('<p/>'), x.count('dolce'), x.count('<invented/>')) == (1, 1, 1)


def test_two_copies_of_a_line_at_once_get_different_numbers(tmp_path):
    first = ENDS[0] + note('G4', length=4)
    score = read(tmp_path, first, note('A4', length=4) + ENDS[1], line('bracket', 'start', 2) + note('B4', length=4) + line('bracket', 'stop', 2))
    r = apply_batch(score, ['copy b3', 'paste b2'])
    numbers = {typ: re.findall(f'<bracket type="{typ}"[^>]* number="([0-9]+)"', to_musicxml(r.score)) for typ in ('start', 'stop')}
    assert all(len(set(found[:2])) == len(found[:2]) for found in numbers.values())
    assert sorted(numbers['start']) == sorted(numbers['stop'])


def test_an_excerpt_and_the_written_out_repeats_keep_whole_lines_only(tmp_path):
    repeat = '<barline location="right"><repeat direction="backward"/></barline>'
    score = read(tmp_path, WHOLE[0] + ENDS[0], note('C5', length=4) + ENDS[1] + repeat)
    assert [n for n, _, _ in kept(excerpt(score, 1, 1))].count('bracket') == 2
    out = [n for n, _, _ in kept(unfold(score)[0])]
    assert out.count('triple-tongue') == 2 and out.count('bracket') == 8


def test_a_merge_takes_what_each_side_kept_and_names_half_a_line(tmp_path):
    base = read(tmp_path, ENDS[0] + note('G4', length=4), note('A4', length=4) + ENDS[1],
                note('G4', '<triple-tongue/>', 4))
    a = apply_batch(base, ['delete b1']).score
    result = three_way(base, a, apply_batch(base, ['pitch b3.1:G4 A4']).score)
    assert result.clean and [n for n, _, _ in kept(result.score)] == ['triple-tongue']


def test_views_name_it_and_other_formats_leave_it_out(tmp_path):
    score = read(tmp_path, *WHOLE)
    plain = without(score, {x.key for x in items(score)})
    part = views(score, ('notation',))['notation']['parts'][0]
    assert {x['element'] for x in part['kept']} == {'bracket', 'fermata on a bar line', 'frame', 'string', 'triple-tongue'}
    assert all(d['kind'] == 'chord' for d in part['directions'])
    assert 'G 4, quarter note; also here, not understood: triple-tongue, string' in describe(score)
    assert to_midi(score) == to_midi(plain) and to_kern(score) == to_kern(plain)
    marks = show_marks(score).splitlines()
    assert '# kept 11/b1.1 triple-tongue' in marks and [m for m in marks if not m.startswith('#')] == show_marks(plain).splitlines()


def test_the_user_can_remove_it(tmp_path):
    score = read(tmp_path, *WHOLE)
    r = apply_batch(score, ['remove kept 11/b1.1'])
    assert {'triple-tongue', 'string'}.isdisjoint(n for n, _, _ in kept(r.score)) and not [x for x in r.dropped if 'tongue' in x]
    with pytest.raises(EditError, match='nothing is kept'):
        apply_batch(score, ['remove kept b2.3'])


def test_the_answer_of_an_edit_names_what_went(tmp_path):
    read(tmp_path, *WHOLE)
    path = str(tmp_path / 'x.clef')
    r = ops.import_file(str(tmp_path / 'a.musicxml'), path, strict=True)
    assert r['lossless'] and 'triple-tongue (bars 1)' in cli.human('import', r)
    r = ops.edit(path, ['pitch b1.1:G4 A4'])
    assert r['dropped'] == ['violin/b1: string: it does not fit the new pitch']
    assert 'dropped violin/b1: string' in cli.human('edit', r)


def test_a_project_with_broken_xml_is_not_valid(tmp_path):
    score = read(tmp_path, *WHOLE)
    p = score.parts[0]
    broken = score.with_part(replace(p, directions=tuple(replace(d, value='<bracket') if d.kind == 'kept' else d for d in p.directions)))
    assert any('not XML' in str(x) for x in errors(validate(broken)))


def test_joined_and_overlaid_scores_keep_it(tmp_path):
    score = read(tmp_path, *WHOLE)
    names = sorted(n for n, _, _ in kept(score))
    for made in (join(score, score).score, overlay(score, score).score):
        assert sorted(n for n, _, _ in kept(made)) == sorted(names * 2)
        x = to_musicxml(made)
        assert x.count('<triple-tongue/>') == 2 and x.count('<bracket type="stop"') == 2


# 9. batches on a score that keeps nothing
def test_what_a_paste_brings_follows_the_same_rules(tmp_path):
    cut = apply_batch(read(tmp_path, FULL, REST), ['cut b1'])
    assert not items(cut.score) and cut.clipboard
    pasted = apply_batch(cut.score, ['paste b2'], cut.clipboard)
    assert [facts(x.value).name for x in items(pasted.score)] == ['triple-tongue', 'string'] and not pasted.dropped
    moved = apply_batch(cut.score, ['paste b2', 'transpose b2 up M2'], cut.clipboard)
    assert [facts(x.value).name for x in items(moved.score)] == ['triple-tongue']
    assert moved.dropped == ('violin/b2: string: it does not fit the new pitch',) and moved.clipboard == pasted.clipboard


def test_a_line_is_seen_whole_when_an_edit_touches_one_end(tmp_path):
    far = [REST] * 6
    s = read(tmp_path, line('bracket', 'start') + REST, *far, REST + line('bracket', 'stop'))
    x, dropped = edit(s, 'delete bars b8')
    assert '<bracket' not in x and dropped
    x, dropped = edit(s, 'pitch b4.1:C5 D5')
    assert x.count('<bracket') == 2 and not dropped
