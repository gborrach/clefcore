"""The performance layer: alignment of a played MIDI with the score (the [align] extra)."""
from __future__ import annotations

import random
import struct

import pytest

from clefcore.interface import ops

np = pytest.importorskip("numpy")


def _smf(notes, tpq=480, usq=500_000) -> bytes:
    """A type-0 MIDI file of (onset s, offset s, pitch, velocity) at one tempo."""
    per_s = tpq * 1e6 / usq
    events = []
    for on, off, pitch, vel in notes:
        events.append((round(on * per_s), 1, bytes([0x90, pitch, vel])))
        events.append((round(off * per_s), 0, bytes([0x80, pitch, 0])))
    events.sort(key=lambda e: (e[0], e[1]))
    body, last = bytearray(b"\x00\xff\x51\x03" + usq.to_bytes(3, "big")), 0
    for tick, _, data in events:
        delta, var = tick - last, bytearray()
        var.insert(0, delta & 0x7F)
        delta >>= 7
        while delta:
            var.insert(0, 0x80 | (delta & 0x7F))
            delta >>= 7
        body += var + data
        last = tick
    body += b"\x00\xff\x2f\x00"
    return b"MThd" + struct.pack(">IHHH", 6, 0, 1, tpq) + b"MTrk" + struct.pack(">I", len(body)) + bytes(body)


def _piece(tmp_path, bars=16):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=bars, parts="piano")
    rng = random.Random(3)
    pitches = ["C5", "D5", "E5", "F5", "G5", "A5", "B4", "C4"]
    lines = []
    for b in range(1, bars + 1):
        rh = "; ".join(f"{1 + k // 2}{'+1/8' if k % 2 else ''} {rng.choice(pitches)} 1/8" for k in range(8))
        tie = "~" if b < bars else ""                  # tied into the next bar's chord: played once
        lines.append(f"b{b} | R1: {rh} | L1: 1 C3+G3 1/2; 3 C3{tie} 1/2")
    ops.write(path, "\n".join(lines))
    return path


def _perform(path, tmp_path, drop=(), add=(), jitter=0.015, slower_after=None, seed=1):
    """Play the score: 100 quarters a minute, slowing to 80 after a bar, onsets jittered."""
    from clefcore.performance.perform import written_notes
    from clefcore.history.project import Project
    score = Project.open(path).score
    rng = random.Random(seed)

    def seconds(q):
        q = float(q)
        if slower_after is None or q <= slower_after:
            return q * 0.6
        return slower_after * 0.6 + (q - slower_after) * 0.75
    notes, kept = [], []
    for w in written_notes(score):
        if w.id in drop:
            continue
        t = seconds(w.onset) + rng.gauss(0, jitter) + 0.5
        notes.append((max(t, 0.01), max(t, 0.01) + 0.2, w.pitch, 64))
        kept.append(w.id)
    for t, pitch in add:
        notes.append((t, t + 0.1, pitch, 50))
    out = tmp_path / "take.mid"
    out.write_bytes(_smf(notes))
    return str(out), kept


def test_a_clean_performance_pairs_every_note(tmp_path):
    path = _piece(tmp_path)
    take, kept = _perform(path, tmp_path)
    r = ops.align(path, take)
    assert r["paired"] == r["written_notes"] == r["played_notes"] == len(kept)
    assert r["missing_count"] == r["extra_count"] == 0
    tempi = [b["tempo"] for b in r["bars"] if "tempo" in b]
    assert all(95 <= t <= 105 for t in tempi[1:-1])


def test_missing_and_extra_notes_are_found_where_they_are(tmp_path):
    from clefcore.performance.perform import written_notes
    from clefcore.history.project import Project
    path = _piece(tmp_path)
    score = Project.open(path).score
    written = written_notes(score)
    drop = {written[10].id, written[57].id, written[140].id}
    # an extra C#6 at quarter 33.5, in bar 9: the performance slows from 100 to 80 a minute at bar 9
    take, _ = _perform(path, tmp_path, drop=drop, add=[(0.5 + 32 * 0.6 + 1.5 * 0.75, 85)], slower_after=32)
    r = ops.align(path, take)
    missing = {x["id"] for b in r["bars"] for x in b["missing"]}
    assert missing == drop
    extra = [(b["bar"], x["name"]) for b in r["bars"] for x in b["extra"]]
    assert extra == [(9, "C#6")]
    tempi = {b["bar"]: b["tempo"] for b in r["bars"] if "tempo" in b}
    assert 95 <= tempi[4] <= 105 and 75 <= tempi[12] <= 85        # the performance slows down


def test_a_long_piece_uses_the_band_and_stays_right(tmp_path):
    import clefcore.performance.perform as perform
    path = _piece(tmp_path, bars=40)
    take, kept = _perform(path, tmp_path, jitter=0.02, slower_after=60)
    old = perform.MAX_CELLS
    perform.MAX_CELLS = 2000                   # force the band
    try:
        r = ops.align(path, take)
    finally:
        perform.MAX_CELLS = old
    assert r["recall"] >= 0.99 and r["precision"] >= 0.99


def test_align_refuses_audio_and_unknown_parts(tmp_path):
    path = _piece(tmp_path, bars=2)
    (tmp_path / "x.wav").write_bytes(b"RIFF")
    for kwargs, words in [({"performance": str(tmp_path / "x.wav")}, "MIDI"),
                          ({"performance": str(tmp_path / "none.mid")}, "no file"),
                          ({"performance": str(tmp_path / "x.wav"), "parts": "flute"}, "flute")]:
        with pytest.raises(ops.ClefcoreError) as exc:
            ops.align(path, **kwargs)
        assert words in exc.value.message


def test_a_stored_performance_and_the_fit_of_each_bar(tmp_path):
    from clefcore.history.project import Project
    path = _piece(tmp_path)
    take, _ = _perform(path, tmp_path, jitter=0.01)
    assert ops.performance(path)["performance"] is None
    stored = ops.performance(path, take)["performance"]
    assert stored["name"] == "take.mid" and stored["note_count"] > 100
    assert ops.align(path)["paired"] == ops.align(path, take)["paired"]
    good = ops.fit(path)
    assert good["mean_fit"] > 0.85
    # bar 5 written with a wrong rhythm: its eighths become a dotted rhythm the performance did not play
    score = Project.open(path).score
    bar5 = score.bars[score.bar_index(5)]
    pitches = [e.heads[0].pitch.name for e in score.part("piano").events
               if (e.staff, e.voice) == (1, 1) and bar5.start <= e.onset < bar5.end]
    assert len(pitches) == 8
    bar = "; ".join(f"{1 + k // 2}{'+3/16' if k % 2 else ''} {p} {'3/16' if k % 2 == 0 else '1/16'}"
                    for k, p in enumerate(pitches))
    ops.write(path, f"b5 | R1: {bar}")
    worse = {b["bar"]: b.get("fit") for b in ops.fit(path)["bars"]}
    assert worse[5] < 0.6 and worse[5] < min(f for n, f in worse.items() if n != 5 and f)
    ops.performance(path, clear=True)
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.fit(path)
    assert "no performance" in exc.value.message
