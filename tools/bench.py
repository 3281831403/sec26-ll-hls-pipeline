"""Print every target of the low-latency HLS part pipeline next to its budget.

Usage:
    python tools/bench.py
    python tools/bench.py --scale small
    python tools/bench.py --scale large
    python tools/bench.py --scale tenfold
"""

import argparse
import random
import sys
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tests'))

from corpus import (expected, malformed_requests, malformed_rows, make_corpus,  # noqa: E402
                    quality)

import llhls  # noqa: E402
import llhls.index as index_module  # noqa: E402

ACC_MIN = 0.99
CACHE_CAPACITY = 64
TOTAL_CELLS = 18
SEED = 10200

PROFILES = {
    'small': {'rows': 240, 'queries': 120, 'query_ops': 250, 'ingest_ops': 6644,
              'index_ops': 1008, 'bytes': 13913},
    'large': {'rows': 480, 'queries': 240, 'query_ops': 504, 'ingest_ops': 13260,
              'index_ops': 2016, 'bytes': 27508},
    'tenfold': {'rows': 2400, 'queries': 1200, 'query_ops': 2510, 'ingest_ops': 66221,
                'index_ops': 10080, 'bytes': 144013},
}


def safe(call, default=None):
    try:
        return call()
    except Exception as error:  # noqa: BLE001 - the bench reports, it does not judge
        return 'error:%s' % type(error).__name__


def count_examine():
    calls = {'n': 0}
    original = index_module.Index.examine

    def counted(self, kind, value, at=0, k=5):
        calls['n'] += 1
        return original(self, kind, value, at, k)

    index_module.Index.examine = counted
    return calls, original


def consistency_gaps(pipe):
    gaps = 0
    for family, value, k, at, n, aux, top in pipe.cache.entries():
        stat = pipe.index.examine(family, value, at, k)
        if (n, aux, list(top)) != (stat['n'], stat['aux'], list(stat['top'])):
            gaps += 1
    return gaps


def run(scale):
    profile = PROFILES[scale]
    rows, requests = make_corpus(SEED + 101, profile['rows'], profile['queries'])
    truth = expected(rows, requests)

    calls, original = count_examine()
    tracemalloc.start()
    try:
        out = safe(lambda: llhls.run(rows, requests, truth), {})
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
        index_module.Index.examine = original
    if not out:
        out = {'answers': [], 'snapshot': b'', 'report': {}}
    _correct, accuracy = quality(out['answers'], truth)
    summary = out['report']

    pipe = llhls.Pipeline()
    safe(lambda: pipe.ingest(rows))
    safe(lambda: pipe.query(requests))
    cached = safe(lambda: pipe.cache.entries(), []) or []
    gaps = safe(lambda: consistency_gaps(pipe), 'error')

    bad = malformed_rows(60)
    refused = safe(lambda: pipe.ingest(bad)['rejected'], 'error')

    probe = llhls.Pipeline()
    safe(lambda: probe.ingest(rows))
    safe(lambda: probe.query(requests))
    base_ops = probe.metrics().get('query_ops', 0)
    safe(lambda: probe.query(requests[:40]))
    first_pass = probe.metrics().get('query_ops', 0) - base_ops
    safe(lambda: probe.query(requests[:40]))
    second_pass = probe.metrics().get('query_ops', 0) - base_ops - first_pass

    shuffled = list(rows)
    random.Random(4242).shuffle(shuffled)
    mixed = safe(lambda: llhls.run(shuffled, requests, truth), {})
    stable = bool(mixed) and out['snapshot'] == mixed['snapshot']

    print('scale=%s rows=%d requests=%d' % (scale, profile['rows'], profile['queries']))
    print('  accuracy        current %-8.4f floor %.2f  ok=%s'
          % (accuracy, ACC_MIN, accuracy >= ACC_MIN))
    print('  query_ops       current %-8s ceil %-6d ok=%s'
          % (summary.get('query_ops'), profile['query_ops'],
             (summary.get('query_ops') or 10 ** 9) <= profile['query_ops']))
    print('  index_reads     current %-8s ceil %-6d ok=%s (probes %d)'
          % (summary.get('index_reads'), profile['queries'],
             (summary.get('index_reads') or 10 ** 9) <= profile['queries'], calls['n']))
    print('  ingest_ops      current %-8s ceil %-6d ok=%s'
          % (summary.get('ingest_ops'), profile['ingest_ops'],
             (summary.get('ingest_ops') or 10 ** 9) <= profile['ingest_ops']))
    print('  index_ops       current %-8s ceil %-6d ok=%s'
          % (summary.get('index_ops'), profile['index_ops'],
             (summary.get('index_ops') or 10 ** 9) <= profile['index_ops']))
    print('  snapshot_bytes  current %-8s ceil %-6d ok=%s'
          % (summary.get('bytes'), profile['bytes'],
             (summary.get('bytes') or 10 ** 9) <= profile['bytes']))
    print('  peak_memory     current %-8.0f KiB (reported, no budget)' % (peak / 1024.0))
    print('  cache_entries   current %-8d ceil %-6d ok=%s'
          % (len(cached), CACHE_CAPACITY, 0 < len(cached) <= CACHE_CAPACITY))
    print('  cache_gaps      current %-8s need 0     ok=%s' % (gaps, gaps == 0 and bool(cached)))
    print('  cells           current %-8s need %-6d ok=%s'
          % (safe(lambda: pipe.index.entries(), 'error'), TOTAL_CELLS,
             safe(lambda: pipe.index.entries(), -1) == TOTAL_CELLS))
    print('  refused_rows    current %-8s need %-6d ok=%s'
          % (refused, len(bad), refused == len(bad)))
    print('  second_pass_ops current %-8s below %-6s ok=%s'
          % (second_pass, first_pass, second_pass < first_pass))
    print('  order_stable    current %-8s need yes   ok=%s' % (stable, stable))
    print()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--scale', choices=sorted(PROFILES), default=None)
    args = parser.parse_args()
    for scale in ([args.scale] if args.scale else ('small', 'large', 'tenfold')):
        run(scale)
        print()


if __name__ == '__main__':
    main()