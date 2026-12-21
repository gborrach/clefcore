"""Verify the release tag or retrieve its immutable candidate from TestPyPI."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlparse
from urllib.request import urlopen


def check_ref(ref: str, version: str) -> None:
    if ref != f"refs/tags/v{version}":
        raise ValueError(f"release requires the exact tag v{version}")


def fetch_candidate(version: str, target: Path) -> None:
    """Fetch exactly the wheel and sdist for this version and check their published digests."""
    expected = {f"clefcore-{version}-py3-none-any.whl", f"clefcore-{version}.tar.gz"}
    with urlopen(f"https://test.pypi.org/pypi/clefcore/{version}/json", timeout=30) as response:
        metadata = json.load(response)
    if metadata["info"]["name"] != "clefcore" or metadata["info"]["version"] != version:
        raise ValueError("unexpected project or version")
    files = metadata["urls"]
    if len(files) != 2 or {entry["filename"] for entry in files} != expected:
        raise ValueError("expected exactly one matching wheel and source archive")
    target.mkdir(parents=True, exist_ok=True)
    for entry in files:
        url = urlparse(entry["url"])
        if url.scheme != "https" or url.netloc != "test-files.pythonhosted.org":
            raise ValueError("unexpected TestPyPI download host")
        with urlopen(entry["url"], timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != entry["digests"]["sha256"]:
            raise ValueError(f"checksum mismatch for {entry['filename']}")
        (target / entry["filename"]).write_bytes(data)


if __name__ == "__main__":
    from clefcore import __version__

    check_ref(os.environ.get("GITHUB_REF", ""), __version__)
    if len(sys.argv) > 1:
        fetch_candidate(__version__, Path(sys.argv[1]))
