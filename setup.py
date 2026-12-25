"""Give the package index the README with full addresses: the index has neither the images nor the pages it links to."""
import re
from pathlib import Path

IMAGES = "https://raw.githubusercontent.com/gborrach/clefcore/main/"
PAGES = "https://github.com/gborrach/clefcore/blob/main/"


def description():
    text = (Path(__file__).resolve().parent / "README.md").read_text(encoding="utf-8")
    text = re.sub(r'(\bsrc=")(?!https://)', rf"\g<1>{IMAGES}", text)
    return re.sub(r'(\]\(|\bhref=")(?!https://|#)', rf"\g<1>{PAGES}", text)


if __name__ == "__main__":
    from setuptools import setup

    setup(long_description=description(), long_description_content_type="text/markdown")
