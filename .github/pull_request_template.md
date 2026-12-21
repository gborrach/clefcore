<!-- Title: a type and a short summary, e.g. "feat: velocity of a single note".
     Types: feat, fix, perf, refactor, docs, test, build, ci, chore. See CONTRIBUTING.md. -->

**What changes**


**Why** (link the issue: `Closes #…`)


**Checks**

- [ ] `PYTHONPATH=src python -m pytest -q` passes
- [ ] tests added or updated for the behaviour changed
- [ ] `docs/` and `clefcore guide` updated if what users see changes
- [ ] `python benchmarks/run.py --check`, with numbers before and after, if performance changes
- [ ] the core still uses the standard library only and no network
