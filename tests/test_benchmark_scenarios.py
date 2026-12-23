"""The scores and calls of benchmarks/scenarios.py, on small scores; nothing here depends on the speed of the machine."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))

import scenarios  # noqa: E402


@pytest.mark.parametrize("kind", list(scenarios.SCORES))
def test_every_operation_gives_back_the_music(kind):
    name, found = scenarios.run((kind, 34, 1))
    assert name == f"{kind}-34" and found["checks"] and all(found["checks"].values()), found["checks"]
    assert all(x["tokens_out"] > 0 for x in found["operations"].values())
    printed = scenarios.table({name: found})
    assert "9 of 9 passed" in printed and "WRONG" not in printed


def test_a_score_is_the_same_each_time(tmp_path):
    from clefcore.interface import ops
    made = []
    for folder in (tmp_path / "a", tmp_path / "b"):
        folder.mkdir()
        made.append(ops.show_text(str(scenarios.make(folder, "quartet", 40)[0]), marks=True))
    assert made[0] == made[1]


def test_two_results_are_compared(tmp_path, monkeypatch, capsys):
    row = {"ms": 10, "MB": 2, "tokens_in": 20, "tokens_out": 180}
    for name, x in (("a", row), ("b", {**row, "tokens_out": 80})):
        (tmp_path / name).write_text(json.dumps({"piano-150": {"operations": {"Read 8 bars": x}}}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["scenarios.py", "--compare", str(tmp_path / "a"), str(tmp_path / "b")])
    assert scenarios.main() == 0
    assert "| Read 8 bars | 10 → 10 ms | 2 → 2 MB | 200 → 100 | -50% |" in capsys.readouterr().out


def test_the_rule_for_tokens():
    assert [scenarios.tokens(x) for x in ("", "note", "notes and rests", "1234", "C5 1/4")] == [0, 1, 3, 2, 5]
