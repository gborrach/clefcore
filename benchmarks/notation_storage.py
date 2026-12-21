"""Experimental event layout. Run with python -m benchmarks.notation_storage."""
from dataclasses import dataclass, replace
import gc
import statistics
import timeit
import tracemalloc

from clefcore.score.model import Event, Head, MARKS, _event_dict, ordered_marks
from clefcore.score.pitch import Pitch, parse_pitch

BITS = {mark: 1 << i for i, mark in enumerate(MARKS)}


@dataclass(frozen=True, slots=True)
class CompactHead:
    id: int
    pitch: Pitch
    tie: bool
    extra: tuple | None

    @classmethod
    def pack(cls, head):
        extra = (head.tie_staff, head.tie_voice, head.courtesy, head.notehead, head.fingering, head.velocity)
        return cls(head.id, head.pitch, head.tie, extra if any(extra) else None)

    def unpack(self):
        return Head(self.id, self.pitch, self.tie, *(self.extra or ()))


@dataclass(frozen=True, slots=True)
class CompactEvent:
    id: int
    staff: int
    voice: int
    onset: int
    duration: int
    end: int
    heads: tuple
    mask: int
    extra: tuple | None

    @classmethod
    def pack(cls, event):
        if ordered_marks(event.marks) != event.marks or any(m not in BITS for m in event.marks):
            raise ValueError("the mask requires known marks in canonical order")
        extra = (event.grace, event.display, event.whole_bar, event.hidden, event.lyrics)
        return cls(event.id, event.staff, event.voice, event.onset, event.duration, event.end,
                   tuple(CompactHead.pack(h) for h in event.heads), sum(BITS[m] for m in event.marks),
                   extra if event.display is not None or any(extra) else None)

    def unpack(self):
        marks = tuple(m for m in MARKS if self.mask & BITS[m])
        return Event(self.id, self.staff, self.voice, self.onset, self.duration,
                     tuple(h.unpack() for h in self.heads), marks, *(self.extra or ()))


def fixture(size, rich):
    pitch = parse_pitch("F#4")
    for i in range(size):
        head = Head(2*i+1, pitch, courtesy="cautionary", fingering="2", velocity=90) if rich else Head(2*i+1, pitch)
        marks = ordered_marks(("accent", "trill")) if rich else ()
        yield Event(2*i+2, 1, 1, i, 1, (head,), marks)


def compare(size=14400, runs=7):
    """Same source objects and edit, excluding shared IDs, times, strings and pitches."""
    if size < 1 or runs < 1 or tracemalloc.is_tracing():
        raise ValueError("use positive sizes and a fresh interpreter")
    result = {}
    for rich in (False, True):
        source = tuple(fixture(size, rich))
        for compact in (False, True):
            def copy(e):
                if compact:
                    return CompactEvent.pack(e)
                return replace(e, heads=tuple(replace(h) for h in e.heads), marks=tuple(list(e.marks)))

            gc.collect()
            tracemalloc.start()
            try:
                events = tuple(copy(e) for e in source)
                gc.collect()
                live = tracemalloc.get_traced_memory()[0]
            finally:
                tracemalloc.stop()
            if compact and any(c.unpack() != e for c, e in zip(events, source)):
                raise ValueError("event round trip failed")

            def add_tenuto():
                if compact:
                    return tuple(replace(e, mask=e.mask | BITS["tenuto"]) for e in events)
                return tuple(replace(e, marks=ordered_marks((*e.marks, "tenuto"))) for e in events)

            def serialize():
                return [_event_dict(e.unpack() if compact else e, 1) for e in events]

            elapsed = timeit.repeat(add_tenuto, number=1, repeat=runs)
            encoding = timeit.repeat(serialize, number=1, repeat=runs)
            result[("rich" if rich else "sparse", "compact" if compact else "current")] = (
                live / size, statistics.median(elapsed) * 1000, statistics.median(encoding) * 1000)
            del events
    return result


if __name__ == "__main__":
    for (density, layout), (size, ms, encode_ms) in compare().items():
        print(f"{density:8} {layout:8} {size:6.1f} bytes/note {ms:6.2f} ms to add tenuto {encode_ms:6.2f} ms to serialize")
