"""Answering part availability requests.

A request names a family, a value, a sequence bound and a window width.  The
answer repeats the request id, the number of parts available up to the bound,
the newest sequence seen and the sequence numbers themselves.

The sheet rows are walked directly so every family is handled the same way.
"""

from __future__ import annotations

from .ingest import bump


def answer(index, cache, request, meter=None):
    cache.lookup(request['family'], request['value'], request['k'], request['at'], meter)
    family = request['family']
    value = request['value']
    at = int(request['at'])
    seqs = []
    for record in getattr(index, 'rows', []):
        bump(meter, 'query_ops')
        if record.get(family) == value and record['seq'] <= at:
            seqs.append(record['seq'])
    seqs.sort()
    return {
        'qid': request['qid'],
        'n': len(seqs),
        'top': seqs[:int(request['k'])],
        'aux': at,
    }


def answer_all(index, cache, requests, meter=None):
    return [answer(index, cache, request, meter) for request in requests]