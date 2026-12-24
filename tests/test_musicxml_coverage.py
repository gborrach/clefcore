"""What clefcore does with every part of MusicXML 4.0, against tests/musicxml_coverage.tsv.

The schema says what exists, the table says what should happen, and a small file for each element, value and
attribute shows what does. Needs the schema in tests/schema (tools/fetch_musicxml_xsd.sh); skipped otherwise.
"""
from __future__ import annotations

import csv
import os
from pathlib import Path

import pytest

from clefcore.formats.coverage import element_class
from musicxml_probe import APPEARANCE, SCHEMA, contexts, items, outcome, probe

NEEDED = os.environ.get("CLEFCORE_NEEDS_SCHEMA")         # a missing schema then fails instead of skipping
pytestmark = pytest.mark.skipif(not NEEDED and not SCHEMA.is_file(), reason="no MusicXML schema (run tools/fetch_musicxml_xsd.sh)")
SILENT = {"usual", "layout", "metadata", "gap"}
VIEWS = {"notation", "graphics", "playback", "import"}
PARTS = 8


def read_table() -> dict[tuple[str, str, str, str], str]:
    """{(parent, element, attribute, one value or ""): outcome}"""
    lines = [x for x in (Path(__file__).parent / "musicxml_coverage.tsv").read_text(encoding="utf-8").splitlines()
             if not x.startswith("#")]
    table = {}
    for row in csv.DictReader(lines, delimiter="\t", restval=""):
        for value in row["value"].split("|"):
            key = row["parent"], row["element"], row["attribute"], value
            assert key not in table, f"two rows for {key}"
            assert row["outcome"] in SILENT | {"reported", "kept"} or set(row["outcome"].split("+")) <= VIEWS, row
            assert row["outcome"] != "gap" or row["note"], f"a gap says what is lost: {key}"
            table[key] = row["outcome"]
    return table


TABLE = read_table()


def row_of(context: tuple[str, str], attribute: str, value: str) -> tuple[str, str, str, str] | None:
    parent, element = context
    keys = [(p, element, attribute, v) for v in (value, "") for p in (parent, "*")]
    return next((k for k in keys if k in TABLE), None)


def covered() -> list[tuple[tuple[str, str], str, str]]:
    """The items of the schema, without what stands inside an element that is reported or kept as a whole."""
    paths = contexts()

    def reported(context) -> bool:
        return TABLE.get((*context, "", "")) in ("reported", "kept")

    def inside(context) -> bool:
        path = paths[context][0]
        return any(reported(pair) for pair in zip(path, path[1:-1]))

    return [x for x in items() if not inside(x[0]) and not (x[1] and reported(x[0]))]


def test_the_table_names_everything_in_the_schema_and_nothing_else():
    missing, used = [], set()
    for context, attribute, value in covered():
        row = row_of(context, attribute, value)
        used.add(row)
        if row is None and attribute not in APPEARANCE:
            missing.append((*context, attribute, value))
    assert not missing, "in the schema, not in the table"
    assert not set(TABLE) - used, "in the table, not in the schema (or never reached)"


@pytest.mark.parametrize("part", range(PARTS))
def test_import_does_what_the_table_says(part, tmp_path):
    wrong = []
    for context, attribute, value in covered()[part::PARTS]:
        row = row_of(context, attribute, value)
        expected = TABLE[row] if row else "layout"
        files = probe(context, attribute, value)
        assert files, f"no file can hold {context}"
        seen = outcome(files, tmp_path)
        if seen["reported"] or seen["all"] and not seen["views"] and not attribute:
            found = "reported"
        elif seen["kept"]:
            found = "kept" if seen["exported"] else "kept, but not written"
        else:
            found = "+".join(seen["views"]) or ("the export changes" if seen["exported"] else "silent")
        if found != ("silent" if expected in SILENT else expected):
            wrong.append(f"{'/'.join(context)} {attribute}={value}: the table says {expected}, import: {found} {seen['reported']}")
    assert not wrong, "\n".join(wrong)


def test_the_table_agrees_with_the_classes_of_the_reader():
    """An element is skipped as page layout or as metadata only when the reader's own list says so."""
    classes = {"layout": {"layout"}, "metadata": {"meta"}, "usual": {"read", "container"}}
    wrong = [(key, outcome_, element_class(key[1])) for key, outcome_ in TABLE.items()
             if not key[2] and not key[3] and outcome_ in classes and element_class(key[1]) not in classes[outcome_]]
    assert not wrong
