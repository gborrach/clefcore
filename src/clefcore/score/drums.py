"""Percussion sounds without a pitch: their names, their keys in the General MIDI drum map, and where they are
usually written on a staff of five lines, read as a treble clef reads it, with the shape of the note head.

A sound outside the table is named by its key: `drum97`."""
from __future__ import annotations

DRUMS: dict[str, tuple[int, str, str]] = {name: (key, place, head) for name, key, place, head in (
    ("high-q", 27, "E4", ""), ("slap", 28, "E4", ""), ("scratch-push", 29, "E4", ""), ("scratch-pull", 30, "E4", ""),
    ("sticks", 31, "C5", "x"), ("square-click", 32, "E4", ""), ("metronome-click", 33, "E4", ""), ("metronome-bell", 34, "E4", ""),
    ("low-kick", 35, "E4", ""), ("kick", 36, "F4", ""), ("side-stick", 37, "C5", "x"), ("snare", 38, "C5", ""),
    ("clap", 39, "D5", "triangle"), ("electric-snare", 40, "C5", "diamond"), ("low-floor-tom", 41, "G4", ""),
    ("hihat", 42, "G5", "x"), ("high-floor-tom", 43, "A4", ""), ("pedal-hihat", 44, "D4", "x"), ("low-tom", 45, "B4", ""),
    ("open-hihat", 46, "G5", "circle-x"), ("low-mid-tom", 47, "D5", ""), ("high-mid-tom", 48, "E5", ""),
    ("crash", 49, "A5", "x"), ("high-tom", 50, "F5", ""), ("ride", 51, "F5", "x"), ("china", 52, "C6", "x"),
    ("ride-bell", 53, "F5", "diamond"), ("tambourine", 54, "D5", "diamond"), ("splash", 55, "D6", "x"),
    ("cowbell", 56, "E5", "triangle"), ("low-crash", 57, "B5", "x"), ("vibraslap", 58, "E4", ""), ("low-ride", 59, "D5", "x"),
    ("high-bongo", 60, "E4", ""), ("low-bongo", 61, "E4", ""), ("mute-conga", 62, "E4", "x"), ("open-conga", 63, "E4", ""),
    ("low-conga", 64, "E4", ""), ("high-timbale", 65, "E4", ""), ("low-timbale", 66, "E4", ""), ("high-bell", 67, "E4", ""),
    ("low-bell", 68, "E4", ""), ("cabasa", 69, "E4", ""), ("maracas", 70, "E4", ""), ("short-whistle", 71, "E4", ""),
    ("long-whistle", 72, "E4", ""), ("short-guiro", 73, "E4", ""), ("long-guiro", 74, "E4", ""), ("claves", 75, "E4", ""),
    ("high-woodblock", 76, "E4", ""), ("low-woodblock", 77, "E4", ""), ("mute-cuica", 78, "E4", "x"), ("open-cuica", 79, "E4", ""),
    ("mute-triangle", 80, "E4", "x"), ("triangle", 81, "E4", ""), ("shaker", 82, "E4", ""), ("jingle-bell", 83, "E4", ""),
    ("bell-tree", 84, "E4", ""), ("castanets", 85, "E4", ""), ("mute-surdo", 86, "E4", "x"), ("surdo", 87, "E4", ""),
)}
NAME_OF = {key: name for name, (key, _, _) in DRUMS.items()}
ONE_LINE = "E4"                       # the line of a staff with one line, as MusicXML writes it
DRUM_PATTERN = "|".join([*sorted(map(str, DRUMS), key=len, reverse=True), r"drum\d{1,3}"])


def drum_name(key: int) -> str:
    return NAME_OF.get(key) or f"drum{key}"


def drum_key(name: str) -> int | None:
    """The MIDI key of a sound, None for what is not one."""
    if name in DRUMS:
        return DRUMS[name][0]
    if name[:4] == "drum" and name[4:].isdigit() and int(name[4:]) <= 127 and len(name) < 8:
        return int(name[4:])
    return None


def usual(name: str, lines: int) -> tuple[str, str]:
    """(place, note head) where a sound is written when the kit of the part says nothing."""
    if lines == 1:
        return ONE_LINE, ""
    _, place, head = DRUMS.get(name, (0, "C5", ""))
    return place, head
