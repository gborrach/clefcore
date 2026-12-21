"""The experimental representation must preserve every serialized event field."""
from dataclasses import replace
from pathlib import Path
import runpy

import pytest

from clefcore.score.model import Event, Head, _event_dict
from clefcore.score.pitch import parse_pitch

prototype = runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks/notation_storage.py"))
compact = prototype["CompactEvent"]


def test_sparse_and_marked_event_parity():
    simple = Event(1, 1, 1, 0, 4, (Head(2, parse_pitch("C4")),))
    second = Head(3, parse_pitch("F#4"), True, 2, 3, "cautionary", "diamond", "2", 88)
    assert compact.pack(simple).extra is None
    assert compact.pack(simple).heads[0].extra is None
    for event in (simple, replace(simple, heads=(*simple.heads, second), marks=("tenuto", "trill")),
                  replace(simple, duration=0, display=1, grace="acciaccatura"),
                  Event(4, 2, 1, 0, 4, whole_bar=True, hidden=True)):
        restored = compact.pack(event).unpack()
        assert restored == event and restored.end == event.end
        assert _event_dict(restored, 4) == _event_dict(event, 4)


@pytest.mark.parametrize("marks", [("unknown",), ("trill", "tenuto"), ("tenuto", "tenuto")])
def test_mask_rejects_lossy_inputs(marks):
    with pytest.raises(ValueError):
        compact.pack(Event(1, 1, 1, 0, 4, marks=marks))
