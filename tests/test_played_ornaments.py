"""The notes heard for grace notes and ornament signs. The expected times were measured with MuseScore 4.7.8."""
from fractions import Fraction as F

import pytest

from clefcore import Project
from clefcore.formats.midi import parse_smf

G, A, F_ = 67, 69, 65


def heard(tmp_path, bar, *commands, tempo="120", key="C", meter="4/4", **options):
    """[(start, length, pitch, ornament)] of one bar, in quarters."""
    song = Project.new(tmp_path / "a.clef", bars=2, parts="violin", tempo=tempo, key=key, meter=meter)
    song.write("b1 | 11: " + bar, fill=True)
    if commands:
        song.edit(list(commands))
    return [(F(n["start"]), F(n["length"]), n["pitch"], n.get("ornament", ""))
            for n in song.view("audio", **options)["audio"]["parts"][0]["notes"]]


def times(rows):
    return [(str(a), str(b), p) for a, b, p, _ in rows]


@pytest.mark.parametrize("bar, expected", [
    ("1 gG5 1/8; 1 C5 1", [("0", "1/16", 79), ("1/16", "63/16", 72)]),                       # an acciaccatura: a 64th
    ("1 GG5 1/8; 1 C5 1", [("0", "1/2", 79), ("1/2", "7/2", 72)]),                            # its written value
    ("1 GG5 1/4; 1 C5 1/2", [("0", "1", 79), ("1", "1", 72)]),                                # half of the note
    ("1 GG5 1/2; 1 C5 1/2", [("0", "1", 79), ("1", "1", 72)]),                                # at most half
    ("1 GG5 1/16; 1 GA5 1/16; 1 C5 1", [("0", "1/16", 79), ("1/16", "1/16", 81), ("1/8", "31/8", 72)]),
    ("1 C5 1/2; 1 aG5 1/16; 1 aA5 1/16", [("0", "3/2", 72), ("3/2", "1/4", 79), ("7/4", "1/4", 81)]),
    ("1 GG5 1/8; 1 C5 1/2 stacc", [("0", "1/2", 79), ("1/2", "3/4", 72)]),
    ("1 GC5~ 1/8; 1 C5 1/2", [("0", "2", 72)]),                                               # tied to its note
])
def test_grace_notes(tmp_path, bar, expected):
    assert times(heard(tmp_path, bar)) == expected


@pytest.mark.parametrize("graces, main, start", [
    *(([(kind, "1/16")] * n, "1/2", F(n, 16)) for kind in "gG" for n in (2, 3, 4, 6, 8)),
    ([("G", "1/16")] * 3, "1/4", F(3, 16)), ([("G", "1/16")] * 3, "1/8", F(3, 16)),
    ([("g", "1/16")] * 4, "1/16", F(1, 8)),                                                   # at most half of the note
    ([("G", "1/8"), ("G", "1/16"), ("G", "1/16")], "1/2", F(3, 16)), ([("G", "1/8")] * 2, "1/2", F(1, 8)),
])
def test_groups_of_grace_notes(tmp_path, graces, main, start):
    names = ["E5", "F5", "G5", "A5", "B5", "C6", "D6", "E6"]
    bar = "; ".join(f"1 {kind}{names[k]} {value}" for k, (kind, value) in enumerate(graces))
    rows = heard(tmp_path, f"{bar}; 1 C4 {main}", tempo="60")
    assert len(rows) == len(graces) + 1
    assert [a for a, b, p, _ in rows if p == 60] == [start] and rows[-1][0] + rows[-1][1] == 4 * F(main)
    assert all(a[0] + a[1] == b[0] for a, b in zip(rows, rows[1:]))                           # one after the other
    total = sum(F(value) for _, value in graces)
    assert [b for _, b, _, _ in rows[:-1]] == [start * F(value) / total for _, value in graces]


def test_an_appoggiatura_takes_two_thirds_in_a_compound_meter(tmp_path):
    assert times(heard(tmp_path, "1 GG5 1/2; 1 C5 1/4.", meter="6/8")) == [("0", "1", 79), ("1", "1/2", 72)]


@pytest.mark.parametrize("sign, steps", [("mord", [G, F_, G]), ("prall", [G, A, G]), ("turn", [A, G, F_, G]),
                                         ("invturn", [F_, G, A, G])])
def test_mordents_and_turns(tmp_path, sign, steps):
    rows = heard(tmp_path, f"1 G4 1/2 {sign}")
    assert [p for _, _, p, _ in rows] == steps
    assert [a for a, _, _, _ in rows] == [F(k, 8) for k in range(len(steps))]
    assert rows[-1][0] + rows[-1][1] == 2 and len({o for *_, o in rows}) == 1
    (tmp_path / "short").mkdir()
    short = heard(tmp_path / "short", f"1 G4 1/16 {sign}")
    assert {b for _, b, _, _ in short} == {F(1, 4 * len(steps))}                             # it fits a short note


@pytest.mark.parametrize("tempo, notes", [("60", 40), ("107", 40), ("108", 16), ("120", 16), ("199", 16), ("200", 8)])
def test_a_trill_starts_on_its_note_and_slows_in_a_fast_tempo(tmp_path, tempo, notes):
    rows = heard(tmp_path, "1 G4 1/2 tr", tempo=tempo)
    assert [p for _, _, p, _ in rows] == [G, A] * (notes // 2)
    assert {b for _, b, _, _ in rows} == {F(2, notes)} and {o for *_, o in rows} == {"trill"}


@pytest.mark.parametrize("bar, key, pair", [
    ("1 G4 1/2 tr", "Eb", {67, 68}), ("1 A4 1/2 tr", "G", {69, 71}), ("1 E4 1/2 tr", "D", {64, 66}),
    ("1 A#4 1/4; 2 G4 1/2 tr", "C", {67, 70}),                                               # the bar's accidental
    ("1 G4 1/2 tr; 3 A#4 1/4", "C", {67, 69}),                                               # not a later one
    ("1 E#4 1/2 tr", "C", {65, 66}),                                                         # never the same pitch
])
def test_the_other_note_follows_the_key_and_the_bar(tmp_path, bar, key, pair):
    assert {p for *_, p, o in heard(tmp_path, bar, key=key) if o == "trill"} == pair


def test_a_transposing_instrument_trills_in_its_written_key(tmp_path):
    song = Project.new(tmp_path / "a.clef", bars=1, parts="clarinet-bb", key="Bb")          # written in C
    song.write("b1 | 11: 1 E4 1 tr")
    assert {n["pitch"] for n in song.view("audio")["audio"]["parts"][0]["notes"]} == {62, 63}


def test_a_trill_goes_on_through_ties_and_lines(tmp_path):
    assert len(heard(tmp_path, "1 G4~ 1/2 tr; 3 G4 1/4")) == 24
    (tmp_path / "line").mkdir()
    rows = heard(tmp_path / "line", "1 G4 1/4; 2 A4 1/4; 3 C5 1/4", "trill 11/b1.1 b1.2")
    assert [o for *_, o in rows] == ["trill"] * 16 + [""]


@pytest.mark.parametrize("bar, count, step", [("1 G4 1/2 trem3", 16, "1/8"), ("1 G4 1/4 trem1", 2, "1/2"),
                                              ("1 G4 1/8 trem1", 2, "1/4"), ("1 G4 1/8 trem2", 4, "1/8")])
def test_a_tremolo_counts_the_flags_of_its_note(tmp_path, bar, count, step):
    rows = heard(tmp_path, bar)
    assert (len(rows), {str(b) for _, b, _, _ in rows}, {o for *_, o in rows}) == (count, {step}, {"tremolo"})


def test_a_tremolo_between_two_notes_alternates_them(tmp_path):
    rows = sorted(heard(tmp_path, "1 G4 1/4; 2 C5 1/4", "tremolo 11/b1.1 b1.2 3"))
    assert [p for _, _, p, _ in rows] == [67, 72] * 8 and rows[1][0] == F(1, 8)


@pytest.mark.parametrize("sign, order", [("arp", [60, 64, 67]), ("arp-up", [60, 64, 67]), ("arp-down", [67, 64, 60])])
def test_an_arpeggio_starts_a_note_every_60_ms(tmp_path, sign, order):
    rows = sorted(heard(tmp_path, f"1 C4+E4+G4 1/2 {sign}"))
    assert [p for _, _, p, _ in rows] == order
    assert [a for a, _, _, _ in rows] == [0, F(3, 25), F(6, 25)] and {a + b for a, b, _, _ in rows} == {2}


def test_every_sound_has_the_id_of_the_written_note(tmp_path):
    song = Project.new(tmp_path / "a.clef", bars=1, parts="violin")
    song.write("b1 | 11: 1 gA4 1/8; 1 G4 1 tr")
    text, audio = (song.view(k)[k]["parts"][0]["notes"] for k in ("text", "audio"))
    assert [n["id"] for n in audio] == [text[0]["id"]] + [text[1]["id"]] * (len(audio) - 1)
    song.edit([f"unmark {text[1]['id']} tr", f"mark {text[1]['id']} mord"])
    assert [n.get("ornament") for n in song.view("audio")["audio"]["parts"][0]["notes"]] == ["acciaccatura"] + ["mordent"] * 3


def test_ornaments_can_be_left_out_of_audio_and_midi(tmp_path):
    song = Project.new(tmp_path / "a.clef", bars=1, parts="violin")
    song.write("b1 | 11: 1 gA4 1/8; 1 G4 1 tr")
    for plain in (False, True):
        out = tmp_path / "a.mid"
        song.export(str(out), without_ornaments=plain)
        tpq, tracks, _ = parse_smf(out.read_bytes())
        rows = song.view("audio", without_ornaments=plain)["audio"]["parts"][0]["notes"]
        midi = [(a, b, p) for a, b, p, *_ in tracks[1].notes]
        assert len(midi) == len(rows) == (1 if plain else 31)
        for (a, b, p), n in zip(sorted(midi), rows):                  # MIDI rounds to its ticks
            assert p == n["pitch"] and abs(a - F(n["start"]) * tpq) <= 1 and abs(b - a - F(n["length"]) * tpq) <= 1
