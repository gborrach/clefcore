"""Instrument table: names, staves, clefs, written-to-sounding transposition and practical ranges.

Transposition is (diatonic steps, semitones) from written to sounding pitch: a B-flat clarinet
sounds a major second lower, (-1, -2). Ranges are sounding MIDI numbers and only give warnings.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Instrument:
    key: str
    name: str
    abbreviation: str
    staves: int
    clefs: tuple[str, ...]
    transposition: tuple[int, int]
    low: int
    high: int
    lines: int = 5                   # of each staff

    @property
    def percussion(self) -> bool:
        """Whether its notes are sounds without a pitch."""
        return self.clefs[0] == "percussion"


def _i(key, name, abbr, clefs, low, high, transposition=(0, 0), lines=5) -> Instrument:
    clefs = tuple(clefs.split())
    return Instrument(key, name, abbr, len(clefs), clefs, transposition, low, high, lines)


TABLE: dict[str, Instrument] = {i.key: i for i in [
    _i("piano", "Piano", "Pno.", "treble bass", 21, 108),
    _i("harpsichord", "Harpsichord", "Hpschd.", "treble bass", 29, 89),
    _i("organ", "Organ", "Org.", "treble bass", 36, 96),
    _i("harp", "Harp", "Hp.", "treble bass", 24, 103),
    _i("celesta", "Celesta", "Cel.", "treble bass", 60, 108, (7, 12)),
    _i("marimba", "Marimba", "Mrb.", "treble bass", 45, 96),
    _i("vibraphone", "Vibraphone", "Vib.", "treble", 53, 89),
    _i("xylophone", "Xylophone", "Xyl.", "treble", 65, 108, (7, 12)),
    _i("glockenspiel", "Glockenspiel", "Glk.", "treble", 79, 108, (14, 24)),
    _i("timpani", "Timpani", "Timp.", "bass", 40, 57),
    _i("flute", "Flute", "Fl.", "treble", 60, 96),
    _i("piccolo", "Piccolo", "Picc.", "treble", 74, 108, (7, 12)),
    _i("alto-flute", "Alto Flute", "A. Fl.", "treble", 55, 91, (-3, -5)),
    _i("recorder", "Recorder", "Rec.", "treble", 72, 98, (7, 12)),
    _i("oboe", "Oboe", "Ob.", "treble", 58, 91),
    _i("english-horn", "English Horn", "E. Hn.", "treble", 52, 81, (-4, -7)),
    _i("clarinet-bb", "Clarinet in B♭", "Cl.", "treble", 50, 91, (-1, -2)),
    _i("clarinet-a", "Clarinet in A", "Cl.", "treble", 49, 90, (-2, -3)),
    _i("clarinet-eb", "Clarinet in E♭", "E♭ Cl.", "treble", 55, 94, (2, 3)),
    _i("bass-clarinet", "Bass Clarinet", "B. Cl.", "treble", 34, 77, (-8, -14)),
    _i("bassoon", "Bassoon", "Bsn.", "bass", 34, 75),
    _i("contrabassoon", "Contrabassoon", "Cbsn.", "bass", 22, 53, (-7, -12)),
    _i("soprano-sax", "Soprano Saxophone", "S. Sax.", "treble", 56, 87, (-1, -2)),
    _i("alto-sax", "Alto Saxophone", "A. Sax.", "treble", 49, 80, (-5, -9)),
    _i("tenor-sax", "Tenor Saxophone", "T. Sax.", "treble", 44, 75, (-8, -14)),
    _i("baritone-sax", "Baritone Saxophone", "Bar. Sax.", "treble", 36, 68, (-12, -21)),
    _i("horn", "Horn in F", "Hn.", "treble", 34, 77, (-4, -7)),
    _i("horn-d", "Horn in D", "Hn.", "treble", 34, 77, (-6, -10)),
    _i("horn-bb-basso", "Horn in B♭ basso", "Hn.", "treble", 34, 77, (-8, -14)),
    _i("trumpet-d", "Trumpet in D", "Tpt.", "treble", 52, 86, (1, 2)),
    _i("trumpet-bb", "Trumpet in B♭", "Tpt.", "treble", 52, 82, (-1, -2)),
    _i("trumpet-c", "Trumpet in C", "Tpt.", "treble", 54, 84),
    _i("cornet", "Cornet in B♭", "Cnt.", "treble", 52, 82, (-1, -2)),
    _i("trombone", "Trombone", "Tbn.", "bass", 40, 72),
    _i("bass-trombone", "Bass Trombone", "B. Tbn.", "bass", 34, 67),
    _i("euphonium", "Euphonium", "Euph.", "bass", 34, 70),
    _i("tuba", "Tuba", "Tba.", "bass", 26, 58),
    _i("violin", "Violin", "Vln.", "treble", 55, 100),
    _i("viola", "Viola", "Vla.", "alto", 48, 88),
    _i("cello", "Violoncello", "Vc.", "bass", 36, 76),
    _i("double-bass", "Contrabass", "Cb.", "bass", 28, 67, (-7, -12)),
    _i("guitar", "Guitar", "Gtr.", "treble8vb", 40, 83),  # the octave clef carries the octave
    _i("bass-guitar", "Bass Guitar", "B. Gtr.", "bass8vb", 28, 67),
    _i("soprano", "Soprano", "S.", "treble", 60, 81),
    _i("mezzo-soprano", "Mezzo-soprano", "Mz.", "treble", 57, 77),
    _i("alto", "Alto", "A.", "treble", 53, 74),
    _i("tenor", "Tenor", "T.", "treble8vb", 48, 69),
    _i("baritone", "Baritone", "Bar.", "bass", 45, 67),
    _i("bass", "Bass", "B.", "bass", 40, 64),
    _i("voice", "Voice", "Vo.", "treble", 55, 79),
    # sounds without a pitch (drums.py)
    _i("drums", "Drums", "Dr.", "percussion", 0, 127),
    _i("snare-drum", "Snare Drum", "S. D.", "percussion", 0, 127, lines=1),
    _i("bass-drum", "Bass Drum", "B. D.", "percussion", 0, 127, lines=1),
    _i("cymbals", "Cymbals", "Cym.", "percussion", 0, 127, lines=1),
    _i("triangle", "Triangle", "Tri.", "percussion", 0, 127, lines=1),
    _i("tambourine", "Tambourine", "Tamb.", "percussion", 0, 127, lines=1),
    _i("percussion", "Percussion", "Perc.", "percussion", 0, 127, lines=1),
    # for imported parts that match no instrument: no range warnings
    _i("staff", "Staff", "St.", "treble", 0, 127),
    _i("grand-staff", "Grand staff", "Gr. St.", "treble bass", 0, 127),
]}

# Distinct keys preserve the original instrument through project and XML round trips.
for _source in tuple(TABLE.values()):
    if _source.transposition != (0, 0):
        _key = _source.key + "-concert"
        TABLE[_key] = Instrument(_key, _source.name + " (concert pitch)", _source.abbreviation,
                                 _source.staves, _source.clefs, (0, 0), _source.low, _source.high)


def transposed_name(name: str, transposition: tuple[int, int]) -> str:
    """The printed name of an instrument built for another pitch: Trumpet in E♭."""
    from .pitch import Pitch
    sounds = Pitch("C", 0, 4).transpose(*transposition).name[:-1]
    return f"{name.split(' in ')[0]} in {sounds.replace('b', '♭').replace('#', '♯')}"
