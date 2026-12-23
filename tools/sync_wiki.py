"""Mirror the docs/ reference pages to the project wiki.

docs/ stays the source of truth. This script copies its pages and assets into the wiki
repository, rewriting links that leave docs/ as absolute GitHub URLs so navigation,
relative links and images keep working on the wiki. Every relative link and image of
the synced wiki is verified to resolve before anything is pushed.

    python tools/sync_wiki.py [--dry-run | --check]

The wiki must exist: create its first page once in the repository's wiki tab. Pushing
needs write access to the repository. Commits use the name and email configured for this
repository.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

LINK = re.compile(r'(\]\(|\bsrc="|\bhref=")(\.\./[^)\s"]+)')
REFERENCE = re.compile(r'\]\(([^)]+)\)|(?:src|href)="([^"]+)"')


def git(*args: str, cwd: Path) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8")
    return done.stdout.strip()


def parse_remote(url: str) -> tuple[str, str]:
    """The owner and repository name of a GitHub origin URL, in SSH or HTTPS form."""
    match = re.search(r"github\.com[:/]([^/:]+)/([^/]+?)(?:\.git)?/?$", url)
    if not match:
        raise SystemExit(f"cannot read the owner and repository from {url!r}")
    return match.group(1), match.group(2)


def wiki_remote(url: str) -> str:
    return re.sub(r"(?:\.git)?/?$", "", url) + ".wiki.git"


def use_identity(source: Path, wiki: Path) -> None:
    """Commit to the wiki as the author configured for this repository, not the global one."""
    for key in ("user.name", "user.email"):
        git("config", key, git("config", key, cwd=source), cwd=wiki)


def default_branch() -> str:
    try:
        return git("rev-parse", "--abbrev-ref", "origin/HEAD", cwd=ROOT).split("/", 1)[1]
    except subprocess.CalledProcessError:
        return "main"


def rewrite(text: str, blob: str) -> str:
    """Point links that leave docs/ at the published repository instead of a parent directory."""
    return LINK.sub(lambda m: m.group(1) + blob + m.group(2)[3:], text)


def sidebar(home: str) -> str:
    """The menu that GitHub shows beside every wiki page: the groups of pages of the documentation home."""
    lines = ["[**Home**](Home.md)"]
    for title, body in re.findall(r"^## ([^\n]+)\n(.*?)(?=^## |\Z)", home, re.M | re.S):
        if pages := re.findall(r"^\| (\[[^]]+\]\([\w-]+\.md\)) \|", body, re.M):
            lines += ["", f"**{title}**", "", *(f"- {page}" for page in pages)]
    return "\n".join(lines) + "\n"


def sync(docs: Path, wiki: Path, blob: str) -> list[Path]:
    """Copy the documentation pages and assets into the wiki tree; return the written pages."""
    wiki.mkdir(parents=True, exist_ok=True)
    written = []
    for page in sorted(docs.glob("*.md")):
        target = wiki / page.name
        target.write_text(rewrite(page.read_text(encoding="utf-8"), blob), encoding="utf-8")
        written.append(target)
    if (docs / "Home.md").is_file():
        menu = wiki / "_Sidebar.md"
        menu.write_text(sidebar((docs / "Home.md").read_text(encoding="utf-8")), encoding="utf-8")
        written.append(menu)
    assets = docs / "assets"
    if assets.is_dir():
        shutil.copytree(assets, wiki / "assets", dirs_exist_ok=True)
    return written


def verify(wiki: Path) -> list[str]:
    """Every relative link and image of the wiki pages must resolve inside the wiki."""
    problems = []
    for page in sorted(wiki.glob("*.md")):
        for match in REFERENCE.finditer(page.read_text(encoding="utf-8")):
            url = match[1] or match[2]
            if "://" in url or url.startswith("#"):
                continue
            path = url.partition("#")[0]
            if path and not (page.parent / path).is_file():
                problems.append(f"{page.name}: {url}")
    return problems


def clone(url: str, dest: Path) -> None:
    done = subprocess.run(["git", "clone", url, str(dest)], capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise SystemExit(f"cannot clone the wiki at {url}:\n  {done.stderr.strip()}\n"
                         "Create the first wiki page once in the repository's wiki tab, "
                         "then run this again.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true",
                      help="sync and verify, report the change, but do not commit or push")
    mode.add_argument("--check", action="store_true",
                      help="exit non-zero when the published wiki is out of date")
    args = parser.parse_args()

    origin = git("remote", "get-url", "origin", cwd=ROOT)
    owner, repo = parse_remote(origin)
    blob = f"https://github.com/{owner}/{repo}/blob/{default_branch()}/"
    sha = git("rev-parse", "--short", "HEAD", cwd=ROOT)

    work = Path(tempfile.mkdtemp(prefix="clefcore-wiki-"))
    wiki = work / "wiki"
    try:
        clone(wiki_remote(origin), wiki)
        sync(DOCS, wiki, blob)
        problems = verify(wiki)
        if problems:
            raise SystemExit("the synced wiki has broken links:\n  " + "\n  ".join(problems))
        status = git("status", "--porcelain", cwd=wiki)
        if not status:
            print(f"wiki is up to date with docs/ at {sha}")
            return
        if args.check:
            raise SystemExit("the wiki is out of date:\n" + status)
        if args.dry_run:
            print(f"the wiki would change (from {sha}):\n{status}")
            return
        use_identity(ROOT, wiki)
        git("add", "-A", cwd=wiki)
        git("commit", "-m", f"docs: mirror reference pages from {sha}", cwd=wiki)
        git("push", cwd=wiki)
        print(f"wiki updated from {sha}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())