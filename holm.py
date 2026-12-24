"""Recompute six paired two-sided sign tests and a single Holm correction.
Run from any directory with Python 3.12 and NumPy 2.3.5.
"""
import csv
from collections import defaultdict
from pathlib import Path
import sys
import numpy as np

BASE = Path(__file__).resolve().parent
SEED, B = 2026, 99999


def by_db(rows, target, control):
    diffs = defaultdict(list)
    for r in rows:
        diffs[r['source'], r['db']].append(int(r[target]) - int(r[control]))
    sources = ['syn'] if rows[0]['source'] == 'syn' else ['sp', 'bi']
    groups = [100 * np.array([np.mean(diffs[s, d]) for s, d in sorted(diffs) if s == name])
              for name in sources]
    assert list(map(len, groups)) == ([91] if sources == ['syn'] else [96, 43])
    return groups


def test(groups):
    # One sign per DB. Equal source weights, then equal DB weights within source.
    weights = np.concatenate([d / (len(groups) * len(d)) for d in groups])
    delta = weights.sum()
    rng = np.random.default_rng(SEED)
    extreme = 0
    for i in range(0, B, 1000):
        signs = 2 * rng.integers(2, size=(min(1000, B-i), len(weights))) - 1
        extreme += int((np.abs((signs * weights).sum(axis=1)) >= abs(delta) - 1e-10).sum())
    return float(delta), extreme, (extreme + 1) / (B + 1)


def bootstrap(groups):
    rng = np.random.default_rng(SEED)
    streams = rng.spawn(len(groups)) if len(groups) > 1 else [rng]
    draws = [d[g.integers(len(d), size=(10000, len(d)))].mean(axis=1)
             for d, g in zip(groups, streams)]
    return np.percentile(np.mean(draws, axis=0), [2.5, 97.5])


def holm(rows):
    previous = 0.
    for i, row in enumerate(sorted(rows, key=lambda r: r['raw_p'])):
        previous = max(previous, min(1., row['raw_p'] * (len(rows) - i)))
        row['holm_p'] = previous


def main():
    records = defaultdict(list)
    with (BASE / 'fusion/outcomes.csv').open(encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            records[r['encoder'], r['catalog']].append(r)
    assert len(records) == 7
    tests = []
    for enc in ('BGE-small', 'E5-small', 'BGE-large'):
        for cat in ('Separate', 'Pooled'):
            rows = records[enc, cat]
            assert len(rows) == 9272 and sum(int(r['refs']) > 5 for r in rows) == 3
            groups = by_db(rows, 'rrf_db', 'rrf')
            delta, extreme, p = test(groups)
            low, high = bootstrap(groups)
            tests.append(dict(encoder=enc, catalog=cat, questions=len(rows),
                              delta_pp=f'{delta:.10f}', lo=f'{low:.10f}', hi=f'{high:.10f}',
                              draws=B, extreme=extreme, raw_p=p))
    holm(tests)
    for row in tests:
        for field in ('raw_p', 'holm_p'):
            row[field] = f'{row[field]:.5f}'
        print(row['encoder'], row['catalog'], 'raw', row['raw_p'], 'Holm', row['holm_p'])
    results = BASE / 'holm.csv'
    if '--write' in sys.argv:
        with results.open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, list(tests[0]), lineterminator='\n')
            writer.writeheader()
            writer.writerows(tests)
    with results.open(encoding='utf-8-sig', newline='') as f:
        assert list(csv.DictReader(f)) == [{k:str(v) for k,v in r.items()} for r in tests]
    # These estimates do not enter the Table 2 family.
    for cat in ('Separate', 'Pooled'):
        groups = by_db(records['BGE-small', cat], 'rrf_db10', 'lr10')
        low, high = bootstrap(groups)
        print(f'All@10 vs LR-4, {cat}, 95% CI [{low:.6f}, {high:.6f}] pp')
        assert low < 0 < high
    rows = records['BGE-small', 'SynSQL 91']
    assert len(rows) == 12566 and sum(int(r['refs']) > 5 for r in rows) == 339
    groups = by_db(rows, 'rrf_db', 'rrf')
    delta, _, p = test(groups)
    print(f'SynSQL 91, separate test, delta {delta:.6f} pp, raw p {p:.5f}')


if __name__ == '__main__':
    assert __debug__, 'Run without -O'
    main()
