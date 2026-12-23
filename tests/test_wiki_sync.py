"""The wiki mirror transform and its checks, offline and without network access."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import sync_wiki  # noqa: E402

BLOB = "https://github.com/gborrach/clefcore/blob/main/"


def test_parse_remote_ssh_and_https():
    assert sync_wiki.parse_remote("git@github.com:gborrach/clefcore.git") == ("gborrach", "clefcore")
    assert sync_wiki.parse_remote("https://github.com/gborrach/clefcore.git") == ("gborrach", "clefcore")
    assert sync_wiki.parse_remote("https://github.com/gborrach/clefcore") == ("gborrach", "clefcore")


def test_wiki_remote():
    assert sync_wiki.wiki_remote("git@github.com:gborrach/clefcore.git") == "git@github.com:gborrach/clefcore.wiki.git"
    assert sync_wiki.wiki_remote("https://github.com/gborrach/clefcore") == "https://github.com/gborrach/clefcore.wiki.git"


def test_wiki_commits_use_the_identity_of_the_repository(tmp_path):
    source, wiki = tmp_path / "source", tmp_path / "wiki"
    for path in (source, wiki):
        path.mkdir()
        sync_wiki.git("init", "-q", cwd=path)
    sync_wiki.git("config", "user.name", "Project", cwd=source)
    sync_wiki.git("config", "user.email", "project@example.com", cwd=source)
    sync_wiki.use_identity(source, wiki)
    sync_wiki.git("commit", "-q", "--allow-empty", "-m", "docs", cwd=wiki)
    assert sync_wiki.git("log", "-1", "--format=%an %ae %cn %ce", cwd=wiki) == "Project project@example.com Project project@example.com"


def test_rewrite_moves_repo_links_to_absolute_urls():
    text = "[readme](../README.md) and [performance](../README.md#performance)\n"
    text += 'also [contributing](../CONTRIBUTING.md) and <img src="../assets/x.png">'
    out = sync_wiki.rewrite(text, BLOB)
    assert f"]({BLOB}README.md)" in out
    assert f"]({BLOB}README.md#performance)" in out
    assert f"]({BLOB}CONTRIBUTING.md)" in out
    assert f'src="{BLOB}assets/x.png"' in out


def test_rewrite_keeps_page_links_and_external_urls():
    text = "[CLI](CLI.md) · [home](Home.md#start) · [github](https://example.com/x) · `clefcore open ../s.clef`"
    assert sync_wiki.rewrite(text, BLOB) == text


def test_sync_copies_pages_and_assets(tmp_path):
    docs, wiki = tmp_path / "docs", tmp_path / "wiki"
    (docs / "assets" / "examples").mkdir(parents=True)
    (docs / "Home.md").write_text("# Home\n[CLI](CLI.md) · [repo](../README.md)\n", encoding="utf-8")
    (docs / "CLI.md").write_text("# CLI\n", encoding="utf-8")
    (docs / "assets" / "logo.png").write_bytes(b"\x89PNG")
    (docs / "assets" / "examples" / "ties.png").write_bytes(b"\x89PNG2")

    written = sync_wiki.sync(docs, wiki, BLOB)

    assert [p.name for p in written] == ["CLI.md", "Home.md", "_Sidebar.md"]
    assert (wiki / "Home.md").read_text(encoding="utf-8") == "# Home\n[CLI](CLI.md) · [repo](https://github.com/gborrach/clefcore/blob/main/README.md)\n"
    assert (wiki / "assets" / "logo.png").read_bytes() == b"\x89PNG"
    assert (wiki / "assets" / "examples" / "ties.png").read_bytes() == b"\x89PNG2"


def test_verify_accepts_a_synced_tree(tmp_path):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "Home.md").write_text("[CLI](CLI.md) · <img src=\"assets/logo.png\">\n[repo](https://github.com/gborrach/clefcore/blob/main/README.md)\n", encoding="utf-8")
    (wiki / "CLI.md").write_text("# CLI\n", encoding="utf-8")
    (wiki / "assets").mkdir()
    (wiki / "assets" / "logo.png").write_bytes(b"\x89PNG")
    assert sync_wiki.verify(wiki) == []


def test_verify_reports_broken_links_and_images(tmp_path):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "Home.md").write_text("[gone](Missing.md) · <img src=\"assets/x.png\">\n[anchor](#start)\n", encoding="utf-8")
    assert sync_wiki.verify(wiki) == ["Home.md: Missing.md", "Home.md: assets/x.png"]


def test_real_docs_mirror_and_verify(tmp_path):
    """The documented example: sync the real pages, then navigation, links and images resolve."""
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    written = sync_wiki.sync(sync_wiki.DOCS, wiki, BLOB)
    pages = {p.name for p in sync_wiki.DOCS.glob("*.md")}
    assert {p.name for p in written} == pages | {"_Sidebar.md"}
    menu = (wiki / "_Sidebar.md").read_text(encoding="utf-8")
    assert sorted(re.findall(r"\]\(([\w-]+\.md)\)", menu)) == sorted(pages) and "**Learn**" in menu
    assert sync_wiki.verify(wiki) == []
    home = (wiki / "Home.md").read_text(encoding="utf-8")
    assert "../README.md" not in home
    assert (wiki / "assets" / "clefcore-logo.png").is_file()