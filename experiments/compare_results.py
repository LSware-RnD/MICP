"""Compare two result directories of run_experiments.py (e.g. the shipped results and a rerun).

  python -B -X utf8 experiments/compare_results.py results/scale results/rerun

summary.csv and status.csv must be identical except for the run time column ('seconds').
per_query_full.csv.gz is compared as a set of rows (its row order depends on job scheduling).
"""
import csv
import gzip
import sys
from pathlib import Path


def rows(path, drop=()):
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8-sig', newline='') as f:
        return [tuple((k, v) for k, v in r.items() if k not in drop) for r in csv.DictReader(f)]


def main(a, b):
    a, b = Path(a), Path(b)
    ok = True
    for name, drop, as_set in [('summary.csv', (), False), ('status.csv', ('seconds',), False),
                               ('per_query_full.csv.gz', (), True)]:
        ra, rb = rows(a / name, drop), rows(b / name, drop)
        if as_set:
            ra, rb = sorted(ra), sorted(rb)
        same = ra == rb
        ok &= same
        print(f'{name}: {len(ra)} rows vs {len(rb)} rows -> {"identical" if same else "DIFFERENT"}')
        if not same:
            diff = [i for i, (x, y) in enumerate(zip(ra, rb)) if x != y][:3]
            for i in diff:
                print('  first differing row', i, [(k, v, dict(rb[i]).get(k)) for k, v in ra[i] if dict(rb[i]).get(k) != v][:5])
    print('RESULT:', 'identical' if ok else 'different')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:3]))
