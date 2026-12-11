"""Deterministic low-latency part sheets and the independent answers."""

from __future__ import annotations

import random

SCHEMA = ('part', 'stream', 'seq', 'dur_ms', 'state', 'codec')
STREAMS = tuple('st%02d' % n for n in range(1, 9))
STATES = ('ready', 'inflight', 'lost')
CODECS = ('h264', 'h265', 'av1')
FAMILIES = ('stream', 'state', 'codec', 'band')
MAX_K = 5


def band_of(dur_ms):
    size = int(dur_ms)
    if size < 100:
        return 'short'
    if size < 500:
        return 'normal'
    if size < 2000:
        return 'long'
    return 'huge'


def key_of(family, record):
    if family == 'band':
        return band_of(record['dur_ms'])
    return record[family]


def canonical(row):
    return {
        'part': str(row['part']).strip(),
        'stream': str(row['stream']).strip().lower(),
        'seq': int(row['seq']),
        'dur_ms': int(row['dur_ms']),
        'state': str(row['state']).strip().lower(),
        'codec': str(row['codec']).strip().lower(),
    }


def make_corpus(seed, rows, queries, focus=None, prefix='pt'):
    rng = random.Random(seed)
    counters = {stream: 0 for stream in STREAMS}
    made = []
    for index in range(rows):
        stream = focus if (focus and index % 3) else rng.choice(STREAMS)
        seq = counters[stream]
        counters[stream] += 1
        made.append({
            'part': '%s%05d' % (prefix, index),
            'stream': stream,
            'seq': seq,
            'dur_ms': rng.randrange(20, 2001, 10),
            'state': rng.choice(STATES),
            'codec': rng.choice(CODECS),
        })
    requests = []
    for index in range(queries):
        family = FAMILIES[index % len(FAMILIES)]
        if made and rng.random() < 0.85:
            record = rng.choice(made)
            value = key_of(family, record)
            at = record['seq'] + rng.randint(0, 2)
        else:
            value = {'stream': rng.choice(STREAMS), 'state': rng.choice(STATES),
                     'codec': rng.choice(CODECS),
                     'band': rng.choice(('short', 'normal', 'long', 'huge'))}[family]
            at = rng.randrange(0, 60)
        requests.append({
            'qid': 'q%05d' % index,
            'family': family,
            'value': value,
            'k': rng.randint(1, MAX_K),
            'at': at,
        })
    return made, requests


def expected(rows, requests):
    seen = set()
    records = []
    for row in rows:
        record = canonical(row)
        if record['part'] in seen:
            continue
        seen.add(record['part'])
        records.append(record)
    truth = {}
    for request in requests:
        family = request['family']
        value = request['value']
        at = int(request['at'])
        k = int(request['k'])
        low = at - k + 1
        picked = sorted(record['seq'] for record in records
                        if record['state'] == 'ready' and key_of(family, record) == value
                        and low <= record['seq'] <= at)
        truth[request['qid']] = {
            'n': len(picked),
            'top': picked[:k],
            'aux': picked[-1] if picked else -1,
        }
    return truth


def quality(answers, truth):
    if not answers:
        return 0, 0.0
    correct = 0
    for answer in answers:
        want = truth.get(answer['qid'])
        if want is None:
            continue
        if (answer['n'], list(answer['top']), answer['aux']) == (want['n'], want['top'], want['aux']):
            correct += 1
    return correct, correct / float(len(answers))


def malformed_rows(count=60):
    base = {
        'part': 'bad0001', 'stream': 'st01', 'seq': 1,
        'dur_ms': 200, 'state': 'ready', 'codec': 'h264',
    }
    kinds = (
        ('not-a-mapping', 'oops'),
        ('missing-state', {key: value for key, value in base.items() if key != 'state'}),
        ('bad-stream', dict(base, stream='st99')),
        ('bad-state', dict(base, state='stalled')),
        ('bad-codec', dict(base, codec='vp9')),
        ('seq-negative', dict(base, seq=-1)),
        ('seq-high', dict(base, seq=100000)),
        ('dur-low', dict(base, dur_ms=0)),
        ('dur-high', dict(base, dur_ms=2001)),
        ('empty-id', dict(base, part='')),
        ('string-seq', dict(base, seq='1')),
        ('float-dur', dict(base, dur_ms=200.5)),
        ('missing-all', {}),
    )
    rows = []
    for index in range(count):
        label, row = kinds[index % len(kinds)]
        if isinstance(row, dict):
            row = dict(row)
            if label != 'empty-id':
                row['part'] = 'bad%05d' % index
        rows.append(row)
    return rows


def malformed_requests(count=30):
    kinds = (
        ('no-qid', {'family': 'stream', 'value': 'st01', 'k': 2}),
        ('no-family', {'qid': 'z1', 'value': 'st01', 'k': 2}),
        ('no-value', {'qid': 'z2', 'family': 'stream', 'k': 2}),
        ('no-k', {'qid': 'z3', 'family': 'stream', 'value': 'st01'}),
        ('bad-family', {'qid': 'z4', 'family': 'rendition', 'value': 'st01', 'k': 2}),
        ('k-zero', {'qid': 'z5', 'family': 'stream', 'value': 'st01', 'k': 0}),
        ('k-high', {'qid': 'z6', 'family': 'stream', 'value': 'st01', 'k': 6}),
        ('k-text', {'qid': 'z7', 'family': 'stream', 'value': 'st01', 'k': 'two'}),
        ('value-int', {'qid': 'z8', 'family': 'codec', 'value': 4, 'k': 2}),
        ('bad-value', {'qid': 'z9', 'family': 'state', 'value': 'zz', 'k': 2}),
        ('negative-at', {'qid': 'z10', 'family': 'stream', 'value': 'st01', 'k': 2, 'at': -1}),
        ('not-a-mapping', 'oops'),
    )
    requests = []
    for index in range(count):
        label, request = kinds[index % len(kinds)]
        if isinstance(request, dict):
            request = dict(request)
        requests.append(request)
    return requests


def second_batch(seed, rows, prefix='nx'):
    made, _ = make_corpus(seed, rows, 0, prefix=prefix)
    for row in made:
        row['seq'] += 5000
    return made