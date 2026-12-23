"""Legal and slightly damaged MusicXML files that once stopped an import, never ended it, or changed the music."""
import pytest

from clefcore.editing.edit import apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.harmony import parse_symbol, symbol_text
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter, written_key
from clefcore.score.validate import errors, validate

FIRST = "<attributes><divisions>{}</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"


def note(pitch, duration, voice="1"):
    return f"<note><pitch><step>{pitch[0]}</step><octave>{pitch[1]}</octave></pitch><duration>{duration}</duration>" + (f"<voice>{voice}</voice>" if voice else "") + "</note>"


def read(tmp_path, *measures, name="Violin"):
    path = tmp_path / "a.musicxml"
    body = "".join(f'<measure number="{k}">{m}</measure>' for k, m in enumerate(measures, 1))
    path.write_text(f'<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>{name}</part-name></score-part></part-list>'
                    f'<part id="P1">{body}</part></score-partwise>', encoding="utf-8")
    score, report = read_musicxml(str(path))
    assert not errors(validate(score))
    return score, report


def heads(score, part=0):
    return [(float(score.quarters(e.onset)), h.pitch.name) for e in score.parts[part].events for h in e.heads]


def test_a_note_without_a_voice_before_its_bar(tmp_path):
    score, _ = read(tmp_path, FIRST.format(4) + note("C5", 16, ""), note("D5", 4, "") + "<backup><duration>8</duration></backup>" + note("E4", 4, ""))
    assert {n for _, n in heads(score)} >= {"C5", "D5"} and len(score.bars) == 2


@pytest.mark.parametrize("before, after", [(8, 4), (4, 8), (4, 4), (2, 6)])
def test_divisions_after_the_last_note(tmp_path, before, after):
    quarters = "".join(note(p, after) for p in ("C5", "D5", "E5", "F5"))
    score, _ = read(tmp_path, FIRST.format(before) + note("G5", 4 * before) + f"<attributes><divisions>{after}</divisions></attributes>", quarters, quarters)
    assert [float(score.quarters(b.length)) for b in score.bars] == [4, 4, 4]
    assert heads(score) == [(0, "G5"), *((4 + k, p) for k, p in enumerate(("C5", "D5", "E5", "F5") * 2))]


def test_a_meter_before_the_second_voice(tmp_path):
    meter = "<attributes><time><beats>3</beats><beat-type>4</beat-type></time></attributes>"
    score, _ = read(tmp_path, FIRST.format(4) + note("C5", 16) + meter + "<backup><duration>16</duration></backup>" + note("E4", 16, "2"), note("D5", 12))
    assert [(i, m.text, m.hidden) for i, m in score.meters] == [(0, "4/4", False), (1, "3/4", False)]


def degree(value, alter, how):
    return f"<degree><degree-value>{value}</degree-value><degree-alter>{alter}</degree-alter><degree-type>{how}</degree-type></degree>"


@pytest.mark.parametrize("chord, symbol", [
    ("<kind>major</kind>" + degree(5, -1, "alter") + degree(9, -1, "alter"), "C(b5,b9)"),
    ("<kind>major</kind>" + degree(9, 1, "alter") + degree(13, -1, "alter"), "C(#9,b13)"),
    ('<kind text="7alt">other</kind>', "C"), ('<kind text="7b9">other</kind>', "C7b9")])
def test_chords(tmp_path, chord, symbol):
    score, _ = read(tmp_path, FIRST.format(4) + f"<harmony><root><root-step>C</root-step></root>{chord}</harmony>" + note("C5", 16))
    assert [d.value for d in score.parts[0].directions] == [symbol]
    (tmp_path / "b.musicxml").write_text(to_musicxml(score), encoding="utf-8")
    again = read_musicxml(str(tmp_path / "b.musicxml"))[0].parts[0].directions[0].value
    same = lambda text: (*parse_symbol(text)[:5], sorted(d[:2] for d in parse_symbol(text)[5]))  # noqa: E731
    assert same(again) == same(symbol)


@pytest.mark.parametrize("text", ["C(#9,b13)", "Bb(b5,add9)", "C7#9b13", "Cadd9", "C(#5)", "F#(b5,b9,no3)/A"])
def test_symbols_are_read_as_they_are_written(text):
    assert parse_symbol(symbol_text(*parse_symbol(text))) == parse_symbol(text)
    apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",)), [f'chord symbol b1.1 "{text}"'])


@pytest.mark.parametrize("parts", [("piano", "clarinet-bb"), ("clarinet-bb",)])
def test_a_key_and_an_instrument_that_change_together(tmp_path, parts):
    before = apply_batch(new_score(parse_meter("4/4"), parse_key("Bb"), 4, parts),
                         ["key b3 A", "change instrument clarinet/b3 clarinet-a", "write b1 | clarinet.11: 1 C5 1", "write b3 | clarinet.11: 1 C5 1"]).score
    (tmp_path / "a.musicxml").write_text(to_musicxml(before), encoding="utf-8")
    after, _ = read_musicxml(str(tmp_path / "a.musicxml"))

    def written(score):
        part = score.parts[-1]
        return [written_key(score.key_of(part, i), part.transposition_at(score.bars[i].start)).name for i in range(4)]
    assert written(after) == written(before) == ["C"] * 4 and [(i, k.name) for i, k in after.keys] == [(0, "Bb"), (2, "A")] and not after.parts[-1].keys


@pytest.mark.parametrize("name, sound", [("Triangle", "triangle"), ("Snare Drum", "snare"), ("Bass Drum", "kick"), ("Tambourine", "tambourine")])
def test_a_percussion_instrument_of_one_sound(tmp_path, name, sound):
    lead = ("<attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>percussion</sign></clef>"
            "<staff-details><staff-lines>1</staff-lines></staff-details></attributes>")
    stroke = "<note><unpitched><display-step>E</display-step><display-octave>4</display-octave></unpitched><duration>16</duration><voice>1</voice></note>"
    score, report = read(tmp_path, lead + stroke, name=name)
    assert heads(score) == [(0, sound)] and "after the name of the part" in str(report.notes)
