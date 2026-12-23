"""The usual sound of instruments and dynamics: what is played where the score does not say otherwise."""
from __future__ import annotations

from .model import Part, Sound
from .pitch import whole

# counted from 0, as in the bytes of MIDI; everywhere else programs count from 1
GM_PROGRAM = {
    "piano": 0, "harpsichord": 6, "celesta": 8, "glockenspiel": 9, "vibraphone": 11, "marimba": 12, "xylophone": 13,
    "organ": 19, "guitar": 24, "bass-guitar": 33, "violin": 40, "viola": 41, "cello": 42, "double-bass": 43,
    "harp": 46, "timpani": 47, "soprano": 52, "mezzo-soprano": 52, "alto": 52, "tenor": 52, "baritone": 52,
    "bass": 52, "voice": 53, "trumpet-bb": 56, "trumpet-c": 56, "cornet": 56, "trombone": 57, "bass-trombone": 57,
    "horn-d": 60, "horn-bb-basso": 60, "trumpet-d": 56,
    "tuba": 58, "horn": 60, "euphonium": 58, "soprano-sax": 64, "alto-sax": 65, "tenor-sax": 66,
    "baritone-sax": 67, "oboe": 68, "english-horn": 69, "bassoon": 70, "contrabassoon": 70, "clarinet-bb": 71,
    "clarinet-a": 71, "clarinet-eb": 71, "bass-clarinet": 71, "piccolo": 72, "flute": 73, "alto-flute": 73,
    "recorder": 74, "staff": 0, "grand-staff": 0,
}
VELOCITY = {"n": 1, "pppppp": 8, "ppppp": 12, "pppp": 16, "ppp": 24, "pp": 36, "p": 49, "mp": 64, "mf": 80, "f": 96,
            "ff": 112, "fff": 120, "ffff": 124, "fffff": 126, "ffffff": 127}
# accents: the notes where they stand only; the dynamic around them goes on
ACCENT = {"sf": 112, "sfz": 112, "fz": 112, "rf": 112, "rfz": 112, "sffz": 124}
# one loudness, then another: the notes where they stand at the first velocity, then the second as the dynamic
ATTACK = {"fp": (96, 49), "sfp": (112, 49), "sfpp": (112, 36), "sfzp": (112, 49), "pf": (49, 96)}
USUAL_CONTROL = {7: 100, 10: 64}               # volume and pan of a player that is told nothing


def usual_program(instrument: str) -> int:
    """The General MIDI program of an instrument, from 1 to 128."""
    return GM_PROGRAM.get(instrument.removesuffix("-concert"), 0) + 1


def usual_velocity(dynamic: str) -> int:
    """How loud a dynamic is played: the note under an accent such as sf or fp."""
    return ACCENT.get(dynamic) or (ATTACK[dynamic][0] if dynamic in ATTACK else VELOCITY.get(dynamic, 80))


USUAL_VOLUME = 78.7402                         # MIDI control 100, as a percentage


def own_sound(instrument: str, program: int = 0, volume: float | None = None, pan: float | None = None) -> Sound:
    """A sound as a file gives it, keeping only what differs from how the instrument is played anyway."""
    if volume is not None:
        volume = None if abs(volume - USUAL_VOLUME) < 0.01 else whole(float(volume))
    if pan is not None:
        pan = None if pan_control(pan) == USUAL_CONTROL[10] else whole(float(pan))
    return Sound(0 if program == usual_program(instrument) else program, volume, pan)


def sounds_of(part: Part) -> list[tuple[int, int, Sound]]:
    """(position, program from 1 to 128, the part's own sound) at the start and at each change."""
    out = []
    for at in sorted({0} | {at for at, _ in (*part.changes, *part.sounds)}):
        own = part.sound_at(at)
        out.append((at, own.program or usual_program(part.instrument_at(at)), own))
    return out


def volume_control(volume: int | float) -> int:
    """A volume from 0 to 100 as MIDI control 7."""
    return round(volume * 127 / 100)


def pan_control(pan: int | float) -> int:
    """A pan in degrees as MIDI control 10. What is behind sounds at its side."""
    return round((max(-90, min(90, pan)) + 90) * 127 / 180)
