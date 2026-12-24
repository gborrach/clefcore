"""Humdrum **kern export: spines, alignment, and what each mark becomes."""
from __future__ import annotations

import re
from fractions import Fraction as Q

import pytest

from clefcore.editing.edit import apply_batch
from clefcore.formats.kern import to_kern
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.interface import ops

from helpers import empty, piece, score_of


def piece():
    s = empty(key="G", parts=("piano", "violin"))
    return apply_batch(s, [
        "write b1 piano.R1: 1 G4 1/4; 2 A4 1/4; 3 B4 1/2 | piano.L1: 1 G2+D3 1",
        "write b2 piano.R1: 1 C5 1/8; 1+1/8 B4 1/8; 2 A4 1/4; 3 G4 1/2 | piano.L1: 1 C3 1/2; 3 D3 1/2",
        "write b1 violin.11: 1 D5 1/4; 2 E5 1/4; 3 r 1/2",
        "write b3 piano.R1: 1 D5 1/12; 1+1/12 C5 1/12; 1+1/6 B4 1/12; 2 A4 3/4",
        "dyn piano.R/b1.1 p", "dyn piano.R/b3.1 f", "cresc piano.R/b1.2 b2.1", "slur piano.R1/b1.1 b1.3",
        "pedal piano.L/b1.1 b2.1", "pedal piano.L/b2.1 b3.1", "text piano.R/b2.1 dolce",
        'lyrics violin.11/b1.1 "Sun- light"', "chord symbol piano.R/b1.1 Gmaj7", "repeat b1-b2",
        "rehearsal b3 A", "meta title A study", "meta composer Someone", "dyn violin/b1.1 mf",
    ]).score


def spines(text):
    lines = [x for x in text.splitlines() if not x.startswith("!!")]
    return [x.split("\t") for x in lines]


def recip(token):
    m = re.match(r"(\d+)(?:%(\d+))?(\.*)", token.lstrip("(["))
    base = Q(4 * int(m.group(2) or 1), int(m.group(1)))
    return base * (2 - Q(1, 2 ** len(m.group(3))))


def check_alignment(text):
    """Every line has a token per spine; in each **kern spine the tokens of a bar add up to the
    bar; tokens that start on one line start at the same time in every spine."""
    rows = spines(text)
    width = len(rows[0])
    assert all(len(r) == width for r in rows)
    kern = [i for i, x in enumerate(rows[0]) if x == "**kern"]
    time = {i: Q(0) for i in kern}
    for r in rows[1:]:
        if r[0].startswith(("*", "!", "=")):
            continue
        starts = {time[i] for i in kern if r[i] != "." and "q" not in r[i]}
        assert len(starts) <= 1, r
        assert any(r[i] != "." for i in kern), r          # a line takes its time from a note
        for i in kern:
            if r[i] != "." and "q" not in r[i]:
                time[i] += recip(r[i].split()[0])
    assert len(set(time.values())) == 1


def test_spines_and_alignment():
    text = to_kern(piece())
    check_alignment(text)
    rows = spines(text)
    assert rows[0] == ["**kern", "**text", "**dynam", "**kern", "**kern", "**dynam"]
    assert rows[1] == ["*staff3"] * 3 + ["*staff2", "*staff1", "*staff1"]
    assert "!!!OTL: A study" in text and "!!!COM: Someone" in text


def test_marks_become_humdrum():
    text = to_kern(piece())
    column = lambda i: [r[i] for r in spines(text)]  # noqa: E731
    assert "(4g" in column(4) and "2b)" in column(4)                         # slur
    assert "Sun-" in column(1) and "-light" in column(1)                     # lyrics
    assert "p" in column(5) and "<" in column(5) and "[" in column(5) and "f" in column(5)
    assert column(3).count("*ped") == 2 and column(3).count("*Xped") == 2    # pedal, re-pedalled
    assert "!LO:TX:a:t=dolce" in column(4) and "!LO:TX:a:t=Gmaj7" in column(4)
    assert "!LO:TX:a:B:t=A" in column(4)                                       # rehearsal mark
    assert "=!|:" in column(0) and "=3:|!" in column(0)                        # repeat


def _note_rows(text):
    """The data rows (one per note), without the spine headers, interpretations and bar lines."""
    return [r for r in spines(text) if not r[0].startswith(("*", "!", "="))]


def test_a_melisma_is_a_line_under_the_notes_it_covers():
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = apply_batch(s, ["write b1 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4",
                        'lyrics 11/b1.1 "Sun _ _ light"']).score
    text = to_kern(s)
    check_alignment(text)
    assert [r[1] for r in _note_rows(text)] == ["Sun", "__", "__", "light"]   # one syllable, three notes


def test_melisma_corner_cases():
    # a melisma keeps going across a rest; the rest itself carries no syllable
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = apply_batch(s, ["write b1 11: 1 C5 1/4; 2 r 1/4; 3 D5 1/4; 4 E5 1/4",
                        'lyrics 11/b1.1 "Sun _ light"']).score
    assert [r[1] for r in _note_rows(to_kern(s))] == ["Sun", ".", "__", "light"]

    # a melisma can run to the end of the voice
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = apply_batch(s, ["write b1 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4",
                        'lyrics 11/b1.1 "Sun _ _ _"']).score
    assert [r[1] for r in _note_rows(to_kern(s))] == ["Sun", "__", "__", "__"]

    # a melisma in one verse leaves the other verse alone
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = apply_batch(s, ["write b1 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4",
                        'lyrics 11/b1.1 "Sun _ _ light"',
                        'lyrics 11/b1.1 "One two three four" --verse 2']).score
    rows = _note_rows(to_kern(s))
    assert [r[1] for r in rows] == ["Sun", "__", "__", "light"]
    assert [r[2] for r in rows] == ["One", "two", "three", "four"]


def test_endings_chords_marks_and_jumps_are_layout_text_in_the_right_place():
    s = new_score(parse_meter("4/4"), parse_key("C"), 3, ("violin",))
    s = apply_batch(s, ["write b1 11: 1 C5 1/2; 3 D5 1/2",
                        "write b2 11: 1 E5 1/2; 3 F5 1/2",
                        "write b3 11: 1 G5 1/2; 3 A5 1/2",
                        "volta b1-b2 1", "volta b3 2", "jump b2 fine",
                        "chord symbol 11/b1.1 C", "rehearsal b1 A"]).score
    lines = to_kern(s).splitlines()
    at = lambda pred: next(i for i, x in enumerate(lines) if pred(x))  # noqa: E731
    first_note = at(lambda x: x == "2cc")
    assert at(lambda x: "!LO:TX:a:t=C" in x) < first_note        # a chord symbol sits over its bar
    assert at(lambda x: "!LO:TX:a:B:t=A" in x) < first_note      # a rehearsal mark
    assert at(lambda x: "!LO:TX:a:t=1." in x) < first_note       # the first ending
    fine = at(lambda x: "!LO:TX:a:B:t=Fine" in x)
    assert at(lambda x: x == "=2") < fine < at(lambda x: x == "=3")   # the jump is in the second bar
    assert at(lambda x: "!LO:TX:a:t=2." in x) > at(lambda x: x == "=3")   # the second ending


def test_hairpin_end_at_a_bar_line_is_written_once():
    text = to_kern(piece())
    assert [r[5] for r in spines(text)].count("[") == 1


def test_hidden_rests_cue_notes_and_text_on_one_line():
    s = new_score(parse_meter("3/4"), parse_key("C"), 2, ("flute",))
    s = apply_batch(s, ["write b1 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4 | 12: 1 r 1/2.",
                        "write b2 11: 1 F5 1/4; 2 G5 1/2", "mark b2.1 cue", "text b1.1 \"a\nb\""]).score
    s = _hide_voice_two(s)
    text = to_kern(s)
    check_alignment(text)
    assert "2.ryy\n" in text and "4ff\t2.ryy" in text          # a voice's own and a filling rest, hidden
    assert text.index("*cue") < text.index("4ff") < text.index("*Xcue") < text.index("2gg")
    assert "!LO:TX:a:t=a b" in text


def _hide_voice_two(s):
    from dataclasses import replace
    return replace(s, parts=tuple(replace(p, events=tuple(replace(e, hidden=True) if e.voice == 2 else e
                                                          for e in p.events)) for p in s.parts))


def test_groups_are_a_system_decoration():
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin", "viola", "cello"))
    s = apply_batch(s, ["group violin cello bracket"]).score
    assert "!!!system-decoration: [(s1,s2,s3)]" in to_kern(s)


def test_corpus_like_scores_stay_aligned():
    import random
    from clefcore.editing.edit import apply_batch as batch
    rng = random.Random(3)
    s = new_score(parse_meter("6/8"), parse_key("D"), 8, ("piano",))
    lines = []
    for b in range(1, 9):
        r = rng.choice(["1 D5 1/4.; 4 E5 1/8; 5 F#5 1/8; 6 G5 1/8",
                        "1 A5 1/8; 2 B5 1/16; 2+1/16 A5 1/16; 3 G5 1/8; 4 F#5 1/4."])
        lines.append(f"write b{b} R1: {r} | L1: 1 D3 1/4.; 4 A2 1/4.")
    s = batch(s, lines + ["pedal L/b2.1 b4.4", "cresc R/b3.1 b5.1", "dim R/b6.1 b8.end"]).score
    check_alignment(to_kern(s))


def test_marks_inside_a_note_go_to_the_next_line_where_a_note_starts():
    # review of 1f7bbc3: tempo and clef changes inside a note were lost; a hairpin's end could
    # share the cell of its start
    s = new_score(parse_meter("4/4"), parse_key("C"), 3, ("violin",))
    s = apply_batch(s, ["write b1 11: 1 C5 1", "write b2 11: 1 D5 1/4; 2 E5 1/4; 3 F5 1/4; 4 G5 1/4",
                        "write b3 11: 1 C5 1", "dim b1.1 b2.1", "cresc b3.1 b3.end", "tempo b2.2+1/8 60",
                        "clef b2.2+1/8 bass"]).score
    text = to_kern(s)
    check_alignment(text)
    lines = text.splitlines()
    assert lines.index("*MM60\t*") == lines.index("*clefF4\t*") - 1 < lines.index("4ff\t.")
    dynam = [r[1] for r in spines(text)]
    assert dynam.index(">") < dynam.index("]") and "<" in dynam and "[" not in dynam


def test_bar_lines_come_before_meter_changes_and_every_bar_has_one():
    from dataclasses import replace
    s = new_score(parse_meter("4/4"), parse_key("C"), 3, ("violin",))
    s = apply_batch(s, ["meter b2 3/4"]).score
    s = replace(s, bars=tuple(replace(b, number=0) if i == 2 else b for i, b in enumerate(s.bars)))
    text = to_kern(s)
    lines = text.splitlines()
    assert lines.index("=2") < lines.index("*M3/4")
    assert sum(1 for x in lines if x.startswith("=") and x != "==") == 2


def test_part_names_stay_on_one_line():
    from dataclasses import replace
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = replace(s, parts=(replace(s.parts[0], name="Violin\tI\nsolo"),))
    assert '*I"Violin I solo' in to_kern(s)


def one(parts, *commands, key="C", bars=1, **options):
    from clefcore.score.model import excerpt
    s = score_of(*commands, key=key, bars=bars, parts=(parts,))
    text = to_kern(excerpt(s, *options["only"], ties=True) if options else s)
    return s, text, [x[0] for x in spines(text)]


def test_a_transposing_instrument_is_written_as_it_sounds():
    for name, sign, notes in (("clarinet-bb", "*ITrd1c2", ["4b-", "4cc", "4dd#", "4ff"]), ("horn", "*ITrd4c7", ["4f", "4g", "4a#", "4cc"]),
                              ("piccolo", "*ITrd-7c-12", ["4ccc", "4ddd", "4eee#", "4ggg"]), ("violin", None, ["4cc", "4dd", "4ee#", "4gg"])):
        _, _, tokens = one(name, "write 11 b1: C5/4 D5 E#5 G5", "chord symbol b1.1 C7")
        assert (sign in tokens) or sign is None
        assert [t for t in tokens if t[0] == "4"] == notes
        assert f"!LO:TX:a:t={ {'clarinet-bb': 'Bb7', 'horn': 'F7'}.get(name, 'C7')}" in tokens
    _, _, tokens = one("clarinet-bb", "write 11 b1: C5/1", "write 11 b2: C5/1", "change instrument clarinet/b2 clarinet-a", bars=2)
    assert [t for t in tokens if t[0] == "1"] == ["1b-", "1a"] and "*ITrd2c3" in tokens


def test_slurs_that_cross_and_slurs_that_do_not():
    line = "write 11 b1: C5/4 D5 E5 F5"
    pick = lambda *slurs: [t for t in one("violin", line, *slurs)[2] if "4" in t and t[0] in "&(4"]  # noqa: E731
    assert pick("slur b1.1 b1.3", "slur b1.2 b1.4") == ["(4cc", "&(4dd", "4ee)", "4ff&)"]
    assert pick("slur b1.1 b1.4", "slur b1.2 b1.3") == ["(4cc", "(4dd", "4ee)", "4ff)"]
    assert pick("slur b1.1 b1.2", "slur b1.2 b1.4") == ["(4cc", "(4dd)", "4ee", "4ff)"]


def test_a_tie_from_before_the_range():
    lines = [f"write 11 b{n}: C5/1" for n in (1, 2, 3)] + ["tie b1.1:C5", "tie b2.1:C5"]
    assert "1cc_" in one("violin", *lines, bars=3, only=(2, 2))[2]
    assert "1cc]" in one("violin", *lines, bars=3, only=(3, 3))[2]


def test_grace_notes_with_and_without_a_slash():
    assert [t for t in one("violin", "write 11 b1: gD5 C5/2 GE5 D5/2")[2] if "q" in t] == ["8ddq", "8eeqq"]


def test_music21_and_verovio_hear_what_midi_plays(tmp_path):
    import pytest
    music21, verovio = pytest.importorskip("music21"), pytest.importorskip("verovio")
    s, text, _ = one("clarinet-bb", "write 11 b1: C5/4 D5 E#5 G5", key="D")
    heard = [70, 72, 75, 77]
    assert [n.pitch.midi for n in music21.converter.parse(text, format="humdrum").recurse().notes] == heard
    tk = verovio.toolkit()
    assert tk.loadData(text)
    tk.renderToMIDI()
    assert [p for t in range(4) for p in [tk.getMIDIValuesForElement(i)["pitch"] for i in tk.getElementsAtTime(t * 500 + 50)["notes"]]] == heard


def test_kern_export_reads_back_in_music21():
    music21 = pytest.importorskip("music21")
    from clefcore.formats.kern import kern_pitch, recip, to_kern
    from clefcore.score.pitch import parse_pitch
    from fractions import Fraction as F
    assert [kern_pitch(parse_pitch(p)) for p in ("C4", "C5", "B3", "C2", "F#4", "Bb3")] == \
        ["c", "cc", "B", "CC", "f#", "B-"]
    assert [recip(F(x)) for x in ("1", "3/2", "1/3", "4", "2/3")] == ["4", "4.", "12", "1", "6"]
    text = to_kern(piece())
    score = music21.converter.parse(text, format="humdrum")
    midi = sorted(n.pitch.midi for n in score.recurse().notes if n.isNote)
    assert 74 in midi and len(midi) >= 10


def test_kern_has_the_rests_of_a_second_voice_and_the_transposition():
    from clefcore.formats.kern import to_kern
    text = to_kern(score_of("write b1 | piano.R2: 1 C5 1", "write b1 | clarinet.11: 1 D5 1", bars=2, parts=("piano", "clarinet-bb")))
    assert "*ITrd1c2" in text and "1r" in text


def test_kern_is_imported(tmp_path):
    pytest.importorskip("music21")
    from clefcore.formats.kern import to_kern
    s = score_of("write b1 | 11: 1 B4 1/4; 2 D5 1/4; 3 G5 1/4", "write b2 | 11: 1 F#5 1/2; 3 D5 1/4", meter="3/4", key="G", bars=2, parts=("flute",))
    krn = tmp_path / "x.krn"
    krn.write_text(to_kern(s), encoding="utf-8")
    out = ops.import_file(str(krn), str(tmp_path / "k.clef"))
    assert "G5" in ops.show_text(str(tmp_path / "k.clef"), long=True)["text"] and out["report"]["notes"][0].startswith("read")
