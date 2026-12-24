"""Excerpts: a bar range on its own, with ties kept open at the edges on request (#14)."""
from __future__ import annotations

import shutil
import subprocess
from fractions import Fraction as Q
from pathlib import Path

import pytest

from clefcore.editing.edit import apply_batch
from clefcore.formats.midi import parse_smf, to_midi
from clefcore.formats.musicxml import to_musicxml
from clefcore.score.model import excerpt, from_dict, to_dict
from clefcore.score.pitch import MusicError
from clefcore.score.validate import errors, validate

from helpers import empty, read_back, score_of

SCHEMA = Path(__file__).parent / "schema"
xsd = pytest.mark.skipif(not (SCHEMA / "musicxml.xsd").is_file() or not shutil.which("xmllint"),
                         reason="no MusicXML schema or no xmllint")


def chain(bars: int):
    """`bars` whole C5s, every note tied to the next but the last, so bars 1..bars-1 each give a
    tie and bars 2..bars each receive one."""
    s = empty(bars=bars)
    writes = [f"write b{i} 11: 1 C5~ 1" for i in range(1, bars)]
    writes.append(f"write b{bars} 11: 1 C5 1")
    return apply_batch(s, writes).score


def two_bar_tie():
    """A self-contained tie in bars 2-3: bar 1 and bar 4 untied, bar 2 tied into bar 3."""
    s = empty()
    return apply_batch(s, ["write b1 11: 1 C5 1", "write b2 11: 1 C5~ 1",
                           "write b3 11: 1 C5 1", "write b4 11: 1 C5 1"]).score


def incoming_tie():
    """A tie that runs into bar 2: bar 1 tied into bar 2, bars 2 and 3 untied."""
    s = empty(bars=3)
    return apply_batch(s, ["write b1 11: 1 C5~ 1", "write b2 11: 1 C5 1",
                           "write b3 11: 1 C5 1"]).score


def heads(score):
    return [h for p in score.parts for e in p.events for h in e.heads]


def test_an_excerpt_is_the_bar_range_on_its_own():
    ex = excerpt(chain(5), 2, 4)
    assert [b.number for b in ex.bars] == [2, 3, 4]          # the bars keep their numbers
    assert [b.start for b in ex.bars] == [0, 4, 8]           # but the excerpt starts at tick 0
    assert [e.onset for p in ex.parts for e in p.events] == [0, 4, 8]
    assert not errors(validate(ex))


def test_a_tie_inside_the_excerpt_is_whole():
    ex = excerpt(two_bar_tie(), 2, 3, ties=True)
    assert [(h.tie, h.tie_stop) for h in heads(ex)] == [(True, False), (False, False)]
    assert not errors(validate(ex))                          # nothing runs past an edge here


def test_a_tie_running_in_from_before_is_marked_on_request():
    ex = excerpt(incoming_tie(), 2, 2, ties=True)
    assert [(h.tie, h.tie_stop) for h in heads(ex)] == [(False, True)]   # it receives, gives nothing
    xml = to_musicxml(ex)
    assert '<tie type="stop"/>' in xml and '<tied type="stop"/>' in xml
    assert '<tie type="start"/>' not in xml


def test_a_tie_running_past_the_end_stays_open_on_request():
    open_end = excerpt(chain(5), 1, 3, ties=True)
    assert heads(open_end)[-1].tie                           # the last note keeps its tie, open
    cut = excerpt(chain(5), 1, 3)
    assert not heads(cut)[-1].tie                            # without the request it is cut


def test_ties_are_cut_at_the_edges_by_default():
    ex = excerpt(chain(5), 2, 2)                             # a bar in the middle of the chain, no request
    assert not any(h.tie or h.tie_stop for h in heads(ex))   # both the incoming and outgoing ties are cut
    assert "<tie" not in to_musicxml(ex)


def test_an_open_tie_at_the_end_does_not_shorten_playback():
    open_end = excerpt(chain(5), 1, 3, ties=True)
    assert heads(open_end)[-1].tie                           # the tie is open at the end
    assert to_midi(open_end, unfold=False) == to_midi(excerpt(chain(5), 1, 3), unfold=False)
    tpq, tracks, _ = parse_smf(to_midi(open_end, unfold=False))
    last = max(b for tr in tracks for _, b, p, *_ in tr.notes if p == 72)
    assert Q(last, tpq) == Q(12)                             # the chain sounds through all three bars


def test_a_single_bar_excerpt():
    ex = excerpt(chain(5), 3, 3, ties=True)
    assert [b.number for b in ex.bars] == [3]
    assert len(heads(ex)) == 1
    assert heads(ex)[0].tie_stop and heads(ex)[0].tie        # it receives a tie and gives one


def test_a_bad_range_is_refused():
    s = chain(5)
    for first, last in ((4, 2), (0, 3), (3, 9)):
        try:
            excerpt(s, first, last)
        except MusicError:
            pass
        else:
            raise AssertionError(f"bars {first}-{last} should be refused")


def test_tie_stop_round_trips_through_the_json_form():
    ex = excerpt(chain(5), 2, 4, ties=True)
    assert from_dict(to_dict(ex)) == ex


def test_export_excerpts_a_bar_range_end_to_end(tmp_path):
    from clefcore.interface import ops
    path = str(tmp_path / "s.clef")
    ops.new(path, meter="4/4", key="C", bars=4, parts="violin")
    ops.write(path, "b1 | 11: 1 C5~ 1\nb2 | 11: 1 C5~ 1\nb3 | 11: 1 C5 1\nb4 | 11: 1 C5 1")
    out = tmp_path / "excerpt.musicxml"
    ops.export(path, str(out), bars="2-3", ties=True)
    xml = out.read_text(encoding="utf-8")
    assert '<measure number="2"' in xml and '<measure number="3"' in xml   # the range, with its numbers
    assert '<measure number="4"' not in xml
    assert xml.count('<tie type="stop"/>') == 2          # bar 2 receives from bar 1, bar 3 from bar 2
    assert xml.count('<tie type="start"/>') == 1          # only bar 2 ties onward within the excerpt
    cut = tmp_path / "cut.musicxml"
    ops.export(path, str(cut), bars="2-3")
    assert cut.read_text(encoding="utf-8").count('<tie type="stop"/>') == 1   # the incoming tie is cut
    mid, mid_cut = tmp_path / "a.mid", tmp_path / "b.mid"
    ops.export(path, str(mid), bars="2-3", ties=True)
    ops.export(path, str(mid_cut), bars="2-3")
    assert mid.read_bytes() == mid_cut.read_bytes()       # playback length is unchanged


@xsd
def test_the_acceptance_excerpt_is_schema_valid(tmp_path):
    # an excerpt that opens and closes in the middle of a tie chain: the opening note receives a
    # tie, the chain runs on within the excerpt, the closing note keeps its tie open, and the file
    # is still valid MusicXML
    ex = excerpt(chain(9), 3, 8, ties=True)
    assert heads(ex)[0].tie_stop                             # the opening note receives a tie
    assert all(h.tie for h in heads(ex))                     # every note is tied onward, the last open
    xml = to_musicxml(ex)
    assert '<tie type="start"/>' in xml and '<tied type="start"/>' in xml     # both tie and tied starts
    assert '<tie type="stop"/>' in xml and '<tied type="stop"/>' in xml       # stops at the opening and within
    d = tmp_path / "xsd"
    d.mkdir()
    for f in ("xlink.xsd", "xml.xsd"):
        shutil.copy(SCHEMA / f, d / f)
    text = (SCHEMA / "musicxml.xsd").read_text(encoding="utf-8")
    text = text.replace("http://www.musicxml.org/xsd/xml.xsd", "xml.xsd")
    text = text.replace("http://www.musicxml.org/xsd/xlink.xsd", "xlink.xsd")
    (d / "musicxml.xsd").write_text(text, encoding="utf-8")
    out = tmp_path / "excerpt.musicxml"
    out.write_text(xml, encoding="utf-8")
    r = subprocess.run(["xmllint", "--nonet", "--noout", "--schema", str(d / "musicxml.xsd"), str(out)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr[-2000:]

def test_musicxml_import_preserves_incoming_excerpt_tie(tmp_path):
    from clefcore.formats.musicxml_reader import read_musicxml

    ex = excerpt(incoming_tie(), 2, 2, ties=True)
    file = tmp_path / "excerpt.musicxml"
    file.write_text(to_musicxml(ex), encoding="utf-8")
    restored, _ = read_musicxml(file)
    assert heads(restored)[0].tie_stop
    assert not errors(validate(restored))


def test_import_and_project_history_keep_both_excerpt_endpoints(tmp_path):
    from clefcore.formats.musicxml_reader import read_musicxml
    from clefcore.formats.textformat import dumps, loads, to_document
    from clefcore.history.project import Project
    from clefcore.interface import ops

    ex = excerpt(chain(5), 2, 4, ties=True)
    file = tmp_path / "excerpt.musicxml"
    file.write_text(to_musicxml(ex), encoding="utf-8")
    restored, _ = read_musicxml(file)
    assert heads(restored)[0].tie_stop
    assert heads(restored)[-1].tie_open
    assert not errors(validate(restored))
    assert loads(dumps(to_document(restored))) == restored
    project = Project.create(tmp_path / "excerpt.clef", restored)
    ops.edit(str(project.path), ["dyn b1 p"])
    reopened = Project.open(project.path)
    assert reopened.state(0) == restored
    assert heads(reopened.score)[-1].tie_open
    assert to_musicxml(reopened.score).count('<tie type="start"/>') == 3


def test_explicit_open_tie_is_removed_when_boundary_becomes_internal(tmp_path):
    from clefcore.formats.musicxml_reader import read_musicxml
    from clefcore.editing.primitives import fix_ties
    from dataclasses import replace

    file = tmp_path / "excerpt.musicxml"
    file.write_text(to_musicxml(excerpt(chain(5), 2, 4, ties=True)), encoding="utf-8")
    score, _ = read_musicxml(file)
    part = score.parts[0]
    # Put an explicit endpoint on an internal note whose destination has changed.
    events = list(part.events)
    original = events[0]
    events[0] = replace(original, heads=(replace(original.heads[0], tie_open=True),))
    events[1] = replace(events[1], heads=(replace(events[1].heads[0], pitch=original.heads[0].pitch.transpose(1, 2)),))
    broken = replace(score, parts=(replace(part, events=tuple(events)),))
    fixed = fix_ties(broken)
    assert not heads(fixed)[0].tie and not heads(fixed)[0].tie_open


def test_excerpt_without_ties_cuts_preexisting_explicit_endpoints(tmp_path):
    from clefcore.formats.musicxml_reader import read_musicxml

    path = tmp_path / "excerpt.musicxml"
    path.write_text(to_musicxml(excerpt(chain(5), 2, 4, ties=True)), encoding="utf-8")
    original, _ = read_musicxml(path)
    cut = excerpt(original, original.bars[0].number, original.bars[-1].number)
    assert not heads(cut)[0].tie_stop
    assert not heads(cut)[-1].tie
    assert heads(cut)[0].tie


def test_inserting_a_bar_before_an_open_incoming_tie_drops_it(tmp_path):
    from clefcore.formats.musicxml_reader import read_musicxml

    path = tmp_path / "excerpt.musicxml"
    path.write_text(to_musicxml(excerpt(chain(5), 2, 4, ties=True)), encoding="utf-8")
    score, _ = read_musicxml(path)
    edited = apply_batch(score, ["insert bars 1 before b1"]).score
    assert not any(h.tie_stop for h in heads(edited))
    assert heads(edited)[-1].tie_open
    assert not errors(validate(edited))


def test_inserting_a_bar_after_an_open_outgoing_tie_drops_it(tmp_path):
    from clefcore.formats.musicxml_reader import read_musicxml

    path = tmp_path / "excerpt.musicxml"
    path.write_text(to_musicxml(excerpt(chain(5), 2, 4, ties=True)), encoding="utf-8")
    score, _ = read_musicxml(path)
    edited = apply_batch(score, ["insert bars 1 at end"]).score
    assert not heads(edited)[-1].tie
    assert not heads(edited)[-1].tie_open
    assert heads(edited)[0].tie_stop
    assert not errors(validate(edited))


def test_copy_and_paste_do_not_duplicate_an_incoming_endpoint(tmp_path):
    from clefcore.formats.musicxml_reader import read_musicxml

    path = tmp_path / "excerpt.musicxml"
    path.write_text(to_musicxml(excerpt(chain(5), 2, 4, ties=True)), encoding="utf-8")
    score, _ = read_musicxml(path)
    for commands in (["copy b1 to b2"], ["copy b1", "paste b2"]):
        copied = apply_batch(score, commands).score
        assert sum(h.tie_stop for h in heads(copied)) == 1
        assert not errors(validate(copied))


def test_writing_beyond_excerpt_end_clears_the_open_endpoint(tmp_path):
    from clefcore.formats.musicxml_reader import read_musicxml

    path = tmp_path / "excerpt.musicxml"
    path.write_text(to_musicxml(excerpt(chain(5), 2, 4, ties=True)), encoding="utf-8")
    score, _ = read_musicxml(path)
    extended = apply_batch(score, ["write b4 | 11: 1 D5 1"]).score
    assert not any(h.tie_open for h in heads(extended))
    assert not errors(validate(extended))


def again(tmp_path, s):
    _, out, _ = read_back(tmp_path, s)
    assert not errors(validate(out))
    return out


@pytest.mark.parametrize("line", ["slur b1.3 b2.1", "gliss b1.3 b2.1", "slide b1.3 b2.1", "trill b1.3 b2.1", "tremolo b1.3 b2.1 3", "cresc b1.3 b2.3"])
def test_a_line_over_the_edge_of_a_range(tmp_path, line):
    s = score_of(*[f"write b{n} | 11: 1 C5 1/2; 3 D5 1/2" for n in (1, 2, 3)], line)
    for first, last, whole in ((1, 1, False), (2, 3, False), (1, 2, True)):
        part = excerpt(s, first, last)
        assert not errors(validate(part))
        assert len(part.parts[0].spans) == (whole or line.startswith("cresc"))
        assert len(again(tmp_path, part).parts[0].spans) == len(part.parts[0].spans)
