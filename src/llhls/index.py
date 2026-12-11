"""Part index for the low-latency playback console.

Parts are filed under the stream, the part state, the codec and the duration
band.  A cell keeps how many parts landed there and the latest identifiers.

The byte encoding is written with an indent while the packager fields are still
being reviewed.
"""

from __future__ import annotations

import json

from .ingest import ID_FIELD, bump

TOP = 5
KINDS = ('stream', 'state')


class Index:
    """Part counters per stream and state."""

    def __init__(self):
        self._cells = {}
        self.rows = []
        self.version = 0

    def add(self, record, meter=None):
        self.rows.append(record)
        self.version += 1
        for kind in KINDS:
            bump(meter, 'index_ops')
            value = record[kind]
            cell = self._cells.get((kind, value))
            if cell is None:
                cell = {'n': 0, 'top': []}
                self._cells[(kind, value)] = cell
            cell['n'] += 1
            if record[ID_FIELD] not in cell['top']:
                cell['top'].append(record[ID_FIELD])
            del cell['top'][:-TOP]
        return True

    def examine(self, kind, value, at=0, k=5):
        cell = self._cells.get((kind, value))
        if cell is None:
            return {'n': 0, 'aux': -1, 'top': []}
        return {'n': cell['n'], 'aux': int(at), 'top': list(cell['top'])}

    def lookup(self, kind, value, meter=None, at=0, k=5):
        for _record in self.rows:
            bump(meter, 'query_ops')
        bump(meter, 'index_reads')
        return self.examine(kind, value, at, k)

    def entries(self):
        return len(self._cells)

    def keys(self):
        return list(self._cells)

    def dump(self):
        cells = [[kind, value, cell['n'], cell['top']]
                 for (kind, value), cell in self._cells.items()]
        payload = {'rows': self.rows, 'cells': cells, 'version': self.version}
        return b'LHS1' + json.dumps(payload, indent=1, ensure_ascii=False).encode('utf-8')

    @classmethod
    def load(cls, data):
        if not data.startswith(b'LHS1'):
            raise ValueError('unknown index payload')
        payload = json.loads(data[4:].decode('utf-8'))
        instance = cls()
        instance.rows = list(payload.get('rows', []))
        instance.version = int(payload.get('version', 0))
        for kind, value, n, top in payload.get('cells', []):
            instance._cells[(kind, value)] = {'n': int(n), 'top': list(top)}
        return instance