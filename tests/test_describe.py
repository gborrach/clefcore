"""The descriptive text view, for screen readers."""
from __future__ import annotations

from fractions import Fraction as Q

from clefcore.interface import ops
from clefcore.review.describe import beat_words, key_words, value_words
from clefcore.score.pitch import parse_key


def _song(tmp_path):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=3, parts="piano,clarinet-bb", key="G", meter="3/4", pickup="1/4")
    ops.write(path, "b0 | piano.R1: 3 D5 1/4\n"
                    "b1 | piano.R1: 1 G5 1/4. stacc; 2+1/8 F#5 1/8; 3 E5+G5~ 1/4 | piano.L1: 1 G2+D3 1/2.\n"
                    "b2 | piano.R1: 1 E5+G5 1/4; 2 C5 1/12; 2+1/12 B4 1/12; 2+1/6 A4 1/12; 3 gB4 1/16; 3 A4? 1/4 | "
                    "piano.L1: 1 C3 1/2; 3 r 1/4\n"
                    "b3 | piano.R1: 1 G4 1/2. ferm | piano.L1: 1 G2 1/2. | clarinet.11: 1 A4 1/2.")
    ops.edit(path, ["dyn piano.R/b1.1 mf", "slur piano.R/b1.1 piano.R/b1.3", "cresc piano.R/b2.1 piano.R/b2.3",
                    "tempo b1.1 96 Andante", "barline b3 final", "pedal piano.L/b1.1 piano.L/b1.3",
                    'lyrics clarinet/b3.1 "la"'])
    return path


def test_words():
    assert value_words(Q(3, 2)) == "dotted quarter note"
    assert value_words(Q(1, 3)) == "triplet eighth note"
    assert value_words(Q(2), rest=True) == "half rest"
    assert key_words(parse_key("Eb")) == "E flat major, three flats"
    assert key_words(parse_key("Am")) == "A minor, no sharps or flats"


def test_a_score_read_aloud(tmp_path):
    path = _song(tmp_path)
    text = ops.describe(path)["text"]
    paragraphs = text.split("\n\n")
    assert paragraphs[0] == "4 bars, for Piano and Clarinet in B♭. The music starts with a pickup bar."
    assert paragraphs[1].startswith("Bar 0 (pickup). Key signature G major, one sharp. 3 4 time. Piano, right hand: "
                                    "treble clef. Beat 3: D 5, quarter note.")
    bar1 = paragraphs[2]
    for words in ("Tempo Andante, quarter equals 96.", "right hand: beat 1: mezzo forte; slur begins; G 5, dotted "
                  "quarter note, staccato.", "Beat 2 and a half: F sharp 5, eighth note.",
                  "chord of E 5 and G 5 tied to the next, quarter note", "Left hand: beat 1: pedal down;", "Beat 3: pedal up."):
        assert words in bar1, words
    bar2 = paragraphs[3]
    for words in ("crescendo begins", "Beat 2 and a third: B 4, triplet eighth note.",
                  "acciaccatura B 4, sixteenth; A 4 (courtesy accidental), quarter note", "Beat 3: quarter rest."):
        assert words in bar2, words
    assert 'A 4, dotted half note, syllable "la". End of the bar: final bar line.' in paragraphs[4]


def test_bars_part_and_concert_pitch(tmp_path):
    path = _song(tmp_path)
    one = ops.describe(path, "b3", part="clarinet")["text"]
    assert one.startswith("Bar 3. Key G major") and "Piano" not in one
    assert "A 4, dotted half note" in one
    assert "G 4, dotted half note" in ops.describe(path, "b3", part="clarinet", concert=True)["text"]


def test_beats_in_a_pickup_and_in_compound_time(tmp_path):
    from clefcore.history.project import Project
    path = str(tmp_path / "c.clef")
    ops.new(path, bars=1, parts="piano", meter="6/8")
    s = Project.open(path).score
    s = s.fit(Q(93, 256))                         # a grid fine enough for the odd position
    assert beat_words(s, 0, s.ticks(Q(3, 4))) == "beat 2 and a half"
    assert beat_words(s, 0, s.ticks(Q(93, 256))) == "during beat 1"
