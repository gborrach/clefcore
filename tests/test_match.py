"""Match files (the [match] extra, through partitura)."""
from __future__ import annotations

import pytest

from clefcore import ClefcoreError
from clefcore.interface import ops

pytest.importorskip("numpy")
try:                                   # through clefcore's guard: a bare import may go to the network
    from clefcore.performance.matchfile import _partitura
    _partitura()
except Exception:                      # MissingComponent
    pytest.skip("partitura is not installed", allow_module_level=True)

from test_align import _perform, _piece  # noqa: E402


def test_an_alignment_written_and_read_back_as_a_match_file(tmp_path):
    from clefcore.performance.matchfile import read_match
    from clefcore.performance.perform import written_notes
    from clefcore.history.project import Project
    path = _piece(tmp_path)
    w = written_notes(Project.open(path).score)
    take, _ = _perform(path, tmp_path, drop={w[7].id}, add=[(3.0, 85)])
    out = str(tmp_path / "take.match")
    first = ops.align(path, take, match=out)
    assert first["match"] == out
    played, found = read_match(out)
    assert len(played) == first["played_notes"]
    assert len(found["pairs"]) == first["paired"] and found["missing"] == [w[7].id] and len(found["extra"]) == 1
    again = ops.align(path, out)                          # the match file as the performance
    assert again["paired"] == first["paired"]
    assert again["agreement"] == {"pairs_in_file": first["paired"], "found_again": first["paired"], "share": 1.0}
    stored = ops.performance(path, out)["performance"]
    assert stored["note_count"] == first["played_notes"]


def test_a_match_file_has_the_notes_of_every_part(tmp_path):
    pytest.importorskip("partitura")
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=1, parts="violin,clarinet-bb")
    ops.write(path, "violin.11 b1: C5/2 D5\nclarinet.11 b1: C5/2 D5")
    ops.export(path, str(tmp_path / "a.mid"))
    assert ops.align(path, str(tmp_path / "a.mid"), match=str(tmp_path / "a.match"))["paired"] == 4
    assert ops.align(path, str(tmp_path / "a.match"))["agreement"] == {"pairs_in_file": 4, "found_again": 4, "share": 1.0}


def test_a_performance_without_notes_makes_no_match_file(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=1, parts="violin")
    ops.export(path, str(tmp_path / "a.mid"))
    with pytest.raises(ClefcoreError, match="the performance has no notes") as error:
        ops.align(path, str(tmp_path / "a.mid"), match=str(tmp_path / "a.match"))
    assert error.value.code == 2


def test_bad_match_names(tmp_path):
    path = _piece(tmp_path, bars=2)
    with pytest.raises(ops.ClefcoreError):
        ops.align(path, str(tmp_path / "x.mid"), match=str(tmp_path / "out.txt"))
    (tmp_path / "bad.match").write_text("not a match file\n", encoding="utf-8")
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.align(path, str(tmp_path / "bad.match"))
    assert exc.value.code == 2


def test_partitura_is_imported_without_network(tmp_path):
    """With pyfluidsynth installed, importing partitura downloads a soundfont; clefcore must not."""
    import subprocess
    import sys
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "fluidsynth.py").write_text("class Synth:\n    pass\n", encoding="utf-8")   # as if pyfluidsynth were installed
    code = ("import socket\n"
            "def refuse(*a, **k):\n    raise AssertionError('network used')\n"
            "socket.socket.connect = refuse\nsocket.socket.connect_ex = refuse\n"
            "socket.create_connection = refuse\nsocket.getaddrinfo = refuse\n"
            "from clefcore.performance.matchfile import _partitura\n_partitura()\nprint('ok')\n")
    import os
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(fake)] + sys.path))
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=120,
                          cwd=str(tmp_path), encoding="utf-8")
    assert done.stdout.strip().endswith("ok"), done.stderr[-500:]


def test_a_performance_is_a_local_file(tmp_path):
    path = _piece(tmp_path, bars=2)
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.align(path, "http://example.org/take.match")
    assert "local file" in exc.value.message
