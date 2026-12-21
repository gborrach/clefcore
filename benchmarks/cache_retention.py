"""Measure cache reuse across saved projects in a fresh process, without clearing application caches."""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import tracemalloc

from clefcore.history.project import Project
from clefcore.score import model


def sample(paths):
    if not paths or tracemalloc.is_tracing():
        raise ValueError("supply project paths in a fresh process")
    caches = (model.id_number, model._t, model._fraction, model.ticks_of)
    results = []
    gc.collect()
    tracemalloc.start()
    try:
        for iteration in range(2):
            digest = hashlib.sha256()
            before = {f: f.cache_info() for f in caches}
            for path in paths:
                # Canonical serialization exercises the reverse conversion cache too.
                digest.update(model.canonical(Project.open(path).score).encode("utf-8"))
            gc.collect()
            retained, peak = tracemalloc.get_traced_memory()
            stats = {}
            for f in caches:
                info = f.cache_info()
                stats[f.__name__] = dict(hits=info.hits - before[f].hits, misses=info.misses - before[f].misses,
                                         entries=info.currsize, limit=info.maxsize)
            results.append(dict(pass_number=iteration + 1, canonical_sha256=digest.hexdigest(), caches=stats,
                                retained_MB=retained / 1e6, peak_MB=peak / 1e6))
            tracemalloc.reset_peak()
    finally:
        tracemalloc.stop()
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", nargs="+")
    print(json.dumps(sample(parser.parse_args().projects), indent=2))
