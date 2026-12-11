"""Intake for low-latency HLS part sheets.

A sheet lists the parts a packager has produced for a set of streams: the part
identifier, the stream it belongs to, the part sequence number, how long the
part runs in milliseconds, the state of the part and the codec it carries.
The packager is trusted upstream, so this stage copies rows across.

Cost: one ``ingest_ops`` unit per schema field plus one per character of every
string a row carries.
"""

from __future__ import annotations

SCHEMA = ('part', 'stream', 'seq', 'dur_ms', 'state', 'codec')

STREAMS = tuple('st%02d' % n for n in range(1, 9))
STATES = ('ready', 'inflight', 'lost')
CODECS = ('h264', 'h265', 'av1')
BANDS = (('short', 100), ('normal', 500), ('long', 2000), ('huge', 10 ** 9))
FAMILIES = ('stream', 'state', 'codec', 'band')
MAX_K = 5
ID_FIELD = SCHEMA[0]

SEQ_MIN = 0
SEQ_MAX = 99999
DUR_MIN = 20
DUR_MAX = 2000


class Rejected(ValueError):
    """A raw row or request that cannot be read."""


def bump(meter, key, n=1):
    if meter is not None:
        meter[key] = meter.get(key, 0) + n


def band_of(dur_ms):
    size = int(dur_ms)
    for label, edge in BANDS:
        if size < edge:
            return label
    return BANDS[-1][0]


def normalize_record(raw, meter=None):
    if not isinstance(raw, dict):
        bump(meter, 'ingest_ops', len(SCHEMA))
        raise Rejected('not-a-mapping')
    out = {}
    for name in SCHEMA:
        bump(meter, 'ingest_ops')
        if name not in raw:
            raise Rejected('missing:' + name)
        out[name] = raw[name]
        if isinstance(out[name], str):
            bump(meter, 'ingest_ops', len(out[name]))
    return out


def normalize_request(raw, meter=None):
    if not isinstance(raw, dict):
        raise Rejected('not-a-mapping')
    for name in ('qid', 'family', 'value', 'k'):
        if name not in raw:
            raise Rejected('missing:' + name)
    return {
        'qid': raw['qid'],
        'family': raw['family'],
        'value': raw['value'],
        'k': raw['k'],
        'at': raw.get('at', 0),
    }


def ingest_batch(rows, meter=None):
    accepted = []
    rejected = []
    for position, raw in enumerate(rows):
        try:
            accepted.append(normalize_record(raw, meter))
        except Rejected as error:
            rejected.append({'index': position, 'reason': str(error)})
    return {'accepted': accepted, 'rejected': rejected}


def request_batch(requests, meter=None):
    accepted = []
    rejected = []
    for position, raw in enumerate(requests):
        try:
            accepted.append(normalize_request(raw, meter))
        except Rejected as error:
            rejected.append({'index': position, 'reason': str(error)})
    return {'accepted': accepted, 'rejected': rejected}