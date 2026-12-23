# Contributing to clefcore

Issues and pull requests are welcome, from people and from agents. This page says what makes
one easy to act on.

## Reporting an issue

Search the open and closed issues first. Then open one with the template that fits:

- **Bug**: clefcore did something wrong.
- **Feature**: something clefcore cannot do yet.

A good bug report holds:

1. **What you ran**: the commands, or the Python calls, as text. The shortest sequence that still
   shows the problem is best: `clefcore new`, a few `write` and `edit` lines, then the failing
   command.
2. **What you expected**, and **what happened**: the output or the error, with `--json` if you
   used it.
3. **The input**, if a file is involved: a small MusicXML, MIDI or `.cleft` file that shows it.
   Share only music you may share; leave out anything private.
4. **Versions**: `clefcore --version`, Python version and operating system, and the version of an
   extra if one is involved (music21, Verovio, MuseScore, Audiveris).

A feature request says what you want to write or check, with an example in bar text or
commands, and how a notation program shows it, if one does.

## Proposing a pull request

1. Open an issue first for anything larger than a small fix, so that the approach can be agreed.
2. Branch from `main`. Keep a pull request to one change.
3. Code:
   - the core uses the Python standard library only; anything else goes in an optional extra,
     imported only when used;
   - clefcore never uses the network at runtime: inputs are local files;
   - values are immutable and time is exact; keep the existing style of the module you touch.
4. Tests: add or update tests in `tests/` for the behaviour you change, and run them:

   ```bash
   PYTHONPATH=src python -m pytest -q
   ```

   Every error a command can return has a case in `tests/test_exit_codes.py`. Add one with each new
   `ClefcoreError`: say what is wrong, where, and what to do instead.

   What import does with each element, value and attribute of MusicXML is listed in
   `tests/musicxml_coverage.tsv`. When you change it, change the row too: `tests/test_musicxml_coverage.py`
   compares both with the schema, which `tools/fetch_musicxml_xsd.sh` downloads.

   Tests check behaviour, not speed. If your change touches performance, run the optional
   benchmarks too and give the numbers before and after:

   ```bash
   python benchmarks/run.py --check
   ```

   Some tests compare notes with music21 and skip without it. Others validate exports against the MusicXML 4.0
   schema with xmllint.

5. Documentation: put a table in `<div align="center">`, with `:---` or `---:` for each column. Update the notes in `docs/` (and `clefcore guide`, in
   `src/clefcore/interface/guide.md`) when what users see changes. Use relative Markdown links such as
   `[Bar text](docs/Bar-text.md)` so the same notes work on GitHub and in Obsidian.
6. Fill in the pull request template.

## Checking documentation

Edit the command catalog in `src/clefcore/editing/catalog.py` and the interface declarations
in `src/clefcore/interface/`. Keep explanatory text outside the reference markers.
Run `python tools/generate_commands.py` to refresh the edit, CLI, Python and MCP tables.
Use `python tools/generate_commands.py --check` to detect stale tables without changing them.

The [illustrated examples](docs/Examples.md) are the source for their PNGs. In a trusted
checkout with the render extra installed, run `python tools/generate_examples.py`.
It runs the Python snippets in temporary directories. Add `--check` to compare pixels
without writing. Use the same renderer and fonts for pixel comparisons. Inspect any
differences when upgrading the renderer.

`python tools/generate_figures.py` draws the figures of the README and the documentation from real scores, with the same
extra and the same `--check`. `docs/assets/figures/social-preview.png` is uploaded by hand in the repository settings.

Run `python -m pytest -q tests/test_docs.py tests/test_docs_api.py tests/test_wiki_sync.py`
after updating examples, navigation or the wiki mirror. The tests execute the documented
workflows in temporary directories.

## Wiki mirror

`docs/` is the source of truth. `python tools/sync_wiki.py` copies its pages and assets to the
project wiki, rewriting links that leave `docs/` as absolute GitHub URLs, verifying that every
relative link and image resolves, and pushing the result. Use `--dry-run` to see the change
without pushing and `--check` to exit non-zero when the published wiki is out of date. The wiki
must exist: create its first page once in the repository's wiki tab.

## Package structure

The package is under `src/clefcore`.

<div align="center">

| Subpackage | Contents |
|:---|:---|
| `score` | the model, pitches and keys, notated durations, chord symbols, instruments, validation, how lengths and beats are written, unfolding and joining |
| `editing` | the edit commands, the bar text, regrouping, queries, the command catalogue |
| `formats` | MusicXML writer and reader, MIDI and quantisation, `**kern`, clefcore/2 |
| `history` | the project file, JSON patches |
| `review` | comparison with a reference, descriptive text, information by kind, rendering and proofs |
| `performance` | alignment with a performance, match files |
| `adapters` | OMR through Audiveris, import through music21 |
| `interface` | the shared operations, the CLI, the MCP server, the Python facade, the guide |

</div>

The packages form layers, from the lowest: `score`; `formats`; `adapters`; `editing`, `history` and
`performance`; `review`; `interface`. Each one imports only from the layers below it.
`tests/test_package_boundaries.py` checks this.

## Commit messages and titles

Commit messages, pull request titles and issue titles start with a type:

<div align="center">

| Type | For |
|:---|:---|
| `feat:` | a new capability |
| `fix:` | a bug fix |
| `perf:` | faster or lighter, same behaviour |
| `refactor:` | code changed without changing behaviour |
| `docs:` | documentation only |
| `test:` | tests only |
| `build:` | packaging and dependencies |
| `ci:` | automation |
| `chore:` | anything else that does not touch the code's behaviour |

</div>

Then a short summary in the imperative: `feat: velocity of a single note`,
`fix: tie into another voice lost on paste`. The body, if any, says what changed in the code and
why. It describes the code, not how the work was organised.

## Licence

By contributing you agree that your contribution is licensed under the MIT licence of the
project.

## Before making a repository public

Review all tracked files and reachable revisions privately, including commit messages,
author and committer identities, local paths, private references and credentials.
Compare the intended branches and tags with the remote and check repository visibility.
Keep findings private and obtain explicit approval before rewriting history or changing
visibility. Repeat this review whenever the publication scope changes.

A clean checkout can run the standard tests independently. Set
`CLEFCORE_MUSICXML_CORPUS` to a directory of additional `.musicxml` files to validate
them recursively with `tests/test_io.py`. Use only scores you are entitled to read.

## Verify release archives

Build in a clean checkout with `python -m build` and check both distributions
with `python -m twine check dist/*`. Keep exactly one wheel and its matching
source archive in `dist/`. In a network-disabled environment run
`python -I tools/check_release.py dist`. CI uses a separate Linux network
namespace and runs the check as the runner user. The script checks the archive
contents against the checkout and installs the wheel in a temporary environment
outside it. Keep the two SHA-256 digests with the release record. Rebuilding
creates a new candidate that must be checked again.

## Publish a release

The manually dispatched `.github/workflows/release.yml` workflow accepts the exact
version tag (for example `v0.1.0a1`). The version must match the package version.
The workflow has three modes.

- `verify` builds and checks the candidate without uploading.
- `testpypi` builds, checks and uploads to TestPyPI, then verifies that the
  published files match the checked artifacts byte for byte.
- `pypi` retrieves that version from TestPyPI, verifies its digests, contents
  and offline installation against the tagged checkout, then publishes those
  same files after approval. The repository must be public.

Before using either publishing mode, configure the GitHub environments
`testpypi` and `pypi` to allow version tags only. Require a maintainer reviewer
for the production environment. Register a trusted publisher in the respective
PyPI account with repository owner `gborrach`, repository `clefcore`, workflow
`release.yml` and the matching environment name. Enable two-factor
authentication for both accounts. GitHub Actions obtains short-lived
credentials through OIDC.

After publishing a version, generate its compatibility fixtures with
`tools/make_compatibility_fixtures.py` from the tagged source and add them to
`tests/fixtures/compatibility`. Never regenerate the fixtures of an earlier version.

After a successful staging run, record the tag, commit and SHA-256 digests in
the release record. Confirm the full release checks before approving production.
The promotion checks the archives against the tagged checkout, so changes to
package contents require a new staged version.
