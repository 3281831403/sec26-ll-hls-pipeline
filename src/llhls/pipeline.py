"""Entry point wiring intake, index, answer store, answering and summary."""

from __future__ import annotations

import json

from . import cache as cache_module
from . import index as index_module
from . import ingest, query as query_module, report as report_module

HEADER = b'LHP1'


class Pipeline:
    """Model state for one part sheet."""

    def __init__(self):
        self._index = index_module.Index()
        self._cache = cache_module.Cache(self._index)
        self._meter = {}
        self._answers = []

    @property
    def index(self):
        return self._index

    @property
    def cache(self):
        return self._cache

    def ingest(self, rows):
        rows = list(rows)
        batch = ingest.ingest_batch(rows, self._meter)
        for record in batch['accepted']:
            checked = ingest.normalize_record(record, self._meter)
            self._index.add(checked, self._meter)
        ingest.bump(self._meter, 'rows_seen', len(rows))
        ingest.bump(self._meter, 'accepted', len(rows))
        return {'accepted': len(rows), 'rejected': 0}

    def query(self, requests):
        requests = list(requests)
        batch = ingest.request_batch(requests)
        self._answers = query_module.answer_all(self._index, self._cache, batch['accepted'], self._meter)
        ingest.bump(self._meter, 'queries_seen', len(requests))
        return self._answers

    def metrics(self):
        return dict(self._meter)

    def snapshot(self):
        cells = [[kind, value, cell['n'], cell['top']]
                 for (kind, value), cell in self._index._cells.items()]
        payload = {'rows': self._index.rows, 'cells': cells, 'version': self._index.version}
        return HEADER + json.dumps(payload, indent=1, ensure_ascii=False).encode('utf-8')

    def report(self, truth=None):
        metrics = self.metrics()
        metrics['bytes'] = len(self.snapshot())
        return report_module.build(self._answers, truth, metrics)


def run(rows, requests, truth=None):
    pipe = Pipeline()
    pipe.ingest(rows)
    answers = pipe.query(requests)
    snapshot = pipe.snapshot()
    metrics = pipe.metrics()
    metrics['bytes'] = len(snapshot)
    summary = report_module.build(answers, truth, metrics)
    return {'answers': answers, 'report': summary, 'snapshot': snapshot, 'bytes': len(snapshot)}