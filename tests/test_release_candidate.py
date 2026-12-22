"""Verify the tag guard and staged distribution selection without publishing."""
from io import BytesIO
import hashlib
import json

import pytest

from tools import release_candidate


@pytest.mark.parametrize("ref", ["refs/heads/main", "refs/heads/v0.1.0a1",
                                 "refs/tags/v0.1.0a2", ""])
def test_release_requires_matching_tag(ref):
    with pytest.raises(ValueError, match="exact tag"):
        release_candidate.check_ref(ref, "0.1.0a1")


def test_matching_tag():
    release_candidate.check_ref("refs/tags/v0.1.0a1", "0.1.0a1")


@pytest.mark.parametrize("defect", [None, "digest", "host", "filename", "version", "extra"])
def test_stage_download_checks_names_and_digests(tmp_path, monkeypatch, defect):
    version = "0.1.0a1"
    files = {f"clefcore-{version}-py3-none-any.whl": b"wheel",
             f"clefcore-{version}.tar.gz": b"source"}
    entries = [{"filename": name, "url": f"https://test-files.pythonhosted.org/{name}",
                "digests": {"sha256": hashlib.sha256(data).hexdigest()}}
               for name, data in files.items()]
    metadata = {"info": {"name": "clefcore", "version": version}, "urls": entries}
    if defect == "digest":
        entries[0]["digests"]["sha256"] = "0" * 64
    elif defect == "host":
        entries[0]["url"] = "https://example.com/wheel"
    elif defect == "filename":
        entries[0]["filename"] = "../wheel"
    elif defect == "version":
        metadata["info"]["version"] = "0.1.0a2"
    elif defect == "extra":
        entries.append(entries[0])

    def fake_open(url, timeout):
        if url == f"https://test.pypi.org/pypi/clefcore/{version}/json":
            return BytesIO(json.dumps(metadata).encode())
        return BytesIO(files[url.rsplit("/", 1)[-1]])

    monkeypatch.setattr(release_candidate, "urlopen", fake_open)
    if defect:
        with pytest.raises(ValueError):
            release_candidate.fetch_candidate(version, tmp_path)
    else:
        release_candidate.fetch_candidate(version, tmp_path)
        assert {file.name: file.read_bytes() for file in tmp_path.iterdir()} == files


def test_release_action_pins_and_permissions():
    from pathlib import Path
    import re
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/release.yml").read_text(encoding="utf-8")
    actions = re.findall(r"uses: (\S+)", workflow)
    assert actions and all(re.fullmatch(r"[\w/-]+@[0-9a-f]{40}", action) for action in actions)
    assert workflow.count("persist-credentials: false") == workflow.count("uses: actions/checkout@")
    writers = [name for name, body in re.findall(
        r"^  ([\w-]+):\n((?:    .*\n|\n)*)", workflow.split("jobs:\n")[1], re.M)]
    assert set(writers) == {"candidate", "testpypi", "verify-staging", "pypi"}
    for job in writers:
        block = workflow.split(f"\n  {job}:\n")[1].split("\n\n  ", 1)[0]
        assert ("id-token: write" in block) == (job in {"pypi", "testpypi"})
