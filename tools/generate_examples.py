"""Run the repository's Python examples and render each score with the render extra."""
from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def examples():
    text = (ROOT / "docs/Examples.md").read_text(encoding="utf-8")
    blocks = re.findall(r"^```python\n(.*?)^```\s+<p align=\"center\"><img src=\"assets/examples/([\w-]+\.png)\"",
                        text, re.M | re.S)
    if not blocks or len(blocks) != text.count("```python") or len({name for _, name in blocks}) != len(blocks):
        raise ValueError("Each Python example needs its own illustration")
    return blocks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare rendered pixels without writing")
    args = parser.parse_args()
    from PIL import Image

    stale = False
    for source, name in examples():
        target = ROOT / "docs/assets/examples" / name
        with tempfile.TemporaryDirectory() as folder:
            previous = Path.cwd()
            try:
                os.chdir(folder)
                namespace = {}
                exec(compile(source, f"Examples.md ({name})", "exec"), namespace)
                namespace["score"].render(name)
                if args.check:
                    with Image.open(name) as generated, Image.open(target) as saved:
                        if (generated.size != saved.size or
                                generated.convert("RGBA").tobytes() != saved.convert("RGBA").tobytes()):
                            print(f"Different rendering: {name}", file=sys.stderr)
                            stale = True
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(Path(name).read_bytes())
            finally:
                os.chdir(previous)
    return int(stale)


if __name__ == "__main__":
    sys.exit(main())
