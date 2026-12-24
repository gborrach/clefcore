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
    assert paragraphs[1].startswith("Bar 0 (pickup). Key signature G major, one sharp. Clarinet in B♭, written in A major, three "
                                    "sharps. 3 4 time. Piano, right hand: "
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
    assert one.startswith("Bar 3. Key A major") and "Piano" not in one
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


def _said(tmp_path, *commands, parts="violin", bars=2, concert=False, **options):
    path = str(tmp_path / "x.clef")
    ops.new(path, bars=bars, parts=parts, **options)
    ops.edit(path, list(commands))
    return ops.describe(path, concert=concert)["text"].split("\n\n")[1:]


def test_the_key_that_a_player_reads(tmp_path):
    (tmp_path / "1").mkdir(), (tmp_path / "2").mkdir(), (tmp_path / "3").mkdir()
    lines = ["write 11 b1: E5/1", "chord symbol b1.1 E7", "key b2 F"]
    bar1, bar2 = _said(tmp_path / "1", *lines, parts="clarinet-bb", key="D")
    assert "Key signature E major, four sharps." in bar1 and "chord symbol E7; E 5" in bar1 and "Key signature G major" in bar2
    bar1, bar2 = _said(tmp_path / "2", *lines, parts="clarinet-bb", key="D", concert=True)
    assert "Key signature D major, two sharps." in bar1 and "chord symbol D7; D 5" in bar1 and "Key signature F major" in bar2
    bar1, bar2 = _said(tmp_path / "3", "key b2 F", "key violin/b2 A", parts="violin,horn,drums", key="D")
    assert "Key signature D major, two sharps. Horn in F, written in A major, three sharps. 4 4" in bar1
    assert "Key signature F major, one flat. Violin, its own key A major, three sharps. Horn in F, written in C major, no sharps or flats." in bar2


def test_a_tempo_inside_a_bar(tmp_path):
    bar1, bar2 = _said(tmp_path, "tempo b1 60", "tempo b2.3 90", 'tempo b2.4 100 "Presto"')
    assert "Tempo quarter equals 60." in bar1
    assert "Tempo quarter equals 90, from beat 3. Tempo Presto, quarter equals 100, from beat 4." in bar2


def test_tuplets_as_written(tmp_path):
    (tmp_path / "1").mkdir(), (tmp_path / "2").mkdir()
    bar1, _ = _said(tmp_path / "1", "write 11 b1: C5*3/16 D5*3/16 E5/4.", "tuplet 2:3 b1.1 b1.2+1/16", meter="6/8")
    assert "C 5, duplet eighth note." in bar1 and "D 5, duplet eighth note." in bar1 and "E 5, dotted quarter note." in bar1
    bar1, _ = _said(tmp_path / "2", "write 11 b1: C5/12 D5/36 E5 F5 G5/12 r/2.", "tuplet 3:2 b1.1 b1.1+1/6 3:2 b1.1+1/12 b1.1+5/36")
    assert "C 5, triplet eighth note." in bar1 and "D 5, triplet sixteenth note inside a triplet." in bar1


def test_what_ends_with_the_score(tmp_path):
    (tmp_path / "1").mkdir(), (tmp_path / "2").mkdir()
    bar1, bar2 = _said(tmp_path / "1", "write 11 b2: C5/1", "cresc b1.1 b2.end")
    assert "crescendo begins" in bar1 and bar2.endswith("End of the bar: crescendo ends.")
    _, bar2 = _said(tmp_path / "2", "pedal piano.L/b1.1 b2.end", parts="violin,piano")
    assert bar2.endswith("End of the bar: Piano, left hand: pedal up.")


def test_a_staff_whose_first_voice_is_hidden(tmp_path):
    note = lambda voice, inside, more="": f"<note{more}>{inside}<duration>4</duration><voice>{voice}</voice></note>"  # noqa: E731
    pitch = "<pitch><step>E</step><octave>4</octave></pitch>"
    says = lambda x: f"<direction><direction-type>{x}</direction-type></direction>"  # noqa: E731
    hidden = note(1, "<rest/>", ' print-object="no"')
    (tmp_path / "h.musicxml").write_text(
        '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Violin</part-name></score-part></part-list><part id="P1">'
        '<measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef>'
        f'</attributes>{says("<dynamics><ff/></dynamics>")}{hidden}<backup><duration>4</duration></backup>{note(2, pitch)}</measure>'
        f'<measure number="2">{says("<words>tacet here</words>")}{hidden}</measure></part></score-partwise>', encoding="utf-8")
    ops.import_file(str(tmp_path / "h.musicxml"), str(tmp_path / "h.clef"))
    _, bar1, bar2 = ops.describe(str(tmp_path / "h.clef"))["text"].split("\n\n")
    assert "treble clef" in bar1 and "fortissimo; E 4, whole note" in bar1 and 'the words "tacet here"' in bar2
