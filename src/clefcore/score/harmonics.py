"""How harmonics sound, from the way they are written.

On a string instrument a diamond note head over a normal note is the place where a finger touches the string above the note
that is stopped (an artificial harmonic): that one note sounds, and the diamond is silent. A diamond alone changes only the
note head, and sounds as written. So does a note with the sign of a harmonic, except on a harp, where it sounds an octave
higher."""
from __future__ import annotations

STRINGS = {"violin", "viola", "cello", "double-bass", "guitar", "bass-guitar"}
NODES = {7: 19, 5: 24, 4: 28, 3: 31, 12: 12}           # semitones from the stopped note to the place touched -> to the sound


def has_harmonics(part) -> bool:
    names = {part.instrument, *(name for _, name in part.changes)}
    if not names & {"harp", *STRINGS}:
        return False
    return any("harmonic" in e.marks or len(e.heads) > 1 and any(h.notehead == "diamond" for h in e.heads) for e in part.events)


def sounds(instrument: str, marks, heads: list[tuple[int | float, bool]]) -> list[int | float | None]:
    """The sounding pitches of a chord given as (sounding pitch as written, whether the head is a diamond); None is silent."""
    out: list[int | float | None] = [pitch for pitch, _ in heads]
    if instrument == "harp" and "harmonic" in marks:
        return [pitch + 12 for pitch, _ in heads]
    if instrument not in STRINGS:
        return out
    stopped = {}                                       # index of a normal note -> index of its diamond
    for k, (pitch, diamond) in enumerate(heads):
        if not diamond:
            continue
        below = [i for i, (other, is_diamond) in enumerate(heads) if not is_diamond and pitch - other in NODES and i not in stopped]
        if below:
            stopped[below[-1]] = k
            out[below[-1]], out[k] = heads[below[-1]][0] + NODES[pitch - heads[below[-1]][0]], None
    for i in stopped:                                  # the sound may also be written, as a third note
        if any(j != i and out[j] == out[i] for j in range(len(out))):
            out[i] = None
    return out
