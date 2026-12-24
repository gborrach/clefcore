"""What is drawn: the key of each staff, percussion without one, movement titles, ranges, and files with any name."""
import re
import stat
import sys
import unicodedata

import pytest

from clefcore.editing.edit import apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.interface import ops
from clefcore.review import render
from clefcore.review.views import views
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter


def score(*commands, parts=("violin",), bars=4, key="C"):
    return apply_batch(new_score(parse_meter("4/4"), parse_key(key), bars, parts), list(commands)).score


def staves(s) -> dict[int, list[str]]:
    """{staff: its key signatures in order} of the MEI that is drawn."""
    text = render.to_mei(s)
    out: dict[int, list[str]] = {}
    for n, inside in re.findall(r'<staffDef[^>]*? n="(\d+)"[^>]*>(.*?)</staffDef>', text, re.S):
        out.setdefault(int(n), []).extend(re.findall(r'<keySig[^>]*sig="(\w+)"', inside))
    return out


def test_each_staff_has_its_own_key():
    pytest.importorskip("verovio")
    s = score("key b1 D", "key b2 F", "meter b2 3/4", "change instrument clarinet/b3 clarinet-a", "key drums/b4 Eb", parts=("violin", "clarinet-bb", "drums"))
    assert staves(s) == {1: ["2s", "1f"], 2: ["4s", "1s", "4f"], 3: []}
    s = score("key b1 D", "key violin/b2 Eb", "key b3 A", parts=("piano", "violin"))
    assert staves(s) == {1: ["2s", "3s"], 2: ["2s", "3s"], 3: ["2s", "3f"]}


def test_the_drawing_keeps_the_ids_of_the_notes():
    pytest.importorskip("verovio")
    s = score("key b2 D", "write violin.11 b2: F#4/1", parts=("violin", "clarinet-bb"))
    head = s.parts[0].events[-1].heads or next(e.heads for e in s.parts[0].events if e.heads)
    assert f'n{head[0].id:06d}' in "".join(render.render_svg(s, 2, 3))


def test_a_percussion_staff_has_no_key(tmp_path):
    s = score("write drums.11 b1: snare/1", parts=("drums", "violin", "snare-drum"), key="Eb")
    xml = to_musicxml(s)
    assert xml.count("<fifths>") == 1
    (tmp_path / "a.musicxml").write_text(xml, encoding="utf-8")
    back, _ = read_musicxml(str(tmp_path / "a.musicxml"))
    assert back.keys == s.keys and not any(p.keys for p in back.parts)
    graphics = views(s, ("graphics",))["graphics"]["parts"]
    assert [bool(p["keys"]) for p in graphics] == [False, True, False]
    alone = score(parts=("drums",), key="Eb")                    # nothing else says the key
    assert "<fifths>-3" in to_musicxml(alone) and "<fifths>-3" not in to_musicxml(render._to_draw(alone))


def test_the_key_of_percussion_staves_in_a_file_says_nothing(tmp_path):
    xml = to_musicxml(score("write drums.11 b1: snare/1", "write snare.11 b1: snare/1", parts=("drums", "violin", "snare-drum"), key="Eb"))
    xml = re.sub(r"(<divisions>\d+</divisions>)(?!<key>)", r"\1<key><fifths>0</fifths></key>", xml)
    assert xml.count("<fifths>0") == 2
    (tmp_path / "a.musicxml").write_text(xml, encoding="utf-8")
    back, _ = read_musicxml(str(tmp_path / "a.musicxml"))
    assert back.key_at(0).fifths == -3 and not any(p.keys for p in back.parts)


def test_movement_titles_are_drawn_and_not_exported():
    s = score('movement b1 "Allegro"', 'movement b3 "Adagio & fuga"')
    assert "Adagio" not in to_musicxml(s)
    drawn = to_musicxml(s, drawing=True)
    assert [x for x in re.findall(r"<words[^>]*>([^<]*)</words>", drawn)] == ["Allegro", "Adagio &amp; fuga"]


def test_a_range_drawn_alone_has_no_title_and_no_earlier_tempo():
    s = score("meta title Song", "tempo b2.3 66", "tempo b4 90")
    later = render.bars_of(s, 3, 4)
    assert not later.meta and [int(t.bpm) for t in later.tempos] == [90]
    assert dict(render.bars_of(s, 1, 2).meta)["title"] == "Song"
    assert [int(t.bpm) for t in render.bars_of(s, 4, 4).tempos] == [90]


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in program is a script")
@pytest.mark.parametrize("name", ["perché.png", unicodedata.normalize("NFD", "è.svg"), "a[1].png", "b*.png", "one page.pdf"])
def test_musescore_pages_with_any_file_name(tmp_path, monkeypatch, name):
    program = tmp_path / "mscore"
    program.write_text("#!/bin/sh\nwhile [ $# -gt 1 ]; do [ \"$1\" = -o ] && out=\"$2\"; shift; done\ncase \"$out\" in\n"
                       "*.pdf) echo page > \"$out\";;\n*) for k in 1 2 10; do echo $k > \"${out%.*}-$k.${out##*.}\"; done;;\nesac\n", encoding="utf-8")
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("CLEFCORE_MUSESCORE", str(program))
    path = str(tmp_path / "s.clef")
    ops.new(path, parts="violin", bars=1)
    out = str(tmp_path / name)
    files = ops.proof(path, out, engine="musescore")["files"]
    stem, ext = out.rsplit(".", 1)
    assert files == ([out] if ext == "pdf" else [f"{stem}-{k}.{ext}" for k in (1, 2, 10)])
    assert [open(f, encoding="utf-8").read().strip() for f in files] == (["page"] if ext == "pdf" else ["1", "2", "10"])
    if ext != "pdf":                                              # a project of that name is never replaced
        project = f"{stem}-2.{ext}"
        (tmp_path / "s.clef").replace(project)
        ops.new(path, parts="violin", bars=1)
        with pytest.raises(ops.ClefcoreError, match="project"):
            ops.proof(path, out, engine="musescore")


def test_naturals_cancel_the_signs_that_go():
    keys = [f"key b{n} {k}" for n, k in enumerate(("D", "G", "F", "C", "Eb", "Bb", "Cb"), 1)]
    s = score(*keys, bars=7)
    assert re.findall(r"<key>(?:<cancel>(-?\d)</cancel>)?<fifths>(-?\d)", to_musicxml(s, drawing=True)) == [
        ("", "2"), ("2", "1"), ("1", "-1"), ("-1", "0"), ("", "-3"), ("-3", "-2"), ("", "-7")]
    assert "<cancel>" not in to_musicxml(s)
    pytest.importorskip("verovio")
    naturals = lambda s: len(re.findall(r'<use [^>]*#E261', "".join(render.render_svg(s))))               # noqa: E731
    assert naturals(score(*keys[:6], bars=6)) == 1 + 1 + 1 + 0 + 1
    assert naturals(score(*keys[:6], bars=6, parts=("violin", "clarinet-bb"))) == 4 + (1 + 2 + 0 + 2 + 1)      # E A G D F C
